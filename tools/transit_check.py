"""Small untimed generalization check on fresh warehouse seeds, including failures."""

import csv
import sys

from benchmark.validation import check_trace
from lab.bounds import bounds
from lab.maps import generate
from lab.solvers import STRATEGIES, plan


def check_case(case, solver):
    options = STRATEGIES[solver]
    ticks = options.get("ticks", 300)
    bound = bounds(case)["combined"]
    frames, stats = plan(case, **options)
    check = check_trace(case, frames)
    if (
        check.status == "invalid"
        or len(frames) > ticks + 1
        or (check.status == "solved") != (stats["stop"] == "solved")
        or (check.makespan is not None and check.makespan < bound)
    ):
        raise ValueError(f"{case.id}/{solver}: {check}, {stats['stop']}")
    return (
        case.id,
        len(case.starts),
        solver,
        ticks,
        bound,
        check.status,
        check.makespan,
        sum(x != y for x, y in zip(frames[-1], case.map.goals)),
        stats["stop"],
    )


def main():
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        (
            "case",
            "agents",
            "solver",
            "ticks",
            "lower_bound",
            "status",
            "makespan",
            "remaining",
            "stop",
        )
    )
    for name, solver in (("aisles-200x120-t48", "transit"), ("aisles-400x240-t48", "transit_600")):
        for seed in (1401, 1402):
            writer.writerow(check_case(generate(name, 90, seed), solver))


if __name__ == "__main__":
    main()
