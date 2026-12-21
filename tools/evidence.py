"""Rebuild compact pilot tables from local immutable run directories, without rerunning solvers."""

import argparse
import csv
import json
from pathlib import Path

from benchmark.artifacts import inside_run
from benchmark.maps import Instance
from benchmark.reports import read_results, validate_results
from lab.bounds import bounds
from lab.experiment import RESULTS
from .paired import audit, comparisons

SERIES = ("port-check", "ablation", "holdout-mini", "crossing", "crossing-mini", "visits-mini")
OUTPUT = Path(__file__).resolve().parents[1] / "docs" / "results"


ACCESS = ("access-300", "access-1200", "access-holdout")


TRANSIT = ("transit-300", "transit-600")


def planner_stats(root, manifest, case, solver, transit):
    path = inside_run(root, f"metrics/{solver}/{case.id}.json")
    stats = json.loads(path.read_text()) if path.is_file() else {}
    budget = (
        manifest["phans_parameters"]["max_loop"]
        if solver == "phans"
        else manifest["strategies"][solver].get("ticks", 300)
    )
    columns = (
        "lookahead",
        "protected_goals",
        "unsealed",
        "maneuver_ticks",
        "validation_s",
        "peak_rss_bytes",
        "stop",
    )
    if transit:
        columns += ("lane_pairs", "flow_moves", "saved_ticks", "phases", "save_s")
    return dict(agents=len(case.starts), ticks=budget, **{k: stats.get(k) for k in columns})


def collect(access=False, transit=False):
    attempts = []
    summaries = []
    series = TRANSIT if transit else ACCESS if access else SERIES
    for run in series:
        root = RESULTS / run
        manifest = json.loads((root / "run.json").read_text())
        rows = read_results(root / "results.csv")
        validate_results(rows, manifest)
        audit(root, manifest, rows)
        computed = {}
        for key in manifest["instance_ids"]:
            case = Instance.from_json(
                json.loads(inside_run(root, f"instances/{key}.json").read_text())
            )
            computed[key] = case, bounds(case)
        for r in rows:
            key, name = r["instance_id"], r["solver"]
            case, lb = computed[key]
            if r["makespan"] is not None and r["makespan"] < lb["combined"]:
                raise ValueError(f"{run}: lower bound exceeds makespan for {key}/{name}")
            stats = {}
            if access or transit:
                stats = planner_stats(root, manifest, case, name, transit)
                if r["makespan"] is not None and r["makespan"] > stats["ticks"]:
                    raise ValueError(f"{run}: plan exceeds tick limit for {key}/{name}")
            attempts.append(
                dict(
                    run=run,
                    configuration=manifest["configuration_digest"],
                    case=key,
                    seed=r["seed"],
                    solver=name,
                    status=r["status"],
                    timeout_s=r["timeout_s"],
                    time_s=r["computation_time_s"],
                    makespan=r["makespan"],
                    **lb,
                    **stats,
                )
            )
        if access or transit:
            continue  # Do not pool different tick budgets.
        for base in ("phans", "cpp", "wave_auto"):
            if base in manifest["solvers"]:
                summaries.extend(dict(run=run, **summary) for summary in comparisons(rows, base))
    return attempts, summaries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--access", action="store_true", help="audit the goal access pilots")
    group.add_argument("--transit", action="store_true", help="audit the warehouse pilots")
    args = parser.parse_args()
    attempts, summaries = collect(args.access, args.transit)
    OUTPUT.mkdir(exist_ok=True)
    if args.access or args.transit:
        tables = [("transit" if args.transit else "access", attempts)]
    else:
        tables = [("attempts", attempts), ("paired", summaries)]
    for name, rows in tables:
        path = OUTPUT / f"{name}.csv"
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0].keys(), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        print(f"{len(rows)} rows in {path}")


if __name__ == "__main__":
    main()
