"""Compare native moves to the archived experiment, without rerunning the benchmark."""

from pathlib import Path
import csv
import gzip
import json
import sys
import subprocess
import tempfile
import hashlib
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "datasets"))
from generate import generate, encode, index  # noqa: E402


def fingerprint(data):
    return hashlib.sha256(data).hexdigest()


def compare(row):
    key, solver = row["case"], row["solver"]
    base = solver.startswith("cpp_")
    path = (
        archive
        / ("control-v2-" + row["profile"])
        / "plans"
        / solver
        / (key + ".json.gz")
    )
    with gzip.open(path) as f:
        raw = f.read()
    if b'"moves":' in raw:
        expected = raw.split(b'"moves":', 1)[1][:-1]
    else:
        frames = json.loads(raw)["frames"]
        moves = [
            [[i, *p] for i, p in enumerate(cur) if prev[i] != p]
            for prev, cur in zip(frames, frames[1:])
        ]
        expected = json.dumps(moves, separators=(",", ":")).encode()
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "input.hd"
        src.write_text(encode(generate(cases[key])))
        proc = subprocess.run(
            [ROOT / "build/transit", src] + (["--base"] if base else []),
            stdout=subprocess.PIPE,
            timeout=180,
        )
        actual = proc.stdout.rstrip().split(b'"moves":', 1)[1][:-1]
        if expected != actual or proc.returncode != (
            0 if row["status"] == "solved" else 2
        ):
            raise ValueError(f"divergence: {key} {solver}")
        return [key, solver, row["status"], fingerprint(actual)]


if __name__ == "__main__":
    archive = Path(sys.argv[1])
    cases = index()
    sample = []
    seen = set()
    with (ROOT / "experiments/results/attempts.csv").open() as f:
        for r in csv.DictReader(f):
            v = cases[r["case"]]
            base = r["solver"].startswith("cpp_")
            if (
                not (base or r["solver"] in ("transit_1200", "transit_2000"))
                or r["status"] == "timeout"
            ):
                continue
            block = (v["map"], v["density_pct"], r["status"], base)
            if int(v["width"]) <= (72 if base else 96) or (
                not base and block not in seen
            ):
                sample.append(r)
                seen.add(block)
    with (
        ThreadPoolExecutor(2) as pool,
        (ROOT / "experiments/results/parity.csv").open("w") as stream,
    ):
        writer = csv.writer(stream)
        writer.writerow(["case", "solver", "status", "moves_sha256"])
        for i, row in enumerate(pool.map(compare, sample), 1):
            writer.writerow(row)
            if i % 100 == 0 or i > len(sample) - 45:
                print(i, len(sample), row[:2], flush=True)
