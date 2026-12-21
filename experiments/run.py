"""Local sequential runs. End-to-end wall time includes process start and JSON output."""

import argparse
import csv
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "datasets"), str(ROOT / "tools")]
from generate import generate, encode, index  # noqa: E402
from validate import read, validate  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int)
    parser.add_argument(
        "--profile", choices=sorted({r["profile"] for r in index().values()})
    )
    parser.add_argument(
        "--solver",
        nargs="+",
        choices=["transit", "cpp", "phans_time", "phans"],
        default=["transit", "cpp"],
    )
    parser.add_argument("--timeout", type=float, default=15)
    args = parser.parse_args()
    commands = {
        "transit": [ROOT / "build/transit"],
        "cpp": [ROOT / "build/transit", "--base"],
        "phans_time": [sys.executable, ROOT / "baselines/phans/run.py"],
        "phans": [sys.executable, ROOT / "baselines/phans/run.py", "--original"],
    }
    selected = [
        r for r in index().values() if not args.profile or r["profile"] == args.profile
    ][: args.limit]
    out = ROOT / "experiments/local"
    out.mkdir(exist_ok=True)
    file = out / (str(time.time_ns()) + ".csv")
    print(file)
    with tempfile.TemporaryDirectory() as d, file.open("x") as stream:
        writer = csv.writer(stream)
        writer.writerow(["case", "solver", "status", "wall_s", "makespan"])
        for row in selected:
            path = Path(d) / "input.hd"
            path.write_text(encode(generate(row)))
            for solver in args.solver:
                cmd = commands[solver].copy()
                cmd.insert(1 if solver in ("transit", "cpp") else 2, path)
                then = time.monotonic()
                try:
                    p = subprocess.run(
                        cmd, stdout=subprocess.PIPE, timeout=args.timeout
                    )
                    elapsed = time.monotonic() - then
                    if p.returncode not in (0, 2):
                        raise RuntimeError(row["case"])
                    result = json.loads(p.stdout)
                    state = result["status"]
                    ticks = validate(read(path), result) if state == "solved" else None
                except subprocess.TimeoutExpired:
                    state = "timeout"
                    ticks = None
                    elapsed = time.monotonic() - then
                writer.writerow([row["case"], solver, state, elapsed, ticks])
                stream.flush()
                print(row["case"], solver, state, ticks, flush=True)


if __name__ == "__main__":
    main()
