"""Reimplementations of Fu et al., Algorithms 2 and 3, with MAPF-HD goals."""
from benchmark.runner import Solver
from lab.solvers import WAREHOUSE_HORIZONS

BASE = {
    "br_heuristic": {"method": "heuristic", "assigned_cost": 3},
    "br_pibt": {"method": "pibt"},
    "br_lacam": {"method": "lacam", "expansion_limit": 200000, "improve": 128},
}
STRATEGIES = dict(BASE)
for ticks in WAREHOUSE_HORIZONS:
    for name, cfg in BASE.items():
        STRATEGIES[f"{name}_{ticks}"] = {**cfg, "ticks": ticks}


def plan(instance, *, method, ticks=300, assigned_cost=3, expansion_limit=200000, improve=128):
    from lab import _brap

    grid = instance.map

    def ids(cells):
        return [x * grid.height + y for x, y in cells]

    return _brap.plan(
        grid.width, grid.height, ids(grid.walls), ids(instance.starts), ids(grid.goals),
        method, ticks, instance.seed % (2**32), assigned_cost, expansion_limit, improve,
    )


def prepare():
    from lab import _brap

    return _brap


def adapter(name):
    def solve(instance):
        frames, solve.planner_metrics = plan(instance, **STRATEGIES[name])
        return frames

    solve.__name__ = name
    solve.prepare_solver = prepare
    return solve


REGISTRY = {}
for name in STRATEGIES:
    globals()[name] = adapter(name)
    REGISTRY[name] = Solver(name, f"brap.solvers:{name}")
