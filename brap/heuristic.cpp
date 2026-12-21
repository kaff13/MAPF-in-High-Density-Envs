#include "brap.hpp"
#include <algorithm>
#include <numeric>
#include <queue>
#include <stdexcept>

namespace hd::brap {
Report solve(const Grid& g, const Cells& starts, const Cells& goals, const std::string& method,
             Settings opt) {
    if (goals.empty() || goals.size() > starts.size() || opt.ticks < 1 || opt.ticks > 100000 ||
        opt.assigned_cost < 2 || opt.assigned_cost > 50 || opt.expansion_limit < 1 || opt.improve < 0)
        throw std::invalid_argument("invalid BR tasks or settings");
    for (auto list : {&starts, &goals}) {
        Mask used = g.wall;
        for (int c : *list) {
            if (c < 0 || c >= g.size || used[c]) throw std::invalid_argument("invalid BR positions");
            used[c] = 1;
        }
    }
    if (method == "heuristic") return heuristic(g, starts, goals, opt);
    if (method == "lacam" || method == "pibt")
        return lacam(g, starts, goals, opt, method == "lacam");
    throw std::invalid_argument("unknown BR method");
}

namespace {
// Fu et al., AAAI 2026, Algorithm 2. Maintain the final state of the
// sequential plan. The last event touching either endpoint determines psi.
struct Scheduler {
    const Grid& g;
    const Cells& goals;
    const Settings opt;
    Cells pos, owner, last, pred, queue;
    Mask fixed;
    Report out;

    Scheduler(const Grid& g, const Cells& starts, const Cells& goals, Settings opt)
        : g(g), goals(goals), opt(opt), pos(starts), owner(g.size, -1), last(g.size),
          pred(g.size, -1), fixed(g.wall) {
        for (int i = 0; i < int(pos.size()); ++i) owner[pos[i]] = i;
    }

    // Appendix h(s,i) counts one move per obstructing block. For actual
    // routes the paper specifies three classes but no numerical weights.
    int route(int i, bool estimate) {
        ++out.searches;
        using Item = std::pair<int, int>;
        std::priority_queue<Item, std::vector<Item>, std::greater<>> open;
        Cells dist(g.size, inf);
        dist[pos[i]] = 0;
        open.emplace(0, pos[i]);
        while (!open.empty()) {
            auto [cost, u] = open.top();
            open.pop();
            if (dist[u] != cost) continue;
            ++out.expanded;
            if (u == goals[i]) return cost;
            for (int v : g.neighbors[u]) {
                if (v < 0 || fixed[v]) continue;
                int a = owner[v];
                int weight = a < 0 ? 1 : (estimate || a >= int(goals.size())) ? 2 : opt.assigned_cost;
                if (cost + weight >= dist[v]) continue;
                pred[v] = u;
                dist[v] = cost + weight;
                open.emplace(dist[v], v);
            }
        }
        return inf;
    }

    bool move(int from, int to) {
        int tick = std::max(last[from], last[to]) + 1;
        if (tick > opt.ticks) {
            out.stop = "tick_limit";
            return false;
        }
        if (int(out.steps.size()) < tick) out.steps.resize(tick);
        int a = owner[from];
        out.steps[tick - 1].push_back({a, from, to});
        last[from] = last[to] = tick;
        owner[from] = -1;
        owner[to] = a;
        pos[a] = to;
        return true;
    }

    // Never displace the block currently being routed. Other pending
    // targets may shift, so later routes must start from updated positions.
    bool clear(int dest, int avoid) {
        if (owner[dest] < 0) return true;
        ++out.searches;
        queue.clear();
        queue.push_back(dest);
        pred[dest] = dest;
        int hole = -1;
        for (size_t j = 0; j < queue.size() && hole < 0; ++j) {
            int u = queue[j];
            ++out.expanded;
            for (int v : g.neighbors[u]) {
                if (v < 0 || v == avoid || fixed[v] || pred[v] >= 0) continue;
                pred[v] = u;
                queue.push_back(v);
                if (owner[v] < 0) {
                    hole = v;
                    break;
                }
            }
        }
        if (hole < 0) {
            out.stop = "no_vacancy_path";
            return false;
        }
        while (hole != dest) {
            int from = pred[hole];
            if (!move(from, hole)) return false;
            hole = from;
        }
        for (int v : queue) pred[v] = -1;
        return true;
    }

    void run() {
        Cells order(goals.size()), priority;
        std::iota(order.begin(), order.end(), 0);
        for (int i : order) {
            priority.push_back(route(i, true));
            if (priority.back() == inf) {
                out.stop = "disconnected";
                return;
            }
        }
        std::stable_sort(order.begin(), order.end(),
                         [&](int a, int b) { return priority[a] < priority[b]; });
        for (int i : order) {
            if (route(i, false) == inf) {
                out.stop = "blocked_route";
                return;
            }
            Cells path;
            for (int u = goals[i]; u != pos[i]; u = pred[u]) path.push_back(u);
            std::fill(pred.begin(), pred.end(), -1);
            for (auto it = path.rbegin(); it != path.rend(); ++it) {
                if (!clear(*it, pos[i]) || !move(pos[i], *it)) return;
            }
            fixed[goals[i]] = 1;
        }
    }
};
} // namespace

Report heuristic(const Grid& g, const Cells& starts, const Cells& goals, Settings opt) {
    Scheduler planner(g, starts, goals, opt);
    planner.run();
    return std::move(planner.out);
}
} // namespace hd::brap
