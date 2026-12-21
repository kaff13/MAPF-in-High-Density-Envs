#include "planner.hpp"

namespace hd {
// Empty fragile goals before the incoming target seals the final approach.
// A hole on such a goal is protected from later vacancy assignments.
void Planner::protect_goals(Cells& requests) {
    for (int i : fragile) {
        const int c = goals[i];
        if (owner[c] < targets) continue;
        auto& r = routes[i];
        if (r.left() == 2 && g.distance(r.next(), c) == 1) ready[i] = r.step + 1;
        auto it = std::find(requests.begin(), requests.end(), c);
        if (it != requests.end()) requests.erase(it);
        requests.insert(requests.begin(), c);
    }
}

// Build the complete maneuver on a private occupancy map before committing.
// Two independent vacancies next to q let the target step aside, the blocker
// leave via q, and the target return to q and enter its destination.
bool Planner::unseal() {
    for (int i = 0; i < targets; ++i) {
        auto& r = routes[i];
        const int q = pos[i], b = goals[i];
        if (r.left() != 1 || owner[b] < targets) continue;
        bool sealed = true;
        for (int n : g.neighbors[b])
            if (n >= 0 && n != b && !g.wall[n] && (owner[n] < 0 || owner[n] >= targets))
                sealed = false;
        if (!sealed) continue;
        Cells exits;
        for (int n : g.neighbors[q])
            if (n >= 0 && n != q && n != b && !g.wall[n] && (owner[n] < 0 || owner[n] >= targets))
                exits.push_back(n);
        if (exits.size() < 2) continue;
        // Avoid remaining here for the entire horizon if just one vacancy exists.
        if (vacancy_count < 2) return false;
        Cells scratch = owner;
        std::vector<std::pair<int, int>> steps;
        auto move = [&](int a, int d) {
            steps.emplace_back(a, d);
            scratch[d] = scratch[a];
            scratch[a] = -1;
        };
        auto clear = [&](int start, int held) {
            if (scratch[start] < 0) return true;
            Cells pred(g.size, -1), queue{start};
            pred[start] = start;
            for (int head = 0; head < int(queue.size()) && head < opt.vacancy_limit; ++head) {
                int c = queue[head];
                for (int n : g.neighbors[c]) {
                    if (n < 0 || g.wall[n] || n == held || n == b || pred[n] != -1) continue;
                    if (scratch[n] >= 0 && scratch[n] < targets) continue;
                    pred[n] = c;
                    if (scratch[n] < 0) {
                        for (int v = n; v != start; v = pred[v])
                            move(pred[v], v);
                        return true;
                    }
                    queue.push_back(n);
                }
            }
            return false;
        };
        int first = -1, second = -1;
        for (int n : exits) {
            if (!clear(n, first)) continue;
            if (first < 0)
                first = n;
            else {
                second = n;
                break;
            }
        }
        if (second < 0) continue;
        move(q, first);
        move(b, q);
        move(q, second);
        move(first, q);
        move(q, b);
        if (result.frames.size() - 1 + steps.size() > size_t(opt.ticks)) continue;
        for (auto [src, dst] : steps) {
            pos[owner[src]] = dst;
            owner[dst] = owner[src];
            owner[src] = -1;
            result.frames.push_back(pos);
        }
        r.refresh(b);
        ++result.stats.unsealed;
        result.stats.maneuver_ticks += int(steps.size());
        ++result.stats.advances;
        return true;
    }
    return false;
}
} // namespace hd
