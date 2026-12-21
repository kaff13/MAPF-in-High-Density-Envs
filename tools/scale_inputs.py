"""Generate or verify a portable set of maps and a solver-independent scenario index."""

import argparse
import csv
from io import StringIO
import json

from benchmark.checkpoints import digest
from benchmark.runner import ROOT
from lab.bounds import bounds
from lab.maps import CATALOG, generate, distances
from lab.scale_maps import LAYOUTS

SUITE = ROOT / "presets/control-v2/manifest.json"
DATA = ROOT / "datasets/control-v2"


def moving_ai(grid):
    # File row zero is y=0. Individual goal order is stored separately.
    rows = ["type octile", f"height {grid.height}", f"width {grid.width}", "map"]
    for y in range(grid.height):
        rows.append("".join("@" if (x, y) in grid.walls else "." for x in range(grid.width)))
    return "\n".join(rows) + "\n"


def record(path, text, write):
    if write:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    elif path.read_text(encoding="utf-8") != text:
        raise ValueError(f"control input changed: {path}")


def layouts():
    return [f"toyota-env{i}" for i in range(1, 5)] + list(LAYOUTS)


def check_layout(g):
    if len(distances(g, g.goals[0])) != g.free_count:
        raise ValueError(f"disconnected {g.id}")
    goals = set(g.goals)
    for x, y in g.goals:
        if not any(
            g.is_free(p) and p not in goals
            for p in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))
        ):
            raise ValueError(f"sealed goal on {g.id}")


def input_rows(groups, write=False):
    maps = {}
    seen = set()
    for _, profile, cfg, _, _, _ in groups:
        for name in cfg["maps"]:
            if name in maps:
                raise ValueError("map used twice")
            grid = CATALOG[name]
            check_layout(grid)
            record(DATA / "maps" / (name + ".map"), moving_ai(grid), write)
            maps[name] = dict(
                width=grid.width, height=grid.height, walls=len(grid.walls), goals=grid.goals
            )
            print(f"{profile}: {name} · {len(grid.goals)} targets", flush=True)
            for seed in cfg["seeds"]:
                for density in cfg["densities"]:
                    case = generate(name, density, seed)
                    if case.id in seen:
                        raise ValueError("duplicate input")
                    seen.add(case.id)
                    lb = bounds(case)
                    yield dict(
                        profile=profile,
                        case=case.id,
                        map=name,
                        width=grid.width,
                        height=grid.height,
                        targets=len(grid.goals),
                        seed=seed,
                        density_pct=density,
                        actual_density_pct=round(100 * case.actual_density, 5),
                        paper_density_pct=round(100 * case.paper_density, 5),
                        agents=len(case.starts),
                        vacancies=case.empty_cells,
                        **lb,
                        strict_ticks=cfg["strict_ticks"],
                        sha256=digest(case.to_json()),
                    )
    if set(maps) != set(layouts()):
        raise ValueError("unexpected control geometries")
    record(DATA / "goals.json", json.dumps(maps, separators=(",", ":")) + "\n", write)


def verify(groups, write=False):
    data = StringIO()
    for i, row in enumerate(input_rows(groups, write)):
        if not i:
            writer = csv.DictWriter(data, fieldnames=row, lineterminator="\n")
            writer.writeheader()
        writer.writerow(row)
    record(DATA / "inputs.csv", data.getvalue(), write)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    from tools.scale_control import profiles

    verify(list(profiles()), args.write)
