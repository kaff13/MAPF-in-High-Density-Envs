"""Verify general-v2 and run its profiles sequentially, resuming saved attempts."""

import argparse

from benchmark.checkpoints import CampaignLock
from benchmark.reports import write_csv
from lab.experiment import RESULTS, read_config, run
from tools.paired import comparisons
from tools.suite import SUITE, check_suite


def launch(groups, *, include_reserve=False, dry_run=False, suite=None):
    suite = suite or SUITE
    selected = [g for g in groups if include_reserve or g[0] != "optional"]
    cases = sum(g[4] for g in selected)
    attempts = sum(g[4] * len(g[2]["solvers"]) for g in selected)
    print(f"Selected {len(selected)} profiles, {cases} cases, {attempts} attempts")
    if dry_run:
        print("Checks passed. No solver executed.")
        return

    RESULTS.mkdir(exist_ok=True, parents=True)
    label = suite.parent.name
    with CampaignLock(RESULTS / f".{label}.lock"):
        for _, name, cfg, ticks, size, _ in selected:
            path = suite.with_name(f"{name}.json")
            if read_config(path) != cfg:
                raise ValueError(f"{name}: profile changed after preflight")
            root = RESULTS / f"{label}-{name}"
            budget = f"C++ {ticks} ticks · PHANS time only" if "phans_time" in cfg["solvers"] else f"{ticks} ticks"
            print(f"\n{name} · {budget} · {root}", flush=True)
            data = run(path, root)
            if len(data) != size * len(cfg["solvers"]):
                raise RuntimeError(f"incomplete profile {name}")
            rows = list(data.values())
            bases = [cfg.get("comparison_baseline", "phans")]
            for solver in ("cpp", "wave_visits", "transit", "br_heuristic", "br_pibt", "br_lacam", "transit_portfolio"):
                candidate = solver if ticks == 300 else f"{solver}_{ticks}"
                if candidate in cfg["solvers"] and candidate not in bases:
                    bases.append(candidate)
            paired = [row for base in bases for row in comparisons(rows, base)]
            write_csv(root / "paired.csv", list(paired[0]), paired)
            if any(row["status"] in ("crash", "invalid") for row in rows):
                raise RuntimeError(f"{name}: invalid plan or crash, inspect {root}/results.csv")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run", action="store_true", help="check inputs without running solvers"
    )
    parser.add_argument(
        "--include-reserve", action="store_true", help="also run the optional profile"
    )
    args = parser.parse_args()
    launch(check_suite(), **vars(args))


if __name__ == "__main__":
    main()
