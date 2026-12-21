#include "brap.hpp"
#include <algorithm>
#include <numeric>
#include <random>
#include <tuple>
#include <unordered_map>

namespace hd::brap {
namespace {
using Priority = std::vector<double>;
using Key = std::vector<std::uint64_t>;
struct Hash {
    size_t operator()(const Key& k) const {
        size_t h = 0;
        for (auto v : k) h ^= v + 0x9e3779b97f4a7c15ULL + (h << 6) + (h >> 2);
        return h;
    }
};

// A low-level node pins the next action of one more block. Parent indices
// share prefixes in a FIFO, instead of copying a partial assignment.
struct Constraint {
    int parent = -1, agent = -1, dest = -1, length = 0;
};
struct Node {
    Priority priority;
    Cells order, mobile;
    std::vector<Constraint> fifo;
    int head = 0;
    int bound = 0;
    int next_rank = 0;
};

struct Planner {
    const Grid& g;
    const Cells& goals;
    const Settings opt;
    const int m;
    std::mt19937 rng;
    Cells pos, owner, vacant, queue;
    std::vector<Cells> distance;
    Mask decided, reserved;
    Key key;
    Report out;
    bool distances_ready = false;
    size_t holes = 0;

    Planner(const Grid& grid, const Cells& starts, const Cells& goals, Settings opt)
        : g(grid), goals(goals), opt(opt), m(int(goals.size())), rng(opt.seed), pos(starts),
          owner(g.size, -1), vacant(g.size), decided(pos.size()), reserved(g.size),
          key((g.size + 63) / 64 + m) {
        for (int i = 0; i < int(pos.size()); ++i) {
            owner[pos[i]] = i;
            toggle(pos[i]);
        }
        queue.reserve(g.size);
    }

    void toggle(int c) { key[m + c / 64] ^= std::uint64_t(1) << (c % 64); }

    // Only the occupied set and the ordered targets matter for duplicate
    // detection. Replay/undo still preserve every individual block identity.
    void apply(const Step& step, bool undo) {
        for (auto [i, a, b] : step) {
            if (undo) std::swap(a, b);
            pos[i] = b;
            owner[a] = -1;
            owner[b] = i;
            toggle(a);
            toggle(b);
        }
    }

    int bound() {
        int d = 0;
        for (int i = 0; i < m; ++i) {
            key[i] = pos[i];
            d = std::max(d, distance[i][pos[i]]);
        }
        return d;
    }

    Node node(const Priority& parent, int lower) {
        Node n;
        n.bound = lower;
        n.order.resize(m);
        std::iota(n.order.begin(), n.order.end(), 0);
        for (int i = 0; i < m; ++i)
            n.priority.push_back(parent.empty() || pos[i] == goals[i]
                                     ? (rng() + 0.5) / 4294967296.0
                                     : parent[i] + 1);
        std::stable_sort(n.order.begin(), n.order.end(),
                         [&](int a, int b) { return n.priority[a] > n.priority[b]; });
        n.fifo.emplace_back();
        return n;
    }

    void distance_to_empty() {
        if (distances_ready) return;
        distances_ready = true;
        queue.clear();
        for (int c = 0; c < g.size; ++c) {
            bool empty = owner[c] < 0 && !g.wall[c];
            vacant[c] = empty ? 0 : inf;
            if (empty) queue.push_back(c);
        }
        for (size_t j = 0; j < queue.size(); ++j) {
            int u = queue[j];
            for (int v : g.neighbors[u]) {
                if (v < 0 || g.wall[v] || vacant[v] != inf) continue;
                vacant[v] = vacant[u] + 1;
                queue.push_back(v);
            }
        }
    }

    // Iterative BR-PIBT (Algorithm 3). The caller waits on success of a
    // displacement request. Only the chain's last block actually moves.
    using Choice = std::tuple<int, unsigned, int>;
    struct Request {
        std::array<Choice, 5> choices;
        int agent, count = 0, next = 0;
    };
    std::vector<Request> requests;

    void push(int i, bool root) {
        decided[i] = 1;
        auto& r = requests.emplace_back();
        r.agent = i;
        for (int u : g.neighbors[pos[i]]) {
            if (u < 0 || g.wall[u] || (u == pos[i] && !root)) continue;
            int first = i < m ? distance[i][u] : vacant[u];
            unsigned second = i < m ? unsigned(vacant[u]) : unsigned(rng());
            r.choices[r.count++] = {first, second, u};
        }
        std::sort(r.choices.begin(), r.choices.begin() + r.count);
    }

    void request(int i, Step& step) {
        requests.clear();
        push(i, true);
        while (!requests.empty()) {
            auto& r = requests.back();
            if (r.next == r.count) {
                requests.pop_back();
                continue;
            }
            int u = std::get<2>(r.choices[r.next++]);
            if (reserved[u]) continue;
            int j = owner[u];
            if (j == r.agent) return; // voluntary wait by the root
            if (j < 0) {
                step.push_back({r.agent, pos[r.agent], u});
                reserved[u] = 1;
                return;
            }
            if (!decided[j]) push(j, false);
        }
    }

    bool generate(Node& n, Step& step) {
        const int id = n.head++;
        const auto constraint = n.fifo[id];
        std::fill(reserved.begin(), reserved.end(), 0);
        std::fill(decided.begin(), decided.end(), 0);
        for (int k = id; k > 0; k = n.fifo[k].parent) {
            auto [parent, i, v, length] = n.fifo[k];
            if (reserved[v]) return false;
            decided[i] = reserved[v] = 1;
            if (pos[i] != v) step.push_back({i, pos[i], v});
        }
        if (id) ++out.constrained;
        // Only blocks next to initial holes can have a non-wait action.
        // Generate the prefix ordering incrementally on first use.
        while (constraint.length == int(n.mobile.size()) && n.next_rank < int(pos.size())) {
            int rank = n.next_rank++;
            int i = rank < m ? n.order[rank] : rank;
            for (int v : g.neighbors[pos[i]]) {
                if (v >= 0 && !g.wall[v] && owner[v] < 0) {
                    n.mobile.push_back(i);
                    break;
                }
            }
        }
        if (constraint.length < int(n.mobile.size())) {
            int i = n.mobile[constraint.length];
            for (int v : g.neighbors[pos[i]]) {
                if (v < 0 || g.wall[v] || reserved[v] || (owner[v] >= 0 && v != pos[i])) continue;
                n.fifo.push_back({id, i, v, constraint.length + 1});
            }
        }
        ++out.searches;
        for (int i : n.order) {
            if (step.size() >= holes) break;
            if (!decided[i]) request(i, step);
        }
        return !step.empty();
    }

    // A hole must reach a neighbor before the target's first move.
    // This admissible bound is also useful near an incumbent's makespan.
    int earliest_finish() const {
        int h = 0;
        for (int i = 0; i < m; ++i) {
            if (pos[i] == goals[i]) continue;
            int best = inf;
            for (int v : g.neighbors[pos[i]]) {
                if (v < 0 || g.wall[v] || v == pos[i]) continue;
                best = std::min(best, vacant[v] + 1 + distance[i][v]);
            }
            h = std::max(h, best);
        }
        return h;
    }

    void run(bool search) {
        for (int c = 0; c < g.size; ++c)
            if (!g.wall[c] && owner[c] < 0) ++holes;
        for (int i = 0; i < m; ++i) {
            distance.push_back(g.distances({goals[i]}, g.wall));
            if (distance.back()[pos[i]] == inf) {
                out.stop = "disconnected";
                return;
            }
        }
        int lower = bound();
        if (!lower) {
            out.first_ticks = 0;
            return;
        }
        if (lower > opt.ticks || !holes) {
            out.stop = holes ? "tick_limit" : "no_vacancy";
            return;
        }
        std::unordered_map<Key, int, Hash> seen;
        seen.emplace(key, 0);
        // Keep the transposition table bounded even on 500x500 maps.
        auto state_cap = (256ULL << 20) / (64 + key.size() * sizeof(key.front()));
        std::vector<Node> stack;
        stack.push_back(node({}, lower));
        Plan path;
        int upper = opt.ticks + 1, limit = opt.expansion_limit;
        bool cut = false;
        while (!stack.empty()) {
            auto& n = stack.back();
            if (!distances_ready) {
                distance_to_empty();
                n.bound = search ? earliest_finish() : 0;
                if (int(path.size()) + n.bound >= upper) cut = true;
            }
            if (n.head == int(n.fifo.size()) || int(path.size()) + n.bound >= upper) {
                if (!search) {
                    out.search_stop = "stalled";
                    break;
                }
                stack.pop_back();
                if (path.empty()) break;
                apply(path.back(), true);
                distances_ready = false;
                path.pop_back();
                ++out.backtracks;
                continue;
            }
            if (out.expanded >= limit || seen.size() >= state_cap) {
                out.search_stop = seen.size() >= state_cap ? "state_limit"
                                  : limit < opt.expansion_limit ? "improvement_limit"
                                                                : "expansion_limit";
                break;
            }
            ++out.expanded;
            Step step;
            if (!generate(n, step)) {
                if (!search) {
                    out.search_stop = "stalled";
                    break;
                }
                continue;
            }
            apply(step, false);
            int depth = int(path.size()) + 1;
            out.max_depth = std::max(out.max_depth, depth);
            int h = bound();
            if (depth + (search ? h : 0) >= upper) {
                cut = true;
                if (!search) {
                    out.search_stop = "tick_limit";
                    break;
                }
            } else if (h == 0) {
                out.steps = path;
                out.steps.push_back(step);
                upper = depth;
                if (out.first_ticks < 0) {
                    out.first_ticks = depth;
                    limit = out.expanded + std::min(opt.improve, limit - out.expanded);
                } else {
                    ++out.improvements;
                }
                if (!search || depth == lower || !opt.improve) {
                    out.search_stop = depth == lower ? "lower_bound" : "first_solution";
                    break;
                }
            } else {
                auto [it, fresh] = seen.emplace(key, depth);
                if (fresh || depth < it->second) {
                    it->second = depth;
                    path.push_back(std::move(step));
                    stack.push_back(node(n.priority, h));
                    distances_ready = false;
                    continue;
                }
                ++out.duplicates;
                if (!search) {
                    out.search_stop = "cycle";
                    break;
                }
            }
            apply(step, true);
        }
        if (out.search_stop.empty()) out.search_stop = cut ? "tick_limit" : "exhausted";
        if (out.first_ticks < 0) {
            out.stop = out.search_stop;
            out.steps = std::move(path);
        }
    }
};
} // namespace

Report lacam(const Grid& g, const Cells& starts, const Cells& goals, Settings opt, bool search) {
    Planner planner(g, starts, goals, opt);
    planner.run(search);
    return std::move(planner.out);
}
} // namespace hd::brap
