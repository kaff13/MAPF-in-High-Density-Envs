#include "planner.hpp"

namespace hd {
// One tick of concurrent exchanges. Search backwards from each blocker,
// stopping at a vacancy. Only the first exchange is committed, so disjoint
// endpoints suffice and no space-time open list is needed.
Trace Planner::wave_moves(const Cells& blockers) {
    Timer timer{result.stats.search_ms};
    Trace moves;
    int available = vacancy_count;
    Mask locked(grid.size);
    Cells exhausted(grid.size, -1);
    Cells priority(grid.size), parent(grid.size), visit(grid.size, -1), queue;
    for (int i = 0; i < targets; ++i) {
        const auto& route = routes[i];
        locked[pos[i]] = 1;
        if (route.step + 1 < ready[i] && owner[route.next()] < 0 && !locked[route.next()]) {
            locked[route.next()] = 1;
            --available;
        }
        for (int j = route.step + 1; j < ready[i]; ++j)
            priority[route.path[j]] = std::max(priority[route.path[j]], int(route.path.size()) - j);
    }
    for (int i : fragile) {
        int cell = goals[i];
        priority[cell] = inf;
        if (owner[cell] < 0 && !locked[cell]) {
            locked[cell] = 1;
            --available;
        }
    }
    // A blocker occurs once per phase. Its id doubles as the visitation stamp.
    for (int blocker : blockers) {
        if (!available) break;
        if (locked[blocker] || exhausted[blocker] >= priority[blocker]) continue;
        ++result.stats.waves;
        queue.clear();
        queue.push_back(blocker);
        visit[blocker] = blocker;
        int hole = -1;
        for (int head = 0; head < int(queue.size()) && head < opt.vacancy_limit && hole < 0;
             ++head) {
            const int cell = queue[head];
            ++result.stats.wave_cells;
            for (int neighbor : grid.neighbors[cell]) {
                if (neighbor < 0 || grid.wall[neighbor] || locked[neighbor] ||
                    visit[neighbor] == blocker)
                    continue;
                visit[neighbor] = blocker;
                if (priority[neighbor] > priority[blocker]) continue;
                parent[neighbor] = cell;
                if (owner[neighbor] < 0) {
                    hole = neighbor;
                    break;
                }
                queue.push_back(neighbor);
            }
        }
        if (hole < 0) {
            // Locks only accumulate. A completely explored component stays empty
            // of usable vacancies at equal or lower priority thresholds.
            if (int(queue.size()) <= opt.vacancy_limit) {
                for (int cell : queue)
                    exhausted[cell] = std::max(exhausted[cell], priority[blocker]);
            } else
                ++result.stats.wave_limits;
            continue;
        }
        --available;
        const int from = parent[hole];
        locked[hole] = locked[from] = 1;
        moves.push_back({hole, from});
        ++result.stats.assignments;
    }
    if (available) feed_routes(locked, moves);
    return moves;
}
} // namespace hd
