"""Compare the sparse move audit with the full lab validator on archived XL plans."""

import csv
import gzip
import json
from pathlib import Path
from time import perf_counter

from benchmark.maps import Instance, point
from benchmark.validation import TraceCheck, check_trace
from lab.experiment import RESULTS


def check_changes(case, initial, changes):
    """Validate moves-v1 without constructing full frames or trusting plan metadata."""
    count = len(case.map.goals)
    try:
        pos = [point(p) for p in initial]
        if tuple(pos) != case.starts:
            return TraceCheck("invalid", detail="starts")
        occupied = set(pos)
        remaining = sum(a != b for a, b in zip(pos, case.map.goals))
        makespan = None if remaining else 0
        for tick, row in enumerate(changes, 1):
            moved = set()
            arrivals = set()
            updates = []
            for agent, x, y in row:
                if type(agent) is not int or not 0 <= agent < len(pos) or agent in moved:
                    return TraceCheck("invalid", detail="index")
                moved.add(agent)
                new = point((x, y))
                old = pos[agent]
                if old == new:
                    continue
                if not case.map.is_free(new):
                    return TraceCheck("invalid", detail="outside")
                if new in arrivals:
                    return TraceCheck("invalid", detail="vertex")
                if abs(old[0] - new[0]) + abs(old[1] - new[1]) != 1:
                    return TraceCheck("invalid", detail="adjacency")
                if new in occupied:
                    return TraceCheck("invalid", detail="following")
                updates.append((agent, old, new))
                arrivals.add(new)
            for agent, old, new in updates:
                if agent < count:
                    goal = case.map.goals[agent]
                    remaining += (new != goal) - (old != goal)
                pos[agent] = new
                occupied.remove(old)
            occupied.update(arrivals)
            if not remaining and makespan is None:
                makespan = tick
    except (TypeError, ValueError, OverflowError):
        return TraceCheck("invalid", detail="format")
    return TraceCheck("unsolved") if makespan is None else TraceCheck("solved", makespan)


def expand(initial, changes):
    pos = list(map(point, initial))
    yield pos
    for changeset in changes:
        pos = pos.copy()
        for agent, x, y in changeset:
            pos[agent] = x, y
        yield pos


def measure(root, row):
    case = Instance.from_json(
        json.loads((root / "instances" / (row["instance_id"] + ".json")).read_text())
    )
    with gzip.open(root / row["plan_path"]) as stream:
        plan = json.load(stream)
    initial, changes = plan["initial"], plan["moves"]
    start = perf_counter()
    sparse = check_changes(case, initial, changes)
    middle = perf_counter()
    full = check_trace(case, expand(initial, changes))
    end = perf_counter()
    expected = row["status"], int(row["makespan"]) if row["makespan"] else None
    if (full.status, full.makespan) != expected or (sparse.status, sparse.makespan) != expected:
        raise ValueError(f"disagreement for {case.id}")
    return dict(
        case=case.id,
        solver=row["solver"],
        status=full.status,
        makespan=full.makespan,
        moves=sum(map(len, changes)),
        ticks=len(changes),
        sparse_s=round(middle - start, 5),
        expand_full_s=round(end - middle, 5),
    )


def main():
    root = RESULTS / "general-v1-xl"
    with (root / "results.csv").open() as stream:
        selected = [
            r
            for r in csv.DictReader(stream)
            if r["seed"] == "2100"
            and r["solver"] in ("transit_1200", "ahead_access_1200")
            and r["plan_path"]
        ]
    if len(selected) != 18:
        raise ValueError("incomplete XL selection")
    path = Path("docs/results/finish-validation.csv")
    with path.open("w", newline="") as stream:
        for i, row in enumerate(selected):
            result = measure(root, row)
            if i == 0:
                writer = csv.DictWriter(stream, fieldnames=result, lineterminator="\n")
                writer.writeheader()
            writer.writerow(result)
            print(result, flush=True)


if __name__ == "__main__":
    main()
