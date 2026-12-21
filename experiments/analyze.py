"""Recompute the control tables and talk figures from recorded attempts."""

from pathlib import Path
import csv
import json
import statistics as st
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.lines import Line2D
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "figures"
OUT.mkdir(exist_ok=True)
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
labels = ["Статья"] + [a[5:] for a in levels[1:]]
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
    if name == "PHANS":
        return "phans_time"
    return name + ("_2000" if profile in ("level384", "level512") else "_1200")


def data(keys, name):
    return [raw[k, method(k, name)] for k in keys if (k, method(k, name)) in raw]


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
print([r for r in table if r["profile"] == "total"])
print(paired[-4:])

ink = "#102840"
muted = "#455f76"
teal = "#007f72"
blue = "#4565c5"
orange = "#cb541d"
gray = "#dce6ea"
pale = "#f0f5f8"
plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 14,
        "text.color": ink,
        "axes.labelcolor": ink,
        "xtick.color": muted,
        "ytick.color": muted,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.left": False,
        "axes.spines.bottom": False,
        "axes.axisbelow": True,
        "axes.grid": False,
        "xtick.major.size": 0,
        "ytick.major.size": 0,
        "xtick.major.pad": 9,
        "ytick.major.pad": 9,
        "pdf.fonttype": 42,
        "svg.hashsalt": "transit",
    }
)
book = PdfPages(OUT / "Transit.pdf")


def frame(number, title, sub, foot, box=(0.085, 0.185, 0.87, 0.54)):
    global fig, base
    base = (
        f"{number:02d}-"
        + [
            "coverage",
            "gap",
            "runtime",
            "paired",
            "density",
            "ablation",
            "limits",
            "finalists",
        ][number - 1]
    )
    fig = plt.figure(figsize=(14, 7.875))
    fig.text(
        0.052, 0.93, "MAPF-HD    /    TRANSIT", fontsize=12, weight="bold", color=teal
    )
    fig.text(
        0.95,
        0.93,
        f"{'ПИЛОТ' if number == 6 else 'CONTROL V2'}     /     {number:02d}",
        size=12,
        color=muted,
        ha="right",
    )
    fig.text(0.05, 0.836, title, fontsize=26, weight="bold")
    fig.text(0.052, 0.777, sub, color=muted, size=14)
    fig.add_artist(Line2D([0.05, 0.95], [0.102, 0.102], color=gray, lw=1))
    fig.text(0.052, 0.045, foot, fontsize=12, color=muted)
    return fig.add_axes(box) if box else None


def save():
    for ext in ["png", "svg", "pdf"]:
        fig.savefig(OUT / (base + "." + ext), dpi=180, facecolor="white")
    book.savefig(fig)
    plt.close(fig)


def line_grid(ax):
    ax.grid(axis="y", color=gray)
    ax.set_xticks(range(len(labels)), labels)
    ax.set_xlim(-0.35, 8.35)


def badge(x, y, label, color=teal):
    fig.text(x, y, label, color=color, weight="bold", fontsize=16)


def series(name, key):
    return [
        stats(cases[p], name)[key] if data(cases[p], name) else None for p in levels
    ]


def legend(ax):
    ax.legend(
        frameon=False,
        ncol=3,
        loc="lower left",
        bbox_to_anchor=(0, 1.015),
        borderaxespad=0,
        fontsize=13,
    )


colors = [
    ("PHANS", "PHANS Time", orange, "s"),
    ("cpp", "C++ Base", blue, "D"),
    ("transit", "Transit", teal, "o"),
]
ax = frame(
    1,
    "Масштабируемость при бюджете 15 секунд",
    "Доля решённых задач, %     /     по горизонтали — сторона квадратной карты в клетках",
    "Статья — 320 входов. Далее по 120 на размер. После 48×48 прогоны PHANS прекращены.",
    (0.092, 0.18, 0.81, 0.48),
)
line_grid(ax)
for i, (n, title, c, m) in enumerate(colors):
    values = [
        100 * s / t if t else np.nan
        for s, t in zip(series(n, "solved"), series(n, "n"))
    ]
    ax.plot(
        range(9),
        values,
        lw=3.1,
        marker=m,
        ms=10 if i != 1 else 12,
        linestyle=["--", "-", "-"][i],
        mec="white",
        color=c,
        label=title,
    )
ax.set_ylim(-5, 110)
ax.set_yticks(range(0, 101, 20))
legend(ax)
ax.text(6.78, 82, "95%", ha="center", color=teal, weight="bold")
ax.text(8.15, 28, "28,3%", color=teal, weight="bold", va="center")
ax.text(1.15, 5, "0 / 120", color=orange, weight="bold")
save()
ax = frame(
    2,
    "Длина плана относительно нижней границы",
    "Превышение LB, %     /     медиана и центральные 50% решений каждого метода",
    "Только решённые входы. Под размером — число успехов Transit. На 512×512 решены 34 из 120 задач.",
    (0.093, 0.20, 0.86, 0.46),
)
line_grid(ax)
for idx, (n, title, c, m) in enumerate(colors[1:]):
    for i, keys in enumerate(cases.values()):
        vals = [gap(r) for r in data(keys, n) if ok(r)]
        if not vals:
            continue
        lo, mid, hi = np.percentile(vals, [25, 50, 75])
        x = i + (-0.115 if idx == 0 else 0.115)
        ax.plot([x, x], [lo, hi], lw=9, color=c, alpha=0.32, solid_capstyle="round")
        ax.plot(
            x,
            mid,
            marker=m,
            ms=9,
            color=c,
            mec="white",
            label=title if i == 0 else None,
        )
ax.set_xticks(
    range(9), [f"{s}\n{n}" for s, n in zip(labels, series("transit", "solved"))]
)
ax.set_ylim(bottom=-4)
legend(ax)
save()
ax = frame(
    3,
    "Время планирования",
    "Медиана в секундах по успешным попыткам     /     логарифмическая шкала",
    "Таймауты исключены из медиан. Время валидации и записи файла учитывалось отдельно.",
    (0.102, 0.18, 0.83, 0.47),
)
line_grid(ax)
ax.set_yscale("log")
for n, title, c, m in colors:
    ax.plot(
        range(9),
        series(n, "median_s"),
        marker=m,
        color=c,
        lw=3,
        ms=10,
        mec="white",
        label=title,
    )
ax.axhline(15, ls="--", color=muted)
ax.text(8.43, 15, "15 с", va="center", color=muted)
ax.set_ylim(0.0001, 30)
ax.set_yticks(
    [0.0001, 0.001, 0.01, 0.1, 1, 10], ["0,0001", "0,001", "0,01", "0,1", "1", "10"]
)
legend(ax)
save()

ax = frame(
    4,
    "Transit и PHANS на картах статьи",
    "316 пар решений     /     одна точка — один и тот же старт для двух методов",
    "Ещё 4 входа решил только Transit. Медиана рассчитана по относительному изменению длины в каждой паре.",
    (0.114, 0.205, 0.44, 0.49),
)
pairs = [
    (int(r["makespan"]), int(raw[r["case"], "transit_1200"]["makespan"]))
    for r in data(cases["paper"], "PHANS")
    if ok(r)
]
x, y = np.array(pairs).T
top = max(x.max(), y.max()) + 4
ax.grid(color=gray)
ax.plot([0, top], [0, top], color=muted, ls="--")
ax.scatter(
    x,
    y,
    c=np.where(x > y, teal, np.where(x < y, orange, muted)),
    alpha=0.74,
    s=42,
    edgecolors="white",
    linewidth=0.45,
)
ax.set(
    xlabel="PHANS Time, такты", ylabel="Transit, такты", xlim=(0, top), ylim=(0, top)
)
p = compare(cases["paper"], "PHANS")
for j, (key, label, c) in enumerate(
    [
        ("shorter", "короче", teal),
        ("equal", "равны", muted),
        ("longer", "длиннее", orange),
    ]
):
    badge(0.634, 0.617 - j * 0.076, str(p[key]), c)
    fig.text(0.70, 0.617 - j * 0.076, label, fontsize=16)
fig.text(
    0.626,
    0.303,
    f"{p['median_change_pct']:.2f}%".replace(".", ","),
    size=34,
    color=teal,
    weight="bold",
)
fig.text(0.63, 0.245, "медиана изменения makespan", color=muted)
save()
frame(
    5,
    "Влияние плотности и геометрии",
    "Transit     /     доля решений, %     /     20 стартовых конфигураций на ячейку",
    "Число целей растёт вместе с площадью. Плотность — доля проходимых клеток, занятых агентами.",
    None,
)
for j, (kind, desc) in enumerate([("posts", "Колонны"), ("racks", "Стеллажи")]):
    ax = fig.add_axes((0.148 + j * 0.436, 0.164, 0.361, 0.47))
    a = np.array(
        [
            [
                5
                * sum(
                    ok(r)
                    for r in data(cases[p], "transit")
                    if kind in r["case"] and int(inputs[r["case"]]["density_pct"]) == d
                )
                for d in (75, 90, 95)
            ]
            for p in levels[1:]
        ]
    )
    ax.imshow(
        a,
        vmin=0,
        vmax=100,
        aspect="auto",
        cmap=LinearSegmentedColormap.from_list("t", ["#fee2d3", "#e4efec", teal]),
    )
    ax.set_xticks(range(3), ["75%", "90%", "95%"])
    ax.xaxis.tick_top()
    ax.set_yticks(range(8), labels[1:] if j == 0 else [""] * 8)
    ax.set_title(desc, size=16, pad=12, weight="bold")
    for (i, k), v in np.ndenumerate(a):
        ax.text(
            k,
            i,
            str(v),
            ha="center",
            va="center",
            color="white" if v >= 85 else ink,
            weight="bold",
        )
    for k in np.arange(0.5, 7.5):
        ax.axhline(k, color="white", lw=2)
    for k in (0.5, 1.5):
        ax.axvline(k, color="white", lw=2)
save()
ax = frame(
    6,
    "Вклад двух механизмов Transit",
    "Пилотная серия     /     12 одинаковых входов на вариант     /     300 тактов и 15 секунд",
    "Карты 200×120 и 80×48, 48 целей, плотности 90% и 95%. На этом пилоте менялись также цены шагов по полосам.",
    (0.332, 0.192, 0.584, 0.49),
)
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
    v = sum(ok(r) for r in pilot if r["solver"] == n)
    ax.barh(i, 12, height=0.54, color=pale)
    ax.barh(i, v, height=0.54, color=[muted, blue, blue, teal][i])
    ax.text(v + 0.24, i, f"{v} / 12", va="center", weight="bold")
ax.set_yticks(
    range(4),
    ["Без обоих механизмов", "Только полосы", "Только подвод пустот", "Оба механизма"],
)
ax.invert_yaxis()
ax.set_xticks([])
save()
ax = frame(
    7,
    "Где Transit останавливается",
    "Причины завершения     /     120 попыток на каждый размер",
    "На 384×384 все 6 неудач связаны с горизонтом. На 512×512 в 74 случаях истекли 15 секунд.",
    (0.18, 0.19, 0.74, 0.46),
)
left = np.zeros(3)
for field, label, c in [
    ("solved", "Решено", teal),
    ("unsolved", "Лимит тактов", "#ecab46"),
    ("timeouts", "Таймаут", orange),
]:
    vals = np.array(series("transit", field)[-3:])
    ax.barh(range(3), vals, left=left, color=c, height=0.56, label=label)
    for i, v in enumerate(vals):
        if v:
            ax.text(
                left[i] + v / 2,
                i,
                str(v),
                color=ink if field == "unsolved" else "white",
                weight="bold",
                va="center",
                ha="center",
            )
    left += vals
ax.set_yticks(range(3), ["288×288", "384×384", "512×512"])
ax.set_xticks([])
ax.set_xlim(0, 120)
ax.invert_yaxis()
legend(ax)
save()
frame(
    8,
    "Выбор финального алгоритма",
    "Все 1 280 входов     /     скорость и длина — на общих решениях с Transit",
    "ATP выбирает стратегию по площади. Политика была задана заранее. Transit выбран после сравнения.",
    None,
)
for x, t in zip(
    [0.065, 0.344, 0.49, 0.665, 0.835],
    ["Метод", "Решено", "Общих", "Ускорение¹", "Короче²"],
):
    fig.text(x, 0.655, t, weight="bold", size=14, color=muted)
for i, (name, tag) in enumerate(
    [
        ("transit", "Transit"),
        ("ATP", "ATP"),
        ("transit_portfolio", "Transit Portfolio"),
        ("cpp", "C++ Base"),
    ]
):
    p = compare(inputs, name)
    s = stats(inputs, name)
    vals = [
        tag,
        str(s["solved"]),
        str(p["both"]) if i else "—",
        f"{p['median_speedup']:.2f}×".replace(".", ",") if i else "—",
        str(p["shorter"]) if i else "—",
    ]
    y = 0.564 - i * 0.09
    for x, v in zip([0.065, 0.344, 0.49, 0.665, 0.835], vals):
        fig.text(
            x,
            y,
            v,
            size=18,
            weight="bold" if not i else "normal",
            color=teal if not i else ink,
        )
    fig.add_artist(Line2D([0.06, 0.94], [y - 0.024, y - 0.024], color=gray, lw=1))
fig.text(
    0.067,
    0.18,
    "¹ Медиана отношения времени метода ко времени Transit.     ² Число пар, где план Transit короче.",
    color=muted,
    fontsize=13,
)
save()
book.close()
