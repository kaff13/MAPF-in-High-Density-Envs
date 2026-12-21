"""Bundle the control rows for offline filtering without a local web server."""

from pathlib import Path
import json
import csv

ROOT = Path(__file__).resolve().parents[1]


def rows(p):
    with (ROOT / p).open() as f:
        return list(csv.DictReader(f))


def render():
    index = {r["case"]: r for r in rows("datasets/inputs.csv")}
    data = []
    for r in rows("experiments/results/attempts.csv"):
        c = index[r["case"]]
        name = r["solver"].removesuffix("_1200").removesuffix("_2000")
        data.append(
            [
                c["map"],
                c["density_pct"],
                c["seed"],
                name,
                r["status"],
                float(r["seconds"] or 0),
                int(r["makespan"]) if r["makespan"] else None,
                int(r["lb"]),
                r["detail"],
            ]
        )
    plots = json.loads((ROOT / "experiments/figures.json").read_text())
    template = (
        Path(__file__)
        .with_suffix(".html")
        .read_text()
        .replace(
            "__PLOTS__", json.dumps(plots, ensure_ascii=False).replace("<", "\\u003c")
        )
    )
    return template.replace(
        "__ROWS__",
        json.dumps(data, separators=(",", ":"), ensure_ascii=False).replace("<", "\\u003c"),
    )


if __name__ == "__main__":
    output = ROOT / "build/dashboard.html"
    output.parent.mkdir(exist_ok=True)
    output.write_text(render())
    print(output)
