"""Opt-in experiment. Apply a blocker window to the fast PHANS engine."""

from research._shared.runtime import solve_planner
from ._copy import fast_deepcopy
from ._planner import EngineeringPHANS
from ._tuple import TupleAStar


def solve_with_k(instance, k):
    """Keep up to k distinct blockers per target in each phase."""
    return solve_planner(
        instance,
        planner_class=EngineeringPHANS,
        planner_kwargs={"lookahead": k},
        search_class=TupleAStar,
        copier=fast_deepcopy,
    )


def solve(instance):
    return solve_with_k(instance, 4)


def k12(instance):
    return solve_with_k(instance, 12)
