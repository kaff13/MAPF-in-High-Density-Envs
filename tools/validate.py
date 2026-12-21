"""Independent MAPF-HD verifier. No solver code or third-party packages."""

from pathlib import Path
import json
import sys


def require(test, reason):
    if not test:
        raise ValueError(reason)


def read(path):
    data = iter(Path(path).read_text().split())
    try:
        w, h = int(next(data)), int(next(data))
        rows = [next(data) for _ in range(h)]
        n, k = int(next(data)), int(next(data))
        coords = [(int(next(data)), int(next(data))) for _ in range(n + k)]
    except StopIteration:
        raise ValueError("truncated input") from None
    require(
        next(data, None) is None and 0 < k <= n and w > 0 and h > 0,
        "invalid dimensions",
    )
    require(
        all(len(row) == w and set(row) <= set(".@") for row in rows), "invalid grid"
    )
    require(
        all(0 <= x < w and 0 <= y < h and rows[y][x] == "." for x, y in coords),
        "invalid cell",
    )
    starts, goals = coords[:n], coords[n:]
    require(len(set(starts)) == n and len(set(goals)) == k, "duplicate position")
    require(sum(line.count(".") for line in rows) > n, "no vacancy")
    return rows, starts, goals


def validate(data, solution):
    rows, starts, goals = data
    pos = list(starts)
    taken = set(pos)
    k = len(goals)
    t = 0 if pos[:k] == goals else None
    require(isinstance(solution.get("moves"), list), "missing moves")
    for tick, actions in enumerate(solution["moves"], 1):
        changed = set()
        vacated = []
        for agent, x, y in actions:
            require(
                all(type(v) is int for v in (agent, x, y))
                and 0 <= agent < len(pos)
                and agent not in changed,
                f"tick {tick}: bad agent",
            )
            a, b = pos[agent]
            require(
                abs(a - x) + abs(b - y) == 1
                and 0 <= y < len(rows)
                and 0 <= x < len(rows[y])
                and rows[y][x] == ".",
                f"tick {tick}: invalid step",
            )
            require((x, y) not in taken, f"tick {tick}: collision or following")
            changed.add(agent)
            vacated.append((a, b))
            taken.add((x, y))
            pos[agent] = (x, y)
        taken.difference_update(vacated)
        if t is None and pos[:k] == goals:
            t = tick
    require(
        t is not None
        and t == len(solution["moves"])
        and t == solution["makespan"]
        and type(solution["makespan"]) is int
        and solution["status"] == "solved",
        "goals not met at the declared makespan",
    )
    return t


if __name__ == "__main__":
    data = read(sys.argv[1])
    print(
        "Validated. Makespan =",
        validate(data, json.loads(Path(sys.argv[2]).read_text())),
    )
