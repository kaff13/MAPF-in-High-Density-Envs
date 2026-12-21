#include "planner.hpp"

namespace hd {
// Real execution can lag behind the target routes because blockers must move.
// For each shared cell, grant service only to its earliest still-pending visit.
// An agent already there is protected by the usual start-of-tick vacancy rule.
void Planner::update_ready() {
    for (int i = 0; i < targets; ++i)
        ready[i] = int(routes[i].path.size());
    if (!ordered) return;
    Cells earliest(g.size, inf);
    for (int i = 0; i < targets; ++i) {
        const auto& r = routes[i];
        for (int j = r.step + 1; j < ready[i]; ++j)
            earliest[r.path[j]] = std::min(earliest[r.path[j]], j);
    }
    for (int i = 0; i < targets; ++i) {
        const auto& r = routes[i];
        for (int j = r.step + 1; j < ready[i]; ++j) {
            if (earliest[r.path[j]] < j) {
                ready[i] = j;
                if (j == r.step + 1) ++result.stats.yields;
                break;
            }
        }
    }
}
} // namespace hd
