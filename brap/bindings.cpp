#include "brap.hpp"
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>
#include <algorithm>
#include <stdexcept>

namespace py = pybind11;
using namespace hd;

PYBIND11_MODULE(_brap, m) {
    m.def("plan", [](int w, int h, const Cells& walls, const Cells& starts, const Cells& goals,
                     const std::string& method, int ticks, unsigned seed, int assigned_cost,
                     int expansion_limit, int improve) {
        Grid grid(w, h, walls);
        brap::Report report;
        {
            py::gil_scoped_release release;
            report = brap::solve(grid, starts, goals, method,
                                 {ticks, assigned_cost, expansion_limit, improve, seed});
        }
        // Reconstruct from sparse moves only once, including all waiting blocks.
        py::list points(grid.size), frames;
        for (int c = 0; c < grid.size; ++c) points[c] = py::make_tuple(c / h, c % h);
        Cells pos = starts;
        size_t moves = 0;
        for (size_t t = 0;; ++t) {
            py::list frame(pos.size());
            for (size_t i = 0; i < pos.size(); ++i) frame[i] = points[pos[i]];
            frames.append(frame);
            if (std::equal(goals.begin(), goals.end(), pos.begin())) {
                report.stop = "solved";
                if (report.first_ticks < 0) report.first_ticks = int(t);
                break;
            }
            if (t == report.steps.size()) {
                if (report.stop == "solved") throw std::logic_error("BR goal mismatch");
                break;
            }
            for (auto [i, from, to] : report.steps[t]) {
                if (pos.at(i) != from) throw std::logic_error("BR plan dependency mismatch");
                pos[i] = to;
                ++moves;
            }
        }
        py::dict stats;
        stats["stop"] = report.stop;
        stats["search_stop"] = report.search_stop;
        stats["first_ticks"] = report.first_ticks;
        stats["searches"] = report.searches;
        stats["expanded"] = report.expanded;
        stats["backtracks"] = report.backtracks;
        stats["constrained"] = report.constrained;
        stats["duplicates"] = report.duplicates;
        stats["max_depth"] = report.max_depth;
        stats["improvements"] = report.improvements;
        stats["moves"] = moves;
        stats["seed"] = seed;
        return py::make_tuple(frames, stats);
    });
}
