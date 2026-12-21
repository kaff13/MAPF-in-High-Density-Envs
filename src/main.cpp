#include "mapf.hpp"
#include <charconv>
#include <fstream>
#include <iostream>
#include <stdexcept>
using namespace hd;
namespace {
int read_number(std::istream& in, int low, int high) {
    int value;
    if (!(in >> value) || value < low || value > high)
        throw std::invalid_argument("missing or out-of-range integer");
    return value;
}
Cells points(std::istream& in, int count, int w, int h) {
    Cells cells;
    for (int i = 0; i < count; ++i) {
        int x = read_number(in, 0, w - 1);
        int y = read_number(in, 0, h - 1);
        cells.push_back(x * h + y);
    }
    return cells;
}
// A tick contains only agents that changed cells. Agent IDs are zero-based.
void write_solution(std::ostream& out, const Result& result, int h) {
    const auto& frames = result.frames;
    auto& s = result.stats;
    out << "{\"status\":\"" << s.stop << "\",\"makespan\":";
    if (s.stop == "solved")
        out << frames.size() - 1;
    else
        out << "null";
    out << ",\"lane_pairs\":" << s.lane_pairs << ",\"flow_moves\":" << s.flow_moves
        << ",\"moves\":[";
    for (size_t t = 1; t < frames.size(); ++t) {
        if (t > 1) out << ',';
        out << '[';
        bool first = true;
        for (size_t i = 0; i < frames[t].size(); ++i) {
            int c = frames[t][i];
            if (c == frames[t - 1][i]) continue;
            if (!first) out << ',';
            first = false;
            out << '[' << i << ',' << c / h << ',' << c % h << ']';
        }
        out << ']';
    }
    out << "]}\n";
    if (!out) throw std::runtime_error("cannot write solution");
}
} // namespace
int main(int argc, char** argv) {
    try {
        std::ios::sync_with_stdio(false);
        if (argc == 2 && (std::string(argv[1]) == "--help" || std::string(argv[1]) == "-h")) {
            std::cout << "Usage: transit INSTANCE [--base] [--ticks N]\n"
                         "Plan a .hd instance with Transit and write JSON to stdout.\n"
                         "  --base     Use the native C++ baseline.\n"
                         "  --ticks N  Limit planning to 1.."
                      << Options::max_ticks << " ticks (default " << Options::default_ticks << ", "
                      << Options::large_grid_ticks << " above " << Options::large_grid_threshold
                      << " cells).\nExit codes: 0 solved, 1 error, 2 stopped without a plan.\n"
                         "Example: build/transit examples/small/input.hd\n";
            return 0;
        }
        if (argc < 2) throw std::invalid_argument("usage: transit INSTANCE [--base] [--ticks N]");
        Options opt;
        bool custom = false;
        for (int i = 2; i < argc; ++i) {
            std::string arg = argv[i];
            if (arg == "--base")
                opt.transit = false;
            else if (arg == "--ticks" && i + 1 < argc) {
                std::string val = argv[++i];
                auto [end, error] = std::from_chars(val.data(), val.data() + val.size(), opt.ticks);
                if (error != std::errc{} || end != val.data() + val.size())
                    throw std::invalid_argument("bad tick limit");
                custom = true;
            } else
                throw std::invalid_argument("unknown or incomplete argument: " + arg);
        }
        std::ifstream in(argv[1]);
        if (!in) throw std::runtime_error("cannot read instance");
        int w = read_number(in, 1, 10000000), h = read_number(in, 1, 10000000 / w);
        if (!custom && w * h > Options::large_grid_threshold) opt.ticks = Options::large_grid_ticks;
        Cells walls;
        for (int y = 0; y < h; ++y) {
            std::string row;
            in >> row;
            if (int(row.size()) != w || row.find_first_not_of(".@") != std::string::npos)
                throw std::invalid_argument("malformed map");
            for (int x = 0; x < w; ++x)
                if (row[x] == '@') walls.push_back(x * h + y);
        }
        int count = read_number(in, 1, w * h - int(walls.size()) - 1);
        int targets = read_number(in, 1, count);
        auto starts = points(in, count, w, h);
        auto goals = points(in, targets, w, h);
        std::string extra;
        if (in >> extra) throw std::invalid_argument("unexpected trailing data");
        const Grid grid(w, h, walls);
        auto result = solve(grid, starts, goals, opt);
        write_solution(std::cout, result, h);
        // A route may be cut off by a goal reservation even on a connected grid.
        // Diagnose this only after planning, preserving the JSON and exit code.
        if (const int id = result.stats.disconnected_target; id >= 0) {
            const int start = result.frames.back()[id];
            std::cerr << "transit: target " << id;
            if (grid.distances({goals[id]}, grid.wall)[start] == inf)
                std::cerr << " cannot reach its goal through traversable cells.\n";
            else
                std::cerr
                    << " has no route with other goals blocked. The grid alone admits a path.\n";
        }
        return result.stats.stop == "solved" ? 0 : 2;
    } catch (const std::exception& e) {
        std::cerr << "transit: " << e.what() << '\n';
        return 1;
    }
}
