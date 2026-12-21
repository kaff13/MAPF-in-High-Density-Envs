#include "planner.hpp"
#include <numeric>
#include <set>
#include <stdexcept>

namespace hd {
bool Planner::finished() const { return std::equal(goals.begin(), goals.end(), pos.begin()); }

Cells Planner::blockers() const {
    Cells out, rank(g.size), seen(g.size, -1);
    for (int i = 0; i < targets; ++i) {
        const auto& r = routes[i];
        int limit = opt.transit ? opt.window : 0;
        int count = 0;
        for (int j = r.step + 1; j < ready[i]; ++j) {
            int c = r.path[j];
            if (owner[c] < targets || seen[c] == i) continue;
            if (limit && ++count > limit) break;
            seen[c] = i;
            if (!rank[c]) out.push_back(c);
            int urgency = int(r.path.size()) - r.first.at(c) + 1;
            rank[c] = std::max(rank[c], urgency);
        }
    }
    std::stable_sort(out.begin(), out.end(), [&](int a, int b) { return rank[a] > rank[b]; });
    // Preserve PHANS' dependency ordering when target paths intersect.
    std::vector<std::pair<int, int>> deps;
    for (int i = 0; i < targets; ++i)
        if (routes[i].left()) {
            for (int j = 0; j < targets; ++j)
                if (i != j) {
                    const auto& r = routes[j];
                    int end = std::min(int(r.path.size()) - 1, routes[i].step);
                    if (end <= r.step || std::find(r.path.begin() + r.step, r.path.begin() + end,
                                                   routes[i].next()) == r.path.begin() + end)
                        continue;
                    bool pending =
                        std::any_of(deps.begin(), deps.end(), [j](auto d) { return d.first == j; });
                    deps.emplace(pending ? deps.end() : deps.begin(), i, j);
                }
        }
    for (auto [i, j] : deps) {
        const auto& r = routes[j];
        int end = std::min(int(r.path.size()), r.first.at(routes[i].next()) + 2);
        for (int k = end - 1; k >= r.step; --k) {
            auto it = std::find(out.begin(), out.end(), r.path[k]);
            if (it != out.end()) std::rotate(out.begin(), it, it + 1);
        }
    }
    return out;
}

void Planner::execute(Trace& paths) {
    Timer timer{result.stats.execute_ms};
    int deadline = opt.transit ? int(result.frames.size()) : opt.ticks;
    bool advanced = false;
    while (int(result.frames.size()) <= deadline) {
        Cells next = owner;
        bool moved = false;
        for (int i = 0; i < targets; ++i) {
            auto& r = routes[i];
            if (!r.left() || r.step + 1 >= ready[i] || owner[r.next()] >= 0 || next[r.next()] >= 0)
                continue;
            next[pos[i]] = -1;
            pos[i] = r.next();
            next[pos[i]] = i;
            ++result.stats.advances;
            if (!advanced) deadline = std::min(deadline, int(result.frames.size()));
            advanced = moved = true;
        }
        // A vacancy may have crossed another empty cell. Use the last eligible position.
        for (size_t idx = 0; idx < paths.size(); ++idx) {
            auto& p = paths[idx];
            int k = int(p.size()) - 1;
            while (k >= 0 && (owner[p[k]] >= targets || next[p[k]] >= targets))
                --k;
            if (k < 0 || k + 1 >= int(p.size()) || next[p[k]] >= 0) continue;
            int src = p[k + 1], dst = p[k];
            if (owner[src] < targets || next[src] != owner[src] || owner[dst] >= 0) continue;
            next[dst] = owner[src];
            pos[next[dst]] = dst;
            next[src] = -1;
            p.erase(p.begin());
            moved = true;
        }
        owner.swap(next);
        result.frames.push_back(pos);
        if (finished()) break;
        if (advanced) {
            for (int i = 0; i < targets; ++i)
                routes[i].refresh(pos[i]);
            for (auto& p : paths)
                if (std::any_of(p.begin(), p.end(),
                                [&](int c) { return owner[c] >= 0 && owner[c] < targets; }))
                    p.clear();
            bool can_move =
                std::any_of(paths.begin(), paths.end(), [](auto& p) { return p.size() > 1; });
            for (auto& r : routes)
                if (r.left() && owner[r.next()] < 0) can_move = true;
            if (!can_move) break;
        }

        if (!moved && opt.transit) break;
    }
    for (int i = 0; i < targets; ++i)
        routes[i].refresh(pos[i]);
}

Result Planner::run() {
    if (!initialize()) return std::move(result);
    std::set<Cells> seen;
    while (!finished() && int(result.frames.size()) <= opt.ticks) {
        if (opt.transit && unseal()) {
            seen.clear();
            continue;
        }
        // Blockers are interchangeable. Keep exact states until one bounded reroute.
        if (opt.transit && targets > 1 && !result.stats.restarts) {
            auto state = holes();
            state.insert(state.end(), pos.begin(), pos.begin() + targets);
            if (!seen.insert(std::move(state)).second) {
                ++result.stats.restarts;
                initial = owner;
                if (!initialize()) return std::move(result);
            }
        }
        ++result.stats.phases;
        update_ready();
        auto requests = blockers();
        if (opt.transit) protect_goals(requests);
        auto paths = opt.transit ? wave_moves(requests) : evacuate(assign(requests));
        const int advances = result.stats.advances;
        execute(paths);
        // Route progress is monotone between reroutes. Returning to a cell
        // later in the schedule is deliberate, not evidence of a cycle.
        if (opt.transit && result.stats.advances > advances) seen.clear();
    }
    if (!finished()) result.stats.stop = "tick_limit";
    if (opt.transit && finished()) {
        Timer timer{result.stats.post_ms};
        auto shorter = compact(result.frames, g.size, targets, &result.stats);
        result.stats.saved_ticks = int(result.frames.size() - shorter.size());
        result.frames.swap(shorter);
        polish(g, targets, result);
    }
    return std::move(result);
}

Result solve(const Grid& grid, const Cells& starts, const Cells& goals, const Options& options) {
    return Planner(grid, starts, goals, options).run();
}
} // namespace hd
