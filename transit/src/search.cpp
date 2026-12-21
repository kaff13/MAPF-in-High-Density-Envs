#include "mapf.hpp"
#include <algorithm>
#include <cstdlib>
#include <queue>
#include <stdexcept>
#include <tuple>
#include <unordered_map>

namespace hd {
Grid::Grid(int w, int h, const Cells& walls) : width(w), height(h) {
    if (w < 1 || h < 1 || std::int64_t(w) * h > 10000000)
        throw std::invalid_argument("unsupported grid dimensions");
    size = w * h;
    wall.resize(size);
    for (int c : walls)
        wall.at(c) = 1;
    neighbors.resize(size);
    for (int c = 0; c < size; ++c) {
        const int x = c / h, y = c % h;
        neighbors[c] = {c, y + 1 < h ? c + 1 : -1, y ? c - 1 : -1, x ? c - h : -1,
                        x + 1 < w ? c + h : -1};
    }
}

int Grid::distance(int a, int b) const {
    return std::abs(a / height - b / height) + std::abs(a % height - b % height);
}

Cells Grid::distances(const Cells& sources, const Mask& blocked) const {
    Cells d(size, inf), queue;
    for (int c : sources) {
        d[c] = 0;
        queue.push_back(c);
    }
    for (size_t i = 0; i < queue.size(); ++i) {
        int c = queue[i];
        for (int n : neighbors[c]) {
            if (n >= 0 && !blocked[n] && d[n] == inf) {
                d[n] = d[c] + 1;
                queue.push_back(n);
            }
        }
    }
    return d;
}

static std::uint64_t key(int a, int b) { return (std::uint64_t(a) << 32) | std::uint32_t(b); }

void Reservations::reserve(const Cells& path, bool keep_edges) {
    for (int t = 0; t < int(path.size()); ++t) {
        vertices.insert(key(path[t], t));
        if (keep_edges && t) edges.insert(key(path[t - 1], path[t]));
    }
}

// Only the permanent directed restrictions matter for this reachability test.
bool Reservations::reachable(const Grid& grid, int start, int goal, const Mask& blocked) const {
    Cells queue{start};
    Mask seen = blocked;
    seen[start] = 1;
    for (size_t i = 0; i < queue.size(); ++i) {
        int c = queue[i];
        if (c == goal) return true;
        for (int n : grid.neighbors[c]) {
            if (n >= 0 && !seen[n] && !edges.contains(key(n, c))) {
                seen[n] = 1;
                queue.push_back(n);
            }
        }
    }
    return false;
}

bool Reservations::allows(int from, int to, int time) const {
    // PHANS forbids following in either direction and reverse target edges at any time.
    return !vertices.contains(key(to, time)) && !vertices.contains(key(to, time - 1)) &&
           !vertices.contains(key(to, time + 1)) && !edges.contains(key(to, from));
}

template <class Penalty>
static Cells reverse_cost(const Grid& g, int goal, const Mask& blocked, Penalty penalty) {
    using Item = std::pair<int, int>;
    std::priority_queue<Item, std::vector<Item>, std::greater<>> queue;
    Cells d(g.size, inf);
    d[goal] = 0;
    queue.emplace(0, goal);
    while (!queue.empty()) {
        auto [cost, c] = queue.top();
        queue.pop();
        if (cost != d[c]) continue;
        int next = cost + 1 + penalty(c);
        for (int n : g.neighbors[c]) {
            if (n >= 0 && !blocked[n] && next < d[n]) {
                d[n] = next;
                queue.emplace(next, n);
            }
        }
    }
    return d;
}

Cells Search::path(int start, int goal, const Mask& blocked, const Reservations& reserved,
                   int limit, bool target, int weight, int avoid) const {
    ++stats.searches;
    if (blocked[goal] && start != goal) return {};
    const bool use_supply = target && !supply_cost.empty();
    auto penalty = [&](int c) {
        return use_supply ? supply_cost[c] : initial_owner[c] >= 0 ? weight : 0;
    };
    const auto potential =
        (weight || use_supply) ? reverse_cost(grid, goal, blocked, penalty) : Cells{};
    auto h = [&](int c) { return !potential.empty() ? potential[c] : grid.distance(c, goal); };
    struct Node {
        int cell, time, cost, parent;
    };
    using Entry = std::tuple<int, int, int>; // f, h, insertion order
    std::priority_queue<Entry, std::vector<Entry>, std::greater<>> queue;
    std::vector<Node> nodes{{start, 0, 0, -1}};
    std::unordered_map<std::uint64_t, int> best{{key(start, 0), 0}};
    queue.emplace(h(start), h(start), 0);
    int count = 0;
    while (!queue.empty()) {
        int index = std::get<2>(queue.top());
        queue.pop();
        const auto [c, t, cost, parent] = nodes[index];
        auto& current = best.at(key(c, t));
        if (current != cost) continue;
        current = -1; // closed
        if (++count > limit) {
            ++stats.limits;
            return {};
        }
        ++stats.expanded;
        if (c == goal) {
            Cells path;
            for (int i = index; i >= 0; i = nodes[i].parent)
                path.push_back(nodes[i].cell);
            std::reverse(path.begin(), path.end());
            return path;
        }
        for (int n : grid.neighbors[c]) {
            if (n < 0 || blocked[n] || !reserved.allows(c, n, t + 1)) continue;
            const int next = cost + 1 + (n != c ? penalty(n) : 0) + (n == avoid ? 8 : 0);
            auto [it, fresh] = best.emplace(key(n, t + 1), next);
            if (!fresh && it->second <= next) continue;
            it->second = next;
            const int delay = target ? std::max(0, vacancy_distance[n] - t - 1) : 0;
            queue.emplace(next + h(n) + delay, h(n), int(nodes.size()));
            nodes.push_back({n, t + 1, next, index});
        }
    }
    return {};
}
} // namespace hd
