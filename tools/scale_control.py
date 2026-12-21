"""Preflight the new paper and growth benchmark. No solving without --run."""

import argparse
import json
from pathlib import Path
import tempfile

from benchmark.runner import ROOT, PHANS_LOCK, extract_baseline
from lab.experiment import read_config
from lab.maps import CATALOG
from lab.scale_maps import LEVELS, LAYOUTS
from tools.control import candidate
from tools.run_suite import launch
from tools.scale_inputs import SUITE, verify
from tools.suite import horizon


def profiles():
    spec = json.loads(SUITE.read_text())
    if json.loads((ROOT / spec["baseline_lock"]).read_text()) != PHANS_LOCK:
        raise ValueError("PHANS lock mismatch")
    expected = {"paper": ["paper"], "scale": [f"level{n}" for n, _ in LEVELS]}
    if spec["stages"] != expected or spec["selection"] != "all_seeds_no_filter":
        raise ValueError("unexpected stages or scenario selection")
    for stage, names in expected.items():
        for name in names:
            cfg = read_config(SUITE.with_name(f"{name}.json"))
            seeds = cfg["seeds"]
            if len(seeds) != spec["seeds_per_map_density"] or len(set(seeds)) != len(seeds):
                raise ValueError(f"{name}: expected distinct seeds matching the manifest")
            if (
                cfg["workers"] != spec["workers"]
                or cfg["timeout"] != spec["timeout"]
                or cfg["workers"] != 1
            ):
                raise ValueError("inconsistent experiment budget")
            if cfg.get("instances"):
                raise ValueError("expected generated cases")
            if stage == "paper":
                maps = [f"toyota-env{i}" for i in range(1, 5)]
            else:
                maps = [k for k, (_, side, _) in LAYOUTS.items() if name == f"level{side}"]
            if cfg["maps"] != maps or ("phans" in cfg["solvers"]) != (stage == "paper"):
                raise ValueError(f"{name}: mismatched maps or baseline")
            ticks = {horizon(s) for s in cfg["solvers"] if s not in ("phans", "phans_time")}
            if len(ticks) != 1:
                raise ValueError("C++ pass horizons must match")
            cap = ticks.pop()
            with_phans = name in spec["phans_profiles"]
            baseline = (
                spec["primary_comparator"] if with_phans else f"{spec['cpp_only_comparator']}_{cap}"
            )
            if ("phans_time" in cfg["solvers"]) != with_phans or cfg["comparison_baseline"] != baseline:
                raise ValueError(f"{name}: mismatched PHANS selection or comparison baseline")
            pick = spec["candidate"][name]
            if pick not in cfg["solvers"] or any(
                candidate(spec["policy"], CATALOG[m], cap) != pick for m in maps
            ):
                raise ValueError(f"{name}: candidate differs from the frozen policy")
            size = len(maps) * len(cfg["seeds"]) * len(cfg["densities"])
            yield stage, name, cfg, cap, size, cfg["seeds"][0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="run sequentially or resume")
    parser.add_argument("--cpp-only", action="store_true", help="only run profiles without PHANS")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        extract_baseline(Path(tmp))
    groups = list(profiles())
    verify(groups)
    if args.cpp_only:
        groups = [g for g in groups if not {"phans", "phans_time"}.intersection(g[2]["solvers"])]
    launch(groups, suite=SUITE, dry_run=not args.run)


if __name__ == "__main__":
    main()
