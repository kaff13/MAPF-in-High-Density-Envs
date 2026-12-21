"""Educational PHANS adapter, keeping the authors' solver files intact."""

from pathlib import Path
import sys
import json
import hashlib
import contextlib
import argparse

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from validate import read, validate  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("instance")
    parser.add_argument(
        "--original", action="store_true", help="use the original 300-step cap"
    )
    args = parser.parse_args()
    settings = json.loads((ROOT / "experiments/phans.lock.json").read_text())
    for name, digest in settings["sha256"].items():
        if (
            hashlib.sha256(
                Path(__file__).with_name("run.py").parent.joinpath(name).read_bytes()
            ).hexdigest()
            != digest
        ):
            raise ValueError(name)
    from solver.phans_null_agent_swapping import PHANS

    rows, starts, goals = read(args.instance)
    walls = sorted(
        (x, y) for y, row in enumerate(rows) for x, v in enumerate(row) if v == "@"
    )
    params = settings["parameters"]
    if not args.original:
        params["max_loop"] = sys.maxsize
    with contextlib.redirect_stdout(sys.stderr):
        frames = PHANS(len(rows[0]), len(rows), static_obstacles=walls).run_loop(
            starts, goals, **params
        )
    if not frames or list(map(tuple, frames[-1][: len(goals)])) != goals:
        print(json.dumps(dict(status="unsolved", makespan=None)))
        return 2
    moves = [
        [[i, int(x), int(y)] for i, (x, y) in enumerate(b) if tuple(a[i]) != (x, y)]
        for a, b in zip(frames, frames[1:])
    ]
    result = dict(status="solved", makespan=len(moves), moves=moves)
    validate((rows, starts, goals), result)
    print(json.dumps(result, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
