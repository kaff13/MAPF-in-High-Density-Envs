"""Small deterministic tests. No scale profile is executed here."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

from benchmark.maps import GridMap, Instance, make_instance
from benchmark.replay import load_plan
from benchmark.runner import Solver, save_plan
from benchmark.validation import check_trace
from lab.dashboard import index, page, player
from lab.experiment import read_config, run
from lab.maps import EXTRA, generate, lower_bound
from lab.solvers import STRATEGIES, optimal, plan
from research.engineering.solver import solve as engineering


class CoreTests(unittest.TestCase):
    def test_exact_engineering_frames(self):
        for name in ("toyota-env1", "toyota-env2"):
            for density in (50, 75, 90, 95):
                for seed in range(3):
                    c = make_instance(name, density, seed)
                    with self.subTest(case=c.id), redirect_stdout(StringIO()):
                        frames, stats = plan(c, compat=True)
                        self.assertEqual(frames, engineering(c))
                        self.assertEqual(check_trace(c, frames).status, "solved")
                        self.assertEqual(stats["stop"], "solved")

    def test_strategies_valid_and_deterministic(self):
        c = make_instance("toyota-env2", 90, 100)
        for name, cfg in STRATEGIES.items():
            with self.subTest(name=name):
                f, stats = plan(c, **cfg)
                self.assertEqual(check_trace(c, f).status, "solved")
                self.assertEqual(f, plan(c, **cfg)[0])
                self.assertGreater(stats["searches"], 0)

    def test_feedback_and_constricted_crossing(self):
        c = generate("toyota-env2", 90, 100)
        self.assertGreater(plan(c, feedback=True)[1]["shifts"], 0)
        walls = frozenset((4, y) for y in range(7) if y != 3)
        grid = GridMap("gate", 9, 7, walls, ((8, 3),))
        starts = ((0, 3),) + tuple(
            (x, y)
            for x in range(9)
            for y in range(7)
            if grid.is_free((x, y)) and (x, y) != (0, 3) and not (x > 4 and y in (1, 2, 4, 5))
        )
        c = Instance("gate", grid, starts, 72, 0)
        f, stats = plan(c, **STRATEGIES["gate"])
        self.assertGreater(stats["gate_biases"], 0)
        self.assertEqual(check_trace(c, f).status, "solved")

    def test_single_restart_keeps_shared_budget(self):
        grid = GridMap("line", 6, 1, frozenset(), ((2, 0), (3, 0)))
        case = Instance("line", grid, tuple((x, 0) for x in (0, 3, 1, 2, 4)), 83, 0)
        f, stats = plan(case, **STRATEGIES["restart"], ticks=4, vacancy_limit=30)
        self.assertEqual(stats["restarts"], 1)
        self.assertEqual(stats["stop"], "tick_limit")
        self.assertEqual(len(f), 5)
        self.assertEqual(check_trace(case, f).status, "unsolved")

    def test_matching_escape(self):
        case = make_instance("toyota-env1", 95, 2)
        frames, _ = plan(case, **STRATEGIES["matching"])
        self.assertEqual(check_trace(case, frames).status, "solved")

    def test_native_rings_and_retiming(self):
        for density in (50, 90, 95):
            for seed in (2, 100):
                case = make_instance("toyota-env2", density, seed)
                full, _ = plan(case)
                self.assertEqual(plan(case, spatial=True)[0], full)
                shorter, _ = plan(case, compact=True)
                self.assertEqual(full[-1], shorter[-1])
                self.assertLessEqual(len(shorter), len(full))
                self.assertEqual(check_trace(case, shorter).status, "solved")

    def test_limits_and_disconnection(self):
        c = make_instance("toyota-env1", 95, 100)
        self.assertEqual(plan(c, ticks=1)[1]["stop"], "tick_limit")
        self.assertEqual(plan(c, target_limit=1)[1]["stop"], "target_limit")
        with self.assertRaises(ValueError):
            plan(c, window=-1)
        grid = GridMap("split", 3, 1, frozenset({(1, 0)}), ((2, 0),))
        c = Instance("split", grid, ((0, 0),), 50, 0)
        self.assertEqual(plan(c)[1]["stop"], "disconnected")
        with self.assertRaises(ValueError):
            lower_bound(c)

    def test_oracle_and_forbidden_following(self):
        grid = GridMap("tiny", 3, 2, frozenset(), ((1, 0),))
        c = Instance("tiny", grid, ((0, 0), (1, 0), (2, 0)), 50, 0)
        frames, stop, _ = optimal(c)
        self.assertEqual(stop, "solved")
        self.assertEqual(check_trace(c, frames).makespan, 2)
        self.assertEqual(lower_bound(c), 1)
        self.assertEqual(optimal(c, 1)[1], "state_limit")
        self.assertEqual(check_trace(c, [c.starts, ((1, 0), (1, 1), (2, 0))]).status, "invalid")
        with self.assertRaises(ValueError):
            optimal(make_instance("toyota-env1", 90, 0))


class LabTests(unittest.TestCase):
    def test_snapshot_embeds_results_safely(self):
        html = page({"runs": ["</script>"]})
        self.assertIn(r'{"runs":["\u003c/script>"]}', html)
        self.assertNotIn("/*DATA*/", html)
        self.assertIn("const frozen = null", page())

    def test_warehouse_generation(self):
        for name, grid in EXTRA.items():
            case = generate(name, 90, 0)
            self.assertEqual(case, generate(name, 90, 0))
            self.assertIn(len(grid.goals), (12, 48, 96, 192))
            self.assertTrue(set(grid.goals).isdisjoint(grid.walls))
            self.assertGreater(case.empty_cells, 0)

    def test_gzip_delta_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            c = make_instance("toyota-env1", 90, 0)
            frames, _ = plan(c)
            frames += [frames[-1]] * 600
            check = check_trace(c, frames)
            dest = Path(tmp) / "plan.json.gz"
            save_plan(dest, c, Solver("cpp"), check, frames)
            loaded = load_plan(dest)
            self.assertEqual(loaded["format"], "moves-v1")
            self.assertEqual(check_trace(c, loaded["frames"]), check)

    def test_resume_index_and_replay(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            root = Path(tmp)
            cfg = root / "preset.json"
            cfg.write_text(
                json.dumps(
                    dict(
                        maps=["toyota-env1"],
                        seeds=[100],
                        densities=[90],
                        solvers=["phans", "cpp_exact", "spatial"],
                        workers=2,
                        timeout=5,
                    )
                )
            )
            folder = root / "demo"
            self.assertEqual(len(run(cfg, folder, 1)), 1)
            self.assertEqual(index(root)["runs"][0]["done"], 1)
            self.assertEqual(len(run(cfg, folder)), 3)
            self.assertEqual(index(root)["runs"][0]["done"], 3)
            key = "toyota-env1-d090-s100"
            self.assertEqual(
                load_plan(folder / f"plans/phans/{key}.json.gz")["frames"],
                load_plan(folder / f"plans/cpp_exact/{key}.json.gz")["frames"],
            )
            self.assertIn(
                b"canvas", player(dict(run=["demo"], id=[key], a=["phans"], b=["spatial"]), root)
            )
            self.assertEqual(len(run(cfg, folder)), 3)
            cfg.write_text(cfg.read_text().replace('"timeout": 5', '"timeout": 7'))
            with self.assertRaises(ValueError):
                run(cfg, folder)

    def test_reject_ambiguous_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            for names in (["cpp"], ["phans", "unknown"], ["phans", "phans"]):
                path.write_text(json.dumps(dict(solvers=names, workers=1, timeout=5)))
                with self.assertRaises(ValueError):
                    read_config(path)
