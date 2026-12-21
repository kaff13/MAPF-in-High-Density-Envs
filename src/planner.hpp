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

void polish(const Grid& grid, int targets, Result& result);

struct Lanes {
    Mask columns, rows;
    int detect(const Grid& grid);
    void costs(const Grid& grid, int start, int goal, const Cells& initial, int weight,
               Cells& out) const;
};
Trace compact(const Trace&, int size, int targets, Stats*);
struct Planner {
    const Grid& grid;
    const Options& opt;
    const Cells& goals;
    int targets;
    int vacancy_count = 0;
    Cells pos;         // agent -> cell
    Cells owner;       // cell -> agent, -1 if vacant. Check walls separately.
    Cells initial;     // occupancy when this routing pass started
    Cells distance;    // initial Manhattan distance to a vacancy
    Cells supply_cost; // optional lane and occupancy penalties
    std::vector<Route> routes;
    Lanes lanes;
    Result result;
    Search search;

    Cells ready;   // exclusive upper bound on the executable prefix of each route
    Cells fragile; // ids of targets whose goals have fewer than two usable exits
    bool ordered = false;

    Planner(const Grid&, const Cells&, const Cells&, const Options&);
    Result run();
    bool finished() const;

    // Initial routing and the single optional restart.
    Cells holes() const;
    bool initialize();
    bool plan_routes(const Cells& priority, int& failed);
    void preserve_visits();

    // Shared execution phase.
    void update_ready();
    Cells blockers() const;
    void prioritize_intersections(Cells& requests) const;
    bool advance_targets(Cells& next);
    bool move_blockers(Trace& paths, Cells& next);
    void execute(Trace& paths);

    // Transit.
    bool unseal();
    bool plan_maneuver(int target, const Cells& exits);
    void protect_goals(Cells& requests);
    void feed_routes(Mask& locked, Trace& moves);
    Trace wave_moves(const Cells& blockers);

    // C++ Base.
    Mask excluded_route(int blocker) const;
    std::vector<std::pair<int, int>> assign(const Cells& blockers);
    Trace evacuate(const std::vector<std::pair<int, int>>& pairs);
};
} // namespace hd
