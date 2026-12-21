// Native baseline only. Transit uses wave.cpp instead.
#include "planner.hpp"
namespace hd {
Mask Planner::excluded_route(int blocker) const {
    Mask blocked = grid.wall;
    for (int i = 0; i < targets; ++i)
        blocked[pos[i]] = 1;
    for (const auto& route : routes) {
        auto it = route.first.find(blocker);
        if (it != route.first.end())
            for (int k = route.step; k < it->second; ++k)
                blocked[route.path[k]] = 1;
    }
    return blocked;
}

std::vector<std::pair<int, int>> Planner::assign(const Cells& blockers) {
    Timer timer{result.stats.select_ms};
    Cells available = holes();
    Cells protected_until(grid.size, -1), penalties(grid.size), touched;
    for (auto& route : routes) {
        for (int j = route.step; j < int(route.path.size()); ++j) {
            int cell = route.path[j];
            protected_until[cell] =
                std::max(protected_until[cell], int(route.path.size()) - route.first.at(cell) - 1);
        }
    }
    std::vector<std::pair<int, int>> pairs;

    for (int blocker : blockers) {
        int remaining = inf;
        for (int cell : touched)
            penalties[cell] = 0;
        touched.clear();
        for (auto& route : routes) {
            auto it = route.first.find(blocker);
            if (it == route.first.end()) continue;
            remaining = std::min(remaining, int(route.path.size()) - it->second - 1);
            for (int k = it->second; k < int(route.path.size()); ++k) {
                int cell = route.path[k];
                touched.push_back(cell);
                penalties[cell] =
                    std::max(penalties[cell], grid.distance(cell, route.path[route.step]));
            }
        }

        // Preserve the first minimum in column-major order.
        auto best = available.end();
        int cost = inf;
        for (auto it = available.begin(); it != available.end(); ++it) {
            const int cell = *it;
            if (protected_until[cell] > remaining) continue;
            const int candidate = grid.distance(cell, blocker) + penalties[cell];
            if (candidate < cost) {
                best = it;
                cost = candidate;
            }
        }
        if (best == available.end()) break;
        pairs.emplace_back(*best, blocker);
        available.erase(best);
        ++result.stats.assignments;
    }
    return pairs;
}
Trace Planner::evacuate(const std::vector<std::pair<int, int>>& pairs) {
    Timer timer{result.stats.search_ms};
    Reservations reserved;
    Trace paths;
    for (auto [hole, blocker] : pairs) {
        auto blocked = excluded_route(blocker);

        auto path =
            search.path(hole, blocker, blocked, reserved, Options::base_vacancy_limit, false);
        reserved.reserve(path, false);
        paths.push_back(std::move(path));
    }
    return paths;
}
} // namespace hd
