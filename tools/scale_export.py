"""Pack the frozen control-v2 inputs without running any planner."""

from base64 import b64encode
import csv
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from benchmark.checkpoints import file_hash
from benchmark.runner import ROOT
from lab.maps import CATALOG, generate
from tools.scale_control import profiles
from tools.scale_inputs import DATA, SUITE, moving_ai


def bitmap(grid, cells):
    bits = bytearray((grid.width * grid.height + 7) // 8)
    for x, y in cells:
        index = y * grid.width + x
        bits[index // 8] |= 1 << (index % 8)
    return b64encode(bits).decode("ascii")


def put(archive, name, data):
    # Stable timestamps keep identical input sets byte-reproducible.
    archive.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED, compresslevel=2)


def export():
    goals = json.loads((DATA / "goals.json").read_text())
    with (DATA / "inputs.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    planned = {
        (profile, name, seed, density)
        for _, profile, cfg, _, _, _ in profiles()
        for name in cfg["maps"]
        for seed in cfg["seeds"]
        for density in cfg["densities"]
    }
    preview = {}
    output = DATA.parent / "control-v2.zip"
    with TemporaryDirectory(dir=DATA.parent) as tmp:
        path = Path(tmp) / output.name
        with ZipFile(path, "w") as archive:
            for name in ("README.md", "goals.json", "inputs.csv"):
                put(archive, name, (DATA / name).read_bytes())
            put(
                archive,
                "benchmark/phans.lock.json",
                (ROOT / "benchmark/phans.lock.json").read_bytes(),
            )
            for profile in sorted(SUITE.parent.glob("*.json")):
                put(archive, profile.relative_to(ROOT).as_posix(), profile.read_bytes())
            for row in rows:
                name, seed, density = row["map"], int(row["seed"]), int(row["density_pct"])
                planned.remove((row["profile"], name, seed, density))
                grid = CATALOG[name]
                if name not in preview:
                    layout = (DATA / "maps" / (name + ".map")).read_text()
                    if moving_ai(grid) != layout or grid.goals != tuple(
                        map(tuple, goals[name]["goals"])
                    ):
                        raise ValueError(f"geometry drift: {name}")
                    put(archive, "maps/" + name + ".map", layout)
                    preview[name] = dict(
                        **goals[name], blocked=bitmap(grid, grid.walls), scenarios=[]
                    )
                    print(name, flush=True)
                case = generate(name, density, seed)
                data = json.dumps(case.to_json(), sort_keys=True, separators=(",", ":")).encode()
                if case.id != row["case"] or sha256(data).hexdigest() != row["sha256"]:
                    raise ValueError(f"scenario drift: {case.id}")
                put(archive, "instances/" + case.id + ".json", data)
                count = len(grid.goals)
                preview[name]["scenarios"].append(
                    dict(
                        seed=seed,
                        density=density,
                        bound=int(row["combined"]),
                        agents=len(case.starts),
                        vacancies=case.empty_cells,
                        targets=case.starts[:count],
                        occupied=bitmap(grid, case.starts[count:]),
                    )
                )
            if planned or preview.keys() != goals.keys():
                raise ValueError("incomplete scenario set")
            template = Path(__file__).with_suffix(".html").read_text()
            html = template.replace("__COUNT__", f"{len(rows):,}".replace(",", " ")).replace(
                "__DATA__", json.dumps(preview, separators=(",", ":"))
            )
            put(archive, "index.html", html)
        with ZipFile(path) as check:
            for row in rows:
                data = check.read("instances/" + row["case"] + ".json")
                if sha256(data).hexdigest() != row["sha256"]:
                    raise ValueError("corrupt archive")
        (DATA / "index.html").write_text(html)
        path.replace(output)
    print(f"{output} · {len(rows)} instances · SHA-256 {file_hash(output)}")


if __name__ == "__main__":
    export()
