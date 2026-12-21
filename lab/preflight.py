"""Inspect a profile without importing the C++ module or starting any solver."""

from collections import defaultdict
import csv
import sys

from .bounds import bounds
from .experiment import read_config
from .maps import scenarios
from .registry import STRATEGIES


def inspect(preset, stream=None):
    config = read_config(preset)
    budgets = sorted(
        {
            STRATEGIES.get(n, {}).get("ticks", 300)
            for n in config["solvers"]
            if n not in ("oracle", "phans_time")
        }
    )
    if "strict_ticks" in config:
        budgets = sorted(set(budgets) | {config["strict_ticks"]})
    groups = defaultdict(list)
    ids = set()
    for case in scenarios(config, preset.parent):
        if case.id in ids:
            raise ValueError(f"duplicate instance {case.id}")
        ids.add(case.id)
        parts = bounds(case)
        groups[case.map.id, case.density, len(case.map.goals)].append(
            (parts["combined"], case.empty_cells, len(case.starts))
        )
    if not groups:
        raise ValueError("empty selection")
    writer = csv.writer(stream or sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "map",
            "density_pct",
            "targets",
            "cases",
            "min_vacancies",
            "max_agents",
            "min_bound",
            "max_bound",
            *(f"impossible_within_{t}" for t in budgets),
        ]
    )
    for key, cases in sorted(groups.items()):
        lbs, empty, agents = zip(*cases)
        writer.writerow(
            [
                *key,
                len(cases),
                min(empty),
                max(agents),
                min(lbs),
                max(lbs),
                *(sum(lb > t for lb in lbs) for t in budgets),
            ]
        )
