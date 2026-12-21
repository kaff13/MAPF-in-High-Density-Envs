"""Reproduce the 40 Dense Portfolio retries from the frozen general-v1 inputs."""

import csv
import json
from pathlib import Path
from benchmark.checkpoints import digest
from lab.experiment import RESULTS, run


def main():
    dense = RESULTS / "general-v1-dense"
    with (dense / "results.csv").open() as f:
        rows = list(csv.DictReader(f))
    ids = sorted(
        r["instance_id"]
        for r in rows
        if r["solver"] == "transit_portfolio" and r["detail"] == "tick_limit"
    )
    assert len(set(ids)) == len(ids) == 40
    root = RESULTS / "finish-horizon"
    profile = Path("presets/finish/horizon.json")
    cfg = json.loads(profile.read_text())
    assert [Path(f).stem for f in cfg["instances"]] == ids
    for case in ids:
        path = dense / "instances" / f"{case}.json"
        meta = json.loads(
            (dense / "checkpoints" / "transit_portfolio" / f"{case}.json").read_text()
        )
        assert digest(json.loads(path.read_text())) == meta["instance_digest"]
    run(profile, root)


if __name__ == "__main__":
    main()
