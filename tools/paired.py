"""Audit a finished lab run and compare solvers within the same seed blocks."""

import argparse
from collections import defaultdict
import csv
import json
from math import ceil
from pathlib import Path
from random import Random
from statistics import median
import sys

from benchmark.artifacts import inside_run
from benchmark.checkpoints import digest, load_checkpoints
from benchmark.maps import Instance
from benchmark.replay import load_plan
from benchmark.reports import RESULT_FIELDS, read_results, validate_results
from benchmark.runner import PHANS_LOCK, PHANS_TIME_PARAMETERS, verify_baseline
from benchmark.validation import check_trace


def audit(root, manifest, rows):
    """Check inputs, stored row digests and plans independently of the current solver build."""
    if "phans_sha256" in manifest:
        if (
            manifest["phans_sha256"] != PHANS_LOCK["sha256"]
            or manifest["phans_parameters"] != PHANS_LOCK["parameters"]
            or manifest["phans_commit"] != PHANS_LOCK["commit"]
        ):
            raise ValueError("baseline identity mismatch")
        if "phans_time" in manifest["solvers"] and (
            manifest.get("phans_time_parameters") != PHANS_TIME_PARAMETERS
            or manifest["solvers"]["phans_time"] is not None
        ):
            raise ValueError("time-only PHANS identity mismatch")
        verify_baseline(root / "baseline")
    cases = {}
    for key in manifest["instance_ids"]:
        path = inside_run(root, f"instances/{key}.json")
        case = Instance.from_json(json.loads(path.read_text()))
        if key != case.id:
            raise ValueError(f"mismatched instance {key}")
        cases[key] = case
    fingerprints = {
        n: manifest["source_sha256"][ep.split(":")[0].replace(".", "/") + ".py"] if ep else None
        for n, ep in manifest["solvers"].items()
    }
    saved = load_checkpoints(
        root, manifest, {k: digest(c.to_json()) for k, c in cases.items()}, fingerprints
    )
    if len(saved) != len(rows):
        raise ValueError("checkpoint count mismatch")
    for row in rows:
        key, name = row["instance_id"], row["solver"]
        src = saved[key, name]
        for col in RESULT_FIELDS:
            if str(src[col] if src[col] is not None else "") != str(
                row[col] if row[col] is not None else ""
            ):
                if col in ("timeout_s", "computation_time_s") and src[col] == row[col]:
                    continue
                raise ValueError(f"changed {key}/{name}/{col}")
        if not row["plan_path"]:
            continue
        plan = load_plan(inside_run(root, row["plan_path"]))
        check = check_trace(cases[key], plan["frames"])
        if (plan["instance_id"], plan["solver"], check.status, check.makespan) != (
            key,
            name,
            row["status"],
            row["makespan"],
        ):
            raise ValueError(f"plan validation failed for {key}/{name}")


def quantile(values, q):
    return sorted(values)[ceil(q * len(values)) - 1] if values else None


def interval(samples, repeats=2000):
    """Percentile interval, resampling whole seeds; avoid reporting it for tiny pilots."""
    blocks = defaultdict(list)
    for seed, value in samples:
        blocks[seed].append(value)
    if len(blocks) < 5:
        return None, None
    rng = Random(23)
    groups = list(blocks.values())
    boots = [
        median(v for group in rng.choices(groups, k=len(groups)) for v in group)
        for _ in range(repeats)
    ]
    return quantile(boots, 0.025), quantile(boots, 0.975)


def comparisons(rows, base):
    indexed = defaultdict(dict)
    for r in rows:
        indexed[r["solver"]][r["instance_id"]] = r
    if base not in indexed:
        raise ValueError(f"baseline {base} is absent")
    ref = indexed[base]
    for name, other in indexed.items():
        if name == base:
            continue
        if set(ref) != set(other):
            raise ValueError("compare complete solver pairs only")
        new = lost = both = longer = shorter = 0
        speed, changes = [], []
        worst = 0
        worst_case = ""
        for key, a in ref.items():
            b = other[key]
            if str(a["seed"]) != str(b["seed"]):
                raise ValueError("seed mismatch")
            left, right = a["status"] == "solved", b["status"] == "solved"
            new += right and not left
            lost += left and not right
            if not (left and right):
                continue
            both += 1
            if b["computation_time_s"] > 0:
                speed.append(a["computation_time_s"] / b["computation_time_s"])
            diff = b["makespan"] - a["makespan"]
            longer += diff > 0
            shorter += diff < 0
            if diff > worst:
                worst, worst_case = diff, key
            if a["makespan"] > 0:
                changes.append((a["seed"], 100 * diff / a["makespan"]))
        values = [v for _, v in changes]
        low, high = interval(changes)
        yield dict(
            base=base,
            solver=name,
            cases=len(ref),
            solved=both + new,
            new=new,
            lost=lost,
            common=both,
            errors=sum(r["status"] in ("crash", "invalid") for r in other.values()),
            shorter=shorter,
            longer=longer,
            worst_loss_ticks=worst,
            worst_case=worst_case,
            speedup=median(speed) if speed else None,
            delta_pct=median(values) if values else None,
            p90_pct=quantile(values, 0.9),
            delta_low95=low,
            delta_high95=high,
            seeds=len({s for s, _ in changes}),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--base")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    manifest = json.loads((args.run / "run.json").read_text())
    rows = read_results(args.run / "results.csv")
    validate_results(rows, manifest)
    if args.verify:
        audit(args.run, manifest, rows)
        print(f"Verified {len(rows)} attempts", file=sys.stderr)
    default = (
        "cpp" if "cpp" in manifest["solvers"] else manifest.get("comparison_baseline", "phans")
    )
    data = list(comparisons(rows, args.base or default))
    if not data:
        parser.error("no candidate in this run")
    writer = csv.DictWriter(sys.stdout, fieldnames=data[0].keys(), lineterminator="\n")
    writer.writeheader()
    for row in data:
        writer.writerow({k: round(v, 4) if type(v) is float else v for k, v in row.items()})


if __name__ == "__main__":
    main()
