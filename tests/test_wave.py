"""Small regressions for target priorities, postprocessing and experiment analysis."""

import csv
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from itertools import permutations
import unittest

from benchmark.maps import GridMap, Instance
from benchmark.validation import check_trace
from lab.bounds import bounds, capacity_bound
from lab.preflight import inspect
from lab.maps import generate
from lab.solvers import STRATEGIES, optimal, plan
from tools.paired import comparisons, interval


class WaveTests(unittest.TestCase):
    def checked(self, case, name):
        frames, stats = plan(case, **STRATEGIES[name])
        check = check_trace(case, frames)
        self.assertEqual(check.status, "solved", (case.id, name, stats))
        self.assertGreaterEqual(check.makespan, bounds(case)["combined"])
        return frames, stats

    def test_downhill_equivalence_and_trimming(self):
        for density in (75, 90, 95):
            for seed in (0, 1, 2):
                c = generate("toyota-env2", density, seed)
                full, _ = self.checked(c, "cpp")
                fast, stats = self.checked(c, "shortcut")
                self.assertEqual(full, fast)
                self.assertGreater(stats["shortcuts"], 0)
                trimmed, _ = self.checked(c, "trim")
                polished, _ = self.checked(c, "polish")
                self.assertLessEqual(len(trimmed), len(full))
                self.assertLessEqual(len(polished), len(trimmed))

    def test_portfolio_chooses_valid_shortest_including_ties(self):
        for seed in (411, 412):
            c = generate("toyota-env3", 90, seed)
            a, ax = self.checked(c, "wave2_safe")
            b, bx = self.checked(c, "wave_supply")
            chosen, stats = self.checked(c, "wave_duo")
            self.assertEqual(chosen, min((a, b), key=len))
            self.assertEqual(stats["chose_second"], len(b) < len(a))
            self.assertEqual(
                (stats["first_ticks"], stats["second_ticks"]), (len(a) - 1, len(b) - 1)
            )
            self.assertEqual(stats["waves"], ax["waves"] + bx["waves"])

    def test_repeated_state_recovered(self):
        c = generate("toyota-env4", 95, 302)
        f, m = plan(c, **STRATEGIES["wave_adapt"])
        self.assertEqual(m["stop"], "tick_limit")
        self.assertEqual(check_trace(c, f).status, "unsolved")
        self.assertEqual(self.checked(c, "wave_restart")[1]["restarts"], 1)

    def test_crossing_with_a_single_opening(self):
        c = generate("cross-23x13-w1", 90, 601)
        baseline, stats = plan(c, target_limit=2000)
        self.assertEqual(stats["stop"], "target_limit")
        self.assertEqual(check_trace(c, baseline).status, "unsolved")
        frames, stats = self.checked(c, "wave_auto")
        self.assertEqual(stats["relaxations"], 1)
        self.assertGreater(stats["yields"], 0)
        self.assertEqual(bounds(c)["combined"], 34)
        for t, frame in enumerate(frames[1:], 1):
            if (11, 6) in frame and (11, 6) in frames[t - 1]:
                self.assertEqual(frame.index((11, 6)), frames[t - 1].index((11, 6)))

    def test_repeated_visit_clears_the_mouth_of_a_gate(self):
        for d in (90, 95):
            c = generate("cross-23x13-w1", d, 702)
            raw, stats = plan(c, **STRATEGIES["wave_auto"])
            self.assertEqual(stats["stop"], "tick_limit")
            self.assertEqual(check_trace(c, raw).status, "unsolved")
            self.checked(c, "wave_visits")
            self.checked(c, "wave_visits_duo")

    def test_rotate_crossing(self):
        c = generate("cross-23x13-w1", 95, 602)

        def flip(points):
            return tuple((y, x) for x, y in points)

        g = GridMap("flip", 13, 23, frozenset(flip(c.map.walls)), flip(c.map.goals))
        transposed = Instance("flip", g, flip(c.starts), 95, 602)
        self.assertEqual(bounds(c), bounds(transposed))
        self.assertGreater(self.checked(transposed, "wave_auto")[1]["relaxations"], 0)

    def test_keeps_existing_policy_on_wide_crossing(self):
        c = generate("cross-23x13-w3", 95, 601)
        frames, stats = self.checked(c, "wave_auto")
        self.assertEqual(stats["relaxations"], 0)
        self.assertEqual(frames, self.checked(c, "wave2_safe")[0])
        self.assertEqual(frames, self.checked(c, "wave_visits")[0])

    def test_conflicting_switches_rejected(self):
        c = generate("toyota-env1", 90, 1)
        for opts in (
            dict(wave=True, reuse=True),
            dict(supply=True, weight=1),
            dict(duo=True),
            dict(precedence=True),
            dict(auto_order=True, timed=True, wave=True),
        ):
            with self.assertRaises(ValueError):
                plan(c, **opts)

    def test_oracle_bounds_exhaustive_small_board(self):
        cells = [(x, y) for x in range(3) for y in range(2)]
        g = GridMap("small", 3, 2, frozenset(), ((0, 0), (2, 0)))
        for starts in permutations(cells, 3):
            c = Instance("small", g, starts, 50, 0)
            frames, status, _ = optimal(c)
            if status == "solved":
                optimum = check_trace(c, frames).makespan
                self.assertLessEqual(bounds(c)["combined"], optimum)
                f, _ = plan(c, **STRATEGIES["wave_auto"], ticks=20, target_limit=300)
                check = check_trace(c, f)
                self.assertNotEqual(check.status, "invalid")
                if check.status == "solved":
                    self.assertGreaterEqual(check.makespan, optimum)

    def test_capacity_windows(self):
        visits = [(3, 4), (3, 4), (3, 4), (3, 4)]
        self.assertEqual(capacity_bound(visits, 1), 13)
        self.assertEqual(capacity_bound(visits, 2), 9)
        self.assertEqual(capacity_bound([(1, 1), (12, 20), (12, 20)], 1), 34)


class PairedTests(unittest.TestCase):
    def test_preflight_has_no_solver_calls(self):
        output = StringIO()
        with patch("lab.solvers.plan", side_effect=AssertionError):
            inspect(Path(__file__).resolve().parents[1] / "presets/visits-mini.json", output)
        rows = list(csv.DictReader(StringIO(output.getvalue())))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["cases"], "5")
        self.assertEqual(rows[0]["impossible_within_300"], "0")
        self.assertEqual(rows[0]["max_bound"], "35")

    def test_seed_bootstrap(self):
        self.assertEqual(interval([(1, 4), (1, 5)]), (None, None))
        self.assertEqual(interval([(i, 3) for i in range(5)]), (3, 3))

    def test_zero_and_failed_pairs(self):
        rows = []
        for i, (left, right) in enumerate([(0, 2), (4, 3), (None, 5), (5, None)]):
            for name, m in [("cpp", left), ("wave", right)]:
                rows.append(
                    dict(
                        solver=name,
                        instance_id=str(i),
                        seed=i,
                        status="solved" if m is not None else "timeout",
                        makespan=m,
                        computation_time_s=1,
                    )
                )
        r = next(comparisons(rows, "cpp"))
        self.assertEqual((r["common"], r["new"], r["lost"]), (2, 1, 1))
        self.assertEqual(r["delta_pct"], -25)
        self.assertEqual(r["worst_loss_ticks"], 2)
