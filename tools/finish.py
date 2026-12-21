"""Generate and run the independent follow-up tracks. Each track resumes separately."""

import argparse
import json
from pathlib import Path
from random import Random

from benchmark.maps import GridMap, Instance
from lab.experiment import RESULTS, run, validate_config
from tools.witnesses import series
from lab.variants import ABLATIONS, EXTRA, FACTORIAL, PORTFOLIOS, SCALE

DIR = Path(__file__).resolve().parents[1] / "presets/finish"
MAPS = ["aisles-200x120-t48", "pillars-140x84-t48", "throat-80x48-t48"]
CONTROLS = [
    "transit_ahead",
    "transit_adaptive",
    "transit_weight2",
    "transit_duo",
    "transit_portfolio",
    "access_duo",
    "ahead_access",
]
SCREEN = [
    *FACTORIAL,
    *PORTFOLIOS,
    *EXTRA,
    *ABLATIONS,
    *CONTROLS,
    "aisle",
    "aisle_flow",
    "aisle_lanes",
    "wave_visits",
    "ahead_protect",
    "ahead_unseal",
]
LARGE = [*SCALE, "transit_weight2", "transit_portfolio", "ahead_access", "access_duo"]


def generated(maps, densities, seeds, names, base="transit", workers=4):
    return dict(
        maps=maps,
        densities=densities,
        seeds=seeds,
        solvers=names,
        comparison_baseline=base,
        workers=workers,
        timeout=15,
    )


# Follow up the full native screen with a hard-budget repeat. This subset
# includes the controls, all single switches, and combinations of interest.
CONFIRM = [
    "transit",
    "transit_portfolio",
    "transit_weight2",
    "tr_pot",
    "tr_c2",
    "tr_c4",
    "tr_ac",
    "tr_det",
    "tr_pot_c4",
    "tr_det_c2",
    "tr_pot_det_c4",
    "tr_pot_det_ac",
    "tr_portfolio_all",
    "tr_portfolio_weight",
    "tr_portfolio_access",
]


def profiles():
    dense = json.loads((DIR.parent / "general-v1/dense.json").read_text())
    yield "dense", generated(dense["maps"], dense["densities"], dense["seeds"], CONFIRM, workers=4)
    yield (
        "residual",
        dict(
            instances=[
                str(Path("../../benchmark-results/general-v1-dense/instances") / (key + ".json"))
                for key in residual_ids()
            ],
            solvers=[
                s + "_1200"
                for s in (
                    "transit",
                    "transit_portfolio",
                    "tr_ac",
                    "tr_pot_c4",
                    "tr_portfolio_weight",
                    "tr_portfolio_access",
                )
            ],
            comparison_baseline="transit_1200",
            strict_ticks=300,
            timeout=15,
            workers=3,
        ),
    )

    # Earlier full-path variants were split between classic and reserve. Run the
    # ablations and their joint variants on the very same instances this time.
    yield (
        "classic-pairs",
        generated(
            ["toyota-env4", "throat-80x48-t12"],
            [90, 95],
            [4104],
            "phans cpp window12 detour detour12 h2 h4 reuse hybrid shortcut quick12 quick_reuse quick_detour quick_hybrid compact trim polish adaptive potential2 repair rescue wave_visits spread ahead_access spread_ahead wave_auto wave_token wave_auto_duo wave_token_duo transit".split(),
            "phans",
            workers=2,
        ),
    )

    yield "screen", generated(MAPS, [90, 95], [2001, 2002], SCREEN)
    yield "holdout", generated(MAPS, [90, 95], [4101, 4102], SCREEN)
    for name, ticks, size, seed in (
        ("xl", 1200, "400x240-t96", 2100),
        ("xxl", 2000, "500x500-t192", 2800),
    ):
        cfg = generated(
            ["aisles-" + size],
            [75, 95],
            [seed],
            [f"{s}_{ticks}" for s in LARGE],
            f"transit_{ticks}",
            workers=3 if name == "xl" else 2,
        )
        yield name, dict(cfg, strict_ticks=ticks // 2)
    yield (
        "matching",
        generated(
            ["toyota-env2", "toyota-env4", "throat-80x48-t12"],
            [90, 95],
            [4101, 4102],
            ["phans", "cpp", "window8", "matching", "bottleneck"],
            "phans",
        ),
    )
    for ticks in (600, 1000):
        from lab.registry import STRATEGIES

        names = sorted(k for k in STRATEGIES if k.endswith("_" + str(ticks)))
        yield (
            f"legacy-{ticks}",
            generated(["aisles-200x120-t48"], [90, 95], [4103], names, f"ahead_access_{ticks}"),
        )
    from lab.solvers import STRATEGIES

    names = [k for k in STRATEGIES if k.endswith("_long") or k == "long"]
    yield (
        "legacy-long",
        generated(
            ["throat-80x48-t48", "aisles-200x120-t48"],
            [90, 95],
            [4103],
            ["ahead_access_1200", "transit_1200", *names],
            "ahead_access_1200",
        ),
    )
    # Repeat the timeout-heavy subset after the other campaigns have exited.
    yield (
        "xxl-repeat",
        dict(
            generated(
                ["aisles-500x500-t192"],
                [75, 95],
                [2800],
                [
                    n + "_2000"
                    for n in (
                        "transit",
                        "tr_c2",
                        "tr_c4",
                        "tr_ac",
                        "tr_pot_ac",
                        "tr_pot_det_c4",
                        "tr_pot_det",
                        "tr_pot_c4",
                        "tr_det_ac",
                        "transit_weight2",
                    )
                ],
                "transit_2000",
                workers=1,
            ),
            strict_ticks=1000,
        ),
    )
    yield (
        "xxl-light",
        dict(
            generated(
                ["aisles-500x500-t48"],
                [90],
                [2801],
                [
                    f"{s}_2000"
                    for s in (
                        "transit",
                        "transit_weight2",
                        "transit_portfolio",
                        "tr_c2",
                        "tr_c4",
                        "tr_ac",
                        "tr_pot",
                        "tr_pot_c4",
                        "tr_pot_ac",
                        "tr_det",
                        "tr_pot_det_ac",
                        "tr_weight_det_ac",
                    )
                ],
                "transit_2000",
                workers=1,
            ),
            strict_ticks=1000,
        ),
    )
    for kind, instances, solvers, base in (
        (
            "witness",
            (case for case, _ in series()),
            [
                "phans",
                "cpp",
                "br_pibt",
                "br_heuristic",
                "br_lacam",
                "transit",
                "transit_weight2",
                "transit_portfolio",
                "tr_ac",
                "tr_c4",
                "tr_pot",
                "tr_det",
                "tr_pot_c4",
                "tr_pot_det_ac",
                "tr_portfolio_access",
            ],
            "phans",
        ),
        ("geometry", geometry(), SCREEN, "transit"),
        (
            "micro",
            micro(),
            ["phans", "oracle", "cpp", "matching", "bottleneck", *FACTORIAL, "tr_portfolio_access"],
            "phans",
        ),
    ):
        paths = []
        for case in instances:
            path = DIR / "instances" / (case.id + ".json")
            path.parent.mkdir(exist_ok=True)
            path.write_text(json.dumps(case.to_json(), separators=(",", ":")) + "\n")
            paths.append(str(path.relative_to(DIR)))
        yield (
            kind,
            dict(
                instances=paths,
                solvers=solvers,
                comparison_baseline=base,
                timeout=15,
                workers=2 if kind == "witness" else 4,
            ),
        )


def geometry():
    # Identical starts in each pair. Aisles alternate openings at different heights.
    w, h = 80, 48
    walls = frozenset(
        (x, y)
        for x in range(5, w - 4, 6)
        for y in range(3, h - 3)
        if not 0 <= y - (12 if (x // 6) % 2 else 32) < 3
    )
    cells = [(x, y) for x in range(w) for y in range(h) if (x, y) not in walls]
    rim = [(x, y) for x, y in cells if x in (0, w - 1) or y in (0, h - 1)]
    for seed in (4111, 4112):
        rng = Random(seed)
        targets = rng.sample([c for c in cells if c not in rim], 48)
        others = [c for c in cells if c not in targets]
        rng.shuffle(others)
        # 24 adjacent pairs, or 48 isolated goals on the perimeter.
        for kind in ("paired", "spaced"):
            goals = []
            anchors = rng.sample([p for p in rim if sum(p) % 2 == 0], 48)
            for x, y in anchors:
                goals.append((x, y))
                if kind == "paired":
                    goals.append((x, (y + 1) % h) if x in (0, w - 1) else ((x + 1) % w, y))
                if len(goals) == 48:
                    break
            grid = GridMap("staggered-" + kind, w, h, walls, tuple(goals))
            for d in (90, 95):
                starts = tuple(targets + others[: round(d * len(cells) / 100) - 48])
                yield Instance(f"{grid.id}-d{d}-s{seed}", grid, starts, d, seed)


def micro():
    for n in (4, 5):
        for seed in range(4120, 4124):
            grid = GridMap(f"micro-{n}", n, n, frozenset(), ((0, 0), (n - 1, n - 1)))
            starts = Random(seed).sample([(x, y) for x in range(n) for y in range(n)], n * n - 2)
            yield Instance(
                f"{grid.id}-s{seed}", grid, tuple(starts), round(100 * len(starts) / n**2), seed
            )


def residual_ids():
    # Selected solely on the frozen 1,200-tick retries of the old Portfolio.
    import csv

    path = RESULTS / "finish-horizon/results.csv"
    if path.exists():
        with path.open() as stream:
            keys = sorted(
                r["instance_id"]
                for r in csv.DictReader(stream)
                if r["solver"] == "transit_portfolio_1200" and r["status"] == "unsolved"
            )
        if len(keys) != 14:
            raise ValueError("unexpected horizon selection")
        return keys
    # The published set also permits generating presets before recreating the retries.
    cfg = json.loads((DIR / "residual.json").read_text())
    return [Path(p).stem for p in cfg["instances"]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("tracks", nargs="*")
    args = parser.parse_args()
    if args.write:
        for name, cfg in profiles():
            (DIR / f"{name}.json").write_text(json.dumps(validate_config(cfg), indent=2) + "\n")
    for name in args.tracks:
        if not name.replace("-", "").isalnum():
            parser.error("invalid profile")
        run(DIR / f"{name}.json", RESULTS / f"finish-{name}")


if __name__ == "__main__":
    main()
