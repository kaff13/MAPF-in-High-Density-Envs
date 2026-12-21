// Small, deterministic tests of the internal rules that affect tie-breaking.
#include "planner.hpp"
#include <cassert>
#include <iostream>

using namespace hd;
namespace {
void neighbors_and_lanes() {
    Grid grid(8, 3, {});
    assert((grid.neighbors[4] == std::array<int, 5>{4, 5, 3, 1, 7}));
    Lanes lanes;
    assert(lanes.detect(grid) == 1);
    Cells occupied(grid.size, -1), cost;
    occupied[4] = 0;
    lanes.costs(grid, 0, 2, occupied, 1, cost);
    assert(cost[3] == 4 && cost[4] == 5 && cost[15] == 5);
    lanes.costs(grid, 2, 0, occupied, 1, cost);
    assert(cost[3] == 5 && cost[15] == 4);
    assert(lanes.detect(Grid(3, 3, {})) == 0);
}

void timed_intersections() {
    Reservations reservations;
    reservations.reserve({0, 1, 2}, true);
    for (int tick = 0; tick <= 2; ++tick)
        assert(!reservations.allows(3, 1, tick));
    assert(reservations.allows(3, 1, 3));
    assert(!reservations.allows(2, 1, 3));
    reservations.edges.clear();
    assert(reservations.allows(2, 1, 3));
    assert(!reservations.allows(2, 1, 2));

    Route route;
    route.preserve = true;
    route.reset({0, 0, 1, 0, 2});
    assert(route.step == 1);
    route.refresh(1);
    route.refresh(0);
    assert(route.step == 3 && route.next() == 2);
}

void reverse_wave() {
    Grid grid(4, 1, {});
    Options options;
    Cells goals{1};
    Planner planner(grid, {0, 1, 2}, goals, options);
    assert(planner.initialize());
    planner.update_ready();
    auto paths = planner.wave_moves(planner.blockers());
    assert((paths == Trace{{3, 2}}));
    planner.execute(paths);
    assert((planner.pos == Cells{0, 1, 3}));
    assert(planner.result.frames.size() == 2);
}

void vacancy_supply() {
    Grid grid(3, 1, {});
    Options options;
    Cells goals{1};
    Planner planner(grid, {0, 1}, goals, options);
    planner.routes[0].reset({0, 1});
    Mask locked(grid.size);
    Trace moves;
    planner.feed_routes(locked, moves);
    assert((moves == Trace{{2, 1}}));
    assert(locked[1] && locked[2]);
    planner.feed_routes(locked, moves);
    assert(moves.size() == 1);
}

void compact_preserves_vacancy_order() {
    Trace input{{0, 1, 4}, {0, 2, 3}, {0, 2, 3}, {1, 2, 3}};
    Stats stats;
    auto result = compact(input, 5, 1, &stats);
    assert((result == Trace{{0, 1, 4}, {0, 2, 4}, {1, 2, 4}}));
    assert(stats.removed == 1);
}
} // namespace

int main() {
    neighbors_and_lanes();
    timed_intersections();
    reverse_wave();
    vacancy_supply();
    compact_preserves_vacancy_order();
    std::cout << "5 core checks passed\n";
}
