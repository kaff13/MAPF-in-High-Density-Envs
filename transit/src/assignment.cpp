#include "planner.hpp"
#include <numeric>
#include <stdexcept>

namespace hd {
// A monotone route certifies that Manhattan distance is attainable.
static bool direct(const Grid& grid, int start, int goal, const Mask& blocked) {
    Cells open{start};
    Mask seen(grid.size);
    while (!open.empty()) {
        int c = open.back();
        open.pop_back();
        if (c == goal) return true;
        for (int n : grid.neighbors[c]) {
            if (n >= 0 && !seen[n] && !blocked[n] &&
                grid.distance(n, goal) < grid.distance(c, goal)) {
                open.push_back(n);
                seen[n] = 1;
            }
        }
    }
    return false;
}

// Rectangular Hungarian assignment. Extra dummy columns allow unassigned blockers.
Cells match(const std::vector<Cells>& cost) {
    const int n = int(cost.size()), m = n ? int(cost.front().size()) : 0;
    if (m < n) throw std::invalid_argument("not enough assignment columns");
    Cells u(n + 1), v(m + 1), parent(m + 1), pred(m + 1);
    for (int i = 1; i <= n; ++i) {
        parent[0] = i;
        Cells slack(m + 1, inf);
        Mask used(m + 1);
        int j = 0;
        do {
            used[j] = 1;
            int k = parent[j], delta = inf, next = 0;
            for (int b = 1; b <= m; ++b)
                if (!used[b]) {
                    int value = cost[k - 1][b - 1] - u[k] - v[b];
                    if (value < slack[b]) {
                        slack[b] = value;
                        pred[b] = j;
                    }
                    if (slack[b] < delta) {
                        delta = slack[b];
                        next = b;
                    }
                }
            for (int b = 0; b <= m; ++b) {
                if (used[b]) {
                    u[parent[b]] += delta;
                    v[b] -= delta;
                } else
                    slack[b] -= delta;
            }
            j = next;
        } while (parent[j]);
        while (j) {
            parent[j] = parent[pred[j]];
            j = pred[j];
        }
    }
    Cells chosen(n, -1);
    for (int j = 1; j <= m; ++j)
        if (parent[j]) chosen[parent[j] - 1] = j - 1;
    return chosen;
}

// Minimize the maximum distance on complete assignments. Dummy columns
// signal a shortage. In that case preserve the original shortage policy.
// An integral 0/1 feasibility problem avoids large forbidden-edge penalties.
Cells bottleneck_match(const std::vector<Cells>& cost) {
    Cells best = match(cost);
    int high = 0, low = -1;
    for (int i = 0; i < int(best.size()); ++i)
        high = std::max(high, cost[i][best[i]]);
    auto feasibility = cost;
    while (high - low > 1) {
        const int mid = low + (high - low) / 2;
        for (int i = 0; i < int(cost.size()); ++i)
            for (int j = 0; j < int(cost[i].size()); ++j)
                feasibility[i][j] = cost[i][j] > mid;
        Cells chosen = match(feasibility);
        bool works = true;
        for (int i = 0; i < int(best.size()); ++i)
            if (feasibility[i][chosen[i]]) works = false;
        if (works) {
            best.swap(chosen);
            high = mid;
        } else
            low = mid;
    }
    return best;
}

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
    Cells available = order ? order(pos) : holes();
    Cells protected_until(g.size, -1), penalties(g.size), touched;
    for (auto& r : routes) {
        for (int j = r.step; j < int(r.path.size()); ++j) {
            int c = r.path[j];
            protected_until[c] =
                std::max(protected_until[c], int(r.path.size()) - r.first.at(c) - 1);
        }
    }
    std::vector<std::pair<int, int>> pairs;
    // Solve at most eight competing assignments together. Nonmatching modes use one row.
    // After two stalled phases fall back to sequential greedy assignment.
    bool matching = opt.matching;
    for (int i = 0; i < targets; ++i)
        if (routes[i].left() && stalled[i] >= 2) matching = false;
    const int batch = matching ? 8 : 1;
    Mask taken(g.size);
    const int deficit = gate.axis >= 0 ? scarcity() : 0;
    const bool rings = !deficit && opt.spatial && !matching && !opt.detour && !opt.bfs && !order;
    for (int start = 0; start < int(blockers.size()) && !available.empty(); start += batch) {
        int count = std::min(batch, int(blockers.size()) - start);
        int m = int(available.size());
        std::vector<Cells> costs;
        if (!rings) costs.assign(count, Cells(m + count, 20000000));
        for (int i = 0; i < count; ++i) {
            int b = blockers[start + i], remaining = inf;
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
            // Pull a vacancy from the better supplied side, only for local assignments.
            if (deficit && std::any_of(gate.openings.begin(), gate.openings.end(),
                                       [&](int c) { return g.distance(c, b) <= 4; })) {
                ++result.stats.gate_biases;
                for (int c : available)
                    if (gate.side(g, c) * deficit > 0) {
                        penalties[c] += 3;
                        touched.push_back(c);
                    }
            }
            if (rings) {
                // A Manhattan ring is a lower bound for all farther vacancies:
                // penalties are nonnegative. Break ties in native cell order.
                int best = inf, choice = -1;
                auto inspect = [&](int x, int y, int radius) {
                    if (x < 0 || x >= g.width || y < 0 || y >= g.height) return;
                    int c = x * g.height + y;
                    if (g.wall[c] || owner[c] >= 0 || taken[c] || protected_until[c] > remaining)
                        return;
                    int value = radius + penalties[c];
                    if (value < best || (value == best && c < choice)) {
                        best = value;
                        choice = c;
                    }
                };
                for (int r = 1; r <= best && r < g.width + g.height; ++r) {
                    for (int dx = -r; dx <= r; ++dx) {
                        int dy = r - std::abs(dx);
                        inspect(b / g.height + dx, b % g.height + dy, r);
                        if (dy) inspect(b / g.height + dx, b % g.height - dy, r);
                    }
                }
                if (choice < 0) return pairs;
                taken[choice] = 1;
                pairs.emplace_back(choice, b);
                ++result.stats.assignments;
                continue;
            }
            auto& row = costs[i];
            for (int j = 0; j < m; ++j) {
                int c = available[j];
                row[j] = protected_until[c] > remaining ? inf : g.distance(c, b) + penalties[c];
            }
            if (opt.detour || matching || opt.bfs) {
                int best = int(std::min_element(row.begin(), row.begin() + m) - row.begin());
                auto blocked = excluded_route(b);
                if (opt.bfs || matching || !direct(g, b, available[best], blocked)) {
                    auto d = g.distances({b}, blocked);
                    for (int j = 0; j < m; ++j) {
                        int c = available[j];
                        if (row[j] != inf) row[j] = d[c] == inf ? inf : d[c] + penalties[c];
                    }
                }
            }
        }
        if (rings) continue;
        Cells chosen;
        std::unordered_set<int> preferred;
        for (auto& row : costs) {
            int pick = int(std::min_element(row.begin(), row.begin() + m) - row.begin());
            chosen.push_back(pick);
            if (row[pick] == inf || !preferred.insert(pick).second) {
                if (matching) chosen = opt.bottleneck ? bottleneck_match(costs) : match(costs);
                break;
            }
        }
        Cells used;
        for (int i = 0; i < count; ++i) {
            int j = chosen[i];
            if (j >= m || costs[i][j] == inf) {
                if (!matching && !opt.bfs && !opt.detour) return pairs;
                continue;
            }
            pairs.emplace_back(available[j], blockers[start + i]);
            used.push_back(j);
            ++result.stats.assignments;
        }
        std::sort(used.rbegin(), used.rend());
        for (int j : used)
            available.erase(available.begin() + j);
    }
    return pairs;
}

// For unit costs the first eligible downhill edge wins (f, h, insertion).
// A fully downhill chain therefore coincides with A*. On a dead end start
// the ordinary search from scratch so its open list and limits are unchanged.
static Cells downhill(const Grid& g, int c, int goal, const Mask& blocked,
                      const Reservations& reserved, int limit) {
    int left = g.distance(c, goal);
    if (left >= limit) return {};
    Cells path;
    path.reserve(left + 1);
    path.push_back(c);
    while (left) {
        int next = -1;
        for (int n : g.neighbors[c]) {
            if (n >= 0 && !blocked[n] && g.distance(n, goal) == left - 1 &&
                reserved.allows(c, n, int(path.size()))) {
                next = n;
                break;
            }
        }
        if (next < 0) return {};
        path.push_back(next);
        c = next;
        --left;
    }
    return path;
}

Trace Planner::evacuate(const std::vector<std::pair<int, int>>& pairs) {
    Timer timer{result.stats.search_ms};
    Reservations reserved;
    Trace paths;
    std::unordered_map<int, Cells> updated;
    for (auto [hole, blocker] : pairs) {
        auto blocked = excluded_route(blocker);
        Cells path;
        if (opt.reuse && cache.contains(blocker)) {
            const auto& old = cache.at(blocker);
            auto it = std::find(old.begin(), old.end(), hole);
            if (it != old.end()) {
                path.assign(it, old.end());
                for (int t = 1; t < int(path.size()); ++t) {
                    if (blocked[path[t]] || !reserved.allows(path[t - 1], path[t], t)) {
                        path.clear();
                        break;
                    }
                }
                if (!path.empty()) ++result.stats.reused;
            }
        }
        if (opt.shortcut && path.empty()) {
            path = downhill(g, hole, blocker, blocked, reserved, opt.vacancy_limit);
            if (!path.empty()) ++result.stats.shortcuts;
        }
        if (path.empty())
            path = search.path(hole, blocker, blocked, reserved, opt.vacancy_limit, false);
        reserved.reserve(path, false);
        if (opt.reuse && !path.empty()) updated.emplace(blocker, path);
        paths.push_back(std::move(path));
    }
    cache.swap(updated);
    return paths;
}
} // namespace hd
