"""Small HD adaptations of Fu et al., including forced backtracking and replay."""
from contextlib import redirect_stdout
import csv
from io import StringIO
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from benchmark.maps import GridMap, Instance
from benchmark.reports import read_results
from benchmark.validation import check_trace
from brap.solvers import BASE, plan
from lab.experiment import read_config, run
from lab.registry import STRATEGIES
from lab.solvers import optimal
from tools.paired import audit
from tools.run_suite import launch
from tools.suite import SUITE, profiles


def tiny(starts, goals, seed=1, walls=(), width=3, height=2):
    grid = GridMap("tiny", width, height, frozenset(walls), tuple(goals))
    return Instance("tiny", grid, tuple(starts), 75, seed)


class BRTests(unittest.TestCase):
    def checked(self, case, method, **opts):
        frames, stats = plan(case, method=method, **opts)
        check = check_trace(case, frames)
        self.assertNotEqual(check.status, "invalid", check)
        self.assertEqual(check.status == "solved", stats["stop"] == "solved", stats)
        self.assertLessEqual(len(frames) - 1, opts.get("ticks", 300))
        if check.status == "solved":
            self.assertEqual(check.makespan, len(frames) - 1)
        return frames, stats

    def test_slide_chain_does_not_follow(self):
        c = tiny([(0, 0), (1, 0), (2, 0)], [(1, 0)], width=4, height=1)
        for cfg in BASE.values():
            with self.subTest(method=cfg["method"]):
                f, s = self.checked(c, cfg["method"], ticks=3)
                self.assertEqual(s["stop"], "solved")
                self.assertEqual([frame[0] for frame in f], [(0, 0)] * 3 + [(1, 0)])
                self.assertEqual(f[1], [(0, 0), (1, 0), (3, 0)])
                _, short = self.checked(c, cfg["method"], ticks=2)
                self.assertNotEqual(short["stop"], "solved")

    def test_dependency_schedule_and_fixed_goals(self):
        c = tiny([(0, 0), (0, 1)], [(2, 0), (2, 1)])
        for cfg in BASE.values():
            f, s = self.checked(c, cfg["method"], ticks=2)
            self.assertEqual(s["stop"], "solved")
            self.assertEqual(f[1], [(1, 0), (1, 1)])
        # On this line the second assigned block must shift before its turn.
        c = tiny([(0, 0), (1, 0)], [(1, 0), (4, 0)], width=5, height=1)
        f, s = self.checked(c, "heuristic")
        self.assertEqual(s["stop"], "solved")
        self.assertEqual(f[-1], list(c.map.goals))

    def test_search_escapes_cycle_and_improves(self):
        c = tiny([(2, 1), (0, 0), (1, 0), (2, 0)], [(2, 1), (2, 0)])
        self.assertEqual(self.checked(c, "pibt", ticks=20)[1]["stop"], "cycle")
        f, stats = self.checked(c, "lacam", ticks=20)
        self.assertEqual(stats["stop"], "solved")
        for key in ("backtracks", "constrained", "duplicates", "improvements"):
            self.assertGreater(stats[key], 0)
        self.assertLess(len(f)-1, stats["first_ticks"])
        self.assertTrue(any(row[0] != (2, 1) for row in f))
        self.assertEqual((f, stats), self.checked(c, "lacam", ticks=20))
        self.assertEqual(self.checked(c, "lacam", expansion_limit=1)[1]["stop"], "expansion_limit")

    def test_trivial_disconnected_and_invalid(self):
        for cfg in BASE.values():
            c = tiny([(0, 0)], [(0, 0)])
            self.assertEqual(len(self.checked(c, cfg["method"])[0]), 1)
            c = tiny([(0, 0)], [(2, 0)], walls=[(1, 0), (1, 1)])
            self.assertEqual(self.checked(c, cfg["method"])[1]["stop"], "disconnected")
        with self.assertRaises(ValueError):
            plan(c, method="lacam", ticks=0)

    def test_tiny_against_oracle(self):
        rng = Random(87)
        cells = [(x, y) for x in range(3) for y in range(2)]
        for seed in range(250):
            goals = rng.sample(cells, 2)
            c = tiny(rng.sample(cells, rng.randrange(2, 6)), goals, seed)
            exact, status, _ = optimal(c)
            horizon = max(1, len(exact)-1) if status == "solved" else 10
            for cfg in BASE.values():
                with self.subTest(seed=seed, method=cfg["method"]):
                    f, s = self.checked(c, cfg["method"], ticks=horizon)
                    if cfg["method"] == "lacam":
                        self.assertEqual(status == "solved", s["stop"] == "solved")
                        if status == "solved":
                            self.assertEqual(len(f), len(exact))
                            if horizon > 1:
                                shorter = self.checked(c, "lacam", ticks=horizon-1)
                                self.assertNotEqual(shorter[1]["stop"], "solved")

    def test_v2_only_adds_competitors(self):
        for stage, name, cfg, horizon, *_ in profiles():
            old = read_config(SUITE.parent.parent / "general-v1" / f"{name}.json")
            if stage == "main" or name == "crossing":
                for method in BASE:
                    solver = method if horizon == 300 else f"{method}_{horizon}"
                    old["solvers"].append(solver)
                    self.assertEqual(STRATEGIES[solver].get("ticks", 300), horizon)
            self.assertEqual(old, cfg)

    def test_archived_native_extension_and_resume(self):
        with TemporaryDirectory() as folder, redirect_stdout(StringIO()):
            path = Path(folder) / "pilot.json"
            cfg = read_config(SUITE.with_name("xl.json"))
            cfg.update(maps=["toyota-env1"], seeds=[2], densities=[75],
                       solvers=["ahead_access_1200", *(f"{n}_1200" for n in BASE)])
            path.write_text(json.dumps(cfg))
            dest = path.parent / "run"
            self.assertEqual(len(run(path, dest, 2)), 2)
            self.assertEqual(len(run(path, dest)), 4)
            manifest = json.loads((dest / "run.json").read_text())
            self.assertIn("brap/lacam.cpp", manifest["source_sha256"])
            self.assertTrue(any(p.startswith("lab/_brap.") for p in manifest["source_sha256"]))
            rows = read_results(dest / "results.csv")
            self.assertTrue(all(r["status"] == "solved" for r in rows))
            audit(dest, manifest, rows)

    def test_paired_suite_report(self):
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            path = Path(tmp) / "case.json"
            cfg = read_config(SUITE.parent.parent / "brap-pilot.json")
            cfg.update(maps=["toyota-env1"], seeds=[88], densities=[90])
            path.write_text(json.dumps(cfg))
            with patch("tools.run_suite.SUITE", path.with_name("manifest.json")), patch(
                "tools.run_suite.RESULTS", path.parent / "output"
            ):
                launch([("main", "case", cfg, 300, 1, 88)])
            with next(path.parent.rglob("paired.csv")).open() as stream:
                pairs = {(r["base"], r["solver"]) for r in csv.DictReader(stream)}
            self.assertEqual(pairs, {(a, b) for a in cfg["solvers"] for b in cfg["solvers"] if a != b})
