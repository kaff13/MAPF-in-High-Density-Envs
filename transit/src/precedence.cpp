#include "planner.hpp"

namespace hd {
// Real execution can lag behind the target routes because blockers must move.
// For each shared cell, grant service only to its earliest still-pending visit.
// An agent already there is protected by the usual start-of-tick vacancy rule.
void Planner::update_ready() {
    for (int i = 0; i < targets; ++i)
        ready[i] = int(routes[i].path.size());
    if (!ordered) return;
    // A one-cell cut and its two mouths need a vacancy to let the blocker
    // inside move. Do not let two waiting targets seal both mouths.
    if (opt.token && gate.openings.size() == 1) {
        const int center = gate.openings[0];
        Cells entry(targets, -1);
        int turn = -1;
        for (int i = 0; i < targets; ++i) {
            const auto& r = routes[i];
            auto it = std::find(r.path.begin() + r.step, r.path.end(), center);
            if (it == r.path.end()) continue;
            entry[i] = int(it - r.path.begin());
            if (turn < 0 || entry[i] < entry[turn]) turn = i;
        }
        for (int i = 0; i < targets; ++i) {
            if (entry[i] < 0 || i == turn || g.distance(pos[i], center) <= 1) continue;
            const auto& r = routes[i];
            for (int j = r.step + 1; j <= entry[i]; ++j)
                if (g.distance(r.path[j], center) <= 1) {
                    ready[i] = j;
                    if (j == r.step + 1) ++result.stats.holds;
                    break;
                }
        }
    }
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
