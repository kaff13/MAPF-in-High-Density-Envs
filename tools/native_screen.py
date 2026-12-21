"""Diagnostic C++ sweep. Each attempt audits the entire trace without serializing it.

Build with make -f tools/screen.mk screen. These runs have a hard tick cap only.
They must never be treated as 15-second lab results.
"""

import argparse
import csv
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from benchmark.checkpoints import CampaignLock, atomic_json, digest, file_hash
from benchmark.maps import Instance
from lab import _native
from lab.experiment import RESULTS
from lab.solvers import STRATEGIES
from tools.finish import SCREEN

ROOT = Path(__file__).resolve().parents[1]


def inputs(track):
    dense = RESULTS / "general-v1-dense"
    with (dense / "results.csv").open() as stream:
        ids = sorted({row["instance_id"] for row in csv.DictReader(stream)})
    if len(ids) != 180:
        raise ValueError("incomplete Dense")
    if track == "residual":
        with (RESULTS / "finish-horizon/results.csv").open() as stream:
            ids = sorted(row["instance_id"] for row in csv.DictReader(stream)
                         if row["solver"] == "transit_portfolio_1200" and row["status"] == "unsolved")
        if len(ids) != 14:
            raise ValueError("unexpected horizon selection")
    for identifier in ids:
        data = json.loads((dense / "instances" / (identifier + ".json")).read_text())
        frozen = dense / "checkpoints/transit_portfolio" / (identifier + ".json")
        if digest(data) != json.loads(frozen.read_text())["instance_digest"]:
            raise ValueError("input drift")
        yield Instance.from_json(data)


def encode(case):
    h = case.map.height
    def cells(points):
        return [x * h + y for x, y in points]
    return (case.map.width, h, cells(sorted(case.map.walls)), cells(case.starts), cells(case.map.goals))


def run(track, workers):
    from build import _screen
    ticks = {"dense":300, "residual":1200}[track]
    settings = {n: STRATEGIES[n] | {"ticks":ticks} for n in SCREEN}
    options={}
    for n, cfg in settings.items():
        opt = _native.Options()
        for k, v in cfg.items():
            setattr(opt,k,v)
        options[n] = opt
    cases = list(inputs(track))
    root = RESULTS / ("diagnostic-"+track)
    info = dict(ticks=ticks, workers=workers, settings=settings,
                inputs={c.id:digest(c.to_json()) for c in cases},
                core=file_hash(_screen.__file__), types=file_hash(_native.__file__),
                driver=file_hash(__file__))
    with CampaignLock(root / ".lock"), ThreadPoolExecutor(max_workers=workers) as pool:
        manifest = root / "settings.json"
        if manifest.exists() and json.loads(manifest.read_text()) != info:
            raise ValueError("different binary, settings or input")
        atomic_json(manifest, info)
        rows=[]
        for i, case in enumerate(cases,1):
            path = root / (case.id+".json")
            if not path.exists():
                args = encode(case)
                def attempt(name):
                    return dict(instance_id=case.id,solver=name,ticks=ticks,
                                **_screen.run(*args, options[name]))
                atomic_json(path, list(pool.map(attempt, settings)))
            batch=json.loads(path.read_text())
            if [r["solver"] for r in batch]!=list(settings) or any(r["instance_id"]!=case.id or r["ticks"]!=ticks for r in batch):
                raise ValueError("inconsistent diagnostic checkpoint")
            rows.extend(batch)
            print(f"{track} {i}/{len(cases)} {case.id} {sum(r['makespan']>=0 for r in batch)}/{len(batch)}", flush=True)
        tmp = root / "audit.pending"
        with tmp.open("w", newline="") as stream:
            writer=csv.DictWriter(stream,fieldnames=rows[0].keys(),lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        tmp.replace(root/"audit.csv")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers",type=int,default=3)
    parser.add_argument("tracks",choices=["dense","residual"],nargs="+")
    args=parser.parse_args()
    for name in args.tracks:
        run(name,args.workers)
