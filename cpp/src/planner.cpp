#include "planner.hpp"
#include <numeric>
#include <set>
#include <stdexcept>

namespace hd {
void Route::reset(Cells cells) {
    path = std::move(cells);
    first.clear();
    for (int i = 0; i < int(path.size()); ++i)
        first.emplace(path[i], i);
    step = 0;
    refresh(path.front());
}

void Route::refresh(int cell) {
    // A scheduled side trip can vacate an intersection for another target.
    // Skip only contiguous waits. A later return is a separate visit.
    if (preserve) {
        if (path[step] != cell) {
            if (!left() || next() != cell) throw std::logic_error("target left ordered route");
            ++step;
        }
        while (left() && next() == cell)
            ++step;
        return;
    }
    auto it = std::find(path.rbegin(), path.rend(), cell);
    if (it == path.rend()) throw std::logic_error("target left its route");
    step = int(path.rend() - it) - 1;
}

Planner::Planner(const Grid& grid, const Cells& starts, const Cells& tasks, const Options& options,
                 const Order& ordering)
    : g(grid), opt(options), order(ordering), goals(tasks), targets(int(tasks.size())), pos(starts),
      owner(g.size, -1), stalled(targets), routes(targets),
      search{g, result.stats, distance, initial, supply_cost} {
    if (!targets || tasks.size() > starts.size() || opt.ticks < 1 || opt.ticks > 100000 ||
        opt.congestion < 0 || opt.congestion > 10 || opt.window < 0 || opt.horizon < 1 ||
        opt.horizon > 100000 || opt.weight < 0 || opt.weight > 20 || opt.target_limit < 1 ||
        opt.target_limit > 10000000 || opt.vacancy_limit < 1 || opt.vacancy_limit > 10000000)
        throw std::invalid_argument("invalid tasks or planner options");
    if (opt.commit_steps < 1 || opt.commit_steps > 4 || (opt.commit_steps > 1 && !opt.wave) ||
        (opt.adaptive_commit && opt.commit_steps < 2))
        throw std::invalid_argument("commit requires Wave and a depth of 1..4");
    if (opt.flow_detour && !opt.flow) throw std::invalid_argument("flow_detour requires flow");
    if (opt.adaptive_potential && (!opt.lanes || opt.weight != 1))
        throw std::invalid_argument("adaptive potential requires lanes with weight 1");
    if (opt.uniform_lanes && !opt.lanes)
        throw std::invalid_argument("uniform control requires lanes");
    if (opt.bottleneck && !opt.matching)
        throw std::invalid_argument("bottleneck requires matching");
    if (opt.wave && (opt.shortcut || opt.reuse || opt.spatial || opt.detour || opt.matching ||
                     opt.bfs || opt.gate || opt.horizon != 1 || order))
        throw std::invalid_argument(
            "wave replaces vacancy assignment and requires single-tick execution");
    if (opt.flow && !opt.wave) throw std::invalid_argument("flow requires wave execution");
    if (opt.lanes && (opt.supply || opt.congestion || opt.duo || opt.repair))
        throw std::invalid_argument("lanes sets a separate cost field per target");
    if (opt.lanes) result.stats.lane_pairs = lanes.detect(g);
    if (opt.prefetch && (opt.adaptive || opt.feedback || opt.window))
        throw std::invalid_argument("prefetch sets its own lookahead");
    if (opt.supply && opt.weight) throw std::invalid_argument("choose one target cost model");
    if ((opt.precedence || opt.auto_order) && (!opt.wave || opt.repair))
        throw std::invalid_argument("precedence requires wave and a shared route time origin");
    if (opt.auto_order && (opt.precedence || opt.timed))
        throw std::invalid_argument("auto_order selects its own time policy");
    ready.resize(targets);
    Mask used = g.wall;
    for (int c : tasks) {
        if (used.at(c)) throw std::invalid_argument("invalid goal");
        used[c] = 1;
    }
    if ((opt.protect || opt.unseal) && !opt.wave)
        throw std::invalid_argument("goal access policies require wave execution");
    if (opt.protect) {
        for (int i = 0; i < targets; ++i) {
            int exits = 0;
            for (int n : g.neighbors[goals[i]])
                if (n >= 0 && !used[n]) ++exits;
            if (exits < 2) fragile.push_back(i);
        }
        // Keep at least one vacancy mobile elsewhere.
        const auto vacancies = std::count(g.wall.begin(), g.wall.end(), 0) - int(pos.size());
        if (vacancies <= int(fragile.size())) fragile.resize(vacancies > 0 ? vacancies - 1 : 0);
        result.stats.protected_goals = int(fragile.size());
    }
    for (int i = 0; i < int(pos.size()); ++i) {
        const int c = pos[i];
        if (g.wall.at(c) || owner[c] >= 0) throw std::invalid_argument("invalid start");
        owner[c] = i;
    }
    if ((opt.token || opt.detours_in_order) && !(opt.auto_order || opt.precedence))
        throw std::invalid_argument("token and detours_in_order require target precedence");
    if (opt.gate || opt.token) gate.detect(g);
    initial = owner;
    result.frames.push_back(pos);
}

Cells Planner::holes() const {
    Cells empty;
    for (int c = 0; c < g.size; ++c)
        if (!g.wall[c] && owner[c] < 0) empty.push_back(c);
    return empty;
}

bool Planner::initialize() {
    Timer timer{result.stats.init_ms};
    auto empty = holes();
    if (empty.empty()) throw std::invalid_argument("at least one vacancy required");
    pending.clear();
    recent_attempts = recent_hits = 0;
    vacancy_count = int(empty.size());
    Mask extra;
    if (opt.adaptive_potential) extra = potential_weights(empty);
    if (opt.prefetch) result.stats.lookahead = std::clamp(vacancy_count / targets, 8, 64);
    // Manhattan distance transform ignores walls exactly as in Engineering.
    distance = g.distances(empty, Mask(g.size));
    Cells base_cost;
    if (opt.supply) {
        base_cost = g.distances(empty, g.wall);
        for (int& cost : base_cost)
            cost = std::min(cost, 3);
    } else if (opt.congestion) {
        base_cost.resize(g.size);
        for (int c = 0; c < g.size; ++c)
            base_cost[c] = initial[c] >= 0 ? opt.weight : 0;
    }
    Cells priority(targets);
    std::iota(priority.begin(), priority.end(), 0);
    std::stable_sort(priority.begin(), priority.end(), [&](int a, int b) {
        return g.distance(pos[a], goals[a]) > g.distance(pos[b], goals[b]);
    });
    if (result.stats.restarts) std::rotate(priority.begin(), priority.begin() + 1, priority.end());
    std::set<Cells> tried;
    while (tried.insert(priority).second) {
        supply_cost = base_cost;
        ordered = opt.precedence;
        Reservations reserved;
        int failed = -1;
        for (int i : priority) {
            Mask blocked = g.wall;
            auto current = reserved;
            for (int j : priority)
                if (i != j) {
                    blocked[goals[j]] = 1;
                    current.reserve({pos[j], pos[j]}, false);
                }
            if (g.distances({goals[i]}, blocked)[pos[i]] == inf && !blocked[pos[i]]) {
                result.stats.stop = "disconnected";
                return false;
            }
            if (opt.auto_order && !ordered && !current.edges.empty() &&
                !current.reachable(g, pos[i], goals[i], blocked)) {
                // Keep all time-indexed reservations. The absolute edge ban
                // would make this route impossible regardless of the horizon.
                ordered = true;
                ++result.stats.relaxations;
                current.edges.clear();
                reserved.edges.clear();
            }
            if (opt.lanes && (result.stats.lane_pairs || opt.uniform_lanes))
                lanes.costs(g, pos[i], goals[i], initial, opt.weight, extra, opt.uniform_lanes,
                            supply_cost);
            else if (!extra.empty()) {
                supply_cost.resize(g.size);
                for (int c = 0; c < g.size; ++c)
                    supply_cost[c] = initial[c] >= 0 ? opt.weight + extra[c] : 0;
            }
            auto path =
                search.path(pos[i], goals[i], blocked, current, opt.target_limit, true, opt.weight);
            if (path.empty()) {
                failed = i;
                break;
            }
            if (opt.congestion) {
                for (int c : path)
                    supply_cost[c] = std::min(supply_cost[c] + opt.congestion, 30);
            }
            routes[i].preserve = false;
            routes[i].reset(std::move(path));
            // Vertex reservations at t-1, t and t+1 already forbid simultaneous swaps.
            // In timed mode, permit later traffic in the reverse direction.
            reserved.reserve(routes[i].path, !opt.timed && !(opt.auto_order && ordered));
        }
        if (failed < 0) {
            if (opt.detours_in_order && ordered) {
                for (int i = 0; i < targets; ++i) {
                    routes[i].preserve = true;
                    routes[i].step = 0;
                    routes[i].refresh(pos[i]);
                }
            }
            return true;
        }
        std::rotate(priority.begin(), std::find(priority.begin(), priority.end(), failed),
                    std::find(priority.begin(), priority.end(), failed) + 1);
    }
    result.stats.stop = result.stats.limits ? "target_limit" : "priority_cycle";
    return false;
}

bool Planner::finished() const { return std::equal(goals.begin(), goals.end(), pos.begin()); }

Cells Planner::blockers() const {
    Cells out, rank(g.size), seen(g.size, -1);
    // Urgency is the estimated arrival of a vacancy minus time until the target needs it.
    Cells supply;
    if (opt.frontier) supply = g.distances(holes(), g.wall);
    int critical = 0;
    for (auto& r : routes)
        critical = std::max(critical, r.left());
    for (int i = 0; i < targets; ++i) {
        const auto& r = routes[i];
        int limit = opt.feedback ? (stalled[i] >= 2 ? 16 : feedback_window) : opt.window;
        if (opt.prefetch) {
            // Reserve a longer clearing front when the map has many vacancies.
            // Short routes get a smaller share until critical traffic has passed.
            limit = r.left() * 4 >= 3 * critical ? result.stats.lookahead
                                                 : std::max(6, result.stats.lookahead / 2);
        }
        if (opt.adaptive)
            limit = stalled[i] >= 4 ? 0 : stalled[i] >= 2 ? 16 : r.left() == critical ? 12 : 4;
        int count = 0;
        for (int j = r.step + 1; j < ready[i]; ++j) {
            int c = r.path[j];
            if (owner[c] < targets || seen[c] == i) continue;
            if (limit && ++count > limit) break;
            seen[c] = i;
            if (!rank[c]) out.push_back(c);
            int urgency = int(r.path.size()) - r.first.at(c) + 1;
            if (opt.frontier) urgency = 1000000 + std::min(supply[c], 1000) - (j - r.step);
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
    const Cells before(pos.begin(), pos.begin() + targets);
    int deadline = opt.wave ? int(result.frames.size()) : opt.ticks;
    bool advanced = false;
    Mask used(paths.size());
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
            if (!advanced)
                deadline = std::min(deadline, int(result.frames.size()) + opt.horizon - 1);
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
            used[idx] = 1;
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
        if (!moved && (opt.adaptive || opt.repair || opt.matching || opt.restart || opt.feedback))
            break;
    }
    if (opt.feedback && !used.empty()) {
        const int active = std::count(used.begin(), used.end(), 1);
        const int old = feedback_window;
        if (active * 3 < int(used.size())) feedback_window = std::max(4, old - 4);
        if (active * 4 >= 3 * int(used.size())) feedback_window = std::min(16, old + 4);
        result.stats.shifts += old != feedback_window;
    }
    for (int i = 0; i < targets; ++i) {
        routes[i].refresh(pos[i]);
        stalled[i] = before[i] == pos[i] ? stalled[i] + 1 : 0;
    }
}

Result Planner::run() {
    if (!initialize()) return std::move(result);
    std::set<Cells> seen;
    while (!finished() && int(result.frames.size()) <= opt.ticks) {
        if (opt.unseal && unseal()) {
            pending.clear();
            recent_attempts = recent_hits = 0;
            seen.clear();
            continue;
        }
        // Blockers are interchangeable. Keep exact states until one bounded reroute.
        if (opt.restart && targets > 1 && !result.stats.restarts) {
            auto state = holes();
            state.insert(state.end(), pos.begin(), pos.begin() + targets);
            if (!seen.insert(std::move(state)).second) {
                ++result.stats.restarts;
                cache.clear();
                std::fill(stalled.begin(), stalled.end(), 0);
                initial = owner;
                if (!initialize()) return std::move(result);
            }
        }
        ++result.stats.phases;
        if (opt.repair) repair();
        update_ready();
        auto requests = blockers();
        if (opt.protect) protect_goals(requests);
        auto paths = opt.wave ? wave_moves(requests) : evacuate(assign(requests));
        const int advances = result.stats.advances;
        execute(paths);
        // Route progress is monotone between reroutes. Returning to a cell
        // later in the schedule is deliberate, not evidence of a cycle.
        if (opt.restart && !opt.repair && result.stats.advances > advances) seen.clear();
    }
    if (!finished()) result.stats.stop = "tick_limit";
    if ((opt.compact || opt.trim || opt.polish) && finished()) {
        Timer timer{result.stats.post_ms};
        auto shorter = compact(result.frames, g.size, opt.trim ? targets : -1, &result.stats);
        result.stats.saved_ticks = int(result.frames.size() - shorter.size());
        result.frames.swap(shorter);
        if (opt.polish) polish(g, targets, result);
    }
    return std::move(result);
}

namespace {
// Work counters cover all passes. Plan-specific counters stay with the winner.
void add_work(Stats& stats, const Stats& extra) {
    stats.commit_candidates += extra.commit_candidates;
    stats.commit_hits += extra.commit_hits;
    stats.commit_resets += extra.commit_resets;
    stats.detour_skips += extra.detour_skips;
    stats.expensive_cells += extra.expensive_cells;
    stats.phases += extra.phases;
    stats.searches += extra.searches;
    stats.expanded += extra.expanded;
    stats.limits += extra.limits;
    stats.assignments += extra.assignments;
    stats.advances += extra.advances;
    stats.waves += extra.waves;
    stats.wave_cells += extra.wave_cells;
    stats.flow_moves += extra.flow_moves;
    stats.wave_limits += extra.wave_limits;
    stats.repairs += extra.repairs;
    stats.restarts += extra.restarts;
    stats.shifts += extra.shifts;
    stats.unsealed += extra.unsealed;
    stats.maneuver_ticks += extra.maneuver_ticks;
    stats.holds += extra.holds;
    stats.yields += extra.yields;
    stats.relaxations += extra.relaxations;
    stats.init_ms += extra.init_ms;
    stats.select_ms += extra.select_ms;
    stats.search_ms += extra.search_ms;
    stats.execute_ms += extra.execute_ms;
    stats.post_ms += extra.post_ms;
}

int solved_ticks(const Result& result) {
    return result.stats.stop == "solved" ? int(result.frames.size()) - 1 : -1;
}

Result transit(const Grid& grid, const Cells& starts, const Cells& goals, const Options& opt,
               const Order& order) {
    if (!opt.wave || !opt.lanes || !opt.flow || opt.duo || opt.access_duo || opt.prefetch ||
        opt.feedback || opt.adaptive || opt.window != 40 || opt.weight != 1)
        throw std::invalid_argument(
            "Transit selection requires fixed Transit with window 40 and weight 1");

    std::vector<std::string> policies;
    if (opt.transit_mode == "duo") {
        policies = {"fixed", "ahead"};
    } else if (opt.transit_mode == "portfolio") {
        policies = {"fixed", "ahead", "adaptive"};
    } else if (opt.transit_mode == "fixed_weight") {
        policies = {"fixed", "weight2"};
    } else if (opt.transit_mode == "duo_weight") {
        policies = {"fixed", "ahead", "weight2"};
    } else if (opt.transit_mode == "portfolio_weight" || opt.transit_mode == "portfolio_access") {
        policies = {"fixed", "ahead", "adaptive", "weight2"};
        if (opt.transit_mode == "portfolio_access") {
            policies.push_back("ahead_unseal");
            policies.push_back("protect");
        }
    } else if (opt.transit_mode == "auto") {
        // A single offline decision using geometry and vacancy supply only.
        const auto vacancies =
            std::count(grid.wall.begin(), grid.wall.end(), 0) - int(starts.size());
        const auto targets = int(goals.size());
        if (!Lanes{}.detect(grid))
            policies = {"adaptive"};
        else if (vacancies < 12 * targets)
            policies = {"feedback"};
        else if (targets <= 12 && vacancies >= 64 * targets)
            policies = {"ahead"};
        else
            policies = {"fixed"};
    } else {
        throw std::invalid_argument("unknown Transit mode");
    }

    Result best;
    Cells ticks;
    int winner = 0;
    for (const auto& policy : policies) {
        auto pass = opt;
        pass.transit_mode.clear();
        pass.prefetch = policy == "ahead";
        pass.adaptive = policy == "adaptive";
        pass.feedback = policy == "feedback";
        if (policy == "weight2") {
            pass.weight = 2;
            pass.adaptive_potential = false;
        } else if (policy == "ahead_unseal" || policy == "protect") {
            // Access Duo uses the default vacancy budget and no lane costs.
            pass = Options{};
            pass.ticks = opt.ticks;
            pass.wave = pass.trim = pass.polish = pass.restart = true;
            pass.auto_order = pass.detours_in_order = true;
            pass.weight = 2;
            pass.prefetch = pass.unseal = policy == "ahead_unseal";
            pass.adaptive = pass.protect = policy == "protect";
        } else if (policy != "fixed")
            pass.window = 0;
        auto candidate = Planner(grid, starts, goals, pass, order).run();
        const int time = solved_ticks(candidate);
        const int index = int(ticks.size());
        ticks.push_back(time);
        // Keep the first pass on ties, including when every pass fails.
        if (!index || (time >= 0 && (ticks[winner] < 0 || time < ticks[winner]))) {
            add_work(candidate.stats, best.stats);
            winner = index;
            best = std::move(candidate);
        } else {
            add_work(best.stats, candidate.stats);
        }
    }
    best.stats.selected_policy = policies[winner];
    best.stats.first_ticks = ticks[0];
    if (ticks.size() > 1) best.stats.second_ticks = ticks[1];
    best.stats.chose_second = winner == 1;
    best.stats.pass_ticks = std::move(ticks);
    return best;
}
} // namespace

Result solve(const Grid& grid, const Cells& starts, const Cells& goals, const Options& options,
             const Order& order) {
    if (!options.transit_mode.empty()) return transit(grid, starts, goals, options, order);
    if (options.duo && (!options.wave || options.supply || !options.weight))
        throw std::invalid_argument("duo requires wave with a positive occupancy cost");
    if (options.access_duo &&
        (options.duo || !options.wave || !options.prefetch || !options.unseal || options.protect))
        throw std::invalid_argument("access_duo requires prefetch and unseal alone on wave");

    auto first = Planner(grid, starts, goals, options, order).run();
    if (!options.duo && !options.access_duo) return first;

    // Both passes share the outer wall-clock limit, with no second process.
    auto other = options;
    if (options.access_duo) {
        // Couple early goal protection to the adaptive window. The first
        // pass handles already sealed arrivals with longer lookahead.
        other.access_duo = other.prefetch = other.unseal = false;
        other.adaptive = other.protect = true;
    } else {
        other.duo = false;
        other.supply = true;
        other.weight = 0;
    }
    auto second = Planner(grid, starts, goals, other, order).run();
    const int a = solved_ticks(first);
    const int b = solved_ticks(second);
    const bool choose_second = b >= 0 && (a < 0 || b < a);
    auto& chosen = choose_second ? second : first;
    const auto& extra = choose_second ? first.stats : second.stats;
    auto& stats = chosen.stats;
    stats.first_ticks = a;
    stats.second_ticks = b;
    stats.chose_second = choose_second;
    add_work(stats, extra);
    return std::move(chosen);
}
} // namespace hd
