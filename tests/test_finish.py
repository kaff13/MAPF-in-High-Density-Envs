"""Regression checks for the follow-up hypotheses and their independent audits."""

from itertools import product
import unittest

from benchmark.maps import GridMap, Instance
from benchmark.validation import check_trace
from lab.experiment import validate_config
from lab.maps import generate
from lab.solvers import STRATEGIES, plan
from lab.variants import FACTORIAL, SCALE
from tools.finish import geometry
from tools.validate_changes import check_changes, expand


class VariantTests(unittest.TestCase):
    def test_factorial_is_complete(self):
        def factors(n):
            cfg = STRATEGIES[n]
            return (
                cfg.get("adaptive_potential", False),
                cfg.get("flow_detour", False),
                "ac" if cfg.get("adaptive_commit") else cfg.get("commit_steps", 1),
            )

        self.assertEqual(len(FACTORIAL), 16)
        self.assertEqual(
            {factors(n) for n in FACTORIAL},
            set(product([True, False], [True, False], [1, 2, 4, "ac"])),
        )
        for ticks, name in product((1200, 2000), SCALE):
            self.assertEqual(STRATEGIES[f"{name}_{ticks}"], STRATEGIES[name] | {"ticks": ticks})

    def test_full_portfolio_passes_under_one_horizon(self):
        case = generate("toyota-env4", 95, 4101)
        singles = [
            "transit",
            "transit_ahead",
            "transit_adaptive",
            "transit_weight2",
            "ahead_unseal",
            "protect",
        ]
        for horizon in (2, 300):
            results = [plan(case, **STRATEGIES[n], ticks=horizon) for n in singles]
            for mode, indices in [
                ("fixed_weight", [0, 3]),
                ("duo_weight", [0, 1, 3]),
                ("portfolio_weight", range(4)),
                ("portfolio_access", range(6)),
            ]:
                plans = [results[i] for i in indices]
                ticks = [len(f) - 1 if m["stop"] == "solved" else -1 for f, m in plans]
                frames, stats = plan(case, **STRATEGIES["tr_" + mode], ticks=horizon)
                self.assertEqual(stats["pass_ticks"], ticks)
                self.assertEqual(stats["expanded"], sum(m["expanded"] for _, m in plans))
                winner = min(range(len(ticks)), key=lambda i: ticks[i] if ticks[i] >= 0 else 10**9)
                self.assertEqual(frames, plans[winner][0])

    def test_commit_and_detour_activity(self):
        case = generate("throat-80x48-t12", 95, 2001)
        for name in FACTORIAL:
            cfg = STRATEGIES[name]
            frames, stats = plan(case, **cfg, ticks=35)
            self.assertNotEqual(check_trace(case, frames).status, "invalid")
            self.assertLessEqual(stats["commit_hits"], stats["commit_candidates"])
            self.assertEqual(stats["commit_hits"] > 0, cfg.get("commit_steps", 1) > 1)
            self.assertEqual(stats["expensive_cells"] > 0, cfg.get("adaptive_potential", False))
            self.assertEqual(stats["detour_skips"] > 0, cfg.get("flow_detour", False))

    def test_reject_undefined_controls(self):
        case = generate("toyota-env2", 90, 1)
        for bad in [
            dict(commit_steps=0),
            dict(commit_steps=2),
            dict(wave=True, commit_steps=5),
            dict(adaptive_commit=True),
            dict(adaptive_potential=True),
            dict(flow_detour=True),
            dict(uniform_lanes=True),
            dict(bottleneck=True),
        ]:
            with self.assertRaises(ValueError):
                plan(case, **bad)
        for base, other in [("transit", "tr_ac_1200"), ("br_pibt", "br_lacam_2000")]:
            with self.assertRaisesRegex(ValueError, "equal tick"):
                validate_config(
                    dict(solvers=[base, other], comparison_baseline=base, timeout=15, workers=1)
                )

    def test_geometry_controls_share_starts(self):
        cases = list(geometry())
        self.assertEqual(len(cases), 8)
        for case in cases:
            self.assertEqual(len(case.map.goals), 48)
            group = [c for c in cases if (case.density, case.seed) == (c.density, c.seed)]
            self.assertEqual(group[0].starts, group[1].starts)
            for x, y in case.map.goals:
                neighbors = {(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)}
                self.assertEqual(
                    bool(neighbors.intersection(case.map.goals)), case.map.id.endswith("paired")
                )


class ValidationTests(unittest.TestCase):
    def test_damaged_and_correct_deltas(self):
        case = Instance(
            "audit",
            GridMap("audit", 4, 3, frozenset({(1, 1)}), ((0, 1),)),
            ((0, 0), (1, 0), (2, 1)),
            27,
            1,
        )
        for moves, expected in [
            ([], "unsolved"),
            ([[(0, 0, 1)], [(0, 0, 0)]], "solved"),
            ([[(1, 1, 1)]], "outside"),
            ([[(1, -1, 0)]], "outside"),
            ([[(0, 0, 2)]], "adjacency"),
            ([[(0, 1, 0), (1, 2, 0)]], "following"),
            ([[(1, 2, 0), (2, 2, 0)]], "vertex"),
            ([[(0, 0, 1)], [(1, 1, 1)]], "outside"),
        ]:
            sparse = check_changes(case, case.starts, moves)
            full = check_trace(case, expand(case.starts, moves))
            self.assertEqual((sparse.status, sparse.makespan), (full.status, full.makespan))
            self.assertEqual(sparse.detail or sparse.status, expected)
            if sparse.detail:
                self.assertIn("non-adjacent" if expected == "adjacency" else expected, full.detail)
        for row in [[(3, 0, 0)], [(0, 0, 1), (0, 0, 2)], [(0, True, 1)]]:
            self.assertEqual(check_changes(case, case.starts, [row]).status, "invalid")

    def test_native_audit_when_built(self):
        try:
            from build import _screen
        except ImportError:
            self.skipTest("build diagnostic extension with make -f tools/screen.mk screen")
        from lab import _native
        from tools.native_screen import encode

        for trace in [
            [[0, 1], [1, 2]],
            [[0, 1], [3, 3]],
            [[0, 1], [2, 1]],
            [[0, 1], [0, 9]],
            [[0]],
        ]:
            with self.assertRaises(ValueError):
                _screen.check(3, 3, [], [0, 1], [3], trace)
        case = generate("toyota-env4", 95, 4112)
        for n in FACTORIAL:
            opt = _native.Options()
            for k, v in STRATEGIES[n].items():
                setattr(opt, k, v)
            row = _screen.run(*encode(case), opt)
            frames, stats = plan(case, **STRATEGIES[n])
            check = check_trace(case, frames)
            self.assertNotEqual(check.status, "invalid")
            self.assertEqual(row["makespan"], -1 if check.makespan is None else check.makespan)
            self.assertEqual(row["stop"], stats["stop"])


class LifecycleTests(unittest.TestCase):
    def test_short_workers_can_be_reaped_concurrently(self):
        from concurrent.futures import ThreadPoolExecutor
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from benchmark.runner import run_attempt
        from lab.registry import REGISTRY

        case = generate("toyota-env1", 50, 100)
        with TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=6) as pool:

            def attempt(i):
                return run_attempt(REGISTRY["transit"], case, 15, Path(tmp), Path(tmp) / f"{i}.log")

            results = list(pool.map(attempt, range(24)))
            self.assertEqual({a.status for a in results}, {"solved"})
            self.assertEqual(len({a.makespan for a in results}), 1)
