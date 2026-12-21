"""Draw the experimental layouts and density examples from the benchmark files."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Rectangle, Circle
from datasets.generate import geometry, generate
from .analyze import inputs

INK = "#122B42"
MUTED = "#415E74"
WALL = "#203B53"
FLOOR = "#EDF3F7"
GRID = "#C4D5DF"
GOAL = "#C24818"
AGENT = "#637F96"
TARGET = "#007969"
plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "text.color": INK,
        "pdf.fonttype": 42,
        "svg.hashsalt": "transit-maps",
    }
)


def draw(fig, name, cx, cy, width, starts=None):
    rows, _, info = geometry(name)
    w, h = info["width"], info["height"]
    fw, fh = fig.get_size_inches()
    height = width * h / w
    ax = fig.add_axes(
        ((cx - width / 2) / fw, (cy - height / 2) / fh, width / fw, height / fh)
    )
    ax.set(xlim=(0, w), ylim=(h, 0), aspect="equal")
    ax.set_axis_off()
    ax.add_patch(Rectangle((0, 0), w, h, facecolor=FLOOR, edgecolor="none"))
    ax.vlines(range(1, w), 0, h, color=GRID, lw=0.24 if w >= 35 else 0.58)
    ax.hlines(range(1, h), 0, w, color=GRID, lw=0.24 if w >= 35 else 0.58)
    for y, row in enumerate(rows):
        for x, c in enumerate(row):
            if c == "@":
                ax.add_patch(
                    Rectangle(
                        (x, y), 1, 1, facecolor=WALL, edgecolor=WALL, lw=0.3, zorder=3
                    )
                )
    ax.add_patch(
        Rectangle(
            (0, 0),
            w,
            h,
            fill=False,
            edgecolor="#849FB0",
            lw=0.85,
            zorder=4,
            clip_on=False,
        )
    )
    if starts is None:
        for x, y in info["goals"]:
            ax.add_patch(
                Circle(
                    (x + 0.5, y + 0.5),
                    max(0.4, 0.014 * w),
                    facecolor=GOAL,
                    edgecolor="white",
                    lw=0.65,
                    zorder=6,
                    clip_on=False,
                )
            )
    else:
        for i, (x, y) in enumerate(starts):
            ax.add_patch(
                Circle(
                    (x + 0.5, y + 0.5),
                    0.39 if i < len(info["goals"]) else 0.33,
                    facecolor=TARGET if i < len(info["goals"]) else AGENT,
                    edgecolor="none",
                    zorder=5,
                )
            )


def text(fig, x, y, s, size=15, bold=False, color=INK):
    w, h = fig.get_size_inches()
    fig.text(
        x / w,
        y / h,
        s,
        ha="center",
        va="center",
        fontsize=size,
        weight="bold" if bold else "regular",
        color=color,
    )


def dot(color, label):
    return Line2D(
        [], [], ls="none", marker="o", mec="none", ms=11, mfc=color, label=label
    )


def legend(fig, items):
    fig.legend(
        handles=items,
        loc="lower center",
        bbox_to_anchor=(0.5, 0),
        ncol=len(items),
        frameon=False,
        fontsize=14,
        handlelength=1,
        handletextpad=0.45,
        columnspacing=2,
        borderaxespad=0,
    )


def layouts():
    fig = plt.figure(figsize=(15.4, 6.83))
    text(fig, 3.41, 6.51, "4 карты PHANS  ·  320 задач", 19, True)
    text(fig, 11.28, 6.51, "16 синтетических карт  ·  960 задач", 19, True)
    text(fig, 3.41, 5.985, "Плотность 50, 75, 90 и 95%", 14, color=MUTED)
    text(
        fig,
        11.28,
        5.985,
        "8 размеров от 48×48 до 512×512  ·  16–192 цели  ·  75, 90 и 95%",
        13.8,
        color=MUTED,
    )
    fig.add_artist(
        Line2D(
            [0.45, 0.45], [0.115, 0.984], transform=fig.transFigure, lw=1, color=GRID
        )
    )
    for j, cx in enumerate([1.73, 5.09]):
        draw(fig, f"toyota-env{j + 1}", cx, 4.76, 3.08)
        draw(fig, f"toyota-env{j + 3}", cx, 2.38, 3.08)
    text(fig, 3.41, 3.67, "14×7  ·  2 целевых агента", 15)
    text(fig, 3.41, 1.10, "35×21  ·  12 целевых агентов", 15)
    for cx, key, title in [(9.19, "posts", "Колонны"), (13.36, "racks", "Стеллажи")]:
        draw(fig, f"scale-{key}-48x48-t16", cx, 3.49, 3.93)
        text(fig, cx, 1.10, title + "  ·  48×48", 15)
    legend(
        fig,
        [
            Patch(facecolor=FLOOR, edgecolor=GRID, label="Проходимая клетка"),
            Patch(facecolor=WALL, label="Препятствие"),
            dot(GOAL, "Цель"),
        ],
    )
    return fig, None


def density():
    fig = plt.figure(figsize=(15.6, 3.64))
    for i, d in enumerate([50, 75, 90, 95]):
        r = inputs[f"toyota-env2-d{d:03}-s6001"]
        c = generate(r)
        x = 1.95 + i * 3.90
        text(fig, x, 3.38, f"{d}%", 19, True)
        draw(fig, r["map"], x, 2.135, 3.58, c["starts"])
        count = len(c["starts"])
        total = len(geometry(r["map"])[1])
        text(fig, x, 0.91, f"Занято {count} из {total} клеток", 14)
    legend(
        fig,
        [
            Patch(facecolor=WALL, label="Препятствие"),
            dot(TARGET, "Целевой агент"),
            dot(AGENT, "Блокер"),
            Patch(facecolor=FLOOR, edgecolor=GRID, label="Свободная клетка"),
        ],
    )
    return fig, None
