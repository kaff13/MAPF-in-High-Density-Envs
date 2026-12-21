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

struct Grid {
    int width, height, size;
    Mask wall;
    std::vector<std::array<int, 5>> neighbors; // wait, up, down, left, right
    Grid(int width, int height, const Cells& walls);
    int distance(int a, int b) const;
    Cells distances(const Cells& sources, const Mask& blocked) const;
};

// Transit is the default. Base reproduces the native PHANS control.
struct Options {
    int ticks = 1200;
    bool transit = true;
    static constexpr int target_limit = 2000000;
    static constexpr int vacancy_limit = 1000;
    static constexpr int window = 40;
};

struct Stats {
    int phases = 0, searches = 0, limits = 0, assignments = 0, advances = 0, saved_ticks = 0;
    int lane_pairs = 0, protected_goals = 0, unsealed = 0, maneuver_ticks = 0;
    int yields = 0, relaxations = 0, polished = 0, polish_ticks = 0, wave_limits = 0;
    int waves = 0, removed = 0, restarts = 0;
    std::int64_t expanded = 0, flow_moves = 0, wave_cells = 0;
    double init_ms = 0, select_ms = 0, search_ms = 0, execute_ms = 0, post_ms = 0;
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
    Trace frames;
    Stats stats;
};

Result solve(const Grid&, const Cells& starts, const Cells& goals, const Options& options = {});
constexpr int inf = 1000000000;
} // namespace hd
