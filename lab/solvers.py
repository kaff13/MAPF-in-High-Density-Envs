"""Registry shared by the CLI, isolated benchmark workers and live views."""

from benchmark.runner import Solver
from .variants import variants

# Every strategy is opt-in. The reference stays pinned in benchmark.runner.
_ADAPT = {"adaptive": True, "trim": True}
_WAVE = {**_ADAPT, "wave": True}
_WEIGHTED = {**_WAVE, "weight": 2}
_SAFE = {**_WEIGHTED, "restart": True, "polish": True}
_AUTO = {**_SAFE, "auto_order": True}
_VISITS = {**_AUTO, "detours_in_order": True}
_LOCAL = {**_WAVE, "vacancy_limit": 128}
_WIDE = {"wave": True, "window": 12, "trim": True, "vacancy_limit": 128, "polish": True}
_AHEAD = {**_VISITS, "adaptive": False, "prefetch": True}
_AISLE = {
    **_VISITS,
    "adaptive": False,
    "window": 40,
    "weight": 1,
    "vacancy_limit": 1000,
    "protect": True,
    "unseal": True,
}
_TRANSIT = {**_AISLE, "lanes": True, "flow": True}
STRATEGIES = {
    # Fixed window and cost control, factorial ablations, and their combination.
    "aisle": _AISLE,
    "aisle_lanes": {**_AISLE, "lanes": True},
    "aisle_flow": {**_AISLE, "flow": True},
    "transit": _TRANSIT,
    "transit_ahead": {**_TRANSIT, "window": 0, "prefetch": True},
    "transit_adaptive": {**_TRANSIT, "window": 0, "adaptive": True},
    "transit_feedback": {**_TRANSIT, "window": 0, "feedback": True},
    "transit_weight2": {**_TRANSIT, "weight": 2},
    "transit_duo": {**_TRANSIT, "transit_mode": "duo"},
    "transit_portfolio": {**_TRANSIT, "transit_mode": "portfolio"},
    "transit_auto": {**_TRANSIT, "transit_mode": "auto"},
    # Goal access ablations share the same route builder and executor.
    "access_duo": {**_AHEAD, "unseal": True, "access_duo": True},
    "access_duo_long": {**_AHEAD, "unseal": True, "access_duo": True, "ticks": 1200},
    "ahead": _AHEAD,
    "ahead_long": {**_AHEAD, "ticks": 1200},
    "access": {**_VISITS, "protect": True, "unseal": True},
    "ahead_access": {**_AHEAD, "protect": True, "unseal": True},
    "ahead_access_long": {**_AHEAD, "protect": True, "unseal": True, "ticks": 1200},
    "ahead_protect": {**_AHEAD, "protect": True},
    "ahead_unseal": {**_AHEAD, "unseal": True},
    "ahead_protect_long": {**_AHEAD, "protect": True, "ticks": 1200},
    "ahead_unseal_long": {**_AHEAD, "unseal": True, "ticks": 1200},
    "spread": {**_VISITS, "congestion": 2},
    "spread_long": {**_VISITS, "congestion": 2, "ticks": 1200},
    "spread_ahead": {**_AHEAD, "congestion": 2, "protect": True, "unseal": True},
    "spread_ahead_long": {
        **_AHEAD,
        "congestion": 2,
        "protect": True,
        "unseal": True,
        "ticks": 1200,
    },
    "protect": {**_VISITS, "protect": True},
    "unseal": {**_VISITS, "unseal": True},
    "protect_long": {**_VISITS, "protect": True, "ticks": 1200},
    "unseal_long": {**_VISITS, "unseal": True, "ticks": 1200},
    # Reference implementation and isolated postprocessing changes.
    "cpp": {},
    "cpp_long": {"ticks": 1200},
    "shortcut": {"shortcut": True},
    "trim": {"trim": True},
    "polish": {"trim": True, "polish": True},
    # Factorial controls for vacancy planning and occupancy penalties.
    "adapt_trim": _ADAPT,
    "adapt2": {**_ADAPT, "weight": 2},
    "wave": {"wave": True, "window": 12},
    "wave_trim": {"wave": True, "window": 12, "trim": True},
    "wave_adapt": _WAVE,
    "wave_repair": {**_WAVE, "repair": True},
    "wave_restart": {**_WAVE, "restart": True},
    "wave2": _WEIGHTED,
    "wave2_safe": _SAFE,
    "wave_duo": {**_SAFE, "duo": True},
    "wave_supply": {**_WAVE, "supply": True, "restart": True, "polish": True},
    "wave_local": _LOCAL,
    "wave_finish": {**_LOCAL, "polish": True},
    "wave_wide": _WIDE,
    "wave_urgent": {**_WIDE, "frontier": True},
    # Reversible traffic on shared paths.
    "wave_timed": {**_WEIGHTED, "timed": True, "restart": True},
    "wave_ordered": {**_WEIGHTED, "timed": True, "precedence": True, "restart": True},
    "wave_auto": _AUTO,
    "wave_auto_duo": {**_AUTO, "duo": True},
    "wave_token": {**_AUTO, "token": True},
    "wave_token_duo": {**_AUTO, "token": True, "duo": True},
    "wave_visits": _VISITS,
    "wave_visits_duo": {**_VISITS, "duo": True},
    "wave_visits_long": {**_VISITS, "ticks": 1200},
    # Full vacancy routes and historical ablations.
    "quick12": {"shortcut": True, "window": 12, "trim": True},
    "quick_reuse": {"shortcut": True, "window": 12, "trim": True, "reuse": True},
    "quick_detour": {"shortcut": True, "window": 12, "trim": True, "detour": True},
    "quick_hybrid": {"shortcut": True, "window": 12, "trim": True, "reuse": True, "detour": True},
    "gate": {"gate": True, "window": 12},
    "restart": {"restart": True, "window": 12},
    "feedback": {"feedback": True},
    "spatial": {"spatial": True},
    "spatial12": {"spatial": True, "window": 12},
    "rescue": {"spatial": True, "adaptive": True, "reuse": True, "repair": True, "compact": True},
    "long": {"spatial": True, "window": 12, "ticks": 1200},
    "cpp_exact": {"compat": True},
    **{f"window{k}": {"window": k} for k in (4, 8, 12, 16)},
    "adaptive": {"adaptive": True},
    "detour": {"detour": True},
    "detour12": {"window": 12, "detour": True},
    "bfs": {"bfs": True},
    "matching": {"matching": True, "window": 8},
    "h2": {"horizon": 2},
    "h4": {"horizon": 4},
    "potential2": {"weight": 2},
    "reuse": {"reuse": True, "window": 12},
    "repair": {"repair": True, "adaptive": True},
    "compact": {"compact": True},
    "frontier": {"frontier": True, "window": 12},
    "hybrid": {"window": 12, "detour": True, "reuse": True, "compact": True},
}
TRANSIT_FAMILY = tuple(name for name in STRATEGIES if name.startswith("transit"))
WAREHOUSE_HORIZONS = (600, 1000, 1200, 2000)
for _ticks in WAREHOUSE_HORIZONS:
    for _base in ("cpp", "ahead_access", "access_duo", *TRANSIT_FAMILY):
        STRATEGIES[f"{_base}_{_ticks}"] = {**STRATEGIES[_base], "ticks": _ticks}

STRATEGIES.update(variants(_TRANSIT))

REGISTRY = {
    "phans": Solver("phans"),
    "engineering": Solver("engineering", "research.engineering.solver:solve"),
    **{name: Solver(name, f"lab.solvers:{name}") for name in STRATEGIES},
}


def plan(instance, *, compat=False, **settings):
    from . import _native

    grid = instance.map
    h = grid.height

    def ids(cells):
        return [x * h + y for x, y in cells]

    order = None
    if compat:
        # Exact set construction sequence from EngineeringPHANS on this interpreter.
        free = [(x, y) for x in range(grid.width) for y in range(h) if (x, y) not in grid.walls]

        def order(positions):
            empty = list(set(free) - set(divmod(c, h) for c in positions))
            return ids(set(empty))

    options = _native.Options()
    for key, value in settings.items():
        setattr(options, key, value)
    return _native.plan(
        grid.width, h, ids(grid.walls), ids(instance.starts), ids(grid.goals), options, order
    )


def _prepare():
    from . import _native

    return _native


def _adapter(name):
    def solve(instance):
        frames, solve.planner_metrics = plan(instance, **STRATEGIES[name])
        return frames

    solve.__name__ = name
    solve.prepare_solver = _prepare
    return solve


for _name in STRATEGIES:
    globals()[_name] = _adapter(_name)


def optimal(instance, limit=100000):
    """Return a certified optimum or an explicit limit/infeasibility status."""
    from . import _native

    grid = instance.map

    def cells(points):
        return [x * grid.height + y for x, y in points]

    frames, stop, expanded = _native.oracle(
        grid.width, grid.height, cells(grid.walls), cells(instance.starts), cells(grid.goals), limit
    )
    return [[divmod(c, grid.height) for c in frame] for frame in frames], stop, expanded


def oracle(instance):
    frames, stop, expanded = optimal(instance)
    oracle.planner_metrics = {"stop": stop, "expanded": expanded}
    return frames


oracle.prepare_solver = _prepare
REGISTRY["oracle"] = Solver("oracle", "lab.solvers:oracle")
