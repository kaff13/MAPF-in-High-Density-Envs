"""Replay frozen native cases and check exact moves without rewriting the reference."""

import argparse
import csv
import gzip
import hashlib
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "datasets"))
from generate import generate, encode, index  # noqa: E402


def moves_digest(raw):
    # Avoid expanding a large, compact plan into millions of Python objects.
    if b'"moves":' in raw:
        moves = raw.rstrip().split(b'"moves":', 1)[1][:-1]
    else:
        frames = json.loads(raw)["frames"]
        steps = [
            [[i, *p] for i, p in enumerate(cur) if prev[i] != p]
            for prev, cur in zip(frames, frames[1:])
        ]
        moves = json.dumps(steps, separators=(",", ":")).encode()
    return hashlib.sha256(moves).hexdigest()


def check(row, case, archive=None):
    key, solver = row["case"], row["solver"]
    if archive:
        path = (
            archive
            / ("control-v2-" + case["profile"])
            / "plans"
            / solver
            / (key + ".json.gz")
        )
        with gzip.open(path) as stream:
            if moves_digest(stream.read()) != row["moves_sha256"]:
                raise ValueError(f"archive mismatch: {key} {solver}")
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "input.hd"
        src.write_text(encode(generate(case)))
        flags = ["--base"] if solver.startswith("cpp_") else []
        proc = subprocess.run(
            [ROOT / "build/transit", src, *flags], stdout=subprocess.PIPE, timeout=180
        )
    code = 0 if row["status"] == "solved" else 2
    if proc.returncode != code or moves_digest(proc.stdout) != row["moves_sha256"]:
        raise ValueError(f"plan mismatch: {key} {solver}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "archive", type=Path, nargs="?", help="also check the original plan archive"
    )
    parser.add_argument("--jobs", type=int, default=2)
    args = parser.parse_args()
    cases = index()
    with (ROOT / "experiments/results/parity.csv").open() as stream:
        sample = list(csv.DictReader(stream))
    if len({(r["case"], r["solver"]) for r in sample}) != 1272 or len(sample) != 1272:
        raise ValueError("incomplete or duplicated reference")

    def replay(row):
        check(row, cases[row["case"]], args.archive)

    with ThreadPoolExecutor(args.jobs) as pool:
        for i, _ in enumerate(pool.map(replay, sample), 1):
            if i % 100 == 0 or i > len(sample) - 30:
                print(f"{i}/{len(sample)} verified", flush=True)


if __name__ == "__main__":
    main()
