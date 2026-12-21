"""Contract checks for the benchmark proposal. Do not execute the suite."""

import csv
import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from benchmark.reports import read_results
from benchmark.runner import PHANS_COMMIT, PHANS_PARAMETERS, extract_baseline, verify_baseline
from lab.experiment import quality_rows, read_config, run, validate_config
from lab.dashboard import view
from lab.registry import REGISTRY
from lab.solvers import TRANSIT_FAMILY
from tools.run_suite import launch
from tools.paired import audit
from tools.suite import REPORTS, SUITE, inventory, profiles


class GeneralSuiteTests(unittest.TestCase):
    def test_pinned_git_source_and_corruption(self):
        self.assertEqual(PHANS_COMMIT, "a82ed819d37932ff845e170805f41e24c82e550b")
        self.assertEqual(PHANS_PARAMETERS, {"a_star_max_iter": -1, "max_loop": 300})
        with TemporaryDirectory() as folder:
            root = Path(folder)
            extract_baseline(root)
            (root / "solver/a_star.py").write_text("changed")
            with self.assertRaisesRegex(ValueError, "a_star.py"):
                verify_baseline(root)

    def test_proposal_counts_and_coverage(self):
        groups = list(profiles())
        totals = {}
        for stage, name, cfg, ticks, size, _ in groups:
            totals[stage] = totals.get(stage, 0) + size * len(cfg["solvers"])
            self.assertEqual(ticks, {"xl": 1200, "xxl": 2000}.get(name, 300))
            if name in ("xl", "xxl"):
                self.assertEqual(cfg["densities"], [75, 90, 95])
                self.assertEqual(size, 54 if name == "xl" else 36)
                self.assertEqual(cfg["strict_ticks"], ticks // 2)
                self.assertEqual(cfg["comparison_baseline"], f"ahead_access_{ticks}")
                self.assertEqual(
                    [int(n.split("-t")[-1]) for n in cfg["maps"]],
                    [12, 48, 96] if name == "xl" else [12, 48, 96, 192],
                )
            if stage == "main":
                suffix = "" if ticks == 300 else f"_{ticks}"
                self.assertEqual(len(TRANSIT_FAMILY), 8)
                for solver in (*TRANSIT_FAMILY, "br_lacam", "br_heuristic", "br_pibt"):
                    self.assertIn(solver + suffix, cfg["solvers"])
        self.assertEqual(totals, {"main": 8640, "diagnostics": 808, "optional": 248})
        self.assertEqual({row["solver"] for row in inventory(groups)}, set(REGISTRY))
        with (REPORTS / "general-inputs.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        allowed = [r for r in rows if r["selection"] == "selected"]
        self.assertEqual(len(allowed), sum(g[4] for g in groups))
        self.assertEqual(len(allowed), len({r["case"] for r in allowed}))
        self.assertTrue(all(int(r["combined"]) <= int(r["ticks"]) for r in allowed))

    def test_strict_rate_counts_failures_and_includes_exact_boundary(self):
        rows = [
            dict(
                instance_id=str(i),
                solver="s",
                map="m",
                targets=96,
                density_pct=75,
                status=status,
                makespan=t,
            )
            for i, (status, t) in enumerate(
                [("solved", 600), ("solved", 601), ("timeout", None), ("unsolved", None)]
            )
        ]
        result = list(quality_rows(rows, 600, {"0": 550, "1": 601, "2": 580, "3": 591}))
        self.assertEqual(len(result), 2)
        for row in result:
            self.assertEqual(row["strict_success_rate"], 0.25)
            self.assertEqual(row["success_rate"], 0.5)
            self.assertEqual(row["above_strict_bound"], 1)
        cfg = read_config(SUITE.with_name("xl.json"))
        for threshold in (True, 0, 1201):
            with self.assertRaises(ValueError):
                validate_config(cfg | {"strict_ticks": threshold})

    def test_launcher_and_resume_on_one_tiny_case(self):
        cfg = read_config(SUITE.with_name("xxl.json"))
        cfg.update(
            maps=["toyota-env1"],
            seeds=[2],
            densities=[75],
            solvers=["ahead_access_2000", "transit_portfolio_2000"],
        )
        for candidate in ("phans", "cpp_600", "cpp_long"):
            with self.assertRaises(ValueError):
                validate_config(cfg | {"solvers": cfg["solvers"] + [candidate]})
        with TemporaryDirectory() as folder, redirect_stdout(StringIO()):
            root = Path(folder)
            (root / "tiny.json").write_text(json.dumps(cfg))
            groups = [("main", "tiny", cfg, 2000, 1, 2), ("optional", "skip", cfg, 2000, 1, 2)]
            with patch("tools.run_suite.SUITE", root / "manifest.json"), patch(
                "tools.run_suite.RESULTS", root / "results"
            ):
                launch(groups, dry_run=True)
                self.assertFalse((root / "results").exists())
                launch(groups)
                out = root / "results" / f"{root.name}-tiny"
                with (out / "paired.csv").open() as stream:
                    row = next(csv.DictReader(stream))
                self.assertEqual(row["base"], "ahead_access_2000")
                self.assertEqual(row["solver"], "transit_portfolio_2000")
                with patch(
                    "lab.experiment.measure", side_effect=AssertionError("duplicate attempt")
                ):
                    launch(groups)

    def test_no_mixed_horizons_in_xl(self):
        cfg = read_config(SUITE.with_name("xl.json"))
        for candidate in ("phans", "cpp", "cpp_1000"):
            with self.assertRaises(ValueError):
                validate_config(cfg | {"solvers": cfg["solvers"] + [candidate]})

    def test_xl_control_in_reports_and_audit(self):
        cfg = read_config(SUITE.with_name("xl.json"))
        cfg.update(
            maps=["toyota-env1"],
            seeds=[2],
            densities=[75],
            solvers=["ahead_access_1200", "transit_1200"],
        )
        with TemporaryDirectory() as folder, redirect_stdout(StringIO()):
            path = Path(folder) / "tiny.json"
            path.write_text(json.dumps(cfg))
            output = path.parent / "result"
            run(path, output)
            manifest = json.loads((output / "run.json").read_text())
            self.assertEqual(manifest["comparison_baseline"], "ahead_access_1200")
            self.assertEqual(view(output, manifest)["strict_ticks"], 600)
            with (output / "quality.csv").open() as stream:
                report = list(csv.DictReader(stream))
            self.assertEqual(len(report), 4)
            self.assertTrue(all(float(row["strict_success_rate"]) == 1 for row in report))
            with (output / "pairs.csv").open() as stream:
                self.assertEqual(next(csv.DictReader(stream))["baseline"], "ahead_access_1200")
            rows = read_results(output / "results.csv")
            audit(output, manifest, rows)
            (output / "baseline/solver/phans_null_agent_swapping.py").write_text("changed")
            with self.assertRaisesRegex(ValueError, "pinned PHANS"):
                audit(output, manifest, rows)
