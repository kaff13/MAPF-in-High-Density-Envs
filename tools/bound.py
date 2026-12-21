"""Distance and earliest-first-move lower bounds for the control maps."""

from collections import deque
from pathlib import Path
import sys
from validate import read


def distances(rows, sources, stop=None):
    seen = {p: 0 for p in sources}
    queue = deque(seen)
    while queue:
        x, y = queue.popleft()
        if (x, y) == stop:
            break
        for a, b in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if (
                (a, b) not in seen
                and 0 <= b < len(rows)
                and 0 <= a < len(rows[0])
                and rows[b][a] == "."
            ):
                seen[a, b] = seen[x, y] + 1
                queue.append((a, b))
    return seen


def bounds(data):
    rows, starts, goals = data
    empty = {
        (x, y) for y, row in enumerate(rows) for x, v in enumerate(row) if v == "."
    } - set(starts)
    holes = distances(rows, empty)
    travel = first = 0
    for start, goal in zip(starts, goals):
        if start == goal:
            continue
        d = distances(rows, [goal], start).get(start)
        if d is None or start not in holes:
            raise ValueError("unreachable goal or vacancy")
        travel = max(travel, d)
        first = max(first, d + holes[start] - 1)
    return travel, first


if __name__ == "__main__":
    d, b = bounds(read(Path(sys.argv[1])))
    print(f"Distance ≥ {d}, with initial waiting ≥ {b}")
