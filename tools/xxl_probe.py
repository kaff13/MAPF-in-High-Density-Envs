"""Audit maximum-load single passes to the tick cap, independent of host timeouts."""

import csv
import json

from benchmark.checkpoints import CampaignLock, atomic_json, digest, file_hash
from benchmark.maps import Instance
from lab import _native
from lab.experiment import RESULTS
from lab.solvers import STRATEGIES
from lab.variants import FACTORIAL
from tools.native_screen import encode


def main():
    from build import _screen

    source = RESULTS / "finish-xxl"
    root = RESULTS / "diagnostic-xxl"
    manifest = json.loads((source / "run.json").read_text())
    policies = [*FACTORIAL, "transit_weight2", "tr_weight_det_ac", "tr_uniform"]
    settings = {n: STRATEGIES[n + "_2000"] for n in policies}
    info = dict(
        core=file_hash(_screen.__file__),
        types=file_hash(_native.__file__),
        settings=settings,
        config=manifest["configuration_digest"],
        driver=file_hash(__file__),
    )
    with CampaignLock(root / ".lock"):
        path = root / "settings.json"
        if path.exists() and json.loads(path.read_text()) != info:
            raise ValueError("incompatible archived probe")
        atomic_json(path, info)
        rows = []
        for key in manifest["instance_ids"]:
            data = json.loads((source / "instances" / (key + ".json")).read_text())
            checkpoint = source / "checkpoints" / "transit_2000" / (key + ".json")
            if json.loads(checkpoint.read_text())["instance_digest"] != digest(data):
                raise ValueError("changed XXL instance")
            args = encode(Instance.from_json(data))
            for name, cfg in settings.items():
                target = root / key / (name + ".json")
                if not target.exists():
                    options = _native.Options()
                    for option, value in cfg.items():
                        setattr(options, option, value)
                    result = _screen.run(*args, options)
                    atomic_json(target, dict(instance_id=key, solver=name, ticks=2000, **result))
                row = json.loads(target.read_text())
                print(key, name, row["makespan"], row["stop"], round(row["core_s"], 3), flush=True)
                rows.append(row)
        with (root / "audit.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    main()
