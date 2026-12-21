#include "planner.hpp"

namespace hd {
// Empty fragile goals before the incoming target seals the final approach.
// A hole on such a goal is protected from later vacancy assignments.
void Planner::protect_goals(Cells& requests) {
    for (int i : fragile) {
        const int cell = goals[i];
        if (owner[cell] < targets) continue;
        auto& route = routes[i];
        if (route.left() == 2 && grid.distance(route.next(), cell) == 1) ready[i] = route.step + 1;
        auto it = std::find(requests.begin(), requests.end(), cell);
        if (it != requests.end()) requests.erase(it);
        requests.insert(requests.begin(), cell);
    }
}

// Build the complete maneuver on a private occupancy map before committing.
// Two independent vacancies next to approach let the target step aside, the blocker
// leave via approach, and the target return to approach and enter its destination.
bool Planner::unseal() {
    for (int i = 0; i < targets; ++i) {
        auto& route = routes[i];
        const int approach = pos[i], goal = goals[i];
        if (route.left() != 1 || owner[goal] < targets) continue;
        bool sealed = true;
        for (int neighbor : grid.neighbors[goal])
            if (neighbor >= 0 && neighbor != goal && !grid.wall[neighbor] &&
                (owner[neighbor] < 0 || owner[neighbor] >= targets))
                sealed = false;
        if (!sealed) continue;
        Cells exits;
        for (int neighbor : grid.neighbors[approach])
            if (neighbor >= 0 && neighbor != approach && neighbor != goal && !grid.wall[neighbor] &&
                (owner[neighbor] < 0 || owner[neighbor] >= targets))
                exits.push_back(neighbor);
        if (exits.size() < 2) continue;
        // Avoid remaining here for the entire horizon if just one vacancy exists.
        if (vacancy_count < 2) return false;
        if (plan_maneuver(i, exits)) return true;
    }
    return false;
}

bool Planner::plan_maneuver(int i, const Cells& exits) {
    const int approach = pos[i], goal = goals[i];
    Cells scratch = owner;
    std::vector<std::pair<int, int>> steps;
    auto move = [&](int a, int d) {
        steps.emplace_back(a, d);
        scratch[d] = scratch[a];
        scratch[a] = -1;
    };
    auto clear = [&](int start, int reserved_exit) {
        if (scratch[start] < 0) return true;
        Cells parent(grid.size, -1), queue{start};
        parent[start] = start;
        for (int head = 0; head < int(queue.size()) && head < opt.vacancy_limit; ++head) {
            int cell = queue[head];
            for (int neighbor : grid.neighbors[cell]) {
                if (neighbor < 0 || grid.wall[neighbor] || neighbor == reserved_exit ||
                    neighbor == goal || parent[neighbor] != -1)
                    continue;
                if (scratch[neighbor] >= 0 && scratch[neighbor] < targets) continue;
                parent[neighbor] = cell;
                if (scratch[neighbor] < 0) {
                    for (int v = neighbor; v != start; v = parent[v])
                        move(parent[v], v);
                    return true;
                }
                queue.push_back(neighbor);
            }
        }
        return false;
    };
    int first = -1, second = -1;
    for (int neighbor : exits) {
        if (!clear(neighbor, first)) continue;
        if (first < 0)
            first = neighbor;
        else {
            second = neighbor;
            break;
        }
    }
    if (second < 0) return false;
    move(approach, first);
    move(goal, approach);
    move(approach, second);
    move(first, approach);
    move(approach, goal);
    if (result.frames.size() - 1 + steps.size() > size_t(opt.ticks)) return false;
    for (auto [src, dst] : steps) {
        pos[owner[src]] = dst;
        owner[dst] = owner[src];
        owner[src] = -1;
        result.frames.push_back(pos);
    }
    routes[i].refresh(goal);
    ++result.stats.unsealed;
    result.stats.maneuver_ticks += int(steps.size());
    ++result.stats.advances;
    return true;
}
} // namespace hd
