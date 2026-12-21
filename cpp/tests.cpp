#include "src/planner.hpp"
#include <algorithm>
#include <cassert>
#include <iostream>
#include <numeric>
#include <random>
using namespace hd;

int main() {
    Grid g(3, 2, {});
    const Cells agents{0, 2, 4}, tasks{2};
    const auto exact = oracle(g, agents, tasks, 100);
    assert(exact.stats.stop == "solved" && exact.frames.size() == 3);
    const auto result = solve(g, agents, tasks, {});
    assert(result.stats.stop == "solved" && result.frames.size() == 3);
    Lanes lanes;
    Grid hall(10, 6, {});
    assert(lanes.detect(hall) == 2);
    assert(lanes.rows[1] == 1 && lanes.rows[4] == 2);
    assert(lanes.columns[3] == 1 && lanes.columns[7] == 2);
    assert(lanes.detect(Grid(4, 4, {0})) == 0);
    Options traffic;
    traffic.wave = traffic.lanes = traffic.flow = traffic.protect = true;
    traffic.window = 40;
    traffic.weight = 1;
    auto fed = solve(hall, {0, 1, 2, 3, 4, 6, 7, 8, 9, 10}, {59}, traffic);
    assert(fed.stats.stop == "solved" && fed.stats.lane_pairs == 2);
    Grid corner(4, 4, {});
    Options access;
    access.wave = access.protect = true;
    access.ticks = 10;
    auto early = solve(corner, {2, 4, 0}, {0, 4}, access);
    assert(early.stats.stop == "solved" && early.stats.protected_goals == 1);
    access.protect = false;
    access.unseal = true;
    auto late = solve(corner, {1, 4, 0, 5, 2}, {0, 4}, access);
    assert(late.stats.stop == "solved" && late.stats.maneuver_ticks == 7);
    assert(late.frames.back()[0] == 0 && late.stats.unsealed == 1);
    Reservations r;
    r.reserve({1, 3, 5}, true);
    assert(!r.allows(1, 3, 2));
    assert(!r.allows(3, 1, 6));
    assert(r.allows(2, 3, 4));
    assert(match({{1, 5}, {5, 8}}) == Cells({0, 1}));
    assert(bottleneck_match({{1, 5}, {5, 8}}) == Cells({1, 0}));
    assert(bottleneck_match({{1, 9, 20}, {1, 8, 20}}) == Cells({0, 1}));
    assert(match({{5, 1, 8}, {2, 3, 4}}) == Cells({1, 0}));
    // Noninteracting moves can share a tick. Following still requires separation.
    assert(compact({{0, 2}, {1, 2}, {1, 3}}, 6).size() == 2);
    assert(compact({{0, 2}, {1, 2}, {1, 0}}, 6).size() == 3);
    Options restart;
    restart.restart = true;
    restart.ticks = 4;
    restart.vacancy_limit = 30;
    auto stuck = solve(Grid(6, 1, {}), {0, 3, 1, 2, 4}, {2, 3}, restart);
    assert(stuck.stats.restarts == 1 && stuck.frames.size() == 5);
    Route visit;
    visit.preserve = true;
    visit.reset({0, 0, 1, 1, 0, 2});
    assert(visit.step == 1 && visit.next() == 1);
    visit.refresh(1);
    assert(visit.step == 3 && visit.next() == 0);
    visit.refresh(0);
    assert(visit.step == 4 && visit.next() == 2);
    // The blocker at cell 4 never serves any target.
    Stats trim_stats;
    assert(compact({{0, 2, 4}, {0, 3, 5}, {2, 3, 5}}, 6, 1, &trim_stats) ==
           Trace({{0, 2, 4}, {0, 3, 4}, {2, 3, 4}}));
    assert(trim_stats.removed == 1);
    Result tail{{{0, 4}, {1, 4}, {3, 4}, {2, 4}}, {}};
    polish(g, 1, tail);
    assert(tail.frames == Trace({{0, 4}, {2, 4}}));
    assert(tail.stats.polish_ticks == 2);
    Result no_follow{{{0, 2}, {0, 3}, {2, 3}}, {}};
    polish(g, 1, no_follow);
    assert(no_follow.frames.size() == 3);
    Reservations barrier;
    barrier.reserve({0, 1}, true);
    Grid line(3, 1, {});
    assert(barrier.reachable(line, 0, 2, line.wall));
    assert(!barrier.reachable(line, 2, 0, line.wall));
    Grid small(8, 5, {});
    std::mt19937 gen(37);
    Cells coords(small.size);
    std::iota(coords.begin(), coords.end(), 0);
    for (int k = 0; k < 12; ++k) {
        std::shuffle(coords.begin(), coords.end(), gen);
        Cells start(coords.begin(), coords.begin() + 34);
        const Cells goals{0, 39};
        const auto plain = solve(small, start, goals, {});
        Options spatial;
        spatial.spatial = true;
        assert(plain.frames == solve(small, start, goals, spatial).frames);
        Options policy;
        policy.adaptive = policy.compact = policy.reuse = policy.repair = true;
        policy.feedback = k % 2;
        policy.gate = policy.restart = true;
        policy.matching = k % 2;
        policy.detour = k % 3 == 0;
        policy.frontier = k % 4 == 0;
        policy.horizon = 1 + k % 4;
        Options wave;
        wave.wave = wave.trim = wave.polish = wave.duo = wave.auto_order = true;
        wave.weight = 2;
        wave.adaptive = wave.restart = true;
        Options transit;
        transit.lanes = transit.flow = transit.wave = true;
        transit.window = 40;
        transit.weight = 1;
        transit.transit_mode = "portfolio";
        auto portfolio = solve(small, start, goals, transit);
        assert(portfolio.stats.pass_ticks.size() == 3);
        assert(portfolio.frames.front() == start);
        auto frames = solve(small, start, goals, k % 2 ? policy : wave).frames;
        assert(frames.front() == start);
        for (size_t t = 1; t < frames.size(); ++t) {
            Mask occupied(small.size), used(small.size);
            for (int c : frames[t - 1])
                occupied.at(c) = 1;
            for (size_t i = 0; i < start.size(); ++i) {
                int a = frames[t - 1][i], b = frames[t][i];
                assert(!used.at(b) && small.distance(a, b) <= 1 && (a == b || !occupied.at(b)));
                used[b] = 1;
            }
        }
    }
    std::cout << "Native checks passed\n";
}
