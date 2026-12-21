#pragma once
#include "mapf.hpp"

namespace hd::brap {
struct Settings {
    int ticks = 300;
    int assigned_cost = 3;
    int expansion_limit = 200000;
    int improve = 128;
    unsigned seed = 0;
};

struct Move {
    int agent, from, to;
};
using Step = std::vector<Move>;
using Plan = std::vector<Step>;

struct Report {
    Plan steps;
    std::string stop = "solved";
    int searches = 0, expanded = 0, backtracks = 0, constrained = 0;
    int duplicates = 0, first_ticks = -1, improvements = 0, max_depth = 0;
    std::string search_stop;
};

// Block numbers are persistent in output, even when search treats blockers as anonymous.
Report solve(const Grid&, const Cells&, const Cells&, const std::string&, Settings);
Report heuristic(const Grid&, const Cells&, const Cells&, Settings);
Report lacam(const Grid&, const Cells&, const Cells&, Settings, bool);
} // namespace hd::brap
