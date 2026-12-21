"""Small experiments and resumable campaigns using the existing isolated runner."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import platform
import sys
import tempfile
import time

from benchmark.__main__ import dependency_versions, git_text, instance_set_hash
from benchmark.campaign import write_or_check
from benchmark.checkpoints import (
    CampaignLock,
    atomic_json,
    digest,
    file_hash,
    load_checkpoints,
    save_checkpoint,
)
from benchmark.reports import RESULT_FIELDS, by_solver, grouped, validate_results, write_csv
from benchmark.runner import (
    PHANS_COMMIT,
    PHANS_LOCK,
    PHANS_PARAMETERS,
    PHANS_TIME_PARAMETERS,
    ROOT,
    extract_baseline,
    run_attempt,
)
from .maps import CATALOG, scenarios
from .bounds import bounds
from .registry import RUNNERS, STRATEGIES
from .solvers import WAREHOUSE_HORIZONS

RESULTS = ROOT / "benchmark-results"


def read_config(path):
    return validate_config(json.loads(path.read_text()))


def validate_config(cfg):
    unknown = set(cfg) - {
        "maps",
        "densities",
        "seeds",
        "instances",
        "solvers",
        "timeout",
        "workers",
        "comparison_baseline",
        "strict_ticks",
    }
    if unknown:
        raise ValueError(f"unknown settings {sorted(unknown)}")
    for field in ("maps", "densities", "seeds", "instances", "solvers"):
        values = cfg.get(field, [])
        if not isinstance(values, list) or len(values) != len(set(values)):
            raise ValueError(f"invalid or duplicate values in {field}")
    generated = [bool(cfg.get(key)) for key in ("maps", "densities", "seeds")]
    if any(generated) and not all(generated):
        raise ValueError("specify maps, densities and seeds together")
    if any(n not in CATALOG for n in cfg.get("maps", [])):
        raise ValueError("unknown map, see python -m lab maps")
    if any(type(n) is not int or n < 0 for n in cfg.get("seeds", [])):
        raise ValueError("invalid seeds")
    if any(type(n) is not int or not 1 <= n <= 99 for n in cfg.get("densities", [])):
        raise ValueError("invalid density")
    names = cfg.get("solvers", [])
    base = cfg.get("comparison_baseline", "phans")
    if any(n not in RUNNERS for n in names) or base not in names:
        raise ValueError("include the comparison baseline and use registered solver names")
    if base.startswith("br_pibt") and all(n.startswith("br_") for n in names):
        if len({STRATEGIES[n].get("ticks", 300) for n in names}) != 1:
            raise ValueError("BR comparisons require equal tick limits")
    elif base in ("transit", "transit_1200", "transit_2000"):
        ticks = STRATEGIES[base].get("ticks", 300)
        if any(n not in STRATEGIES or STRATEGIES[n].get("ticks", 300) != ticks for n in names):
            raise ValueError("Transit comparisons require equal tick limits")
    elif base not in ("phans", "phans_time"):
        # Long horizons are compared only within their own track.
        ticks = {f"ahead_access_{t}": t for t in WAREHOUSE_HORIZONS}.get(base)
        if not ticks or any(STRATEGIES.get(n, {}).get("ticks", 300) != ticks for n in names):
            raise ValueError("use PHANS or the matching long-horizon Ahead Access control")
    if "strict_ticks" in cfg:
        threshold = cfg["strict_ticks"]
        if (
            type(threshold) is not int
            or threshold < 1
            or any(
                threshold > STRATEGIES.get(n, {}).get("ticks", 300)
                for n in names if n != "phans_time"
            )
        ):
            raise ValueError("strict_ticks must be a positive integer within all horizons")
    if (
        type(cfg["timeout"]) not in (int, float)
        or not math.isfinite(cfg["timeout"])
        or cfg["timeout"] <= 0
    ):
        raise ValueError("invalid timeout")
    if type(cfg["workers"]) is not int or not 1 <= cfg["workers"] <= 64:
        raise ValueError("invalid workers")
    return cfg


def describe(cfg):
    total = len(cfg.get("instances", [])) + math.prod(
        len(cfg.get(k, [])) for k in ("maps", "densities", "seeds")
    )
    if not total:
        raise ValueError("empty selection")
    n = total * len(cfg["solvers"])
    print(
        f"{total} cases · {n} attempts · {cfg['workers']} workers · "
        f"up to {n*cfg['timeout']/60:.1f} cumulative solver minutes"
    )
    return n


def now():
    return datetime.now(timezone.utc).isoformat()


def freeze(root, cfg, cases):
    from . import _native

    binary = Path(_native.__file__)
    if any(
        p.stat().st_mtime_ns > binary.stat().st_mtime_ns
        for p in (ROOT / "cpp").rglob("*")
        if p.suffix in (".cpp", ".hpp") and p.name != "tests.cpp"
    ):
        raise ValueError("native sources changed, run make before benchmarking")
    files = [ROOT / "Makefile", ROOT / "requirements.txt", ROOT / "LICENCE.md", binary]
    files.extend([ROOT / "brap/Makefile", *sorted((ROOT / "brap").glob("*.py"))])
    if any(RUNNERS[n].entrypoint and RUNNERS[n].entrypoint.startswith("brap.")
           for n in cfg["solvers"]):
        from . import _brap

        br_binary = Path(_brap.__file__)
        sources = [p for p in (ROOT / "brap").iterdir() if p.suffix in (".hpp", ".cpp")]
        shared = [ROOT / "cpp/include/mapf.hpp", ROOT / "cpp/src/search.cpp"]
        if any(p.stat().st_mtime_ns > br_binary.stat().st_mtime_ns for p in sources + shared):
            raise ValueError("BR sources changed, run make before benchmarking")
        files.extend([br_binary, *sources])
    for name in ("cpp", "lab", "solver", "research/engineering", "research/_shared", "benchmark"):
        files.extend(
            p
            for p in (ROOT / name).rglob("*")
            if p.suffix in (".hpp", ".cpp", ".py", ".html") and "results" not in p.parts
        )
    files = [p for p in files if p.name not in ("dashboard.py", "dashboard.html")]
    files.extend([ROOT / "research/__init__.py", ROOT / "benchmark/phans.lock.json"])
    hashes = {p.relative_to(ROOT).as_posix(): file_hash(p) for p in files}
    profile = {
        "profile": cfg,
        "source_sha256": hashes,
        "instance_set_sha256": instance_set_hash(cases),
        "solvers": {n: RUNNERS[n].entrypoint for n in cfg["solvers"]},
        "strategies": {n: STRATEGIES[n] for n in cfg["solvers"] if n in STRATEGIES},
        "phans_commit": PHANS_COMMIT,
        "phans_parameters": PHANS_PARAMETERS,
        "phans_sha256": PHANS_LOCK["sha256"],
        "comparison_baseline": cfg.get("comparison_baseline", "phans"),
        "timeout_s": cfg["timeout"],
        "python": sys.version,
        "platform": platform.platform(),
        "cpu": platform.machine(),
        "dependencies": dependency_versions(),
        "instance_ids": [c.id for c in cases],
        "dataset_version": "mapf-hd-lab-v2",
    }
    if "phans_time" in cfg["solvers"]:
        profile["phans_time_parameters"] = PHANS_TIME_PARAMETERS
    path = root / "run.json"
    if path.exists():
        manifest = json.loads(path.read_text())
        if digest(profile) != manifest["configuration_digest"] or any(
            manifest[k] != value for k, value in profile.items()
        ):
            raise ValueError(
                "changed inputs, build or configuration — choose a new output directory"
            )
    else:
        if any(f.name != ".campaign.lock" for f in root.iterdir()):
            raise ValueError("output must be new or an existing lab run")
        # Reuse the same per-goal distance tables across seeds and densities.
        # Only the precomputation is sorted. Attempt order remains unchanged.
        bounds_by_id = {c.id: bounds(c) for c in sorted(cases, key=lambda x: x.map.id)}
        manifest = dict(
            profile,
            started_at=now(),
            configuration_digest=digest(profile),
            checkout_commit=git_text("rev-parse", "HEAD"),
            checkout_dirty=bool(git_text("status", "--porcelain")),
            lower_bounds={key: b["combined"] for key, b in bounds_by_id.items()},
            bound_components=bounds_by_id,
        )
        atomic_json(path, manifest)
    for name in hashes:
        write_or_check(root / "sources" / name, (ROOT / name).read_bytes())
    for c in cases:
        write_or_check(root / "instances" / (c.id + ".json"), json.dumps(c.to_json()).encode())
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        extract_baseline(folder)
        for file in folder.rglob("*"):
            if file.is_file():
                write_or_check(root / "baseline" / file.relative_to(folder), file.read_bytes())

    return manifest


def measure(job, root, budget):
    case, solver = job
    log = root / "logs" / solver.name / (case.id + ".log")
    dest = root / "plans" / solver.name / (case.id + ".json.gz")
    log.parent.mkdir(parents=True, exist_ok=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    a = run_attempt(solver, case, budget, root / "baseline", log, dest, root / "sources")
    metrics = {"wall_s": time.monotonic() - start, **(a.metrics or {})}
    atomic_json(root / "metrics" / solver.name / (case.id + ".json"), metrics)
    return dict(
        instance_id=case.id,
        map=case.map.id,
        density_pct=case.density,
        actual_density_pct=case.actual_density * 100,
        paper_density_pct=case.paper_density * 100,
        empty_cells=case.empty_cells,
        targets=len(case.map.goals),
        seed=case.seed,
        solver=solver.name,
        solver_source_sha256=a.source_sha256,
        status=a.status,
        computation_time_s=a.computation_time_s,
        makespan=a.makespan,
        timeout_s=budget,
        detail=metrics.get("stop") or a.detail if a.status == "unsolved" else a.detail,
        plan_path=str(dest.relative_to(root)) if a.plan_path else "",
    )


def _measure_jobs(jobs, root, cfg):
    # With one worker a Ctrl-C reaches run_attempt immediately. Do not
    # enqueue thousands of attempts that would drain during shutdown.
    if cfg["workers"] == 1:
        for job in jobs:
            yield measure(job, root, cfg["timeout"])
        return
    pool = ThreadPoolExecutor(cfg["workers"])
    try:
        pending = [pool.submit(measure, job, root, cfg["timeout"]) for job in jobs]
        for task in as_completed(pending):
            yield task.result()
    finally:
        pool.shutdown(cancel_futures=True)


def quality_rows(rows, strict_ticks, lower_bounds):
    """Report quality on the whole sample, including failures and hard lower bounds."""
    for (grid, density, targets), subset in {("all", None, None): rows, **grouped(rows)}.items():
        for solver, attempts in by_solver(subset).items():
            total = len(attempts)
            solved = [r for r in attempts if r["status"] == "solved"]
            strict = sum(r["makespan"] <= strict_ticks for r in solved)
            yield dict(
                map=grid,
                density_pct=density,
                targets=targets,
                solver=solver,
                strict_ticks=strict_ticks,
                total=total,
                above_strict_bound=sum(
                    lower_bounds[r["instance_id"]] > strict_ticks for r in attempts
                ),
                solved=len(solved),
                success_rate=len(solved) / total,
                strict_solved=strict,
                strict_success_rate=strict / total,
            )


def run(preset, root, limit=None):
    cfg = read_config(preset)
    expected = describe(cfg)
    cases = list(scenarios(cfg, preset.parent))
    ids = {c.id: digest(c.to_json()) for c in cases}
    if len(ids) != len(cases):
        raise ValueError("duplicate instance ID")
    if "oracle" in cfg["solvers"] and any(
        c.map.width * c.map.height > 25 or len(c.map.goals) > 3 or c.empty_cells > 4 for c in cases
    ):
        raise ValueError("oracle supports up to 25 cells, 3 goals and 4 vacancies")
    root.mkdir(exist_ok=True, parents=True)
    with CampaignLock(root / ".campaign.lock"):
        manifest = freeze(root, cfg, cases)
        fingerprints = {
            n: (
                manifest["source_sha256"][ep.split(":")[0].replace(".", "/") + ".py"]
                if ep
                else None
            )
            for n, ep in manifest["solvers"].items()
        }
        done = load_checkpoints(root, manifest, ids, fingerprints)
        names = cfg["solvers"]
        jobs = []
        for i, case in enumerate(cases):
            offset = i % len(names)
            jobs.extend(
                (case, RUNNERS[n])
                for n in names[offset:] + names[:offset]
                if (case.id, n) not in done
            )

        def export():
            tmp = root / "results.pending"
            write_csv(tmp, RESULT_FIELDS, done.values())
            tmp.replace(root / "results.csv")

        export()
        for row in _measure_jobs(jobs[:limit], root, cfg):
            key = row["instance_id"], row["solver"]
            validate_results([row], manifest, require_complete=False)
            if row["solver_source_sha256"] != fingerprints[key[1]]:
                raise ValueError(f"source mismatch, see logs for {key}")
            save_checkpoint(root, row, manifest["configuration_digest"], ids[key[0]])
            done[key] = row
            export()
            print(f"{len(done)}/{expected} {key[0]} {key[1]} {row['status']}", flush=True)
        if len(done) == expected:
            from benchmark.reports import write_reports

            validate_results(list(done.values()), manifest)
            write_reports(root, list(done.values()), manifest["comparison_baseline"])
            if "strict_ticks" in cfg:
                quality = list(
                    quality_rows(list(done.values()), cfg["strict_ticks"], manifest["lower_bounds"])
                )
                write_csv(root / "quality.csv", list(quality[0]), quality)
            manifest.setdefault("finished_at", now())
            atomic_json(root / "run.json", manifest)
        print(root)
        return done
