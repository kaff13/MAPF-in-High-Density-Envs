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
    const Grid& g;
    const Options& opt;
    const Cells& goals;
    int targets;
    int vacancy_count = 0;
    Cells pos, owner, initial, distance, supply_cost;
    std::vector<Route> routes;
    Lanes lanes;
    Result result;
    Search search;

    Planner(const Grid&, const Cells&, const Cells&, const Options&);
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
    bool finished() const;
    Result run();
};
} // namespace hd
