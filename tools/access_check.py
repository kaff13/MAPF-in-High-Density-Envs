"""Reproduce the joint-policy checks without timing or launching another campaign."""

import csv
import sys

from benchmark.validation import check_trace
from lab.maps import generate
from lab.solvers import STRATEGIES, plan


def cases():
    for seed in (1201, 1202):
        for name in ("pillars-140x84-t48", "aisles-200x120-t12"):
            yield generate(name, 90, seed), ("ahead_access", "access_duo")
        yield generate("aisles-200x120-t48", 90, seed), (
            "ahead_access",
            "ahead_long",
            "ahead_access_long",
            "access_duo",
            "access_duo_long",
        )
    for seed in (1301, 1302):
        yield generate("pillars-140x84-t48", 95, seed), ("access", "ahead_access", "access_duo")


def main():
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        (
            "case",
            "solver",
            "ticks",
            "status",
            "makespan",
            "remaining",
            "protected_goals",
            "unsealed",
            "maneuver_ticks",
            "first_ticks",
            "second_ticks",
        )
    )
    for case, variants in cases():
        for name in variants:
            options = STRATEGIES[name]
            ticks = options.get("ticks", 300)
            frames, stats = plan(case, **options)
            check = check_trace(case, frames)
            if (
                check.status == "invalid"
                or len(frames) > ticks + 1
                or (check.status == "solved") != (stats["stop"] == "solved")
            ):
                raise ValueError(f"{case.id}/{name}: {check}, {stats['stop']}")
            remaining = sum(x != y for x, y in zip(frames[-1], case.map.goals))
            writer.writerow(
                (
                    case.id,
                    name,
                    ticks,
                    check.status,
                    check.makespan,
                    remaining,
                    stats["protected_goals"],
                    stats["unsealed"],
                    stats["maneuver_ticks"],
                    stats["first_ticks"] if options.get("access_duo") else "",
                    stats["second_ticks"] if options.get("access_duo") else "",
                )
            )
            del frames


if __name__ == "__main__":
    main()
