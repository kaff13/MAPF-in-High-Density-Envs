#pragma once

#include <array>
#include <cstdint>
#include <string>
#include <unordered_set>
#include <vector>

namespace hd {
using Cells = std::vector<int>;
using Trace = std::vector<Cells>;
using Mask = std::vector<unsigned char>;

// Column-major cell id = x * height + y. The origin is at the top left.
struct Grid {
    int width, height, size;
    Mask wall;
    std::vector<std::array<int, 5>> neighbors; // wait, down, up, left, right
    Grid(int width, int height, const Cells& walls);
    int distance(int a, int b) const;
    Cells distances(const Cells& sources, const Mask& blocked) const;
};

// Transit is the default. Base reproduces the native PHANS control.
struct Options {
    static constexpr int default_ticks = 1200;
    static constexpr int large_grid_ticks = 2000;
    static constexpr int large_grid_threshold = 96000;
    static constexpr int max_ticks = 100000;
    int ticks = default_ticks;
    bool transit = true;
    static constexpr int target_limit = 2000000;
    static constexpr int vacancy_limit = 1000;
    static constexpr int window = 40; // distinct blockers per ready route prefix
    static constexpr int base_vacancy_limit = 10000;

    // Fixed heuristics used in the control series.
    static constexpr int min_lane_width = 4;
    static constexpr int lane_spacing = 4;
    static constexpr int lane_penalty = 4; // added to the unit edge cost
    static constexpr int off_lane_penalty = 5;
    static constexpr int slack_step = 6;
    static constexpr int lookahead_step = 12;
    static constexpr int min_supply_span = 200;
    static constexpr int polish_horizon = 96;
    static constexpr int polish_entries = 16000000;
};

struct Stats {
    int phases = 0, searches = 0, limits = 0, assignments = 0, advances = 0, saved_ticks = 0;
    int lane_pairs = 0, protected_goals = 0, unsealed = 0, maneuver_ticks = 0;
    int yields = 0, relaxations = 0, polished = 0, polish_ticks = 0, wave_limits = 0;
    int waves = 0, removed = 0, restarts = 0;
    std::int64_t expanded = 0, flow_moves = 0, wave_cells = 0;
    double init_ms = 0, select_ms = 0, search_ms = 0, execute_ms = 0, post_ms = 0;
    int disconnected_target = -1; // for post-run diagnostics only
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
               bool target, int weight = 0) const;
};

struct Result {
    Trace frames; // frames[t][agent] is a cell id. Frame zero holds the starts.
    Stats stats;
};

Result solve(const Grid&, const Cells& starts, const Cells& goals, const Options& options = {});
constexpr int inf = 1000000000;
} // namespace hd
