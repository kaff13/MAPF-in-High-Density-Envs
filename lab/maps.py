"""Versioned warehouse layouts, materialized scenarios and makespan lower bounds."""

from array import array
from collections import ChainMap, deque
from collections.abc import Mapping
from functools import lru_cache
import json
from random import Random

from .scale_maps import ScaleCatalog
from benchmark.maps import (
    GridMap,
    Instance,
    MAPS,
    make_instance,
    perimeter_goals,
    rectangles,
    scenario_id,
)


def _all_goals_accessible(width, height, walls, goals):
    occupied = set(goals)
    return all(
        any(
            0 <= i < width and 0 <= j < height and (i, j) not in walls and (i, j) not in occupied
            for i, j in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))
        )
        for x, y in goals
    )


def _extend_goals(width, height, goals, targets):
    """Split the longest perimeter gaps, preserving the existing task order."""
    ring = (
        [(x, 0) for x in range(width)]
        + [(width - 1, y) for y in range(1, height)]
        + [(x, height - 1) for x in range(width - 2, -1, -1)]
        + [(0, y) for y in range(height - 2, 0, -1)]
    )
    index = {p: i for i, p in enumerate(ring)}
    positions = sorted(index[p] for p in goals) + [len(ring)]  # (0, 0) is a goal
    result = list(goals)
    while len(result) < targets:
        gap, i = max((b - a, i) for i, (a, b) in enumerate(zip(positions, positions[1:])))
        if gap < 4:
            raise ValueError("insufficient perimeter for separated goals")
        midpoint = positions[i] + gap // 2
        positions.insert(i + 1, midpoint)
        result.append(ring[midpoint])
    return tuple(result)


def warehouse(family, width, height, targets):
    if family == "pillars":
        walls = rectangles(
            (x, y, 3, 3) for x in range(6, width - 4, 11) for y in range(5, height - 4, 9)
        )
    elif family == "aisles":
        walls = rectangles(
            (x, y, 4, height // 2 - 8)
            for x in range(10, width - 9, 7)
            for y in (6, height // 2 + 2)
        )
    elif family == "throat":
        walls = frozenset((width // 2, y) for y in range(height) if abs(y - height // 2) > 1)
    else:
        raise ValueError(f"unknown layout {family}")
    goals = perimeter_goals(width, height)
    if targets > 12:
        perimeter = [(x, y) for x in range(width) for y in (0, height - 1)]
        perimeter += [(x, y) for y in range(1, height - 1) for x in (0, width - 1)]
        extra = [c for c in perimeter if c not in walls and c not in goals]
        count = min(targets, 48) - 12
        additions = tuple(extra[i * len(extra) // count] for i in range(count))
        # The two perimeter axes align on square grids. If the regular sample
        # seals a corner, use interval midpoints, preserving all old layouts.
        if not _all_goals_accessible(width, height, walls, goals + additions):
            additions = tuple(extra[(2 * i + 1) * len(extra) // (2 * count)] for i in range(count))
            if not _all_goals_accessible(width, height, walls, goals + additions):
                raise ValueError("perimeter goals block all approaches")
        goals += additions
        if targets > 48:
            goals = _extend_goals(width, height, goals, targets)
            if not _all_goals_accessible(width, height, walls, goals):
                raise ValueError("extended goals block all approaches")
    return GridMap(f"{family}-{width}x{height}-t{targets}", width, height, walls, goals[:targets])


EXTRA = {
    f"{family}-{w}x{h}-t{size}": warehouse(family, w, h, size)
    for family, w, h, sizes in (
        ("pillars", 140, 84, (12, 48)),
        ("aisles", 200, 120, (12, 48)),
        ("aisles", 400, 240, (12, 48, 96)),
        ("aisles", 500, 500, (12, 48, 96, 192)),
        ("throat", 80, 48, (12, 48)),
    )
    for size in sizes
}


def crossing(width):
    """Fixed opposing traffic across an opening in a single dividing wall."""
    goals = ((22, 2), (22, 10), (0, 2), (0, 10))
    walls = frozenset((11, y) for y in range(13) if abs(y - 6) > width // 2)
    return GridMap(f"cross-23x13-w{width}", 23, 13, walls, goals)


CROSSINGS = {grid.id: grid for grid in (crossing(1), crossing(3))}
CATALOG = ChainMap({**MAPS, **EXTRA, **CROSSINGS}, ScaleCatalog())


@lru_cache(maxsize=4)
def _open_cells(grid):
    # A one-cell border lets BFS check neighbors without crossing a row.
    stride = grid.height + 2
    cells = bytearray((grid.width + 2) * stride)
    for x in range(grid.width):
        start = (x + 1) * stride + 1
        cells[start : start + grid.height] = b"\x01" * grid.height
    for x, y in grid.walls:
        cells[(x + 1) * stride + y + 1] = 0
    return cells


class _DistanceTable(Mapping):
    """Use about 1 MiB per goal on the 500x500 layout."""

    def __init__(self, grid, goal):
        self.grid = grid
        stride = grid.height + 2
        cells = _open_cells(grid)
        values = self.values_by_index = array("i", [-1]) * len(cells)
        index = (goal[0] + 1) * stride + goal[1] + 1
        values[index] = 0
        queue = deque([index])
        self.count = 0
        while queue:
            i = queue.popleft()
            self.count += 1
            for j in (i - 1, i + 1, i - stride, i + stride):
                if cells[j] and values[j] == -1:
                    values[j] = values[i] + 1
                    queue.append(j)

    def __getitem__(self, cell):
        x, y = cell
        if 0 <= x < self.grid.width and 0 <= y < self.grid.height:
            value = self.values_by_index[(x + 1) * (self.grid.height + 2) + y + 1]
            if value >= 0:
                return value
        raise KeyError(cell)

    def __len__(self):
        return self.count

    def __iter__(self):
        for i, value in enumerate(self.values_by_index):
            if value >= 0:
                x, y = divmod(i, self.grid.height + 2)
                yield x - 1, y - 1


# Keep a complete set for the largest map, avoiding repeated BFS at each density.
_large_distances = lru_cache(maxsize=192)(_DistanceTable)


def distances(grid, goal):
    if grid.width * grid.height >= 90000 or grid.id.startswith("scale-"):
        return _large_distances(grid, goal)
    return _small_distances(grid, goal)


@lru_cache(maxsize=48)
def _small_distances(grid, goal):
    result = {goal: 0}
    queue = deque([goal])
    while queue:
        x, y = queue.popleft()
        for cell in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if grid.is_free(cell) and cell not in result:
                result[cell] = result[x, y] + 1
                queue.append(cell)
    return result


def lower_bound(case):
    lengths = []
    for src, dst in zip(case.starts, case.map.goals):
        length = distances(case.map, dst).get(src)
        if length is None:
            raise ValueError(f"unreachable target in {case.id}")
        lengths.append(length)
    return max(lengths)


def generate(name, density, seed):
    if name in MAPS:
        return make_instance(name, density, seed)
    if not 1 <= density <= 99 or seed < 0:
        raise ValueError("invalid density or seed")
    grid = CATALOG[name]
    rng = Random(seed)
    cells = [(x, y) for x in range(grid.width) for y in range(grid.height) if grid.is_free((x, y))]
    if name in CROSSINGS:
        targets = [(1, 3), (1, 9), (21, 3), (21, 9)]
        others = [c for c in cells if c not in targets]
        rng.shuffle(others)
        count = round(len(cells) * density / 100)
        if count < len(targets):
            raise ValueError("too few agents for crossing")
        return Instance(
            scenario_id(name, density, seed),
            grid,
            tuple(targets + others[: count - len(targets)]),
            density,
            seed,
        )
    goals = set(grid.goals)
    ranked = sorted((c for c in cells if c not in goals), key=lambda _: rng.random())
    targets = ranked[: len(goals)]
    chosen = set(targets)
    blockers = sorted((c for c in cells if c not in chosen), key=lambda _: rng.random())
    count = round(len(cells) * density / 100)
    if count < len(targets):
        raise ValueError("too few agents for the selected goals")
    return Instance(
        scenario_id(name, density, seed),
        grid,
        tuple(targets + blockers[: count - len(targets)]),
        density,
        seed,
    )


def scenarios(config, directory):
    for filename in config.get("instances", []):
        yield Instance.from_json(json.loads((directory / filename).read_text()))
    for seed in config.get("seeds", []):
        for name in config.get("maps", []):
            for density in config.get("densities", []):
                yield generate(name, density, seed)
