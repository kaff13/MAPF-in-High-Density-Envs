#pragma once
#include "mapf.hpp"
#include <algorithm>
#include <chrono>
#include <unordered_map>

namespace hd {
using Clock = std::chrono::steady_clock;
struct Timer {
    double& total;
    Clock::time_point start = Clock::now();
    ~Timer() { total += std::chrono::duration<double, std::milli>(Clock::now() - start).count(); }
};

struct Route {
    Cells path;
    std::unordered_map<int, int> first;
    bool preserve = false;
    int step = 0;
    void reset(Cells cells);
    void refresh(int cell);
    int left() const { return int(path.size()) - step - 1; }
    int next() const { return path[step + 1]; }
};

struct Gate {
    int axis = -1, index = 0;
    Cells openings;
    int side(const Grid& g, int c) const;
    void detect(const Grid& g);
};

void polish(const Grid& grid, int targets, Result& result);

struct Lanes {
    Mask columns, rows;
    int detect(const Grid& grid);
    void costs(const Grid& grid, int start, int goal, const Cells& initial, int weight,
               const Mask& extra, bool uniform, Cells& out) const;
};

struct Planner {
    const Grid& g;
    const Options& opt;
    const Order& order;
    const Cells& goals;
    int targets;
    int vacancy_count = 0;
    Cells pos, owner, initial, distance, stalled, supply_cost;
    std::vector<Route> routes;
    std::unordered_map<int, Cells> cache;
    Gate gate;
    Lanes lanes;
    // At most three further exchanges per active blocker. Never reserve future cells.
    struct Continuation {
        std::array<int, 4> cells{};
        int next = 0, last = 0;
    };
    std::unordered_map<int, Continuation> pending;
    int recent_attempts = 0, recent_hits = 0;
    int commit_depth(const Cells& requests);
    Mask potential_weights(const Cells& empty);
    int feedback_window = 12;
    int scarcity() const;
    Result result;
    Search search;

    Planner(const Grid&, const Cells&, const Cells&, const Options&, const Order&);
    // Exclusive upper bound on the part of each route ready to be served.
    Cells ready, fragile;
    bool unseal();
    void protect_goals(Cells& requests);
    bool ordered = false;
    void update_ready();
    Cells holes() const;
    bool initialize();
    Cells blockers() const;
    Mask excluded_route(int blocker) const;
    std::vector<std::pair<int, int>> assign(const Cells& blockers);
    void feed_routes(Mask& locked, Trace& moves);
    Trace wave_moves(const Cells& blockers);
    Trace evacuate(const std::vector<std::pair<int, int>>& pairs);
    void execute(Trace& paths);
    void repair();
    bool finished() const;
    Result run();
};
} // namespace hd
