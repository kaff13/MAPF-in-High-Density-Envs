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
        if (width < Options::min_lane_width) continue;
        const int margin = width / 4;
        const int high = i - 1 - margin;
        const int low = std::max(start + 1, high - Options::lane_spacing);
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
    for (int cell = 0; cell < grid.size; ++cell) {
        if (!grid.wall[cell]) continue;
        columns[cell / grid.height] = 1;
        rows[cell % grid.height] = 1;
    }
    return mark_lanes(columns) + mark_lanes(rows);
}

void Lanes::costs(const Grid& grid, int start, int goal, const Cells& initial, int weight,
                  Cells& out) const {
    const int h = grid.height;
    const int horizontal = start / h < goal / h ? 2 : 1;
    const int vertical = start % h < goal % h ? 1 : 2;
    out.resize(grid.size);
    for (int cell = 0; cell < grid.size; ++cell) {
        bool preferred = rows[cell % h] == horizontal || columns[cell / h] == vertical;
        // A step costs 5 on a preferred lane and 6 elsewhere before occupancy.
        // Waits still cost one. No lane is forbidden to opposing traffic.
        const int surcharge = weight;
        out[cell] = (preferred ? Options::lane_penalty : Options::off_lane_penalty) +
                    (initial[cell] >= 0 ? surcharge : 0);
    }
}
// Route demand is a multi-source shortest path field. Every complete six
// steps of slack and every twelve steps into the future add one unit of cost.
// Only idle vacancies participate, after all immediate exchanges are locked.
void Planner::feed_routes(Mask& locked, Trace& moves) {
    int longest = 0;
    for (const auto& route : routes)
        longest = std::max(longest, route.left());
    const int span = std::max(Options::min_supply_span, longest + 1);
    Cells level(grid.size, inf);
    Trace layers(span + 1);
    for (const auto& route : routes) {
        int slack = longest - route.left();
        for (int j = route.step + 1; j < int(route.path.size()); ++j) {
            int cost = slack / Options::slack_step + (j - route.step - 1) / Options::lookahead_step;
            int cell = route.path[j];
            if (cost >= level[cell]) continue;
            level[cell] = cost;
            layers[cost].push_back(cell);
        }
    }
    for (int t = 0; t < span; ++t) {
        for (int cell : layers[t]) {
            if (level[cell] != t) continue;
            for (int neighbor : grid.neighbors[cell]) {
                if (neighbor < 0 || grid.wall[neighbor] || level[neighbor] <= t + 1) continue;
                level[neighbor] = t + 1;
                layers[t + 1].push_back(neighbor);
            }
        }
    }
    for (int cell = 0; cell < grid.size; ++cell) {
        if (locked[cell] || grid.wall[cell] || owner[cell] >= 0 || level[cell] == inf) continue;
        for (int neighbor : grid.neighbors[cell]) {
            if (neighbor < 0 || owner[neighbor] < targets || locked[neighbor] ||
                level[neighbor] >= level[cell])
                continue;
            locked[cell] = locked[neighbor] = 1;
            moves.push_back({cell, neighbor});
            ++result.stats.flow_moves;
            break;
        }
    }
}
} // namespace hd
