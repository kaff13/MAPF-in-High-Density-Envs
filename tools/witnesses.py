"""Generate solvable stress tests by reversing synchronous vacancy exchanges."""

from random import Random

from benchmark.maps import GridMap, Instance
from benchmark.validation import check_trace


def scramble(width, targets, density, seed, rooms=False):
    # On single-vacancy inputs the nominal density field is capped at 99.
    # Record the exact vacancy count and actual density in the standard report.
    rng = Random(seed)
    mid = width // 2
    walls = frozenset(
        (x, y)
        for x in range(width)
        for y in range(width)
        if rooms
        and ((x == mid and y not in (3, width - 4)) or (y == mid and x not in (3, width - 4)))
    )
    cells = [(x, y) for x in range(width) for y in range(width) if (x, y) not in walls]
    count = len(cells) - 1 if density == 99 else round(len(cells) * density / 100)
    rng.shuffle(cells)
    # Start with a vacancy adjacent to the first target even with a single hole.
    x, y = cells[0]
    neighbor = next(p for p in cells[1:] if abs(p[0] - x) + abs(p[1] - y) == 1)
    cells.remove(neighbor)
    cells.append(neighbor)
    goals = tuple(cells[:targets])
    desc = "rooms" if rooms else "open"
    name = f"{desc}-{width}-t{targets}"
    grid = GridMap(name, width, width, walls, goals)
    frames = [tuple(cells[:count])]
    holes = cells[count:]
    last = 0
    for t in range(2 * width):
        owners = {p: i for i, p in enumerate(frames[-1])}
        moved = set()
        row = list(frames[-1])
        rng.shuffle(holes)
        for j, (x, y) in enumerate(holes):
            choices = [
                p
                for p in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))
                if p in owners and p not in moved
            ]
            if choices:
                # Avoid endlessly undoing the same move on one-hole instances.
                def priority(p):
                    agent = owners[p]
                    undo = t > 0 and frames[-2][agent] == (x, y)
                    return undo, agent >= targets, rng.random()

                cell = min(choices, key=priority)
                moved.add(cell)
                row[owners[cell]] = (x, y)
                holes[j] = cell
        frames.append(tuple(row))
        if frames[-1][:targets] != goals:
            last = t + 1
    frames = frames[: last + 1]
    case = Instance(f"{name}-d{density}-s{seed}", grid, frames[-1], density, seed)
    check = check_trace(case, reversed(frames))
    if check.status != "solved" or check.makespan == 0:
        raise ValueError(f"bad reverse witness for {case.id}")
    return case, check.makespan


def series():
    for seed in (4131, 4132):
        for density in (75, 90, 95, 98, 99):
            for targets in (1, 4, 20, 40):
                yield scramble(20, targets, density, seed)
        for width in (10, 40, 80):
            yield scramble(width, 12, 95, seed)
        yield scramble(40, 24, 95, seed, rooms=True)
