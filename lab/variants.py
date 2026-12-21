"""Finite follow-up design, separate from the historical Transit family."""

from itertools import product


def factorial():
    """Cross route potential and flow with four exclusive commit schedules."""
    schedules = {
        "": {},
        "c2": dict(commit_steps=2),
        "c4": dict(commit_steps=4),
        "ac": dict(commit_steps=4, adaptive_commit=True),
    }
    for potential, detour, schedule in product((False, True), (False, True), schedules):
        tags = [s for s in ("pot" if potential else "", "det" if detour else "", schedule) if s]
        if not tags:
            continue  # The unmodified Transit is the sixteenth cell.
        yield "tr_" + "_".join(tags), dict(
            adaptive_potential=potential, flow_detour=detour, **schedules[schedule]
        )


FACTORIAL = ("transit", *dict(factorial()))
PORTFOLIOS = {
    "tr_" + mode: dict(transit_mode=mode)
    for mode in ("fixed_weight", "duo_weight", "portfolio_weight", "portfolio_access")
}
ABLATIONS = {
    "tr_uniform": dict(uniform_lanes=True),
    "tr_no_protect": dict(protect=False),
    "tr_no_unseal": dict(unseal=False),
    "tr_no_access": dict(protect=False, unseal=False),
    "tr_no_restart": dict(restart=False),
    "tr_no_polish": dict(polish=False),
    "tr_raw": dict(trim=False, polish=False),
    "tr_no_order": dict(auto_order=False, detours_in_order=False),
}
EXTRA = {
    "tr_ahead_pot": dict(window=0, prefetch=True, adaptive_potential=True),
    "tr_ahead_all": dict(window=0, prefetch=True, adaptive_potential=True, flow_detour=True, commit_steps=4, adaptive_commit=True),
    "tr_adapt_all": dict(window=0, adaptive=True, adaptive_potential=True, flow_detour=True, commit_steps=4, adaptive_commit=True),
    "tr_portfolio_all": dict(transit_mode="portfolio", adaptive_potential=True, flow_detour=True, commit_steps=4, adaptive_commit=True),
    "tr_weight_det_ac": dict(weight=2, flow_detour=True, commit_steps=4, adaptive_commit=True),
}
SCALE = (*FACTORIAL, *PORTFOLIOS, "tr_uniform", "tr_portfolio_all", "tr_weight_det_ac")


def variants(transit):
    changes = dict(factorial()) | PORTFOLIOS | ABLATIONS | EXTRA
    strategies = {name: transit | options for name, options in changes.items()}
    for ticks in (1200, 2000):
        for name in SCALE:
            if name != "transit":
                strategies[f"{name}_{ticks}"] = strategies[name] | {"ticks": ticks}
    strategies["bottleneck"] = dict(matching=True, window=8, bottleneck=True)
    return strategies
