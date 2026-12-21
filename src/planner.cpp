#include "planner.hpp"
#include <numeric>
#include <set>
#include <stdexcept>

namespace hd {
bool Planner::finished() const { return std::equal(goals.begin(), goals.end(), pos.begin()); }

Cells Planner::blockers() const {
    Cells requests, rank(grid.size), seen(grid.size, -1);
    for (int i = 0; i < targets; ++i) {
        const auto& route = routes[i];
        int limit = opt.transit ? opt.window : 0;
        int count = 0;
        for (int j = route.step + 1; j < ready[i]; ++j) {
            int cell = route.path[j];
            if (owner[cell] < targets || seen[cell] == i) continue;
            if (limit && ++count > limit) break;
            seen[cell] = i;
            if (!rank[cell]) requests.push_back(cell);
            int urgency = int(route.path.size()) - route.first.at(cell) + 1;
            rank[cell] = std::max(rank[cell], urgency);
        }
    }
    std::stable_sort(requests.begin(), requests.end(),
                     [&](int a, int b) { return rank[a] > rank[b]; });
    prioritize_intersections(requests);
    return requests;
}

// Preserve PHANS' dependency ordering when target paths intersect.
void Planner::prioritize_intersections(Cells& requests) const {
    std::vector<std::pair<int, int>> dependencies;
    for (int i = 0; i < targets; ++i) {
        if (!routes[i].left()) continue;
        for (int j = 0; j < targets; ++j) {
            if (i == j) continue;
            const auto& route = routes[j];
            const int end = std::min(int(route.path.size()) - 1, routes[i].step);
            if (end <= route.step) continue;
            auto last = route.path.begin() + end;
            if (std::find(route.path.begin() + route.step, last, routes[i].next()) == last)
                continue;
            bool pending = std::any_of(dependencies.begin(), dependencies.end(),
                                       [j](auto dep) { return dep.first == j; });
            dependencies.emplace(pending ? dependencies.end() : dependencies.begin(), i, j);
        }
    }
    for (auto [i, j] : dependencies) {
        const auto& route = routes[j];
        int end = std::min(int(route.path.size()), route.first.at(routes[i].next()) + 2);
        for (int k = end - 1; k >= route.step; --k) {
            auto it = std::find(requests.begin(), requests.end(), route.path[k]);
            if (it != requests.end()) std::rotate(requests.begin(), it, it + 1);
        }
    }
}

// owner is fixed for this tick. next also includes destinations claimed earlier
// in the tick. Both must be free, even if an agent is already leaving the cell.
bool Planner::advance_targets(Cells& next) {
    bool advanced = false;
    for (int i = 0; i < targets; ++i) {
        const auto& route = routes[i];
        if (!route.left() || route.step + 1 >= ready[i]) continue;
        const int destination = route.next();
        if (owner[destination] >= 0 || next[destination] >= 0) continue;
        next[pos[i]] = -1;
        pos[i] = destination;
        next[destination] = i;
        ++result.stats.advances;
        advanced = true;
    }
    return advanced;
}

bool Planner::move_blockers(Trace& paths, Cells& next) {
    bool moved = false;
    for (auto& path : paths) {
        // A vacancy may have crossed another empty cell. Use the last eligible position.
        int k = int(path.size()) - 1;
        while (k >= 0 && (owner[path[k]] >= targets || next[path[k]] >= targets))
            --k;
        if (k < 0 || k + 1 >= int(path.size()) || next[path[k]] >= 0) continue;
        const int src = path[k + 1], dst = path[k];
        if (owner[src] < targets || next[src] != owner[src] || owner[dst] >= 0) continue;
        next[dst] = owner[src];
        pos[next[dst]] = dst;
        next[src] = -1;
        path.erase(path.begin());
        moved = true;
    }
    return moved;
}

void Planner::execute(Trace& paths) {
    Timer timer{result.stats.execute_ms};
    // Transit replans after one tick. Base keeps moving vacancies until a target advances.
    int deadline = opt.transit ? int(result.frames.size()) : opt.ticks;
    while (int(result.frames.size()) <= deadline) {
        Cells next = owner;
        const bool advanced = advance_targets(next);
        const bool moved = move_blockers(paths, next);
        owner.swap(next);
        result.frames.push_back(pos);
        if (finished() || advanced) break;
        if (!moved && opt.transit) break;
    }
    for (int i = 0; i < targets; ++i)
        routes[i].refresh(pos[i]);
}

Result Planner::run() {
    if (!initialize()) return std::move(result);
    std::set<Cells> seen;
    while (!finished() && int(result.frames.size()) <= opt.ticks) {
        if (opt.transit && unseal()) {
            seen.clear();
            continue;
        }
        // Blockers are interchangeable. Keep exact states until one bounded reroute.
        if (opt.transit && targets > 1 && !result.stats.restarts) {
            auto state = holes();
            state.insert(state.end(), pos.begin(), pos.begin() + targets);
            if (!seen.insert(std::move(state)).second) {
                ++result.stats.restarts;
                initial = owner;
                if (!initialize()) return std::move(result);
            }
        }
        ++result.stats.phases;
        update_ready();
        auto requests = blockers();
        if (opt.transit) protect_goals(requests);
        auto paths = opt.transit ? wave_moves(requests) : evacuate(assign(requests));
        const int advances = result.stats.advances;
        execute(paths);
        // Route progress is monotone between reroutes. Returning to a cell
        // later in the schedule is deliberate, not evidence of a cycle.
        if (opt.transit && result.stats.advances > advances) seen.clear();
    }
    if (!finished()) result.stats.stop = "tick_limit";
    if (opt.transit && finished()) {
        Timer timer{result.stats.post_ms};
        auto shorter = compact(result.frames, grid.size, targets, &result.stats);
        result.stats.saved_ticks = int(result.frames.size() - shorter.size());
        result.frames.swap(shorter);
        polish(grid, targets, result);
    }
    return std::move(result);
}

Result solve(const Grid& grid, const Cells& starts, const Cells& goals, const Options& options) {
    return Planner(grid, starts, goals, options).run();
}
} // namespace hd
