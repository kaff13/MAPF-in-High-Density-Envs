"""Warehouse scale and regression tests for the through lanes and vacancy flow."""

import unittest
from pathlib import Path

from benchmark.validation import check_trace
from lab.experiment import read_config
from lab.maps import generate
from lab.solvers import STRATEGIES, plan


class TransitTests(unittest.TestCase):
    def test_limit_is_enforced_before_compaction(self):
        for seed in (1201, 1202):
            with self.subTest(seed=seed):
                case = generate("aisles-200x120-t48", 90, seed)
                frames, stats = plan(case, **STRATEGIES["transit"])
                check = check_trace(case, frames)
                self.assertEqual(check.status, "solved", check.detail)
                self.assertLessEqual(check.makespan + stats["saved_ticks"], 300)
                self.assertEqual(stats["lane_pairs"], 5)
                self.assertGreater(stats["flow_moves"], 0)
                self.assertEqual(stats["stop"], "solved")

    def test_scaled_warehouse_and_horizons(self):
        source = Path(__file__).resolve().parents[1] / "presets"
        for ticks in (300, 600):
            cfg = read_config(source / f"transit-{ticks}.json")
            for solver in cfg["solvers"]:
                if solver != "phans":
                    self.assertEqual(STRATEGIES[solver].get("ticks", 300), ticks)
        case = generate("aisles-400x240-t48", 90, 1201)
        self.assertEqual((case.map.width, case.map.height), (400, 240))
        self.assertEqual(len(case.map.goals), 48)
        self.assertEqual((len(case.starts), case.empty_cells), (42048, 4672))
        self.assertEqual(STRATEGIES["transit"] | {"ticks": 600}, STRATEGIES["transit_600"])

    def test_same_control_configuration(self):
        base = STRATEGIES["aisle"]
        self.assertEqual(STRATEGIES["aisle_flow"], base | {"flow": True})
        self.assertEqual(STRATEGIES["aisle_lanes"], base | {"lanes": True})
        self.assertEqual(STRATEGIES["transit"], base | {"flow": True, "lanes": True})

    def test_cost_policies_and_flow_constraints(self):
        case = generate("toyota-env1", 90, 100)
        for opts in (
            dict(flow=True),
            dict(lanes=True, supply=True),
            dict(lanes=True, congestion=1),
            dict(lanes=True, repair=True),
        ):
            with self.assertRaises(ValueError):
                plan(case, **opts)

    def test_flow_respects_a_tight_horizon(self):
        case = generate("toyota-env2", 90, 100)
        frames, stats = plan(case, **STRATEGIES["transit"], ticks=3)
        self.assertEqual(stats["stop"], "tick_limit")
        self.assertEqual(len(frames), 4)
        self.assertEqual(check_trace(case, frames).status, "unsolved")

    def test_transit_choices_match_standalone_runs(self):
        for name, density, limit in (
            ("toyota-env2", 90, 2),
            ("toyota-env4", 90, 300),
            ("aisles-100x60", 90, 300),
        ):
            case = generate(name, density, 111)
            policies = ["fixed", "ahead", "adaptive"]
            plans = [
                plan(case, **STRATEGIES[s], ticks=limit)
                for s in ("transit", "transit_ahead", "transit_adaptive")
            ]
            for mode, count in (("duo", 2), ("portfolio", 3)):
                ticks = [check_trace(case, f).makespan for f, _ in plans[:count]]
                winner = min(
                    range(count), key=lambda i: limit + 1 if ticks[i] is None else ticks[i]
                )
                frames, stats = plan(case, **STRATEGIES["transit_" + mode], ticks=limit)
                self.assertEqual(stats["pass_ticks"], [-1 if n is None else n for n in ticks])
                self.assertEqual(stats["selected_policy"], policies[winner])
                self.assertEqual(frames, plans[winner][0])
                self.assertEqual(stats["expanded"], sum(s["expanded"] for _, s in plans[:count]))
            frames, stats = plan(case, **STRATEGIES["transit_auto"], ticks=limit)
            self.assertEqual(len(stats["pass_ticks"]), 1)
            key = stats["selected_policy"]
            expected = "transit" if key == "fixed" else "transit_" + key
            self.assertEqual(frames, plan(case, **STRATEGIES[expected], ticks=limit)[0])
            for bad in (
                dict(transit_mode="nonsense"),
                dict(window=0),
                dict(feedback=True),
                dict(duo=True),
            ):
                with self.assertRaises(ValueError):
                    plan(case, **(STRATEGIES["transit_duo"] | bad))

    def test_warehouse_goals_and_distance_table(self):
        from lab.maps import CATALOG, _DistanceTable, distances

        small = CATALOG["toyota-env4"]
        self.assertEqual(
            dict(_DistanceTable(small, small.goals[0])), distances(small, small.goals[0])
        )
        grid = CATALOG["aisles-500x500-t48"]
        self.assertEqual(grid.free_count, 116416)
        self.assertEqual(len(grid.goals), 48)
        for x, y in grid.goals:
            adjacent = ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))
            self.assertTrue(any(grid.is_free(p) and p not in grid.goals for p in adjacent))
        table = distances(grid, (0, 0))
        self.assertEqual(len(table), grid.free_count)
        self.assertEqual(table[499, 499], 998)
        self.assertNotIn((-1, 0), table)
        self.assertNotIn((10, 6), table)

    def test_extended_targets_are_nested_and_accessible(self):
        from lab.maps import CATALOG

        for layout, sizes in [("400x240", (48, 96)), ("500x500", (48, 96, 192))]:
            previous = ()
            for count in sizes:
                grid = CATALOG[f"aisles-{layout}-t{count}"]
                self.assertEqual(grid.goals[: len(previous)], previous)
                self.assertEqual(len(set(grid.goals)), count)
                for x, y in grid.goals:
                    adjacent = ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))
                    self.assertTrue(any(grid.is_free(p) and p not in grid.goals for p in adjacent))
                previous = grid.goals

    def test_validation_does_not_trust_mutable_coordinates(self):
        case = generate("toyota-env1", 75, 101)

        def mutated_frames():
            frame = list(map(list, case.starts))
            yield frame
            frame[0][0] = True
            yield frame

        self.assertEqual(check_trace(case, mutated_frames()).status, "invalid")
