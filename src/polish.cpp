#include "planner.hpp"
#include <numeric>

namespace hd {
// Find an earlier permanent arrival for one target while the others stay fixed.
// At time t a cell must be free of other agents at t-1, t and t+1: this
// forbids both following moves and a later agent entering our departure cell.
void polish(const Grid& grid, int targets, Result& result) {
    auto& frames = result.frames;
    int end = int(frames.size()) - 1;
    // Keep occupancy and parents below 16M entries each, including time zero.
    int span = std::min({Options::polish_horizon, end, Options::polish_entries / grid.size - 1});
    if (span < 2) return;
    int offset = end - span;
    std::vector<Mask> occupied(span + 1, Mask(grid.size));
    for (int t = 0; t <= span; ++t)
        for (int cell : frames[offset + t])
            occupied[t][cell] = 1;
    Cells order(targets), arrival(targets, span);
    std::iota(order.begin(), order.end(), 0);
    for (int i : order) {
        while (arrival[i] && frames[offset + arrival[i] - 1][i] == frames.back()[i])
            --arrival[i];
    }
    std::stable_sort(order.begin(), order.end(),
                     [&](int a, int b) { return arrival[a] > arrival[b]; });
    // Improve the tail first. Recompute occupancy immediately after each accepted change.
    Cells parent((span + 1) * grid.size, -1);
    Cells seen(grid.size, -1);
    int stamp = 0;
    for (int i : order) {
        int old = arrival[i], goal = frames.back()[i], start = frames[offset][i];
        if (old <= grid.distance(start, goal)) continue;
        for (int t = 0; t <= span; ++t)
            occupied[t][frames[offset + t][i]] = 0;
        int earliest = 0;
        for (int t = 0; t < old; ++t)
            if (occupied[t][goal]) earliest = t + 2;
        Cells layer{start}, next;
        int found = -1;
        for (int t = 0; t < old && !layer.empty(); ++t) {
            if (t >= earliest && std::find(layer.begin(), layer.end(), goal) != layer.end()) {
                found = t;
                break;
            }
            if (t + 1 >= old) break;
            next.clear();
            ++stamp;
            for (int cell : layer) {
                for (int neighbor : grid.neighbors[cell]) {
                    if (neighbor < 0 || grid.wall[neighbor] || seen[neighbor] == stamp ||
                        occupied[t][neighbor] || occupied[t + 1][neighbor] ||
                        occupied[t + 2][neighbor] || grid.distance(neighbor, goal) + t + 1 >= old)
                        continue;
                    seen[neighbor] = stamp;
                    parent[(t + 1) * grid.size + neighbor] = cell;
                    next.push_back(neighbor);
                }
            }
            layer.swap(next);
        }
        if (found >= 0) {
            int cell = goal;
            for (int t = old - 1; t > 0; --t) {
                frames[offset + t][i] = cell;
                if (t <= found) cell = parent[t * grid.size + cell];
            }
            ++result.stats.polished;
            arrival[i] = found;
        }
        for (int t = 0; t <= span; ++t)
            occupied[t][frames[offset + t][i]] = 1;
    }
    int saved = span - *std::max_element(arrival.begin(), arrival.end());
    frames.resize(frames.size() - saved);
    result.stats.polish_ticks = saved;
    result.stats.saved_ticks += saved;
}
} // namespace hd
