"""Public contract and negative tests for the standalone planner and validator."""

from pathlib import Path
import csv
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "datasets")]
from validate import read, validate  # noqa: E402
from generate import encode, generate, index  # noqa: E402


def run(path, *args):
    return subprocess.run(
        [ROOT / "build/transit", path, *args], capture_output=True, timeout=30
    )


def csv_rows(file):
    with (ROOT / "experiments/results" / file).open() as f:
        return list(csv.DictReader(f))


class TransitTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.hd"

    def test_examples(self):
        for example in ("intro", "small", "warehouse"):
            with self.subTest(example=example):
                folder = ROOT / "examples" / example
                path = folder / "input.hd"
                proc = run(path)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                plan = json.loads(proc.stdout)
                self.assertEqual(plan, json.loads((folder / "output.json").read_text()))
                self.assertEqual(validate(read(path), plan), plan["makespan"])

    def test_generated_warehouse(self):
        key = "scale-racks-144x144-t48-d090-s6101"
        self.path.write_text(encode(generate(index()[key])))
        proc = run(self.path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        plan = json.loads(proc.stdout)
        self.assertEqual(validate(read(self.path), plan), 294)
        reference = next(
            row
            for row in csv_rows("parity.csv")
            if row["case"] == key and row["solver"] == "transit_1200"
        )
        moves = json.dumps(plan["moves"], separators=(",", ":")).encode()
        self.assertEqual(hashlib.sha256(moves).hexdigest(), reference["moves_sha256"])

    def test_archived_moves(self):
        inputs = index()
        # One seed per geometry, density and solver. Keep the slow full replay
        # in make parity so the regular suite stays suitable for CI.
        seen = set()
        for row in csv_rows("parity.csv"):
            case = inputs[row["case"]]
            block = (case["map"], case["density_pct"], row["solver"])
            if int(case["width"]) > 72 or block in seen:
                continue
            seen.add(block)
            self.path.write_text(encode(generate(inputs[row["case"]])))
            opts = ["--base"] if row["solver"].startswith("cpp_") else []
            proc = run(self.path, *opts)
            self.assertEqual(proc.returncode, 0)
            raw = json.dumps(
                json.loads(proc.stdout)["moves"], separators=(",", ":")
            ).encode()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), row["moves_sha256"])

        self.assertEqual(len(seen), 56)

    def test_cli_help_and_limits(self):
        for flag in ("-h", "--help"):
            p = run(flag)
            self.assertEqual(p.returncode, 0)
            self.assertIn(b"--ticks", p.stdout)
            self.assertIn(b"--base", p.stdout)
        for ticks in ("0", "-1", "100001", "abc"):
            p = run(ROOT / "examples/intro/input.hd", "--ticks", ticks)
            self.assertEqual(p.returncode, 1)
            self.assertFalse(p.stdout)

    def test_disconnected_is_conditional_on_frozen_goals(self):
        # The second agent could cross the first goal if it were open.
        self.path.write_text("4 1\n....\n2 2\n0 0\n1 0\n2 0\n3 0\n")
        p = run(self.path)
        self.assertEqual(p.returncode, 2)
        self.assertEqual(json.loads(p.stdout)["status"], "disconnected")
        self.assertIn(b"other goals blocked", p.stderr)
        witness = dict(
            status="solved",
            makespan=3,
            moves=[[[1, 2, 0]], [[1, 3, 0], [0, 1, 0]], [[0, 2, 0]]],
        )
        self.assertEqual(validate(read(self.path), witness), 3)

    def test_baseline_identity(self):
        pin = json.loads((ROOT / "experiments/phans.lock.json").read_text())
        for path, sha in pin["sha256"].items():
            self.assertEqual(
                hashlib.sha256(
                    (ROOT / "baselines/phans" / path).read_bytes()
                ).hexdigest(),
                sha,
            )
        small = ROOT / "examples/small"
        self.assertEqual(
            validate(
                read(small / "input.hd"), json.loads((small / "phans.json").read_text())
            ),
            44,
        )

    def test_stop_reasons(self):
        for grid, options, code, reason in [
            ("...", ["--ticks", "1"], 2, "tick_limit"),
            (".@.", [], 2, "disconnected"),
            ("...", [], 0, "solved"),
        ]:
            self.path.write_text(f"3 1\n{grid}\n1 1\n0 0\n2 0\n")
            proc = run(self.path, *options)
            self.assertEqual(proc.returncode, code, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["status"], reason)
            if reason == "disconnected":
                self.assertIn(b"cannot reach its goal", proc.stderr)

    def test_already_home(self):
        self.path.write_text("2 1\n..\n1 1\n0 0\n0 0\n")
        self.assertEqual(
            validate(read(self.path), json.loads(run(self.path).stdout)), 0
        )

    def test_reject_bad_inputs(self):
        for body in [
            ".x.\n1 1\n0 0\n2 0",
            "...\n2 1\n0 0\n0 0\n1 0",
            "...\n1 1\n-1 0\n2 0",
            "...\n1 1\n0 0\n3 0",
            "...\n1 1\n0 0\n2 0\nextra",
        ]:
            self.path.write_text("3 1\n" + body + "\n")
            self.assertEqual(run(self.path).returncode, 1)
            with self.assertRaises(ValueError):
                read(self.path)

    def test_validator_rejects_following_swaps_and_duplicates(self):
        data = (["...."], [(0, 0), (1, 0)], [(1, 0)])
        for move in [
            [[1, 2, 0], [0, 1, 0]],
            [[1, 0, 0], [0, 1, 0]],
            [[0, 2, 0]],
            [[1, 2, 0], [1, 3, 0]],
        ]:
            with self.assertRaises(ValueError):
                validate(data, dict(moves=[move], status="solved", makespan=1))
        with self.assertRaisesRegex(ValueError, "collision"):
            validate(
                (["..."], [(0, 0), (2, 0)], [(1, 0)]),
                dict(moves=[[[0, 1, 0], [1, 1, 0]]], status="solved", makespan=1),
            )

    def test_complete_control(self):
        rows = csv_rows("attempts.csv")
        cases = index()
        self.assertEqual(len(cases), 1280)
        self.assertEqual(len(rows), 5640)
        self.assertEqual(len({(r["case"], r["solver"]) for r in rows}), len(rows))
        for r in rows:
            self.assertEqual(r["lb"], cases[r["case"]]["combined"])
            if r["status"] == "solved":
                self.assertGreaterEqual(int(r["makespan"]), int(r["lb"]))
        self.assertEqual(
            sum(
                r["status"] == "solved"
                and r["solver"] in ("transit_1200", "transit_2000")
                for r in rows
            ),
            1188,
        )
        self.assertFalse(
            any(
                r["solver"].startswith("phans")
                and r["profile"] not in ["paper", "level48"]
                for r in rows
            )
        )


class BoundTests(unittest.TestCase):
    def test_wait_for_first_move(self):
        from bound import bounds

        self.assertEqual(
            bounds((["....."], [(0, 0), (1, 0), (2, 0), (3, 0)], [(4, 0)])), (4, 7)
        )
        self.assertEqual(bounds(read(ROOT / "examples/warehouse/input.hd")), (66, 68))
