"""Reconstruct the control inputs using only Python's standard library."""

from pathlib import Path
from random import Random
import argparse
import csv
import hashlib
import json
from functools import lru_cache

DATA = Path(__file__).resolve().parent


def index():
    with (DATA / "inputs.csv").open() as f:
        return {r["case"]: r for r in csv.DictReader(f)}


@lru_cache(maxsize=3)
def geometry(name):
    rows = (DATA / "maps" / f"{name}.map").read_text().splitlines()[4:]
    spec = json.loads((DATA / "goals.json").read_text())[name]
    w, h = spec["width"], spec["height"]
    if len(rows) != h or any(len(row) != w or set(row) - set(".@") for row in rows):
        raise ValueError(f"bad map {name}")
    free = []
    walls = []
    for x in range(w):
        for y in range(h):
            (free if rows[y][x] == "." else walls).append((x, y))
    return (
        rows,
        free,
        dict(id=name, width=w, height=h, walls=walls, goals=spec["goals"]),
    )


def generate(row):
    rows, free, grid = geometry(row["map"])
    rng = Random(int(row["seed"]))
    goals = set(map(tuple, grid["goals"]))

    # Preserve the exact RNG call order and column-major order of control-v2.
    def ranked(exclude, n):
        return sorted(
            (p for p in free if p not in exclude), key=lambda _: rng.random()
        )[:n]

    targets = ranked(goals, len(goals))
    count = round(len(free) * int(row["density_pct"]) / 100)
    starts = targets + ranked(set(targets), count - len(targets))
    case = dict(
        id=row["case"],
        map=grid,
        starts=starts,
        density=int(row["density_pct"]),
        seed=int(row["seed"]),
    )
    data = json.dumps(case, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(data).hexdigest() != row["sha256"]:
        raise ValueError(f"input changed: {row['case']}")
    return case


def encode(case):
    g = case["map"]
    rows = geometry(g["id"])[0]
    return (
        "\n".join(
            [
                f"{g['width']} {g['height']}",
                *rows,
                f"{len(case['starts'])} {len(g['goals'])}",
                *(f"{x} {y}" for x, y in case["starts"] + g["goals"]),
            ]
        )
        + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "case", help="ID in inputs.csv or all to verify the whole dataset"
    )
    args = parser.parse_args()
    cases = index()
    if args.case == "all":
        for row in cases.values():
            generate(row)
        print(f"{len(cases)} hashes verified")
    elif args.case in cases:
        print(encode(generate(cases[args.case])), end="")
    else:
        parser.error("unknown case")
