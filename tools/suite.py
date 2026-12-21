"""Plan the benchmark, or verify its inputs. Never execute a solver."""

import argparse
from collections import defaultdict
import csv
from io import StringIO
from itertools import product
import json
from pathlib import Path
import tempfile

from benchmark.checkpoints import digest
from benchmark.maps import scenario_id
from benchmark.runner import PHANS_LOCK, ROOT, extract_baseline
from lab.bounds import bounds
from lab.experiment import read_config
from lab.maps import generate
from lab.registry import REGISTRY, STRATEGIES

SUITE = ROOT / "presets/general-v2/manifest.json"
REPORTS = ROOT / "docs/results"


def horizon(name):
    if name == "phans":
        return PHANS_LOCK["parameters"]["max_loop"]
    return STRATEGIES.get(name, {}).get("ticks", 300)


def profiles(path=SUITE):
    manifest = json.loads(path.read_text())
    if json.loads((ROOT / manifest["baseline_lock"]).read_text()) != PHANS_LOCK:
        raise ValueError("PHANS lock mismatch")
    if manifest["seed_policy"] != "first_complete_blocks_within_lower_bound":
        raise ValueError("unknown seed policy")
    if manifest["primary"] not in manifest["stages"]["main"]:
        raise ValueError("primary experiment must be in main")
    seen, names = set(), set()
    for stage, group in manifest["stages"].items():
        for name in group:
            if name in names or not name.isidentifier():
                raise ValueError(f"invalid profile name: {name}")
            names.add(name)
            cfg = read_config(path.parent / f"{name}.json")
            if cfg.get("instances") or not cfg.get("maps") or "oracle" in cfg["solvers"]:
                raise ValueError("use generated scenarios and comparable solver horizons")
            if any(cfg[k] != manifest[k] for k in ("timeout", "workers")):
                raise ValueError(f"{name}: inconsistent budget")
            limits = {horizon(s) for s in cfg["solvers"]}
            if len(limits) != 1 or len(cfg["solvers"]) < 2:
                raise ValueError(f"{name}: require a comparison at one tick limit")
            ids = {scenario_id(*x) for x in product(cfg["maps"], cfg["densities"], cfg["seeds"])}
            if seen & ids:
                raise ValueError(f"{name}: repeated scenarios")
            seen.update(ids)
            yield stage, name, cfg, limits.pop(), len(ids), manifest["first_seed"][name]
    if set(manifest["first_seed"]) != names:
        raise ValueError("inconsistent profile list")


def inspect_inputs(name, cfg, ticks, first):
    # Evaluate whole seed blocks. A rejected seed is removed at every density
    # and on every map in the profile, before looking at any solver output.
    selected = cfg["seeds"]
    candidates = range(first, max(selected) + 1)
    rejected = set()
    rows = []
    for grid, seed, density in product(cfg["maps"], candidates, cfg["densities"]):
        case = generate(grid, density, seed)
        lb = bounds(case)
        if lb["combined"] > ticks:
            rejected.add(seed)
        rows.append(
            dict(
                profile=name,
                case=case.id,
                seed=seed,
                density_pct=density,
                agents=len(case.starts),
                vacancies=case.empty_cells,
                targets=len(case.map.goals),
                **lb,
                ticks=ticks,
                strict_ticks=cfg.get("strict_ticks", ticks),
                sha256=digest(case.to_json()),
            )
        )
    if selected != [seed for seed in candidates if seed not in rejected]:
        raise ValueError(f"{name}: chosen seeds disagree with the lower-bound rule")
    for row in rows:
        row["selection"] = (
            "over_limit"
            if row["combined"] > ticks
            else "excluded_block" if row["seed"] in rejected else "selected"
        )
    return rows


def inventory(groups):
    membership = defaultdict(list)
    for stage, name, cfg, *_ in groups:
        for solver in cfg["solvers"]:
            membership[solver].append((stage, name))
    rows = []
    for solver in sorted(REGISTRY):
        entries = membership[solver]
        opts = PHANS_LOCK["parameters"] if solver == "phans" else STRATEGIES.get(solver, {})
        rows.append(
            dict(
                solver=solver,
                stage=entries[0][0] if entries else "excluded",
                profiles=" ".join(n for _, n in entries),
                ticks=horizon(solver) if solver != "oracle" else None,
                settings=json.dumps(opts, sort_keys=True, separators=(",", ":")),
            )
        )
    return rows


def report(name, rows, write):
    path = REPORTS / ("general-inputs.csv" if name == "inputs" else "general-v2-solvers.csv")
    data = StringIO()
    writer = csv.DictWriter(data, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    if write:
        path.write_text(data.getvalue(), encoding="utf-8")
    elif path.read_text(encoding="utf-8") != data.getvalue():
        raise ValueError(f"proposal changed: {path}")
    print(f"{path.name}: {len(rows)} rows")


def preview(groups, write):
    path = ROOT / "docs/general-v2.html"
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    series = [
        dict(stage=stage, name=name, cfg=cfg, ticks=ticks, cases=cases)
        for stage, name, cfg, ticks, cases, _ in groups
    ]
    content = json.dumps(series, ensure_ascii=False).replace("<", r"\u003c")
    html = template.replace("__SUITE__", content)
    if write:
        path.write_text(html, encoding="utf-8")
    elif path.read_text(encoding="utf-8") != html:
        raise ValueError(f"proposal changed: {path}")


def check_suite(check=True, write=False):
    with tempfile.TemporaryDirectory() as temp:
        extract_baseline(Path(temp))
    groups = list(profiles())
    totals = defaultdict(int)
    print("stage        profile       ticks  cases  solvers  attempts  solver hours (cap)")
    for stage, name, cfg, ticks, cases, first in groups:
        n = len(cfg["solvers"])
        total = n * cases
        totals[stage] += total
        hours = total * cfg["timeout"] / 3600
        print(f"{stage:12} {name:13} {ticks:5} {cases:6} {n:8} {total:9} {hours:10.2f}")
    print("Attempts", dict(totals))
    if check or write:
        inputs = []
        for _, name, cfg, ticks, _, first in groups:
            inputs.extend(inspect_inputs(name, cfg, ticks, first))
        print("Selected", sum(r["selection"] == "selected" for r in inputs))
        report("inputs", inputs, False)  # v2 reuses the exact frozen v1 cases
        report("solvers", inventory(groups), write)
        preview(groups, write)
    return groups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check", action="store_true", help="verify input hashes, solver inventory and preview"
    )
    mode.add_argument("--write", action="store_true", help="replace benchmark tables and preview")
    args = parser.parse_args()
    check_suite(args.check, args.write)


if __name__ == "__main__":
    main()
