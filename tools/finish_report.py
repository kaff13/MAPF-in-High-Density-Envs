"""Audit the archived blocks, then export paired follow-up results, including failures."""

import argparse
import csv
import gzip
import json
from collections import defaultdict, Counter
from statistics import median

from benchmark.checkpoints import digest, file_hash, load_checkpoints
from benchmark.reports import read_results, validate_results
from benchmark.runner import PHANS_LOCK, verify_baseline
from benchmark.validation import check_trace
from lab.solvers import optimal
from lab.experiment import RESULTS
from lab.registry import REGISTRY, STRATEGIES
from tools.finish import DIR, SCREEN, micro
from tools.paired import quantile
from tools.suite import profiles
from tools.witnesses import series

DEST = DIR.parents[1] / "docs/results"


def write(name, rows):
    rows = list(rows)
    with (DEST / f"finish-{name}.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def read(path):
    return json.loads(path.read_text())


def archive(name):
    root = RESULTS / name
    m = read(root / "run.json")
    rows = read_results(root / "results.csv")
    validate_results(rows, m)
    if not m.get("finished_at") or any(r["status"] in {"crash", "invalid"} for r in rows):
        raise ValueError(f"{name} incomplete or failed")
    if (m["phans_commit"], m["phans_parameters"], m["phans_sha256"]) != (
        PHANS_LOCK["commit"],
        PHANS_LOCK["parameters"],
        PHANS_LOCK["sha256"],
    ):
        raise ValueError("PHANS drift")
    verify_baseline(root / "baseline")
    for path, sha in m["source_sha256"].items():
        if file_hash(root / "sources" / path) != sha:
            raise ValueError(f"source mismatch {name}/{path}")
    if any(STRATEGIES[s] != cfg for s, cfg in m["strategies"].items()):
        raise ValueError(f"strategy changed {name}")
    inputs = {k: digest(read(root / "instances" / (k + ".json"))) for k in m["instance_ids"]}
    hashes = {
        n: m["source_sha256"][ep.split(":")[0].replace(".", "/") + ".py"] if ep else None
        for n, ep in m["solvers"].items()
    }
    saved = load_checkpoints(root, m, inputs, hashes)
    for r in rows:
        rec = saved[r["instance_id"], r["solver"]]
        for field, v in r.items():
            raw = rec[field]
            if raw != v and str(raw if raw is not None else "") != str(v if v is not None else ""):
                raise ValueError(f"{name}: edited result {field}")
        r["strict"] = m["profile"].get("strict_ticks")
        r["bound"] = m["bound_components"][r["instance_id"]]["combined"]
        r["ticks"] = m["strategies"].get(r["solver"], {}).get("ticks", 300)
        r["source"] = name
        r["rss"] = read(root / "metrics" / r["solver"] / (r["instance_id"] + ".json")).get(
            "peak_rss_bytes"
        )
        if r["status"] == "solved" and not r["bound"] <= r["makespan"] <= r["ticks"]:
            raise ValueError(f"inconsistent makespan in {name}")
    print(name, len(rows), dict(Counter(r["status"] for r in rows)), flush=True)
    return rows, inputs, m


def number(x):
    return None if x is None else round(x, 4)


def med(xs):
    return number(median(xs)) if xs else None


def index(rows):
    by = defaultdict(dict)
    for r in rows:
        key = r["instance_id"]
        if key in by[r["solver"]]:
            raise ValueError("duplicate attempt")
        by[r["solver"]][key] = r
    return by


def compare(group, rows, base):
    by = index(rows)
    control = by[base]
    if not control:
        raise ValueError("missing control")
    solved = {k: r["makespan"] for k, r in control.items() if r["status"] == "solved"}
    for name in sorted(by):
        data = by[name]
        if data.keys() != control.keys():
            raise ValueError(f"unpaired results {group}, {name}")
        valid = {k: r["makespan"] for k, r in data.items() if r["status"] == "solved"}
        common = valid.keys() & solved.keys()
        diff = {k: 100 * (valid[k] / solved[k] - 1) for k in common if solved[k]}
        changes = list(diff.values())
        times = [
            r["computation_time_s"]
            for r in data.values()
            if r["status"] == "solved" and r["computation_time_s"] is not None
        ]
        rss = [r["rss"] / 2**20 for r in data.values() if r.get("rss")]
        strict = next(iter(data.values())).get("strict")
        yield dict(
            series=group,
            solver=name,
            control=base,
            n=len(data),
            solved=len(valid),
            timeout=sum(r["status"] == "timeout" for r in data.values()),
            tick_limit=sum(r["detail"] == "tick_limit" for r in data.values()),
            strict_limit=strict,
            strict_solved=sum(v <= strict for v in valid.values()) if strict else None,
            new=len(valid.keys() - solved.keys()),
            lost=len(solved.keys() - valid.keys()),
            both=len(common),
            shorter=sum(valid[k] < solved[k] for k in common),
            longer=sum(valid[k] > solved[k] for k in common),
            median_pct=med(changes),
            p90_pct=number(quantile(changes, 0.9)),
            worst_pct=number(max(changes)) if changes else None,
            worst_case=max(sorted(diff), key=diff.get) if diff else None,
            median_T=med(list(valid.values())),
            median_T_over_L=med(
                [t / data[k]["bound"] for k, t in valid.items() if data[k].get("bound")]
            ),
            median_s=med(times),
            solved_1s=sum(t <= 1 for t in times) if times else None,
            solved_5s=sum(t <= 5 for t in times) if times else None,
            peak_MiB=number(max(rss)) if rss else None,
        )


def diagnostics(track, timed, dense, residual):
    root = RESULTS / ("diagnostic-" + track)
    info = read(root / "settings.json")
    ticks = 300 if track == "dense" else 1200
    keys = set(dense) if ticks == 300 else residual
    expected = {n: STRATEGIES[n] | {"ticks": ticks} for n in SCREEN}
    if info["settings"] != expected or info["inputs"] != {k: dense[k] for k in keys}:
        raise ValueError("diagnostic inputs differ")
    with (root / "audit.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    # Cross-check the diagnostic export against each per-instance checkpoint.
    checkpoint = {
        (k, r["solver"]): {field: str(v) for field, v in r.items()}
        for k in keys
        for r in read(root / (k + ".json"))
    }
    if any(checkpoint.get((r["instance_id"], r["solver"])) != r for r in rows):
        raise ValueError("diagnostic export drift")
    reference = {}
    for r in timed:
        if r["status"] == "timeout" or r["ticks"] != ticks:
            continue
        key = (r["instance_id"], r["solver"].removesuffix("_1200"))
        if reference.setdefault(key, r["makespan"]) != r["makespan"]:
            raise ValueError(f"disagreement between timed runs {key}")
    checked = 0
    for r in rows:
        key = r["instance_id"], r["solver"]
        t = int(r["makespan"])
        val = t if t >= 0 else None
        if key in reference:
            if val != reference[key]:
                raise ValueError(f"core/lab discrepancy {key}")
            checked += 1
        r.update(
            status="solved" if t >= 0 else "unsolved",
            detail=r["stop"],
            makespan=val,
            computation_time_s=None,
        )
    by = index(rows)
    if set(by) != set(SCREEN) or any(set(cases) != keys for cases in by.values()):
        raise ValueError("missing diagnostic rows")
    print(track, len(rows), "checked against timed", checked)
    results = list(compare("diagnostic-" + track, rows, "transit"))
    for item in results:
        metrics = list(by[item["solver"]].values())
        for field in (
            "wave_cells",
            "search_ms",
            "commit_hits",
            "commit_candidates",
            "commit_resets",
            "detour_skips",
            "expensive_cells",
            "flow_moves",
            "max_wait",
            "moves",
        ):
            item["median_" + field] = med([float(r[field]) for r in metrics])
        attempts = sum(int(r["commit_candidates"]) for r in metrics)
        item["reuse_pct"] = (
            number(100 * sum(int(r["commit_hits"]) for r in metrics) / attempts)
            if attempts
            else None
        )
    return results, by


def grouped_rows(group, rows, base):
    groups = defaultdict(list)
    for r in rows:
        groups[(r["map"], r["density_pct"])].append(r)
    for (name, density), items in sorted(groups.items()):
        for pair in compare(group, items, base):
            yield dict(map=name, density=density, **pair)


def horizon_diagnostics(allrows):
    previous = index(allrows["dense"])
    portfolio = index(allrows["finish-horizon"])["transit_portfolio_1200"]
    for key, r in sorted(portfolio.items()):
        if previous["transit_portfolio"][key]["detail"] != "tick_limit":
            raise ValueError("wrong horizon retry")
        root = RESULTS / r["source"]
        m = read(root / "metrics" / r["solver"] / (key + ".json"))
        with gzip.open(root / r["plan_path"]) as stream:
            plan = json.load(stream)
        if plan.get("format") != "moves-v1":
            raise ValueError("expected sparse plan")
        last = max(
            (
                i
                for i, changes in enumerate(plan["moves"], 1)
                if any(a < r["targets"] for a, x, y in changes)
            ),
            default=0,
        )
        yield dict(
            instance_id=key,
            any_original=any(
                d[key]["status"] == "solved"
                for d in previous.values()
                if not d[key]["solver"].startswith("br_")
            ),
            status=r["status"],
            T=r["makespan"],
            seconds=r["computation_time_s"],
            policy=m["selected_policy"],
            last_target_move=last,
            tail=len(plan["moves"]) - last,
            restarts_all=m["restarts"],
            pass_T=" ".join(map(str, m["pass_ticks"])),
        )


def exact_comparison(rows):
    by = index(rows)
    for case in micro():
        frames, stop, expanded = optimal(case, limit=1_000_000)
        result = check_trace(case, frames)
        if result.status != "solved" or stop != "solved":
            raise ValueError(f"uncertified optimum {case.id}")
        optimum = result.makespan
        default = by["oracle"][case.id]
        gaps = {}
        for name, attempts in sorted(by.items()):
            t = attempts[case.id]["makespan"]
            if t is not None and (t < optimum or (name == "oracle" and t != optimum)):
                raise ValueError("impossible exact result")
            if name != "oracle":
                gaps[name] = t - optimum if t is not None else None
        yield dict(
            instance_id=case.id,
            default_status=default["detail"] or default["status"],
            optimum=optimum,
            expanded=expanded,
            **gaps,
        )


def extra_exports(allrows):
    write("optima", exact_comparison(allrows["finish-micro"]))
    controls = {
        "finish-screen": "transit_portfolio",
        "finish-holdout": "transit_portfolio",
        "finish-geometry": "transit_portfolio",
        "finish-classic-pairs": "quick12",
        "finish-matching": "matching",
        "finish-witness": "transit",
        "finish-micro": "oracle",
        "dense": "transit",
        "reference": "transit",
        "xl": "transit_1200",
        "xxl": "transit_2000",
    }
    if "finish-dense" in allrows:
        controls["finish-dense"] = "transit_portfolio"
        controls["finish-residual"] = "transit_portfolio_1200"
        for label in ("dense", "residual"):
            rows = allrows["finish-" + label]
            by = index(rows)
            write(
                label + "-timed",
                (
                    dict(
                        instance_id=k,
                        **{
                            n: (d[k]["makespan"] if d[k]["status"] == "solved" else d[k]["status"])
                            for n, d in sorted(by.items())
                        },
                    )
                    for k in sorted(next(iter(by.values())))
                ),
            )
    write(
        "controls",
        (p for group, base in controls.items() for p in compare(group, allrows[group], base)),
    )
    write(
        "groups",
        (p for group, base in controls.items() for p in grouped_rows(group, allrows[group], base)),
    )
    write("horizon", horizon_diagnostics(allrows))
    witnesses = []
    for case, t in series():
        path = RESULTS / "finish-witness" / "instances" / (case.id + ".json")
        if digest(case.to_json()) != digest(read(path)):
            raise ValueError("witness and lab input differ")
        witnesses.append(
            dict(
                instance_id=case.id,
                targets=len(case.map.goals),
                holes=case.empty_cells,
                actual_density=case.actual_density,
                known_valid_T=t,
            )
        )
    write("witness", witnesses)
    # Portable per-case matrix. Non-solutions remain explicit in the table.
    for group in (
        "finish-holdout",
        "finish-geometry",
        "finish-witness",
        "finish-screen",
        "finish-micro",
    ):
        by = index(allrows[group])
        write(
            group[7:] + "-cases",
            (
                dict(
                    instance_id=k,
                    **{
                        n: (d[k]["makespan"] if d[k]["status"] == "solved" else d[k]["status"])
                        for n, d in sorted(by.items())
                    },
                )
                for k in sorted(next(iter(by.values())))
            ),
        )
    rows = []
    for group in ("finish-xl", "finish-xxl", "finish-xxl-light", "finish-xxl-repeat"):
        for r in allrows[group]:
            metrics = read(
                RESULTS / r["source"] / "metrics" / r["solver"] / (r["instance_id"] + ".json")
            )
            rows.append(
                dict(
                    series=group,
                    instance_id=r["instance_id"],
                    solver=r["solver"],
                    status=r["status"],
                    T=r["makespan"],
                    lower=r["bound"],
                    strict=r["strict"],
                    seconds=r["computation_time_s"],
                    peak_MiB=number(r["rss"] / 2**20) if r["rss"] else None,
                    wave_cells=metrics.get("wave_cells"),
                    search_ms=metrics.get("search_ms"),
                    hits=metrics.get("commit_hits"),
                    candidates=metrics.get("commit_candidates"),
                )
            )
    write("scale", rows)
    root = RESULTS / "diagnostic-xxl"
    with (root / "audit.csv").open() as stream:
        audit = list(csv.DictReader(stream))
    config = read(root / "settings.json")
    timed = index(allrows["finish-xxl"])
    expected = {(k, n) for k in timed["transit_2000"] for n in config["settings"]}
    if {(r["instance_id"], r["solver"]) for r in audit} != expected or len(audit) != len(expected):
        raise ValueError("incomplete XXL probe")
    for r in audit:
        k, n = r["instance_id"], r["solver"]
        src = read(root / k / (n + ".json"))
        ref = timed[n + "_2000"][k]
        repeated = index(allrows["finish-xxl-repeat"]).get(n + "_2000", {}).get(k)
        if (
            repeated
            and repeated["status"] != "timeout"
            and src["makespan"] != (repeated["makespan"] if repeated["status"] == "solved" else -1)
        ):
            raise ValueError("XXL repeat discrepancy")
        if r != {field: str(v) for field, v in src.items()} or (
            ref["status"] != "timeout"
            and src["makespan"] != (ref["makespan"] if ref["status"] == "solved" else -1)
        ):
            raise ValueError("XXL probe discrepancy")
    write("xxl-probe", audit)


def export():
    history = {}
    summaries = []
    ledger = defaultdict(list)
    archive_manifest = []
    for stage, name, cfg, ticks, n, _ in profiles():
        sources = ["general-v1-" + name] if name != "reserve" else ["finish-reserve"]
        if any(n.startswith("br_") for n in cfg["solvers"]):
            sources.append("finish-br-" + name)
        history[name] = (cfg, sources)
    for p in sorted(DIR.glob("*.json")):
        if p.stem.startswith("br-") or p.stem == "reserve":
            continue
        history["finish-" + p.stem] = (read(p), ["finish-" + p.stem])
    cases = {}
    allrows = {}
    for group, (cfg, sources) in history.items():
        group_rows = []
        for source in sources:
            rows, inputs, m = archive(source)
            if group in cases and inputs != cases[group]:
                raise ValueError("unmatched BR block")
            cases[group] = inputs
            group_rows.extend(rows)
            archive_manifest.append(
                dict(
                    group=group,
                    archive=source,
                    cases=len(inputs),
                    solvers=len(m["solvers"]),
                    attempts=len(rows),
                    workers=m["profile"]["workers"],
                    timeout=m["timeout_s"],
                    digest=m["configuration_digest"],
                    inputs_sha256=m["instance_set_sha256"],
                )
            )
            for s in m["solvers"]:
                ledger[s].append((source, len(inputs)))
        if set(cfg["solvers"]) != set(index(group_rows)):
            raise ValueError(f"missing strategy {group}")
        allrows[group] = group_rows
        summaries.extend(compare(group, group_rows, cfg.get("comparison_baseline", "phans")))
    if set(ledger) != set(REGISTRY):
        raise ValueError(f"missing solvers {set(REGISTRY) - set(ledger)}")
    if sum(len(allrows[k]) for k in history if not k.startswith("finish-")) != 9696:
        raise ValueError("incomplete general-v2")
    extra_exports(allrows)
    write("series", archive_manifest)
    write("summary", summaries)
    write(
        "registry",
        (
            dict(
                solver=s,
                attempts=sum(n for _, n in ledger[s]),
                series=" ".join(k for k, _ in ledger[s]),
            )
            for s in sorted(ledger)
        ),
    )
    timed = allrows["finish-screen"] + allrows["dense"]
    retry = allrows["finish-horizon"]
    residual = {
        r["instance_id"]
        for r in retry
        if r["solver"] == "transit_portfolio_1200" and r["status"] != "solved"
    }
    if "finish-dense" in cases:
        if cases["dense"] != cases["finish-dense"] or cases["finish-residual"] != {
            k: cases["dense"][k] for k in residual
        }:
            raise ValueError("hard-budget follow-up inputs differ")
        timed += allrows["finish-dense"]
        retry = retry + allrows["finish-residual"]
    detail, by = diagnostics("dense", timed, cases["dense"], residual)
    extra, rem = diagnostics("residual", retry, cases["dense"], residual)
    write("diagnostic", detail + extra)
    write(
        "matrix",
        (
            dict(instance_id=k, **{n: by[n][k]["makespan"] for n in SCREEN})
            for k in sorted(cases["dense"])
        ),
    )
    write(
        "residual",
        (
            dict(instance_id=k, **{n: rem[n][k]["makespan"] for n in SCREEN})
            for k in sorted(residual)
        ),
    )
    print(
        "Validated lab attempts", sum(map(len, allrows.values())), "registered names", len(ledger)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", nargs="*", help="check only the listed archive directories")
    args = parser.parse_args()
    if args.archives:
        for folder in args.archives:
            archive(folder)
    else:
        export()
