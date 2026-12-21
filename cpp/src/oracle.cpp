#include "mapf.hpp"
#include <algorithm>
#include <stdexcept>
#include <unordered_map>

namespace hd {
// Exact breadth-first search on tiny dense instances. Non-target identities are
// interchangeable during search. The stored representative restores real IDs.
Result oracle(const Grid& g, const Cells& starts, const Cells& goals, int budget) {
    if (g.size > 25 || goals.empty() || goals.size() > 3 || goals.size() > starts.size() ||
        budget <= 0 || budget > 1000000)
        throw std::invalid_argument("oracle requires <=25 cells, <=3 targets, <=1M states");
    auto vacancies = [&](const Cells& frame) {
        Mask taken = g.wall;
        for (int c : frame) {
            if (taken.at(c)) throw std::invalid_argument("duplicate or blocked start");
            taken[c] = 1;
        }
        Cells holes;
        for (int c = 0; c < g.size; ++c)
            if (!taken[c]) holes.push_back(c);
        return holes;
    };
    if (vacancies(starts).size() > 4)
        throw std::invalid_argument("oracle supports up to four vacancies");
    auto encode = [&](const Cells& frame) {
        std::uint64_t code = 0;
        for (int c : frame)
            code |= 1ULL << c;
        for (size_t i = 0; i < goals.size(); ++i)
            code = (code << 5) | frame[i];
        return code;
    };
    Result result;
    Trace queue{starts};
    Cells parent{-1};
    std::unordered_set<std::uint64_t> seen{encode(starts)};
    for (int head = 0; head < int(queue.size()); ++head) {
        ++result.stats.expanded;
        Cells frame = queue[head];
        if (std::equal(goals.begin(), goals.end(), frame.begin())) {
            for (int j = head; j != -1; j = parent[j])
                result.frames.push_back(queue[j]);
            std::reverse(result.frames.begin(), result.frames.end());
            return result;
        }
        const auto empty = vacancies(frame);
        Cells owner(g.size, -1);
        for (int i = 0; i < int(frame.size()); ++i)
            owner[frame[i]] = i;
        auto enumerate = [&](auto&& recurse, size_t k) -> void {
            if (int(queue.size()) > budget) return;
            if (k == empty.size()) {
                if (seen.insert(encode(frame)).second) {
                    queue.push_back(frame);
                    parent.push_back(head);
                }
                return;
            }
            recurse(recurse, k + 1);
            for (int c : g.neighbors[empty[k]]) {
                if (c < 0 || owner[c] < 0 || frame[owner[c]] != c) continue;
                frame[owner[c]] = empty[k];
                recurse(recurse, k + 1);
                frame[owner[c]] = c;
            }
        };
        enumerate(enumerate, 0);
        if (int(queue.size()) > budget) {
            result.stats.stop = "state_limit";
            result.frames = {starts};
            return result;
        }
    }
    result.frames = {starts};
    result.stats.stop = "infeasible";
    return result;
}
} // namespace hd
