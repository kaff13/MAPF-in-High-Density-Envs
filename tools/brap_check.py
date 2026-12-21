"""Audit the BR pilot archives and reproduce the auxiliary search-budget check."""

import argparse
import csv
import json
from pathlib import Path
from time import perf_counter

from benchmark.maps import Instance
from benchmark.reports import read_results, validate_results
from benchmark.runner import ROOT
from benchmark.validation import check_trace
from brap.solvers import plan, prepare
from tools.paired import audit, comparisons
from tools.suite import REPORTS


def export_pilots():
    fields = ("first_ticks", "search_stop", "expanded", "constrained", "backtracks", "peak_rss_bytes")
    output = []
    for label in ("brap-pilot", "brap-dense-pilot"):
        root = ROOT / "benchmark-results" / label
        manifest = json.loads((root / "run.json").read_text())
        rows = read_results(root / "results.csv")
        validate_results(rows, manifest)
        audit(root, manifest, rows)
        paired = list(comparisons(rows, "br_lacam"))
        with (REPORTS / f"{label}-paired.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=paired[0].keys(), lineterminator="\n")
            writer.writeheader()
            for row in paired:
                writer.writerow({k: round(v, 4) if type(v) is float else v for k, v in row.items()})
        for row in rows:
            name, key = row["solver"], row["instance_id"]
            s = json.loads((root / "metrics" / name / (key + ".json")).read_text())
            output.append([label, key, name, row["status"], row["makespan"], row["computation_time_s"],
                           row["detail"], *(s.get(k) for k in fields)])
    with (REPORTS / "brap-pilots.csv").open("w", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["profile", "case", "solver", "status", "T", "solver_seconds", "detail", *fields])
        writer.writerows(output)
    print(f"Verified {len(output)} attempts")


def improvement_check():
    prepare()
    root = ROOT / "benchmark-results/brap-pilot"
    with (REPORTS / "brap-improvement-check.csv").open("w", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["case", "first_ticks", "final_ticks", "expanded", "constrained",
                         "improvements", "stop", "elapsed_s"])
        for item in sorted((root / "instances").glob("*.json")):
            case = Instance.from_json(json.loads(item.read_text()))
            start = perf_counter()
            frames, m = plan(case, method="lacam", improve=200000)
            elapsed = perf_counter() - start
            v = check_trace(case, frames)
            if v.status != "solved":
                raise ValueError(f"{case.id}: {v}")
            writer.writerow([case.id, m["first_ticks"], v.makespan, m["expanded"], m["constrained"],
                             m["improvements"], m["search_stop"], elapsed])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--improvement-check", action="store_true")
    args = parser.parse_args()
    export_pilots()
    if args.improvement_check:
        improvement_check()
