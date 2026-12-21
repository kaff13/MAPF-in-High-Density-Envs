#include "planner.hpp"
#include <stdexcept>

namespace hd {
void Planner::repair() {
    // Limit local reroutes and preserve already scheduled target prefixes.
    if (result.stats.repairs >= 2 * targets) return;
    for (int i = 0; i < targets; ++i) {
        auto& r = routes[i];
        if (!r.left() || stalled[i] < 3) continue;
        Mask blocked = g.wall;
        Reservations reserved;
        for (int j = 0; j < targets; ++j)
            if (j != i) {
                const auto& other = routes[j];
                blocked[goals[j]] = 1;
                reserved.reserve(Cells(other.path.begin() + other.step, other.path.end()), true);
            }
        auto path = search.path(pos[i], goals[i], blocked, reserved,
                                std::min(opt.target_limit, 50000), true, opt.weight, r.next());
        ++result.stats.repairs;
        if (!path.empty()) r.reset(std::move(path));
        stalled[i] = 0;
        break;
    }
}

Trace compact(const Trace& frames, int size, int targets, Stats* stats) {
    // A move matters if a later move needs this agent or the vacancy it creates.
    // Keep a prefix per agent. A kept move consumes the vacancy at its destination.
    Cells last_needed(frames.front().size(), int(frames.size()) - 1);
    if (targets > int(last_needed.size())) throw std::invalid_argument("invalid target count");
    if (targets >= 0) {
        std::fill(last_needed.begin() + targets, last_needed.end(), 0);
        Mask needed(size);
        for (int t = int(frames.size()) - 1; t > 0; --t) {
            for (int i = 0; i < int(last_needed.size()); ++i) {
                int a = frames[t - 1][i], b = frames[t][i];
                if (a == b) continue;
                if (!last_needed[i] && !needed[a]) {
                    if (stats) ++stats->removed;
                    continue;
                }
                if (!last_needed[i]) last_needed[i] = t;
                needed[a] = 0;
                needed[b] = 1;
            }
        }
    }
    // Keep both the sequence of moves per agent and the event order at each cell.
    // Entering a vacated cell always requires a strictly later tick.
    Cells last_agent(frames.front().size()), last_cell(size);
    std::vector<std::vector<std::pair<int, int>>> events(frames.size());
    int last = 0;
    for (int t = 1; t < int(frames.size()); ++t) {
        for (int i = 0; i < int(last_agent.size()); ++i) {
            int src = frames[t - 1][i], dst = frames[t][i];
            if (src == dst || t > last_needed[i]) continue;
            int tick = 1 + std::max({last_agent[i], last_cell[src], last_cell[dst]});
            if (tick > t) return frames;
            last_agent[i] = last_cell[src] = last_cell[dst] = tick;
            events[tick].emplace_back(i, dst);
            last = std::max(last, tick);
        }
    }
    Trace out{frames.front()};
    for (int t = 1; t <= last; ++t) {
        out.push_back(out.back());
        for (auto [i, c] : events[t])
            out.back()[i] = c;
    }
    return out;
}
} // namespace hd
