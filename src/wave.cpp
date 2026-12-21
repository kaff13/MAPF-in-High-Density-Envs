#include "planner.hpp"

namespace hd {
// One tick of concurrent exchanges. Search backwards from each blocker,
// stopping at a vacancy. Only the first exchange is committed, so disjoint
// endpoints suffice and no space-time open list is needed.
Trace Planner::wave_moves(const Cells& blockers) {
    Timer timer{result.stats.search_ms};
    Trace moves;
    int free = vacancy_count;
    Mask locked(g.size);
    Cells exhausted(g.size, -1);
    Cells priority(g.size), parent(g.size), visit(g.size, -1), queue;
    for (int i = 0; i < targets; ++i) {
        const auto& r = routes[i];
        locked[pos[i]] = 1;
        if (r.step + 1 < ready[i] && owner[r.next()] < 0 && !locked[r.next()]) {
            locked[r.next()] = 1;
            --free;
        }
        for (int j = r.step + 1; j < ready[i]; ++j)
            priority[r.path[j]] = std::max(priority[r.path[j]], int(r.path.size()) - j);
    }
    for (int i : fragile) {
        int c = goals[i];
        priority[c] = inf;
        if (owner[c] < 0 && !locked[c]) {
            locked[c] = 1;
            --free;
        }
    }
    // A blocker occurs once per phase. Its id doubles as the visitation stamp.
    for (int b : blockers) {
        if (!free) break;
        if (locked[b] || exhausted[b] >= priority[b]) continue;
        ++result.stats.waves;
        queue.clear();
        queue.push_back(b);
        visit[b] = b;
        int hole = -1;
        for (int head = 0; head < int(queue.size()) && head < opt.vacancy_limit && hole < 0;
             ++head) {
            const int c = queue[head];
            ++result.stats.wave_cells;
            for (int n : g.neighbors[c]) {
                if (n < 0 || g.wall[n] || locked[n] || visit[n] == b) continue;
                visit[n] = b;
                if (priority[n] > priority[b]) continue;
                parent[n] = c;
                if (owner[n] < 0) {
                    hole = n;
                    break;
                }
                queue.push_back(n);
            }
        }
        if (hole < 0) {
            // Locks only accumulate. A completely explored component stays empty
            // of usable vacancies at equal or lower priority thresholds.
            if (int(queue.size()) <= opt.vacancy_limit) {
                for (int c : queue)
                    exhausted[c] = std::max(exhausted[c], priority[b]);
            } else
                ++result.stats.wave_limits;
            continue;
        }
        --free;
        const int from = parent[hole];
        locked[hole] = locked[from] = 1;
        moves.push_back({hole, from});
        ++result.stats.assignments;
    }
    if (free) feed_routes(locked, moves);
    return moves;
}
} // namespace hd
