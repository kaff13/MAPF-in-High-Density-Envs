// Native baseline only. Transit uses wave.cpp instead.
#include "planner.hpp"
namespace hd {
Mask Planner::excluded_route(int blocker) const {
    Mask blocked = g.wall;
    for (int i = 0; i < targets; ++i)
        blocked[pos[i]] = 1;
    for (const auto& r : routes) {
        auto it = r.first.find(blocker);
        if (it != r.first.end())
            for (int k = r.step; k < it->second; ++k)
                blocked[r.path[k]] = 1;
    }
    return blocked;
}

std::vector<std::pair<int, int>> Planner::assign(const Cells& blockers) {
    Timer timer{result.stats.select_ms};
    Cells available = holes();
    Cells protected_until(g.size, -1), penalties(g.size), touched;
    for (auto& r : routes) {
        for (int j = r.step; j < int(r.path.size()); ++j) {
            int c = r.path[j];
            protected_until[c] =
                std::max(protected_until[c], int(r.path.size()) - r.first.at(c) - 1);
        }
    }
    std::vector<std::pair<int, int>> pairs;

    for (int b : blockers) {
        int remaining = inf;
        for (int c : touched)
            penalties[c] = 0;
        touched.clear();
        for (auto& r : routes) {
            auto it = r.first.find(b);
            if (it == r.first.end()) continue;
            remaining = std::min(remaining, int(r.path.size()) - it->second - 1);
            for (int k = it->second; k < int(r.path.size()); ++k) {
                int c = r.path[k];
                touched.push_back(c);
                penalties[c] = std::max(penalties[c], g.distance(c, r.path[r.step]));
            }
        }

        // Preserve the first minimum in column-major order.
        auto best = available.end();
        int cost = inf;
        for (auto it = available.begin(); it != available.end(); ++it) {
            const int c = *it;
            if (protected_until[c] > remaining) continue;
            const int candidate = g.distance(c, b) + penalties[c];
            if (candidate < cost) {
                best = it;
                cost = candidate;
            }
        }
        if (best == available.end()) break;
        pairs.emplace_back(*best, b);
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

        auto path = search.path(hole, blocker, blocked, reserved, 10000, false);
        reserved.reserve(path, false);
        paths.push_back(std::move(path));
    }
    return paths;
}
} // namespace hd
