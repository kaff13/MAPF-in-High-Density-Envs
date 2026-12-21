#include "planner.hpp"

namespace hd {
int Planner::commit_depth(const Cells& requests) {
    if (!opt.adaptive_commit) return opt.commit_steps;
    int active = 0, delayed = 0, progress = 0, shared = 0;
    for (int i = 0; i < targets; ++i) {
        if (!routes[i].left()) continue;
        ++active;
        delayed += stalled[i] >= 2;
        progress += stalled[i] == 0;
    }
    for (int b : requests)
        shared += pending.contains(b);
    if (!progress || (recent_attempts && recent_hits * 2 < recent_attempts) ||
        shared * 2 < int(pending.size())) {
        ++result.stats.commit_resets;
        return 1;
    }
    return delayed * 3 > active ? 2 : opt.commit_steps;
}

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
    const int depth = commit_depth(blockers);
    recent_hits = recent_attempts = 0;
    decltype(pending) next;
    if (depth > 1) next.reserve(pending.size());
    // A blocker occurs once per phase. Its id doubles as the visitation stamp.
    for (int b : blockers) {
        if (!free) break;
        if (locked[b] || exhausted[b] >= priority[b]) continue;
        if (depth > 1) {
            auto it = pending.find(b);
            if (it != pending.end() && it->second.next + 1 < depth) {
                ++recent_attempts;
                ++result.stats.commit_candidates;
                auto hint = it->second;
                int hole = hint.cells[hint.next], from = hint.cells[hint.next + 1];
                // Recheck the entire remaining path against this tick's
                // target priorities, reservations, and earlier wave exchanges.
                bool valid = owner[hole] < 0 && !locked[hole] && priority[hole] <= priority[b];
                for (int i = hint.next + 1; valid && i <= hint.last; ++i) {
                    int c = hint.cells[i];
                    valid = owner[c] >= targets && !locked[c] && priority[c] <= priority[b];
                }
                if (valid) {
                    locked[hole] = locked[from] = 1;
                    moves.push_back({hole, from});
                    --free;
                    ++result.stats.assignments;
                    ++result.stats.commit_hits;
                    ++recent_hits;
                    ++hint.next;
                    if (hint.next < hint.last && hint.next + 1 < depth) next.emplace(b, hint);
                    continue;
                }
            }
        }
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
        if (depth > 1 && from != b) {
            Continuation hint;
            hint.cells[0] = from;
            for (int c = from; c != b && hint.last + 1 < depth;) {
                c = parent[c];
                hint.cells[++hint.last] = c;
            }
            next.emplace(b, hint);
        }
        locked[hole] = locked[from] = 1;
        moves.push_back({hole, from});
        ++result.stats.assignments;
    }
    if (opt.commit_steps > 1) pending.swap(next);
    if (opt.flow && free) feed_routes(locked, moves);
    return moves;
}
} // namespace hd
