#include "planner.hpp"
#include <cstdlib>

namespace hd {
int Gate::side(const Grid& g, int c) const {
    return (axis == 0 ? c / g.height : c % g.height) - index;
}

// A conservative detector for a single wall with one narrow crossing.
// Ignore perimeter cuts, separated openings and long parallel aisles.
void Gate::detect(const Grid& g) {
    for (int dim : {0, 1}) {
        int length = dim == 0 ? g.width : g.height;
        int span = dim == 0 ? g.height : g.width;
        if (span < 6) continue;
        auto at = [&](int x, int y) { return dim == 0 ? x * g.height + y : y * g.height + x; };
        for (int x = 2; x < length - 2; ++x) {
            Cells candidates;
            int adjacent[2]{};
            for (int y = 0; y < span; ++y) {
                if (!g.wall[at(x, y)]) candidates.push_back(y);
                adjacent[0] += !g.wall[at(x - 1, y)];
                adjacent[1] += !g.wall[at(x + 1, y)];
            }
            if (candidates.empty() || candidates.size() > 3 ||
                candidates.back() - candidates.front() + 1 != int(candidates.size()) ||
                std::min(adjacent[0], adjacent[1]) <= int(candidates.size()))
                continue;
            axis = dim;
            index = x;
            for (int y : candidates)
                openings.push_back(at(x, y));
            return;
        }
    }
}

// Positive means demand on the high-coordinate side exceeds its local supply.
int Planner::scarcity() const {
    int balance[2]{};
    for (const auto& r : routes) {
        for (int j = r.step + 1; j <= r.step + std::min(12, r.left()); ++j) {
            if (gate.side(g, r.path[j]) == 0) {
                int from = gate.side(g, r.path[j - 1]);
                if (from) ++balance[from > 0];
                break;
            }
        }
    }
    if (!balance[0] && !balance[1]) return 0;
    for (int c : holes()) {
        int side = gate.side(g, c);
        if (side && std::any_of(gate.openings.begin(), gate.openings.end(),
                                [&](int a) { return g.distance(c, a) <= 4; }))
            --balance[side > 0];
    }
    return std::max(0, balance[1]) - std::max(0, balance[0]);
}
} // namespace hd
