"""Build the release figures from the same measurements as the summary tables."""

import csv
from collections import Counter
import json
from statistics import median

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.backends.backend_pdf import PdfPages
import numpy as np

from . import map_figures
from .analyze import ROOT, DATA, inputs, raw, get, data as records, ok as solved, read

OUT = ROOT / "docs/figures"


def successes(keys, method):
    return [r for r in records(keys, method) if solved(r)]


def pct(v, d=1):
    return (f"{v:.{d}f}".rstrip("0").rstrip(".") if d else str(round(v))).replace(
        ".", ","
    ) + "%"


def num(v):
    return str(v).replace(".", ",")


sizes = list(dict.fromkeys(int(v["width"]) for v in inputs.values()))
sizes.sort()
keys = {n: [k for k, v in inputs.items() if int(v["width"]) == n] for n in sizes}
scale = [k for k, v in inputs.items() if v["profile"] != "paper"]
paper = [k for k, v in inputs.items() if v["profile"] == "paper"]
square = sizes[2:]


def label(n):
    return str(n) + "×" + inputs[keys[n][0]]["height"]


assert (
    len(scale) == 960 and len(paper) == 320 and all(len(keys[n]) == 120 for n in square)
)
ink = "#122B42"
axis = "#334E64"
muted = "#536C81"
light = "#DDE6EB"
teal = "#007969"
blue = "#4059B5"
orange = "#BF4B1C"
yellow = "#F5B254"
pale = "#DCE4E9"
plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 15,
        "text.color": ink,
        "axes.labelcolor": ink,
        "xtick.color": axis,
        "ytick.color": axis,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.left": False,
        "axes.spines.bottom": False,
        "axes.axisbelow": True,
        "axes.labelpad": 11,
        "xtick.major.size": 0,
        "ytick.major.size": 0,
        "xtick.major.pad": 9,
        "ytick.major.pad": 9,
        "legend.frameon": False,
        "legend.fontsize": 15,
        "legend.handlelength": 1.4,
        "legend.handletextpad": 0.5,
        "pdf.fonttype": 42,
        "svg.hashsalt": "mapf-hd-transit",
        "axes.unicode_minus": False,
        "grid.color": light,
        "grid.linewidth": 0.95,
    }
)


def plot(w=12, h=5):
    return plt.subplots(figsize=(w, h))


def legend(ax, n, y=1.025, **kwargs):
    ax.legend(
        ncol=n, loc="lower center", bbox_to_anchor=(0.5, y), borderaxespad=0, **kwargs
    )


def target_count(n):
    (targets,) = {int(inputs[k]["targets"]) for k in keys[n]}
    return targets


def scale_tick(n):
    t = target_count(n)
    noun = "цели" if 2 <= t % 10 <= 4 and not 12 <= t % 100 <= 14 else "целей"
    return f"{label(n)}\n{t} {noun}"


def success_rate():
    """Equal-weight groups from the scaling experiment, excluding the paper maps."""
    fig, ax = plot(13.2, 5.9)
    ticks = []
    table = []
    for n in square:
        targets = target_count(n)
        ticks.append(scale_tick(n))
        for method in ["transit", "cpp", "phans_time"]:
            runs = records(keys[n], method)
            if not runs:
                continue
            assert len(runs) == len(keys[n])
            count = sum(map(solved, runs))
            table.append(
                dict(
                    size=label(n),
                    targets=targets,
                    method=method,
                    solved=count,
                    n=len(runs),
                    percent=100 * count / len(runs),
                )
            )
    for method, name, color, marker, style, size in [
        ("transit", "Transit", teal, "o", "-", 10),
        ("cpp", "C++ Base", blue, "s", "--", 15),
        ("phans_time", "PHANS Time (только 48×48)", orange, "D", "none", 10),
    ]:
        values = {r["size"]: r["percent"] for r in table if r["method"] == method}
        rates = [values.get(label(n), np.nan) for n in square]
        ax.plot(
            range(len(square)),
            rates,
            marker=marker,
            markersize=size,
            color=color,
            linestyle=style,
            lw=3.5,
            label=name,
            markeredgewidth=1.6,
            markeredgecolor="white",
            zorder=4 if method == "transit" else 3,
        )
        for i, rate in enumerate(rates):
            if np.isnan(rate):
                continue
            if rate in (0, 100) and i and rates[i - 1] == rate:
                continue
            if rate == 100 and method == "cpp":
                continue
            offset = (0, 12)
            if method == "cpp" and rate > 80:
                offset = (-24, -23)
            elif method == "cpp" and rate > 0:
                offset = (39, 7)
            elif method == "transit" and rate < 50:
                offset = (0, -23)
            ax.annotate(
                pct(rate),
                (i, rate),
                xytext=offset,
                textcoords="offset points",
                ha="center",
                weight="bold",
                color=ink if i == 0 and rate == 100 else color,
                fontsize=15,
            )
    ax.set_xticks(range(len(square)), ticks, fontsize=14, linespacing=1.55)
    ax.set_xlim(-0.4, len(square) - 0.6)
    ax.set_yticks(range(0, 101, 20))
    ax.set_ylim(-4, 113)
    ax.grid(axis="y")
    ax.set_ylabel("Доля решённых задач за 15 с, %")
    legend(ax, 3, 1.01, handlelength=2.2)
    return fig, table


def add_solved_counts(ax, data):
    ax.text(
        -0.50,
        -0.14,
        "Решено",
        transform=ax.get_xaxis_transform(),
        ha="right",
        va="center",
        fontsize=13,
        color=muted,
    )
    for j, (m, title, color) in enumerate(
        [("transit", "Transit", teal), ("cpp", "C++ Base", blue)]
    ):
        y = -0.245 - j * 0.083
        ax.text(
            -0.50,
            y,
            title,
            transform=ax.get_xaxis_transform(),
            ha="right",
            va="center",
            color=color,
            fontsize=13,
            weight="bold",
        )
        for i, r in enumerate(d for d in data if d["method"] == m):
            ax.text(
                i,
                y,
                f"{r['solved']}/{r['attempts']}",
                transform=ax.get_xaxis_transform(),
                ha="center",
                va="center",
                color=color if r["solved"] else muted,
                fontsize=13,
            )
    ax.plot(
        [0, 1], [-0.194] * 2, transform=ax.transAxes, clip_on=False, color=light, lw=1
    )
    legend(ax, 2, 1.015, handlelength=2.2)


def draw_medians(ax, column, measure, annotate, data):
    x = np.arange(len(square))
    for method, name, color, marker, style in [
        ("transit", "Transit", teal, "o", "-"),
        ("cpp", "C++ Base", blue, "s", "--"),
    ]:
        values = []
        for i, n in enumerate(square):
            runs = records(keys[n], method)
            assert len(runs) == 120
            valid = [measure(r) for r in runs if solved(r)]
            t = median(valid) if valid else None
            values.append(t if t is not None else np.nan)
            data.append(
                dict(
                    size=label(n),
                    targets=target_count(n),
                    method=method,
                    solved=len(valid),
                    attempts=len(runs),
                    **{column: t},
                )
            )
            if t is not None:
                annotate(ax, i, t, method, color)
        ax.plot(
            x,
            values,
            color=color,
            marker=marker,
            markersize=11,
            markeredgecolor="white",
            markeredgewidth=1.6,
            linestyle=style,
            lw=3.5,
            label=name,
        )
    ax.set_xlim(-0.4, len(square) - 0.6)
    ax.set_xticks(x, [scale_tick(n) for n in square], fontsize=14, linespacing=1.55)
    ax.grid(axis="y")
    add_solved_counts(ax, data)


def annotate_time(ax, i, t, method, color):
    precision = 3 if t < 0.1 else 2
    txt = num(f"{t:.{precision}f}")
    ax.annotate(
        txt,
        (i, t),
        xytext=(0, -24 if method == "transit" else (21 if t >= 10 else 14)),
        textcoords="offset points",
        ha="center",
        color=color,
        fontsize=15,
        weight="bold",
    )


def computation_time():
    """Median planning time conditional on success, in seconds."""
    fig, ax = plot(13.2, 6.1)
    data = []
    draw_medians(
        ax, "median_seconds", lambda r: float(r["seconds"]), annotate_time, data
    )
    ax.set_yscale("log")
    yticks = [0.01, 0.03, 0.1, 0.3, 1, 3, 10]
    ax.set_yticks(yticks, [num(v) for v in yticks])
    ax.minorticks_off()
    ax.set_ylim(0.009, 27)
    ax.set_ylabel("Медиана времени решения, с (лог. шкала)")
    ax.axhline(15, color=muted, lw=1.5, linestyle=(0, (4, 4)), zorder=0)
    ax.text(
        0.01,
        15.9,
        "Лимит 15 с",
        transform=ax.get_yaxis_transform(),
        va="bottom",
        color=muted,
        fontsize=13,
    )
    return fig, data


def makespan_gap():
    """Compute each plan's ratio before taking the median over solved cases."""
    fig, ax = plot(13.2, 6.1)
    data = []

    def ratio(row):
        t, lb = int(row["makespan"]), int(row["lb"])
        if not t >= lb > 0:
            raise ValueError(f"Invalid lower bound for {row['case']}")
        return 100 * (t - lb) / lb

    def annotate(ax, i, value, method, color):
        # Keep labels clear of steep segments and the lower-bound line.
        offset = {
            ("cpp", 72): (16, 17),
            ("cpp", 192): (39, 7),
            ("transit", 48): (-7, -28),
            ("transit", 384): (0, 15),
            ("transit", 512): (-51, 6),
        }.get((method, square[i]), (0, 17 if method == "cpp" else -24))
        ax.annotate(
            num(f"+{value:.1f}%"),
            (i, value),
            xytext=offset,
            textcoords="offset points",
            ha="center",
            color=color,
            fontsize=15,
            weight="bold",
        )

    draw_medians(ax, "median_gap_pct", ratio, annotate, data)
    ax.set_ylim(-2, 44.5)
    ticks = list(range(0, 41, 5))
    ax.set_yticks(ticks, [f"{v}%" for v in ticks])
    ax.set_ylabel("Медианное превышение makespan над LB")
    ax.axhline(0, color=muted, lw=1.5, linestyle=(0, (4, 4)), zorder=1)
    ax.text(
        0.01,
        0.6,
        "Нижняя граница",
        transform=ax.get_yaxis_transform(),
        va="bottom",
        color=muted,
        fontsize=13,
    )
    return fig, data


def makespan_phans():
    """Original PHANS (300 ticks), paired by case with Transit."""
    data = []
    for k in paper:
        a, b = raw[k, "phans"], get(k, "transit")
        if solved(a) and solved(b):
            x, y = int(a["makespan"]), int(b["makespan"])
            data.append(
                dict(
                    case=k,
                    phans=x,
                    transit=y,
                    delta_ticks=y - x,
                    change_pct=100 * (y / x - 1),
                )
            )
    fig, ax = plot(8.65, 7.85)
    ax.set_aspect("equal")
    freq = Counter((d["phans"], d["transit"]) for d in data)
    limit = 10 * int(np.ceil((max(max(p) for p in freq) + 3) / 10))
    ax.plot([0, limit], [0, limit], lw=1.7, color=muted, ls=(0, (4, 3)), zorder=1)
    for sign, color, title in [
        (-1, teal, "Transit короче"),
        (0, muted, "Равны"),
        (1, orange, "Transit длиннее"),
    ]:
        group = [p for p in freq if np.sign(p[1] - p[0]) == sign]
        total = sum(freq[p] for p in group)
        ax.scatter(
            *zip(*group),
            s=[54 * np.sqrt(freq[p]) for p in group],
            color=color,
            alpha=0.86,
            edgecolors="white",
            linewidths=0.65,
            zorder=2,
        )
        ax.scatter([], [], s=90, color=color, label=f"{title} · {total}")
    ax.set(
        xlim=(0, limit),
        ylim=(0, limit),
        xlabel="Makespan PHANS, такты",
        ylabel="Makespan Transit, такты",
    )
    ax.grid()
    legend(
        ax,
        3,
        1.022,
        fontsize=13.2,
        columnspacing=1.25,
        handletextpad=0.3,
        handlelength=1,
    )
    return fig, data


def density():
    fig, axes = plt.subplots(1, 2, figsize=(11.8, 3.42), gridspec_kw={"wspace": 0.09})
    data = []
    cmap = LinearSegmentedColormap.from_list("heat", ["#F7D1B7", "#F1F4F4", teal])
    for j, (kind, desc) in enumerate([("posts", "Колонны"), ("racks", "Стеллажи")]):
        ax = axes[j]
        a = np.zeros((3, 3))
        for i, n in enumerate(square[-3:]):
            for k, d in enumerate([75, 90, 95]):
                group = [
                    key
                    for key in keys[n]
                    if kind in key and int(inputs[key]["density_pct"]) == d
                ]
                assert len(group) == 20
                cnt = len(successes(group, "transit"))
                a[i, k] = cnt * 5
                data.append(
                    dict(
                        family=kind,
                        size=label(n),
                        density=d,
                        solved=cnt,
                        total=len(group),
                    )
                )
        ax.imshow(a, cmap=cmap, vmin=0, vmax=100, aspect="auto")
        ax.set_xticks(range(3), ["75%", "90%", "95%"])
        ax.xaxis.tick_top()
        ax.set_yticks(range(3), list(map(label, square[-3:])) if j == 0 else [""] * 3)
        ax.set_title(desc, size=17, weight="bold", pad=14)
        ax.set_xlabel("Плотность агентов")
        ax.xaxis.set_label_position("top")
        for (i, k), v in np.ndenumerate(a):
            ax.text(
                k,
                i,
                f"{int(v)}%",
                color="white" if v >= 80 else ink,
                ha="center",
                va="center",
                weight="bold",
                fontsize=18,
            )
        for line in [0.5, 1.5]:
            ax.axhline(line, color="white", lw=3)
            ax.axvline(line, color="white", lw=3)
    axes[0].set_ylabel("Transit · решено за 15 с")
    return fig, data


def ablation():
    fig, ax = plot(9.8, 4.0)
    data = []
    pilot = read(DATA / "traffic.csv")
    methods = ["aisle", "aisle_lanes", "aisle_flow", "transit"]
    assert (
        len(
            {
                frozenset(r["instance_id"] for r in pilot if r["solver"] == n)
                for n in methods
            }
        )
        == 1
    )
    for i, n in enumerate(methods):
        group = [r for r in pilot if r["solver"] == n]
        total = len(group)
        cnt = sum(map(solved, group))
        ax.barh(i, cnt, height=0.58, color=[muted, blue, blue, teal][i])
        ax.text(
            cnt + 0.19, i, f"{cnt} из {total}", va="center", weight="bold", fontsize=16
        )
        data.append(dict(method=n, solved=cnt, total=total))
    ax.set_yticks(
        range(4),
        [
            "Без обоих механизмов",
            "Только полосы",
            "Только подвод пустот",
            "Оба механизма",
        ],
    )
    ax.invert_yaxis()
    ax.set_xlim(0, 12)
    ax.set_xticks(range(0, 13, 2))
    ax.grid(axis="x")
    ax.set_xlabel("Решено в пилотной серии за 300 тактов и 15 с")
    return fig, data


def build():
    plots = {
        "success-rate": success_rate,
        "computation-time": computation_time,
        "makespan-comparison": makespan_phans,
        "makespan-gap": makespan_gap,
        "density": density,
        "ablation": ablation,
        "maps": map_figures.layouts,
        "occupancy": map_figures.density,
    }
    tables = ROOT / "build" / "plot-data"
    tables.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(exist_ok=True)
    titles = json.loads((ROOT / "experiments/figures.json").read_text())
    if titles.keys() != plots.keys():
        raise ValueError("Figure list does not match the dashboard")
    with PdfPages(
        ROOT / "build/results.pdf",
        metadata={"CreationDate": None, "Title": "Transit · MAPF-HD"},
    ) as book:
        for name, title in titles.items():
            fig, rows = plots[name]()
            if rows:
                with (tables / f"{name}.csv").open(
                    "w", newline="", encoding="utf-8"
                ) as stream:
                    writer = csv.DictWriter(
                        stream, fieldnames=list(rows[0]), lineterminator="\n"
                    )
                    writer.writeheader()
                    writer.writerows(rows)
            svg = OUT / f"{name}.svg"
            fig.savefig(
                svg,
                bbox_inches="tight",
                pad_inches=0.115,
                facecolor="white",
                metadata={"Date": None, "Title": title},
            )
            # Matplotlib adds trailing spaces to multiline path coordinates.
            svg.write_text(
                "".join(line.rstrip() + "\n" for line in svg.read_text().splitlines())
            )
            # Top ticks, legends and subplot titles can extend beyond the figure.
            # Position the PDF heading above the full measured chart, in inches.
            fig.canvas.draw()
            box = fig.get_tightbbox(fig.canvas.get_renderer())
            fig.text(
                (box.x0 + box.width / 2) / fig.get_figwidth(),
                (box.y1 + 0.18) / fig.get_figheight(),
                title,
                va="bottom",
                ha="center",
                fontsize=18,
                weight="bold",
            )
            book.savefig(fig, bbox_inches="tight", pad_inches=0.15, facecolor="white")
            plt.close(fig)


if __name__ == "__main__":
    build()
