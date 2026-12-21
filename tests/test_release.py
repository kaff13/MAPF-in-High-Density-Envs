"""Offline release checks. No optional Python dependencies or network required."""

import json
from pathlib import Path
import re
import unittest
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]


class ReleaseTests(unittest.TestCase):
    def test_docs_links(self):
        for folder in (".", "docs", "examples", "visualization"):
            for path in (ROOT / folder).glob("*.md"):
                for link in re.findall(r"\]\(([^)]+)\)", path.read_text()):
                    if not link.startswith(("https://", "http://", "#")):
                        target = path.parent / link.split("#")[0]
                        self.assertTrue(target.exists(), f"{path.name}: {link}")

    def test_dashboard_figures(self):
        dashboard = (ROOT / "index.html").read_text()
        self.assertNotIn("__ROWS__", dashboard)
        titles = json.loads((ROOT / "experiments/figures.json").read_text())
        self.assertEqual(len(titles), 8)
        figures = ROOT / "figures"
        self.assertEqual({p.stem for p in figures.glob("*.svg")}, set(titles))
        for name, title in titles.items():
            with self.subTest(name=name):
                self.assertIn(title, dashboard)
                svg = ElementTree.parse(figures / f"{name}.svg")
                self.assertTrue(svg.getroot().tag.endswith("}svg"))
        self.assertTrue((figures / "results.pdf").read_bytes().startswith(b"%PDF-"))

    def test_archived_sample(self):
        import csv

        with (ROOT / "experiments/results/parity.csv").open() as f:
            sample = list(csv.DictReader(f))
        self.assertEqual(len(sample), 1272)
        with (ROOT / "experiments/results/attempts.csv").open() as f:
            statuses = {
                (r["case"], r["solver"]): r["status"] for r in csv.DictReader(f)
            }
        for row in sample:
            self.assertEqual(statuses[row["case"], row["solver"]], row["status"])
            self.assertRegex(row["moves_sha256"], r"^[a-f0-9]{64}$")
