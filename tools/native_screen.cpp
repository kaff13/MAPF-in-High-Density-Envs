// Fast diagnostic pass over the very same C++ core. No Python frame materialization.
// Results are kept separate from the isolated, wall-clock-limited lab campaigns.
#include "mapf.hpp"
#include <algorithm>
#include <chrono>
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>
#include <stdexcept>

namespace py = pybind11;
using namespace hd;
using Clock = std::chrono::steady_clock;

namespace {
struct Audit {
    int makespan = -1;
    int last_target_move = 0;
    int max_wait = 0;
    long long moves = 0;
};

// Independent of Planner's owner array and statistics. Time stamps encode arrivals
// this tick and occupied cells one tick ago. A mover cannot follow a departure.
Audit audit(const Grid& grid, const Cells& starts, const Cells& goals, const Trace& frames) {
    if (frames.empty() || frames.front() != starts || goals.size() > starts.size())
        throw std::invalid_argument("starts");
    Cells arrival(grid.size, -2), last(goals.size());
    Audit result;
    for (int t = 0; t < int(frames.size()); ++t) {
        const auto& row = frames[t];
        if (row.size() != starts.size()) throw std::invalid_argument("agent count");
        for (int i = 0; i < int(row.size()); ++i) {
            const int c = row[i];
            if (c < 0 || c >= grid.size || grid.wall[c]) throw std::invalid_argument("outside");
            if (arrival[c] == t) throw std::invalid_argument("vertex");
            if (t && frames[t - 1][i] != c) {
                const int old = frames[t - 1][i];
                if (std::abs(old / grid.height - c / grid.height) +
                        std::abs(old % grid.height - c % grid.height) !=
                    1)
                    throw std::invalid_argument("adjacency");
                if (arrival[c] == t - 1) throw std::invalid_argument("following");
                ++result.moves;
                if (i < int(goals.size())) {
                    result.last_target_move = last[i] = t;
                }
            }
            if (i < int(goals.size()) && c != goals[i])
                result.max_wait = std::max(result.max_wait, t - last[i]);
            arrival[c] = t;
        }
        if (result.makespan == -1 && std::equal(goals.begin(), goals.end(), row.begin()))
            result.makespan = t;
    }
    return result;
}
} // namespace

PYBIND11_MODULE(_screen, m) {
    m.def("check", [](int w, int h, const Cells& walls, const Cells& starts, const Cells& goals,
                      const Trace& frames) {
        return audit(Grid(w, h, walls), starts, goals, frames).makespan;
    });
    m.def("run", [](int w, int h, const Cells& walls, const Cells& starts, const Cells& goals,
                    const Options& opt) {
        Result r;
        Audit a;
        double seconds;
        {
            py::gil_scoped_release release;
            auto start = Clock::now();
            Grid grid(w, h, walls);
            r = solve(grid, starts, goals, opt);
            seconds = std::chrono::duration<double>(Clock::now() - start).count();
            if (int(r.frames.size()) > opt.ticks + 1) throw std::runtime_error("horizon exceeded");
            a = audit(grid, starts, goals, r.frames);
            if ((a.makespan >= 0) != (r.stats.stop == "solved"))
                throw std::runtime_error("solver and audit disagree");
        }
        py::dict out;
        out["makespan"] = a.makespan;
        out["last_target_move"] = a.last_target_move;
        out["max_wait"] = a.max_wait;
        out["moves"] = a.moves;
        out["core_s"] = seconds;
#define STAT(field) out[#field] = r.stats.field
        STAT(stop);
        STAT(wave_cells);
        STAT(commit_hits);
        STAT(commit_candidates);
        STAT(commit_resets);
        STAT(search_ms);
        STAT(expensive_cells);
        STAT(detour_skips);
        STAT(flow_moves);
        STAT(advances);
        STAT(restarts);
        STAT(unsealed);
        STAT(selected_policy);
        STAT(saved_ticks);
        STAT(polish_ticks);
#undef STAT
        return out;
    });
}
