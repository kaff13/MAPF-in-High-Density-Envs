"""Run from the repository root with python -m docs.mapf_hd_audit.

Write one record per case to stdout. Validate each claimed optimal trace and
independently recompute its lower bound. No solver or benchmark is started.
"""
import csv
import json
import sys
from collections import deque
from pathlib import Path
from statistics import median

from benchmark.checkpoints import digest
from benchmark.maps import Instance
from benchmark.replay import load_plan
from benchmark.validation import check_trace
from tools.paired import interval

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    with path.open(encoding="utf-8") as file:
        return list(csv.DictReader(file))


def certificate(case):
    """BFS from each moving target to its nearest initial hole and its goal."""
    occupied = set(case.starts)
    best = 0
    for start, goal in zip(case.starts, case.map.goals):
        if start == goal:
            continue
        seen = {start}
        queue = deque([(start, 0)])
        hole = length = None
        while queue:
            cell, distance = queue.popleft()
            if cell not in occupied and hole is None:
                hole = distance
            if cell == goal:
                length = distance
            if hole is not None and length is not None:
                best = max(best, length + hole - 1)
                break
            x, y = cell
            for v in ((x+1, y), (x-1, y), (x, y+1), (x, y-1)):
                if v not in seen and case.map.is_free(v):
                    seen.add(v)
                    queue.append((v, distance+1))
        else:
            raise ValueError(case.id)
    return best


def verify(root, row, meta, ticks):
    key = row["instance_id"]
    obj = json.loads((root / "instances" / (key + ".json")).read_text())
    if digest(obj) != meta["sha256"] or obj["id"] != key:
        raise ValueError(f"{key} input mismatch")
    case = Instance.from_json(obj)
    plan = load_plan(root / row["plan_path"])
    check = check_trace(case, plan["frames"])
    if (check.status != "solved" or check.makespan != ticks or certificate(case) != ticks
            or plan["solver"] != row["solver"] or plan["instance_id"] != key):
        raise ValueError(f"{key} certificate failed")


def records(profile):
    root = ROOT / "benchmark-results" / ("general-v1-" + profile)
    meta = {r["case"]: r for r in read(ROOT / "docs/results/general-inputs.csv")
            if r["profile"] == profile and r["selection"] == "selected"}
    rows = {}
    for r in read(root / "results.csv"):
        key = r["instance_id"], r["solver"].removesuffix("_1200")
        if key in rows or float(r["timeout_s"]) != 15 or key[0] not in meta:
            raise ValueError(key)
        rows[key] = r
    for key, info in sorted(meta.items()):
        lb = int(info["first_move"])
        out = dict(profile=profile, case=key, density=info["density_pct"],
                   agents=info["agents"], targets=info["targets"], lb=lb)
        for solver in ("phans", "cpp", "transit", "transit_weight2", "transit_portfolio"):
            if solver == "phans" and profile == "xl":
                out[solver] = out[solver + "_s"] = ""
                continue
            row = rows[key, solver]
            status = row["status"]
            t = int(row["makespan"]) if status == "solved" else 0
            if status in ("invalid", "crash") or (status == "solved" and t < lb):
                raise ValueError((key, solver))
            out[solver] = t or status
            out[solver + "_s"] = row["computation_time_s"]
        candidate = "transit_portfolio"
        t = out[candidate] if isinstance(out[candidate], int) else 0
        if t == lb:
            verify(root, rows[key, candidate], info, t)
        out["certified_optimum"] = int(t == lb)
        out["portfolio_over_lb"] = round(t / lb, 6) if t else ""
        yield out


def summary(label, data):
    p = "transit_portfolio"
    solved = [r for r in data if isinstance(r[p], int)]
    print(label, len(solved), "/", len(data), "optimal", sum(r["certified_optimum"] for r in data),
          "within 5%", sum(100*r[p] <= 105*r["lb"] for r in solved),
          "median T/LB", round(median(r[p]/r["lb"] for r in solved), 4), file=sys.stderr)
    for s in ("phans", "cpp", "transit", "transit_weight2"):
        if not data[0][s]:
            continue
        pairs = [r for r in solved if isinstance(r[s], int)]
        print(" vs", s, "solved", sum(isinstance(r[s], int) for r in data),
              "common", len(pairs), end=" ", file=sys.stderr)
        if pairs:
            changes = [(r["case"].rsplit("-s", 1)[1], 100*(r[p]-r[s])/r[s]) for r in pairs]
            print("short/tie/long", sum(r[p] < r[s] for r in pairs),
                  sum(r[p] == r[s] for r in pairs), sum(r[p] > r[s] for r in pairs),
                  "delta %", round(median(x for _, x in changes), 2),
                  "CI", tuple(None if x is None else round(x, 2) for x in interval(changes)),
                  "speedup", round(median(float(r[s+"_s"])/float(r[p+"_s"]) for r in pairs), 2),
                  end="", file=sys.stderr)
        print(file=sys.stderr)


def main():
    data = [r for profile in ("reference", "dense", "xl") for r in records(profile)]
    writer = csv.DictWriter(sys.stdout, fieldnames=data[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(data)
    for profile in ("reference", "dense", "xl"):
        group = [r for r in data if r["profile"] == profile]
        summary(profile, group)
        if profile == "reference":
            for label, prefixes in (("14x7", ("toyota-env1", "toyota-env2")),
                                    ("35x21", ("toyota-env3", "toyota-env4"))):
                subset = [r for r in group if r["case"].startswith(prefixes)]
                summary(label, subset)
                summary(label+" 90/95", [r for r in subset if int(r["density"]) >= 90])
        else:
            for d in ("75", "90", "95"):
                summary(profile+" "+d, [r for r in group if r["density"] == d])


if __name__ == "__main__":
    main()
