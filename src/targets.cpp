#include "planner.hpp"
#include <numeric>
#include <set>
#include <stdexcept>

namespace hd {
void Route::reset(Cells cells) {
    path = std::move(cells);
    first.clear();
    for (int i = 0; i < int(path.size()); ++i)
        first.emplace(path[i], i);
    step = 0;
    refresh(path.front());
}

void Route::refresh(int cell) {
    // A scheduled side trip can vacate an intersection for another target.
    // Skip only contiguous waits. A later return is a separate visit.
    if (preserve) {
        if (path[step] != cell) {
            if (!left() || next() != cell) throw std::logic_error("target left ordered route");
            ++step;
        }
        while (left() && next() == cell)
            ++step;
        return;
    }
    auto it = std::find(path.rbegin(), path.rend(), cell);
    if (it == path.rend()) throw std::logic_error("target left its route");
    step = int(path.rend() - it) - 1;
}

Planner::Planner(const Grid& grid, const Cells& starts, const Cells& tasks, const Options& options)
    : grid(grid), opt(options), goals(tasks), targets(int(tasks.size())), pos(starts),
      owner(grid.size, -1), routes(targets),
      search{grid, result.stats, distance, initial, supply_cost} {
    if (!targets || tasks.size() > starts.size() || opt.ticks < 1 || opt.ticks > Options::max_ticks)
        throw std::invalid_argument("invalid tasks or planner options");
    if (opt.transit) result.stats.lane_pairs = lanes.detect(grid);
    ready.resize(targets);
    Mask used = grid.wall;
    for (int cell : tasks) {
        if (used.at(cell)) throw std::invalid_argument("invalid goal");
        used[cell] = 1;
    }
    if (opt.transit) {
        for (int i = 0; i < targets; ++i) {
            int exits = 0;
            for (int neighbor : grid.neighbors[goals[i]])
                if (neighbor >= 0 && !used[neighbor]) ++exits;
            if (exits < 2) fragile.push_back(i);
        }
        // Keep at least one vacancy mobile elsewhere.
        const auto vacancies = std::count(grid.wall.begin(), grid.wall.end(), 0) - int(pos.size());
        if (vacancies <= int(fragile.size())) fragile.resize(vacancies > 0 ? vacancies - 1 : 0);
        result.stats.protected_goals = int(fragile.size());
    }
    for (int i = 0; i < int(pos.size()); ++i) {
        const int cell = pos[i];
        if (grid.wall.at(cell) || owner[cell] >= 0) throw std::invalid_argument("invalid start");
        owner[cell] = i;
    }
    initial = owner;
    result.frames.push_back(pos);
}

Cells Planner::holes() const {
    Cells empty;
    for (int cell = 0; cell < grid.size; ++cell)
        if (!grid.wall[cell] && owner[cell] < 0) empty.push_back(cell);
    return empty;
}

bool Planner::initialize() {
    Timer timer{result.stats.init_ms};
    auto empty = holes();
    if (empty.empty()) throw std::invalid_argument("at least one vacancy required");
    vacancy_count = int(empty.size());
    // Manhattan distance to vacancies ignores walls, unlike physical reachability.
    distance = grid.distances(empty, Mask(grid.size));
    Cells priority(targets);
    std::iota(priority.begin(), priority.end(), 0);
    std::stable_sort(priority.begin(), priority.end(), [&](int a, int b) {
        return grid.distance(pos[a], goals[a]) > grid.distance(pos[b], goals[b]);
    });
    if (result.stats.restarts) std::rotate(priority.begin(), priority.begin() + 1, priority.end());
    std::set<Cells> tried;
    while (tried.insert(priority).second) {
        int failed = -1;
        if (plan_routes(priority, failed)) {
            if (ordered) preserve_visits();
            return true;
        }
        // A reachability failure cannot be repaired by changing the priority.
        if (failed < 0) return false;
        auto target = std::find(priority.begin(), priority.end(), failed);
        std::rotate(priority.begin(), target, target + 1);
    }
    result.stats.stop = result.stats.limits ? "target_limit" : "priority_cycle";
    return false;
}

// On a failed search, report the target to move to the front of the next pass.
bool Planner::plan_routes(const Cells& priority, int& failed) {
    supply_cost.clear();
    ordered = false;
    Reservations reserved;

    for (int i : priority) {
        Mask blocked = grid.wall;
        auto current = reserved;
        for (int j : priority)
            if (i != j) {
                blocked[goals[j]] = 1;
                current.reserve({pos[j], pos[j]}, false);
            }
        if (grid.distances({goals[i]}, blocked)[pos[i]] == inf && !blocked[pos[i]]) {
            result.stats.disconnected_target = i;
            result.stats.stop = "disconnected";
            return false;
        }
        if (opt.transit && !ordered && !current.edges.empty() &&
            !current.reachable(grid, pos[i], goals[i], blocked)) {
            // Keep all time-indexed reservations. The absolute edge ban
            // would make this route impossible regardless of the horizon.
            ordered = true;
            ++result.stats.relaxations;
            current.edges.clear();
            reserved.edges.clear();
        }
        if (opt.transit && result.stats.lane_pairs)
            lanes.costs(grid, pos[i], goals[i], initial, 1, supply_cost);
        auto path = search.path(pos[i], goals[i], blocked, current, opt.target_limit, true,
                                opt.transit ? 1 : 0);
        if (path.empty()) {
            failed = i;
            return false;
        }
        routes[i].preserve = false;
        routes[i].reset(std::move(path));
        // Vertex reservations at t-1, t and t+1 already forbid simultaneous swaps.
        // In timed mode, permit later traffic in the reverse direction.
        reserved.reserve(routes[i].path, !ordered);
    }
    return true;
}

// Timed reservations allow separate visits to the same intersection.
void Planner::preserve_visits() {
    for (int i = 0; i < targets; ++i) {
        routes[i].preserve = true;
        routes[i].step = 0;
        routes[i].refresh(pos[i]);
    }
}
} // namespace hd
