#include "mapf.hpp"
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

namespace py = pybind11;
using namespace hd;

PYBIND11_MODULE(_native, m) {
    py::class_<Options>(m, "Options")
        .def(py::init<>())
        .def_readwrite("shortcut", &Options::shortcut)
        .def_readwrite("wave", &Options::wave)
        .def_readwrite("trim", &Options::trim)
        .def_readwrite("polish", &Options::polish)
        .def_readwrite("supply", &Options::supply)
        .def_readwrite("duo", &Options::duo)
        .def_readwrite("timed", &Options::timed)
        .def_readwrite("precedence", &Options::precedence)
        .def_readwrite("auto_order", &Options::auto_order)
        .def_readwrite("token", &Options::token)
        .def_readwrite("detours_in_order", &Options::detours_in_order)
        .def_readwrite("protect", &Options::protect)
        .def_readwrite("unseal", &Options::unseal)
        .def_readwrite("prefetch", &Options::prefetch)
        .def_readwrite("congestion", &Options::congestion)
        .def_readwrite("access_duo", &Options::access_duo)
        .def_readwrite("lanes", &Options::lanes)
        .def_readwrite("flow", &Options::flow)
        .def_readwrite("transit_mode", &Options::transit_mode)
        .def_readwrite("commit_steps", &Options::commit_steps)
        .def_readwrite("adaptive_commit", &Options::adaptive_commit)
        .def_readwrite("adaptive_potential", &Options::adaptive_potential)
        .def_readwrite("flow_detour", &Options::flow_detour)
        .def_readwrite("uniform_lanes", &Options::uniform_lanes)
        .def_readwrite("bottleneck", &Options::bottleneck)
        .def_readwrite("gate", &Options::gate)
        .def_readwrite("restart", &Options::restart)
        .def_readwrite("feedback", &Options::feedback)
        .def_readwrite("ticks", &Options::ticks)
        .def_readwrite("window", &Options::window)
        .def_readwrite("horizon", &Options::horizon)
        .def_readwrite("weight", &Options::weight)
        .def_readwrite("target_limit", &Options::target_limit)
        .def_readwrite("vacancy_limit", &Options::vacancy_limit)
        .def_readwrite("adaptive", &Options::adaptive)
        .def_readwrite("detour", &Options::detour)
        .def_readwrite("reuse", &Options::reuse)
        .def_readwrite("repair", &Options::repair)
        .def_readwrite("spatial", &Options::spatial)
        .def_readwrite("compact", &Options::compact)
        .def_readwrite("matching", &Options::matching)
        .def_readwrite("bfs", &Options::bfs)
        .def_readwrite("frontier", &Options::frontier);
    m.def("oracle",
          [](int w, int h, const Cells& walls, const Cells& starts, const Cells& goals, int limit) {
              auto result = oracle(Grid(w, h, walls), starts, goals, limit);
              return py::make_tuple(result.frames, result.stats.stop, result.stats.expanded);
          });
    m.def("plan", [](int w, int h, const Cells& walls, const Cells& starts, const Cells& goals,
                     Options opt, py::object ordering) {
        Grid grid(w, h, walls);
        Order order;
        if (!ordering.is_none())
            order = [&](const Cells& pos) {
                py::gil_scoped_acquire lock;
                auto cells = ordering(pos).cast<Cells>();
                Mask used = grid.wall;
                for (int c : pos)
                    used.at(c) = 1;
                for (int c : cells) {
                    if (used.at(c)) throw std::invalid_argument("invalid vacancy order");
                    used[c] = 1;
                }
                return cells;
            };
        Result result;
        {
            py::gil_scoped_release release;
            result = solve(grid, starts, goals, opt, order);
        }
        py::dict stats;
#define STAT(name) stats[#name] = result.stats.name
        STAT(phases);
        STAT(searches);
        STAT(limits);
        STAT(reused);
        STAT(repairs);
        STAT(assignments);
        STAT(advances);
        STAT(saved_ticks);
        STAT(expanded);
        STAT(init_ms);
        STAT(select_ms);
        STAT(search_ms);
        STAT(execute_ms);
        STAT(shifts);
        STAT(gate_biases);
        STAT(restarts);
        STAT(shortcuts);
        STAT(waves);
        STAT(wave_cells);
        STAT(removed);
        STAT(polished);
        STAT(polish_ticks);
        STAT(wave_limits);
        STAT(post_ms);
        STAT(first_ticks);
        STAT(second_ticks);
        STAT(chose_second);
        STAT(yields);
        STAT(relaxations);
        STAT(holds);
        STAT(protected_goals);
        STAT(unsealed);
        STAT(maneuver_ticks);
        STAT(lookahead);
        STAT(flow_moves);
        STAT(lane_pairs);
        STAT(pass_ticks);
        STAT(selected_policy);
        STAT(commit_candidates);
        STAT(commit_hits);
        STAT(commit_resets);
        STAT(detour_skips);
        STAT(expensive_cells);
        STAT(stop);
#undef STAT
        // Reuse immutable coordinate tuples across frames. No per-tick Python callbacks.
        py::list points(grid.size), frames;
        for (int c = 0; c < grid.size; ++c)
            points[c] = py::make_tuple(c / h, c % h);
        for (const auto& frame : result.frames) {
            py::list row(frame.size());
            for (size_t i = 0; i < frame.size(); ++i)
                row[i] = points[frame[i]];
            frames.append(row);
        }
        return py::make_tuple(frames, stats);
    });
}
