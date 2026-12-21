"""Validate the frozen measurements and recompute summary and paired statistics."""

from pathlib import Path
import csv
import json
import statistics as st

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "experiments/results"


def read(p):
    with p.open() as f:
        return list(csv.DictReader(f))


def write(name, rows):
    with (DATA / name).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def med(a):
    a = list(a)
    return round(st.median(a), 5) if a else None


inputs = {r["case"]: r for r in read(ROOT / "datasets/inputs.csv")}
spec = json.loads((ROOT / "experiments/configs/manifest.json").read_text())
attempts = read(DATA / "attempts.csv")
raw = {(r["case"], r["solver"]): r for r in attempts}
levels = list(spec["candidate"])
cases = {
    name: [k for k, v in inputs.items() if v["profile"] == name] for name in levels
}
configs = {
    p: json.loads((ROOT / "experiments/configs" / f"{p}.json").read_text())
    for p in levels
}
expected = {(k, s) for p in levels for k in cases[p] for s in configs[p]["solvers"]}
if set(raw) != expected or len(attempts) != len(expected):
    raise ValueError("Missing or duplicated result")


def method(k, name):
    profile = inputs[k]["profile"]
    if name == "ATP":
        return spec["candidate"][profile]
    if name in ("PHANS", "phans_time"):
        return "phans_time"
    return name + ("_2000" if profile in ("level384", "level512") else "_1200")


def get(key, name):
    return raw.get((key, method(key, name)))


def data(keys, name):
    return [row for key in keys if (row := get(key, name)) is not None]


def ok(r):
    return r["status"] == "solved"


def gap(r):
    return 100 * (int(r["makespan"]) / int(r["lb"]) - 1)


def compare(keys, other):
    common = [
        (a, raw[a["case"], method(a["case"], "transit")]) for a in data(keys, other)
    ]
    pairs = [(a, b) for a, b in common if ok(a) and ok(b)]
    delta = [100 * (int(b["makespan"]) / int(a["makespan"]) - 1) for a, b in pairs]
    return dict(
        other=other,
        observed=len(common),
        both=len(pairs),
        new=sum(ok(b) and not ok(a) for a, b in common),
        lost=sum(ok(a) and not ok(b) for a, b in common),
        shorter=sum(d < 0 for d in delta),
        equal=delta.count(0),
        longer=sum(d > 0 for d in delta),
        median_change_pct=med(delta),
        median_speedup=med(
            float(a["seconds"]) / float(b["seconds"])
            for a, b in pairs
            if float(b["seconds"]) > 0
        ),
    )


def stats(keys, solver):
    rows = data(keys, solver)
    good = [r for r in rows if ok(r)]
    return dict(
        n=len(rows),
        solved=len(good),
        timeouts=sum(r["status"] == "timeout" for r in rows),
        unsolved=sum(r["status"] == "unsolved" for r in rows),
        median_s=med(float(r["seconds"]) for r in good),
        gap_pct=med(gap(r) for r in good),
        tight=sum(gap(r) == 0 for r in good),
    )


if __name__ == "__main__":
    names = ["PHANS", "cpp", "transit", "transit_portfolio", "ATP"]
    groups = {**cases, "total": list(inputs)}
    table = [
        dict(profile=p, method=n, **stats(keys, n))
        for p, keys in groups.items()
        for n in names
        if data(keys, n)
    ]
    paired = [
        dict(profile=p, **compare(keys, n))
        for p, keys in groups.items()
        for n in names
        if n != "transit" and data(keys, n)
    ]
    write("summary.csv", table)
    write("paired.csv", paired)
