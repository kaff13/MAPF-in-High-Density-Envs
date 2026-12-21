"""Rebuild the offline cross-branch comparison with python -m tools.archive_15s."""

import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from benchmark.__main__ import instance_set_hash
from benchmark.maps import make_instance
from benchmark.reports import read_results, validate_results
from benchmark.runner import PHANS_COMMIT, ROOT

REPORTS = (
    ("65f71d46c4f181a3bf88e83be713193673e44909", "engineering", "engineering"),
    ("8a6257b6d9cf6c922bb28215ac1c09159bc7c789", "blocker_window", "window4"),
    ("2e37f76b676e3892db86a527513d1c9fcd1cbd43", "execution_commit", "h2"),
    ("2e37f76b676e3892db86a527513d1c9fcd1cbd43", "execution_commit", "h4"),
    ("eccbff2a99976b190ae2e5c71dbae68d14156b6a", "detour", "detour"),
    ("87c2646d379b1733498542f71a5802b81bfa17be", "route_potential", "potential2"),
)


def read_git(path):
    return subprocess.check_output(["git", "show", path], cwd=ROOT)


def collect():
    cases = {}
    for name in ("toyota-env1", "toyota-env2", "toyota-env3", "toyota-env4",
                 "pillars-70x42", "aisles-100x60"):
        for density in (50, 75, 90, 95):
            for seed in range(100, 110):
                case = make_instance(name, density, seed)
                cases[case.id] = case
    checksum = instance_set_hash(cases[key] for key in sorted(cases))
    data = {key: {} for key in cases}
    baseline = {}
    with TemporaryDirectory() as tmp:
        csv_path = Path(tmp) / "results.csv"
        for commit, idea, candidate in REPORTS:
            prefix = f"{commit}:research/{idea}/reports/{candidate}/"
            manifest = json.loads(read_git(prefix + "run.json"))
            if (manifest["instance_set_sha256"] != checksum
                    or manifest["phans_commit"] != PHANS_COMMIT
                    or manifest["comparison_baseline"] != "phans"
                    or set(manifest["solvers"]) != {"phans", candidate}
                    or sorted(manifest["instance_ids"]) != sorted(cases)):
                raise ValueError(f"Incompatible report: {candidate}")
            csv_path.write_bytes(read_git(prefix + "results.csv"))
            rows = read_results(csv_path)
            validate_results(rows, manifest)
            for row in rows:
                key, name = row["instance_id"], row["solver"]
                case = cases[key]
                if (row["timeout_s"] != 15 or row["map"] != case.map.id
                        or row["density_pct"] != case.density or int(row["seed"]) != case.seed
                        or row["status"] not in ("solved", "timeout")):
                    raise ValueError(f"Unexpected result: {name} {key}")
                if name == "phans" and baseline.setdefault(key, row) != row:
                    raise ValueError(f"Conflicting baseline: {key}")
                data[key][name] = ([row["computation_time_s"], row["makespan"]]
                                   if row["status"] == "solved" else None)
    return data


def main():
    data = collect()
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    output = ROOT / "benchmark-results" / "archive-15s.html"
    output.parent.mkdir(exist_ok=True)
    payload = json.dumps(data, separators=(",", ":")).replace("<", r"\u003c")
    output.write_text(template.replace("/*DATA*/{}", payload), encoding="utf-8")
    print(output)
    for name in ("phans", *(entry[2] for entry in REPORTS)):
        solved = [key for key, row in data.items() if row[name]]
        extra = [key for key in solved if not data[key]["engineering"]]
        print(f"{name}: {len(solved)}/{len(data)}, additional over engineering: {extra}")


if __name__ == "__main__":
    main()
