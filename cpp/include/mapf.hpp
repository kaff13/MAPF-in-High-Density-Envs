#pragma once

#include <array>
#include <cstdint>
#include <functional>
#include <string>
#include <unordered_set>
#include <vector>

namespace hd {
using Cells = std::vector<int>;
using Trace = std::vector<Cells>;
using Mask = std::vector<unsigned char>;
using Order = std::function<Cells(const Cells&)>;

struct Grid {
    int width, height, size;
    Mask wall;
    std::vector<std::array<int, 5>> neighbors; // wait, up, down, left, right
    Grid(int width, int height, const Cells& walls);
    int distance(int a, int b) const;
    Cells distances(const Cells& sources, const Mask& blocked) const;
};

struct Options {
    int ticks = 300, window = 0, horizon = 1, weight = 0;
    int target_limit = 2000000, vacancy_limit = 10000;
    std::string transit_mode; // empty, duo, portfolio or auto
    int commit_steps = 1;
    bool adaptive_commit = false, adaptive_potential = false, flow_detour = false;
    bool uniform_lanes = false, bottleneck = false;
    bool lanes = false, flow = false;
    bool prefetch = false;
    int congestion = 0;
    bool protect = false, unseal = false, access_duo = false;
    bool token = false, detours_in_order = false;
    bool timed = false, precedence = false, auto_order = false;
    bool polish = false, supply = false, duo = false;
    bool shortcut = false, wave = false, trim = false;
    bool adaptive = false, detour = false, reuse = false, repair = false;
    bool feedback = false, gate = false, restart = false;
    bool spatial = false, compact = false, matching = false, bfs = false, frontier = false;
};

struct Stats {
    int phases = 0, searches = 0, limits = 0, reused = 0, repairs = 0;
    int assignments = 0, advances = 0, saved_ticks = 0;
    std::int64_t flow_moves = 0;
    std::int64_t commit_candidates = 0, commit_hits = 0, commit_resets = 0;
    std::int64_t detour_skips = 0, expensive_cells = 0;
    int lane_pairs = 0;
    int lookahead = 0;
    int protected_goals = 0, unsealed = 0, maneuver_ticks = 0;
    int holds = 0;
    int yields = 0, relaxations = 0;
    int polished = 0, polish_ticks = 0, wave_limits = 0;
    int shortcuts = 0, waves = 0, removed = 0;
    std::int64_t wave_cells = 0;
    int shifts = 0, restarts = 0, gate_biases = 0;
    std::int64_t expanded = 0;
    double post_ms = 0;
    double init_ms = 0, select_ms = 0, search_ms = 0, execute_ms = 0;
    int first_ticks = -1, second_ticks = -1;
    std::string selected_policy;
    Cells pass_ticks; // -1 for an unsolved pass
    bool chose_second = false;
    std::string stop = "solved";
};

struct Reservations {
    std::unordered_set<std::uint64_t> vertices, edges;
    void reserve(const Cells& path, bool keep_edges);
    bool reachable(const Grid& grid, int start, int goal, const Mask& blocked) const;
    bool allows(int from, int to, int time) const;
};

struct Search {
    const Grid& grid;
    Stats& stats;
    const Cells& vacancy_distance;
    const Cells& initial_owner;
    const Cells& supply_cost;
    Cells path(int start, int goal, const Mask& blocked, const Reservations& reserved, int limit,
               bool target, int weight = 0, int avoid = -1) const;
};

struct Result {
    Trace frames;
    Stats stats;
};

Result solve(const Grid&, const Cells& starts, const Cells& goals, const Options& options,
             const Order& vacancy_order = {});
Result oracle(const Grid&, const Cells&, const Cells&, int budget);
Trace compact(const Trace& frames, int size, int targets = -1, Stats* stats = nullptr);
Cells bottleneck_match(const std::vector<Cells>& cost);
Cells match(const std::vector<Cells>& cost);
constexpr int inf = 1000000000;
} // namespace hd
