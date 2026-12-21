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
    : g(grid), opt(options), goals(tasks), targets(int(tasks.size())), pos(starts),
      owner(g.size, -1), routes(targets), search{g, result.stats, distance, initial, supply_cost} {
    if (!targets || tasks.size() > starts.size() || opt.ticks < 1 || opt.ticks > 100000)
        throw std::invalid_argument("invalid tasks or planner options");
    if (opt.transit) result.stats.lane_pairs = lanes.detect(g);
    ready.resize(targets);
    Mask used = g.wall;
    for (int c : tasks) {
        if (used.at(c)) throw std::invalid_argument("invalid goal");
        used[c] = 1;
    }
    if (opt.transit) {
        for (int i = 0; i < targets; ++i) {
            int exits = 0;
            for (int n : g.neighbors[goals[i]])
                if (n >= 0 && !used[n]) ++exits;
            if (exits < 2) fragile.push_back(i);
        }
        // Keep at least one vacancy mobile elsewhere.
        const auto vacancies = std::count(g.wall.begin(), g.wall.end(), 0) - int(pos.size());
        if (vacancies <= int(fragile.size())) fragile.resize(vacancies > 0 ? vacancies - 1 : 0);
        result.stats.protected_goals = int(fragile.size());
    }
    for (int i = 0; i < int(pos.size()); ++i) {
        const int c = pos[i];
        if (g.wall.at(c) || owner[c] >= 0) throw std::invalid_argument("invalid start");
        owner[c] = i;
    }
    initial = owner;
    result.frames.push_back(pos);
}

Cells Planner::holes() const {
    Cells empty;
    for (int c = 0; c < g.size; ++c)
        if (!g.wall[c] && owner[c] < 0) empty.push_back(c);
    return empty;
}

bool Planner::initialize() {
    Timer timer{result.stats.init_ms};
    auto empty = holes();
    if (empty.empty()) throw std::invalid_argument("at least one vacancy required");
    vacancy_count = int(empty.size());
    // Manhattan distance transform ignores walls exactly as in Engineering.
    distance = g.distances(empty, Mask(g.size));
    Cells priority(targets);
    std::iota(priority.begin(), priority.end(), 0);
    std::stable_sort(priority.begin(), priority.end(), [&](int a, int b) {
        return g.distance(pos[a], goals[a]) > g.distance(pos[b], goals[b]);
    });
    if (result.stats.restarts) std::rotate(priority.begin(), priority.begin() + 1, priority.end());
    std::set<Cells> tried;
    while (tried.insert(priority).second) {

        supply_cost.clear();
        ordered = false;
        Reservations reserved;
        int failed = -1;
        for (int i : priority) {
            Mask blocked = g.wall;
            auto current = reserved;
            for (int j : priority)
                if (i != j) {
                    blocked[goals[j]] = 1;
                    current.reserve({pos[j], pos[j]}, false);
                }
            if (g.distances({goals[i]}, blocked)[pos[i]] == inf && !blocked[pos[i]]) {
                result.stats.stop = "disconnected";
                return false;
            }
            if (opt.transit && !ordered && !current.edges.empty() &&
                !current.reachable(g, pos[i], goals[i], blocked)) {
                // Keep all time-indexed reservations. The absolute edge ban
                // would make this route impossible regardless of the horizon.
                ordered = true;
                ++result.stats.relaxations;
                current.edges.clear();
                reserved.edges.clear();
            }
            if (opt.transit && result.stats.lane_pairs)
                lanes.costs(g, pos[i], goals[i], initial, 1, supply_cost);
            auto path = search.path(pos[i], goals[i], blocked, current, opt.target_limit, true,
                                    opt.transit ? 1 : 0);
            if (path.empty()) {
                failed = i;
                break;
            }
            routes[i].preserve = false;
            routes[i].reset(std::move(path));
            // Vertex reservations at t-1, t and t+1 already forbid simultaneous swaps.
            // In timed mode, permit later traffic in the reverse direction.
            reserved.reserve(routes[i].path, !ordered);
        }
        if (failed < 0) {
            if (ordered) {
                for (int i = 0; i < targets; ++i) {
                    routes[i].preserve = true;
                    routes[i].step = 0;
                    routes[i].refresh(pos[i]);
                }
            }
            return true;
        }
        std::rotate(priority.begin(), std::find(priority.begin(), priority.end(), failed),
                    std::find(priority.begin(), priority.end(), failed) + 1);
    }
    result.stats.stop = result.stats.limits ? "target_limit" : "priority_cycle";
    return false;
}

} // namespace hd
