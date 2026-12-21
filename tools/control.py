"""Validate the proposed control suite. Only --run starts the solvers."""

import argparse
import csv
import json
from pathlib import Path
import tempfile

from benchmark.runner import ROOT, extract_baseline
from lab.maps import CATALOG
from tools.run_suite import launch
from tools.suite import inspect_inputs, profiles

MANIFEST = ROOT / "presets/control-v1/manifest.json"
INPUTS = ROOT / "docs/results/control-v1-inputs.csv"


def candidate(policy, grid, ticks):
    if policy["feature"] != "width_times_height":
        raise ValueError("unexpected policy feature")
    area = grid.width * grid.height
    for rule in policy["rules"]:
        if rule["max_cells"] is None or area <= rule["max_cells"]:
            return rule["solver"] + (f"_{ticks}" if ticks != 300 else "")
    raise ValueError("no matching policy")


def check_selection(manifest, groups):
    if set(manifest["candidate"]) != {g[1] for g in groups}:
        raise ValueError("missing or extra control track")
    if manifest["workers"] != 1 or manifest["timeout"] != 15:
        raise ValueError("control budget changed")
    for _, name, cfg, ticks, _, _ in groups:
        pick = manifest["candidate"][name]
        expected = {candidate(manifest["policy"], CATALOG[m], ticks) for m in cfg["maps"]}
        if expected != {pick} or pick not in cfg["solvers"]:
            raise ValueError(f"{name}: policy and profile disagree")
        baseline = "phans" if ticks == 300 else f"transit_{ticks}"
        if cfg.get("comparison_baseline", "phans") != baseline:
            raise ValueError(f"{name}: incorrect comparison baseline")
        if name == manifest["primary"] and manifest["primary_comparator"] not in cfg["solvers"]:
            raise ValueError("missing primary comparator")


def check():
    manifest = json.loads(MANIFEST.read_text())
    groups = list(profiles(MANIFEST))
    check_selection(manifest, groups)
    with tempfile.TemporaryDirectory() as tmp:
        extract_baseline(Path(tmp))
    with INPUTS.open(newline="") as stream:
        frozen = list(csv.DictReader(stream))
    actual = []
    for _, name, cfg, ticks, size, first in groups:
        print(f"{name} · {manifest['candidate'][name]} · {size} cases · {ticks} ticks", flush=True)
        for row in inspect_inputs(name, cfg, ticks, first):
            actual.append({k: str(v) for k, v in row.items()})
    if actual != frozen:
        raise ValueError("control scenarios differ from the frozen inputs")
    return groups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="execute sequentially or resume")
    args = parser.parse_args()
    launch(check(), suite=MANIFEST, dry_run=not args.run)


if __name__ == "__main__":
    main()
