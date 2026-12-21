"""Contract checks for the proposed final benchmark without executing a solver."""

import csv
import json
from unittest import TestCase
from unittest.mock import patch

from tools.control import INPUTS, MANIFEST, check_selection
from tools.run_suite import launch
from tools.suite import profiles


class ControlSuiteTests(TestCase):
    def setUp(self):
        self.groups = list(profiles(MANIFEST))
        self.manifest = json.loads(MANIFEST.read_text())

    def test_selected_cases_and_policy(self):
        check_selection(self.manifest, self.groups)
        with INPUTS.open() as stream:
            rows = list(csv.DictReader(stream))
        selected = [r for r in rows if r["selection"] == "selected"]
        self.assertEqual(len(selected), 450)
        self.assertEqual(len({r["case"] for r in selected}), 450)
        self.assertTrue(all(int(r["combined"]) <= int(r["ticks"]) for r in selected))
        self.assertEqual({r["seed"] for r in rows if r["selection"] != "selected"}, {"5102"})
        self.assertEqual(sum(g[4] * len(g[2]["solvers"]) for g in self.groups), 2400)
        with patch("tools.run_suite.run") as run:
            launch(self.groups, suite=MANIFEST, dry_run=True)
            run.assert_not_called()

    def test_policy_cannot_be_chosen_per_outcome(self):
        self.manifest["candidate"]["xxl"] = "tr_ac_2000"
        with self.assertRaisesRegex(ValueError, "policy and profile disagree"):
            check_selection(self.manifest, self.groups)

    def test_baseline_and_horizons(self):
        for _, name, cfg, horizon, _, _ in self.groups:
            with self.subTest(name=name):
                self.assertEqual(cfg["workers"], 1)
                self.assertEqual(cfg["timeout"], 15)
                self.assertEqual("phans" in cfg["solvers"], horizon == 300)
                if horizon != 300:
                    self.assertEqual(cfg["comparison_baseline"], f"transit_{horizon}")
