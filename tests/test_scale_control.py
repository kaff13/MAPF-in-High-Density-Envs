"""Contracts for the independent control set. Never solve a held-out input."""

from contextlib import redirect_stdout
import csv
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from benchmark.maps import GridMap, Instance, MAPS
from benchmark.reports import read_results
from benchmark.runner import PHANS_PARAMETERS, PHANS_TIME_PARAMETERS
from lab.experiment import run
from lab.maps import CATALOG
from lab.scale_maps import LEVELS
from tools.paired import audit
from tools.scale_control import main, profiles
from tools.scale_inputs import DATA, layouts, moving_ai


class ScaleControlTests(unittest.TestCase):
    def test_map_files(self):
        goals = json.loads((DATA / "goals.json").read_text())
        self.assertEqual(len(layouts()), 20)
        self.assertEqual(set(goals), set(layouts()))
        for name in layouts():
            grid = CATALOG[name]
            self.assertEqual((DATA / "maps" / (name + ".map")).read_text(), moving_ai(grid))
            self.assertEqual(tuple(map(tuple, goals[name]["goals"])), grid.goals)
            if name in MAPS:
                self.assertEqual(grid, MAPS[name])
            else:
                self.assertIn((grid.width, len(grid.goals)), LEVELS)
                self.assertEqual(grid.width, grid.height)

    def test_balanced_unfiltered_controls(self):
        groups = list(profiles())
        with (DATA / "inputs.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 1280)
        self.assertEqual(len({r["case"] for r in rows}), 1280)
        self.assertEqual(sum(g[4] * len(g[2]["solvers"]) for g in groups), 5640)
        self.assertTrue(all(a < c and b < d for (a, b), (c, d) in zip(LEVELS, LEVELS[1:])))
        for _, name, cfg, ticks, size, _ in groups:
            selection = [r for r in rows if r["profile"] == name]
            self.assertEqual(len(selection), size)
            self.assertEqual(len(set(cfg["seeds"])), 20)
            self.assertEqual(
                {(r["map"], int(r["density_pct"]), int(r["seed"])) for r in selection},
                {(m, d, s) for m in cfg["maps"] for d in cfg["densities"] for s in cfg["seeds"]},
            )
            self.assertTrue(
                all(int(r["combined"]) <= ticks and int(r["vacancies"]) > 0 for r in selection)
            )
            with_phans = name in ("paper", "level48")
            self.assertEqual("phans" in cfg["solvers"], name == "paper")
            self.assertEqual("phans_time" in cfg["solvers"], with_phans)
            self.assertEqual(
                cfg["comparison_baseline"], "phans_time" if with_phans else f"transit_{ticks}"
            )
        self.assertEqual(sum(int(r["combined"]) > 300 for r in rows), 470)

    def test_cpp_only_continuation_excludes_all_phans_jobs(self):
        with (
            patch("sys.argv", ["scale_control", "--cpp-only", "--run"]),
            patch("tools.scale_control.verify"),
            patch("tools.scale_control.extract_baseline"),
            patch("tools.scale_control.launch") as launch,
        ):
            main()
        groups = launch.call_args.args[0]
        self.assertFalse(launch.call_args.kwargs["dry_run"])
        self.assertEqual([g[1] for g in groups], [f"level{n}" for n, _ in LEVELS if n >= 72])
        self.assertEqual(sum(g[4] * len(g[2]["solvers"]) for g in groups), 3120)
        for _, _, cfg, *_ in groups:
            self.assertTrue({"phans", "phans_time"}.isdisjoint(cfg["solvers"]))

    def test_pinned_solver_can_finish_after_tick_300(self):
        # A separate, deterministic single-agent corridor. This is not a benchmark input.
        grid = GridMap("corridor", 302, 1, frozenset(), ((301, 0),))
        case = Instance("corridor_test", grid, ((0, 0),), 1, 0)
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()):
            root = Path(tmp)
            (root / "case.json").write_text(json.dumps(case.to_json()))
            profile = root / "probe.json"
            profile.write_text(
                json.dumps(
                    dict(
                        instances=["case.json"],
                        workers=1,
                        timeout=15,
                        solvers=["phans", "phans_time", "transit_1200"],
                        comparison_baseline="phans_time",
                        strict_ticks=300,
                    )
                )
            )
            dest = root / "out"
            run(profile, dest)
            manifest = json.loads((dest / "run.json").read_text())
            self.assertEqual(manifest["phans_parameters"], PHANS_PARAMETERS)
            self.assertEqual(manifest["phans_time_parameters"], PHANS_TIME_PARAMETERS)
            rows = read_results(dest / "results.csv")
            audit(dest, manifest, rows)
            by = {r["solver"]: r for r in rows}
            self.assertEqual(by["phans"]["status"], "unsolved")
            self.assertEqual(by["phans_time"]["makespan"], 301)
            self.assertEqual(by["transit_1200"]["makespan"], 301)
            self.assertEqual(len(run(profile, dest)), 3)
