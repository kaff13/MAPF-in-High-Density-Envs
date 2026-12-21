"""Admissible makespan bounds for synchronous moves into previously vacant cells."""

from collections import deque
from functools import lru_cache

from .maps import distances


@lru_cache(maxsize=32)
def separators(grid):
    """Any complete row/column separates the two open half-planes."""
    result = []
    for axis, (length, width) in enumerate(((grid.width, grid.height), (grid.height, grid.width))):
        for line in range(1, length - 1):
            cells = []
            for j in range(width):
                p = (line, j) if axis == 0 else (j, line)
                if grid.is_free(p):
                    cells.append(p)
                    if len(cells) > 3:
                        break
            if 1 <= len(cells) <= 3:
                result.append((axis, line, tuple(cells)))
    return result


def vacancy_distances(case):
    grid = case.map
    occupied = set(case.starts)
    values = {
        (x, y): 0
        for x in range(grid.width)
        for y in range(grid.height)
        if (x, y) not in occupied and grid.is_free((x, y))
    }
    queue = deque(values)
    while queue:
        x, y = queue.popleft()
        for p in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if grid.is_free(p) and p not in values:
                values[p] = values[x, y] + 1
                queue.append(p)
    return values


def capacity_bound(visits, width):
    """At most width new arrivals in any two consecutive ticks.

    Consider each release threshold and each prefix ordered by decreasing
    remaining distance. They give necessary constraints even when agents
    can choose which opening to use.
    """
    best = 0
    by_tail = sorted(visits, key=lambda v: -v[1])
    for threshold in {r for r, _ in visits}:
        count = 0
        for release, tail in by_tail:
            if release >= threshold:
                best = max(best, threshold + 2 * (count // width) + tail)
                count += 1
    return best


def bounds(case):
    vacancies = vacancy_distances(case)
    path = first = capacity = 0
    cuts = separators(case.map)
    visits = [[] for _ in cuts]
    for src, dst in zip(case.starts, case.map.goals):
        if src == dst:
            continue
        remaining = distances(case.map, dst)
        if src not in remaining:
            raise ValueError(f"unreachable target in {case.id}")
        # A hole travels at most one edge per tick. The start becomes vacant
        # on the first move. A component with no holes gives no finite estimate.
        wait = vacancies.get(src, 1) - 1
        path = max(path, remaining[src])
        first = max(first, wait + remaining[src])
        for i, (axis, line, cells) in enumerate(cuts):
            if (src[axis] - line) * (dst[axis] - line) >= 0:
                continue
            usable = [p for p in cells if p in remaining]
            release = wait + min(abs(src[0] - x) + abs(src[1] - y) for x, y in usable)
            tail = min(remaining[p] for p in usable)
            visits[i].append((release, tail))
    for group, (_, _, cells) in zip(visits, cuts):
        capacity = max(capacity, capacity_bound(group, len(cells)))
    return dict(
        distance=path, first_move=first, capacity=capacity, combined=max(path, first, capacity)
    )
