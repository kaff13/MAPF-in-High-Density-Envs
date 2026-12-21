#include "mapf.hpp"
#include <iostream>
#include <stdexcept>
#include <string>

namespace {
// Single Transit pass used by the control benchmark.
hd::Options transit(int ticks) {
    hd::Options o;
    o.ticks = ticks;
    o.wave = o.trim = o.polish = o.restart = true;
    o.auto_order = o.detours_in_order = true;
    o.protect = o.unseal = true;
    o.lanes = o.flow = true;
    o.weight = 1;
    o.window = 40;
    o.vacancy_limit = 1000;
    return o;
}

int number(int low, int high) {
    int v;
    if (!(std::cin >> v) || v < low || v > high)
        throw std::invalid_argument("invalid integer in instance");
    return v;
}

hd::Cells points(int n, int w, int h) {
    hd::Cells cells;
    for (int i = 0; i < n; ++i) {
        const int x = number(0, w - 1);
        const int y = number(0, h - 1);
        cells.push_back(x * h + y);
    }
    return cells;
}

void emit(const hd::Result& result, int h) {
    std::cout << result.stats.stop << ' ' << result.frames.size() - 1 << '\n';
    for (size_t t = 1; t < result.frames.size(); ++t) {
        const auto& now = result.frames[t];
        for (size_t i = 0; i < now.size(); ++i) {
            if (now[i] == result.frames[t - 1][i]) continue;
            std::cout << t << ' ' << i << ' ' << now[i] / h << ' ' << now[i] % h << '\n';
        }
    }
}
} // namespace

int main() {
    try {
        std::ios::sync_with_stdio(false);
        std::cin.tie(nullptr);
        const int w = number(1, 10000000), h = number(1, 10000000 / w);
        hd::Cells walls;
        for (int y = 0; y < h; ++y) {
            std::string row;
            if (!(std::cin >> row) || int(row.size()) != w ||
                row.find_first_not_of(".@") != std::string::npos)
                throw std::invalid_argument("invalid grid row");
            for (int x = 0; x < w; ++x)
                if (row[x] == '@') walls.push_back(x * h + y);
        }
        const int n = number(1, w * h - int(walls.size()) - 1);
        const int k = number(1, n);
        const auto starts = points(n, w, h);
        const auto goals = points(k, w, h);
        std::string extra;
        if (std::cin >> extra) throw std::invalid_argument("trailing input");
        const auto result = hd::solve(hd::Grid(w, h, walls), starts, goals,
                                      transit(w * h > 96000 ? 2000 : 1200));
        emit(result, h);
        return result.stats.stop == "solved" ? 0 : 2;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
