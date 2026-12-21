#include "planner.hpp"

namespace hd {
namespace {
// Label a pair of through lanes in each sufficiently wide band. Leave a
// shoulder for blockers at the edge, and keep the two lanes close enough
// that a vacancy can be shared between them. Zero means no preference.
int mark_lanes(Mask& lines) {
    int pairs = 0;
    for (int i = 0; i < int(lines.size());) {
        if (lines[i]) {
            lines[i++] = 0;
            continue;
        }
        const int start = i;
        while (i < int(lines.size()) && !lines[i])
            ++i;
        const int width = i - start;
        if (width < 4) continue;
        const int margin = width / 4;
        const int high = i - 1 - margin;
        const int low = std::max(start + 1, high - 4);
        lines[low] = 1;
        lines[high] = 2;
        ++pairs;
    }
    return pairs;
}
} // namespace

int Lanes::detect(const Grid& grid) {
    columns.assign(grid.width, 0);
    rows.assign(grid.height, 0);
    for (int c = 0; c < grid.size; ++c) {
        if (!grid.wall[c]) continue;
        columns[c / grid.height] = 1;
        rows[c % grid.height] = 1;
    }
    return mark_lanes(columns) + mark_lanes(rows);
}

void Lanes::costs(const Grid& grid, int start, int goal, const Cells& initial, int weight,
                  const Mask& extra, bool uniform, Cells& out) const {
    const int h = grid.height;
    const int horizontal = start / h < goal / h ? 2 : 1;
    const int vertical = start % h < goal % h ? 1 : 2;
    out.resize(grid.size);
    for (int c = 0; c < grid.size; ++c) {
        bool preferred = rows[c % h] == horizontal || columns[c / h] == vertical;
        // A step costs 5 on a preferred lane and 6 elsewhere before occupancy.
        // Waits still cost one. No lane is forbidden to opposing traffic.
        const int surcharge = weight + (!extra.empty() ? extra[c] : 0);
        out[c] = (preferred && !uniform ? 4 : 5) + (initial[c] >= 0 ? surcharge : 0);
    }
}

// Recompute at route construction and after a restart. Measure distance to
// vacancies through traversable cells, without seeing through shelves.
Mask Planner::potential_weights(const Cells& empty) {
    auto distance_to_hole = g.distances(empty, g.wall);
    Mask extra(g.size);
    for (int c = 0; c < g.size; ++c) {
        if (initial[c] < 0 || g.wall[c]) continue;
        int degree = 0, occupied = 0;
        for (int n : g.neighbors[c]) {
            if (n < 0 || n == c || g.wall[n]) continue;
            ++degree;
            occupied += initial[n] >= 0;
        }
        // Penalize obstructed cells with scarce local supply. The same
        // cost field is used in the forward search and the reverse Dijkstra.
        extra[c] =
            distance_to_hole[c] >= 3 || (distance_to_hole[c] == 2 && occupied == 4 && degree == 4);
        result.stats.expensive_cells += extra[c];
    }
    return extra;
}

// Route demand is a multi-source shortest path field. Every complete six
// steps of slack and every twelve steps into the future add one unit of cost.
// Only idle vacancies participate, after all immediate exchanges are locked.
void Planner::feed_routes(Mask& locked, Trace& moves) {
    int longest = 0;
    for (const auto& r : routes)
        longest = std::max(longest, r.left());
    const int span = std::max(200, longest + 1);
    Cells level(g.size, inf);
    Trace layers(span + 1);
    for (const auto& r : routes) {
        int slack = longest - r.left();
        for (int j = r.step + 1; j < int(r.path.size()); ++j) {
            int cost = slack / 6 + (j - r.step - 1) / 12;
            int c = r.path[j];
            if (opt.flow_detour && locked[c]) continue;
            if (cost >= level[c]) continue;
            level[c] = cost;
            layers[cost].push_back(c);
        }
    }
    for (int t = 0; t < span; ++t) {
        for (int c : layers[t]) {
            if (level[c] != t) continue;
            for (int n : g.neighbors[c]) {
                if (n < 0 || g.wall[n] || level[n] <= t + 1) continue;
                // Detour around target reservations and exchanges committed
                // this tick. Static walls are already handled by normal flow.
                if (opt.flow_detour && locked[n]) {
                    ++result.stats.detour_skips;
                    continue;
                }
                level[n] = t + 1;
                layers[t + 1].push_back(n);
            }
        }
    }
    for (int c = 0; c < g.size; ++c) {
        if (locked[c] || g.wall[c] || owner[c] >= 0 || level[c] == inf) continue;
        for (int n : g.neighbors[c]) {
            if (n < 0 || owner[n] < targets || locked[n] || level[n] >= level[c]) continue;
            locked[c] = locked[n] = 1;
            moves.push_back({c, n});
            ++result.stats.flow_moves;
            break;
        }
    }
}
} // namespace hd
