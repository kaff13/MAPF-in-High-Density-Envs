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
    for (int cell : walls)
        wall.at(cell) = 1;
    neighbors.resize(size);
    for (int cell = 0; cell < size; ++cell) {
        const int x = cell / h, y = cell % h;
        neighbors[cell] = {cell, y + 1 < h ? cell + 1 : -1, y ? cell - 1 : -1, x ? cell - h : -1,
                           x + 1 < w ? cell + h : -1};
    }
}

int Grid::distance(int a, int b) const {
    return std::abs(a / height - b / height) + std::abs(a % height - b % height);
}

Cells Grid::distances(const Cells& sources, const Mask& blocked) const {
    Cells d(size, inf), queue;
    for (int cell : sources) {
        d[cell] = 0;
        queue.push_back(cell);
    }
    for (size_t i = 0; i < queue.size(); ++i) {
        int cell = queue[i];
        for (int neighbor : neighbors[cell]) {
            if (neighbor >= 0 && !blocked[neighbor] && d[neighbor] == inf) {
                d[neighbor] = d[cell] + 1;
                queue.push_back(neighbor);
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
        int cell = queue[i];
        if (cell == goal) return true;
        for (int neighbor : grid.neighbors[cell]) {
            if (neighbor >= 0 && !seen[neighbor] && !edges.contains(key(neighbor, cell))) {
                seen[neighbor] = 1;
                queue.push_back(neighbor);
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
static Cells reverse_cost(const Grid& grid, int goal, const Mask& blocked, Penalty penalty) {
    using Item = std::pair<int, int>;
    std::priority_queue<Item, std::vector<Item>, std::greater<>> queue;
    Cells d(grid.size, inf);
    d[goal] = 0;
    queue.emplace(0, goal);
    while (!queue.empty()) {
        auto [cost, cell] = queue.top();
        queue.pop();
        if (cost != d[cell]) continue;
        int next = cost + 1 + penalty(cell);
        for (int neighbor : grid.neighbors[cell]) {
            if (neighbor >= 0 && !blocked[neighbor] && next < d[neighbor]) {
                d[neighbor] = next;
                queue.emplace(next, neighbor);
            }
        }
    }
    return d;
}

Cells Search::path(int start, int goal, const Mask& blocked, const Reservations& reserved,
                   int limit, bool target, int weight) const {
    ++stats.searches;
    if (blocked[goal] && start != goal) return {};
    const bool use_supply = target && !supply_cost.empty();
    auto penalty = [&](int cell) {
        return use_supply ? supply_cost[cell] : initial_owner[cell] >= 0 ? weight : 0;
    };
    const auto potential =
        (weight || use_supply) ? reverse_cost(grid, goal, blocked, penalty) : Cells{};
    auto h = [&](int cell) {
        return !potential.empty() ? potential[cell] : grid.distance(cell, goal);
    };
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
        const auto [cell, t, cost, parent] = nodes[index];
        auto& current = best.at(key(cell, t));
        if (current != cost) continue;
        current = -1; // closed
        if (++count > limit) {
            ++stats.limits;
            return {};
        }
        ++stats.expanded;
        if (cell == goal) {
            Cells path;
            for (int i = index; i >= 0; i = nodes[i].parent)
                path.push_back(nodes[i].cell);
            std::reverse(path.begin(), path.end());
            return path;
        }
        for (int neighbor : grid.neighbors[cell]) {
            if (neighbor < 0 || blocked[neighbor] || !reserved.allows(cell, neighbor, t + 1))
                continue;
            const int next = cost + 1 + (neighbor != cell ? penalty(neighbor) : 0);
            auto [it, fresh] = best.emplace(key(neighbor, t + 1), next);
            if (!fresh && it->second <= next) continue;
            it->second = next;
            const int delay = target ? std::max(0, vacancy_distance[neighbor] - t - 1) : 0;
            queue.emplace(next + h(neighbor) + delay, h(neighbor), int(nodes.size()));
            nodes.push_back({neighbor, t + 1, next, index});
        }
    }
    return {};
}
} // namespace hd
