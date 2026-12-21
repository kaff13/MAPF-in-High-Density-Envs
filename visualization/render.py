"""Offline lecture clips from recorded agent coordinates. No solver reruns."""

from pathlib import Path
import sys
import json
import csv
import hashlib
import subprocess
from functools import lru_cache
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import imageio_ffmpeg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from validate import read, validate  # noqa: E402

OUT = ROOT / "media"
OUT.mkdir(exist_ok=True)
W, H, FPS = 1600, 900, 30
ink = "#102840"
text = "#475f73"
blue = "#225bde"
teal = "#00846f"
mint = "#d4f5ea"
gray = "#93a8b8"
orange = "#e47623"
paper = "#f4f8fa"


@lru_cache(None)
def font(size, bold):
    from matplotlib.font_manager import findfont, FontProperties

    return ImageFont.truetype(
        findfont(
            FontProperties(family="DejaVu Sans", weight="bold" if bold else "normal")
        ),
        size,
    )


def label(d, xy, string, size=25, color=ink, strong=False, anchor="lm"):
    d.text(xy, str(string), font=font(size, strong), fill=color, anchor=anchor)


def start(n, title, caption):
    im = Image.new("RGB", (W, H), paper)
    d = ImageDraw.Draw(im)
    label(d, (56, 49), "MAPF-HD    /    TRANSIT", 22, teal, True)
    label(d, (1540, 49), f"ДЕМОНСТРАЦИЯ    /    {n:02d}", 21, text, True, "rm")
    label(d, (54, 116), title, 47, ink, True)
    label(d, (56, 174), caption, 25, text)
    return im, d


def footer(d, progress, t, total):
    d.line((58, 808, 1540, 808), fill="#dce6ee", width=7)
    d.line((58, 808, 58 + 1482 * progress, 808), fill=teal, width=7)
    for x, c, legend in [
        (60, blue, "Целевой агент"),
        (352, gray, "Блокер"),
        (550, teal, "Цель"),
        (708, ink, "Препятствие"),
    ]:
        d.rounded_rectangle((x, 847, x + 18, 865), 5, fill=c)
        label(d, (x + 30, 855), legend, 22, text)
    label(d, (1540, 855), f"Такт   {t} / {total}", 24, ink, True, "rm")


def emit(name, n, draw):
    path = OUT / (name + ".mp4")
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        ff,
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{W}x{H}",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-threads",
        "3",
        "-crf",
        "16",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(path),
    ]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as p:
        for i in range(-24, n + 52):
            im = draw(max(0, min(i / n, 1.0)))
            if i == n // 2:
                im.save(ROOT / "build" / (name + ".png"))
            p.stdin.write(im.tobytes())
        p.stdin.close()
        if p.wait():
            raise RuntimeError(name)
    print(path, flush=True)


def box(x, y, z):
    return (x - z, y - z, x + z, y + z)


def grid(d, rows, origin, z, region=None):
    x0, y0 = origin
    x1, y1, w, h = region or (0, 0, len(rows[0]), len(rows))
    d.rectangle((x0, y0, x0 + w * z, y0 + h * z), fill="white")
    for y in range(y1, y1 + h):
        for x in range(x1, x1 + w):
            a = x0 + (x - x1) * z
            b = y0 + (y - y1) * z
            if rows[y][x] == "@":
                d.rectangle((a, b, a + z - 1, b + z - 1), fill=ink)
            elif z > 8:
                d.rectangle((a, b, a + z, b + z), outline="#e3eaf0")
    return lambda x, y: (x0 + (x - x1 + 0.5) * z, y0 + (y - y1 + 0.5) * z)


def agents(d, pos, goals, pt, z, focus=(), region=None, number=True):
    k = len(goals)

    def inside(x, y):
        return not region or (
            region[0] <= x < region[0] + region[2]
            and region[1] <= y < region[1] + region[3]
        )

    for i, (x, y) in enumerate(goals):
        if not inside(x, y):
            continue
        a, b = pt(x, y)
        d.rounded_rectangle(
            box(a, b, z * 0.46),
            z * 0.1,
            fill=mint,
            outline=teal,
            width=max(2, int(z * 0.06)),
        )
    for i in range(len(pos) - 1, -1, -1):
        x, y = pos[i]
        if not inside(x, y):
            continue
        a, b = pt(x, y)
        c = blue if i < k else orange if i in focus else gray
        d.ellipse(box(a, b, z * (0.365 if i < k else 0.296)), fill=c)
        if i < k and number:
            label(d, (a, b - 1), str(i + 1), int(z * 0.33), "white", True, "mm")
    if number:
        for i, (x, y) in enumerate(goals):
            if inside(x, y) and not any(abs(x - u) + abs(y - v) < 0.7 for u, v in pos):
                label(d, pt(x, y), str(i + 1), int(z * 0.32), teal, True, "mm")


def states(starts, plan):
    a = [np.array(starts, dtype=float)]
    for moves in plan["moves"]:
        f = a[-1].copy()
        for i, x, y in moves:
            f[i] = (x, y)
        a.append(f)
    return a


def tween(seq, t):
    t = min(t, len(seq) - 1)
    i = int(t)
    return seq[i] + (seq[min(i + 1, len(seq) - 1)] - seq[i]) * (t - i)


def small(n):
    directory = ROOT / "examples" / ("intro" if n == 1 else "small")
    rows, starts, goals = read(directory / "input.hd")

    def load(f):
        obj = json.loads((directory / f).read_text())
        validate((rows, starts, goals), obj)
        return states(starts, obj)

    a = load("output.json" if n == 1 else "phans.json")
    b = load("output.json")
    total = len(a) - 1

    def draw(p):
        t = p * total
        title = [
            "",
            "Движение в плотной среде",
            "Как PHANS освобождает маршрут",
            "Один старт, два плана",
        ][n]
        sub = [
            "",
            "8×8   /   53 агента   /   2 цели   /   11 свободных клеток",
            "Toyota Env 2   /   90%   /   seed 6011",
            "Toyota Env 2   /   90%   /   seed 6011   /   синхронное воспроизведение",
        ][n]
        im, d = start(n, title, sub)
        if n == 3:
            for x, s, name in ((60, a, "PHANS"), (825, b, "Transit")):
                label(d, (x, 285), name, 35, ink, True)
                label(
                    d,
                    (x + 700, 285),
                    f"{min(int(t), len(s) - 1)} / {len(s) - 1}",
                    31,
                    teal if t >= len(s) - 1 else text,
                    True,
                    "rm",
                )
                pt = grid(d, rows, (x, 333), 50)
                agents(d, tween(s, t), goals, pt, 50)
                if t >= len(s) - 1:
                    label(d, (x, 727), "Все цели достигнуты", 24, teal, True)
        else:
            z = 66 if n == 1 else 68
            pt = grid(d, rows, (90, 239 if n == 1 else 258), z)
            agents(d, tween(a, t), goals, pt, z)
            x = 765 if n == 1 else 1112
            label(d, (x, 315), "Правило движения" if n == 1 else "PHANS", 32, ink, True)
            words = (
                [
                    "Только в соседнюю клетку,",
                    "свободную в начале такта.",
                    "",
                    "Серые агенты могут уступать",
                    "дорогу. Синие должны прийти",
                    "к целям со своим номером.",
                ]
                if n == 1
                else [
                    "Пути к целям",
                    "↓",
                    "Выбор блокеров",
                    "↓",
                    "Подвод пустых клеток",
                ]
            )
            for i, line in enumerate(words):
                label(d, (x, 398 + i * 46), line, 27, text)
            count = sum(tuple(u) == v for u, v in zip(a[int(t)], goals))
            label(d, (x, 705), f"На целях    {count} / 2", 29, teal, True)
        footer(d, p, int(t), total)
        return im

    emit(
        ["", "01-rules", "02-phans", "03-comparison"][n],
        total * (17 if n == 1 else 9),
        draw,
    )


def traffic():
    rows, starts, goals = read(ROOT / "examples/warehouse/input.hd")
    info = json.loads((ROOT / "visualization/data/warehouse.json").read_text())
    seq = states(starts, info)
    base, d = start(
        4,
        "Предпочтительные полосы движения",
        "Стеллажи 48×48   /   планируемые маршруты двух агентов до начала движения",
    )
    pt = grid(d, rows, (70, 222), 12)
    # Rows 0..3 at the top, columns 0..3 on the left. Highlight the actual
    # pair at columns 1 and 2, computed by mark_lanes for the 4-cell band.
    for i in range(48):
        for x in (1, 2):
            a, b = pt(x, i)
            d.rectangle(box(a, b, 5.5), fill="#c0e0f9" if x == 1 else "#fae0c2")
    agents(d, starts, goals, pt, 12, number=False)
    label(d, (745, 303), "Встречные направления", 33, ink, True)
    for i, line in enumerate(
        [
            "Пара полос в сквозном проходе",
            "Стоимость шага по своей полосе — 5",
            "По другой клетке — 6",
            "За исходную занятость — ещё 1",
        ]
    ):
        label(d, (745, 382 + 45 * i), line, 26, text)
    label(d, (745, 621), "Полосы задают предпочтение.", 27, teal, True)
    label(d, (745, 666), "Двигаться навстречу разрешено.", 27, teal, True)

    def lanes(p):
        im = base.copy()
        d = ImageDraw.Draw(im)
        for i, c in [(0, blue), (10, orange)]:
            route = info["routes"][i]
            j = min(len(route) - 1, int(p * (len(route) - 1)))
            xy = [pt(*v) for v in route[: j + 1]]
            if j:
                d.line(xy, fill=c, width=6)
            d.ellipse(box(*xy[-1], 8), outline="white", fill=c, width=2)
            d.rectangle(box(*pt(*route[-1]), 8), outline=teal, width=3)
        label(
            d,
            (72, 850),
            "Синий и оранжевый — два маршрута. Линии показывают план, а не физическое движение.",
            23,
            text,
        )
        return im

    emit("04-lanes", 225, lanes)

    def flow(p):
        t = p * 12
        i = min(int(t), 11)
        im, d = start(
            5,
            "Заблаговременный подвод пустот",
            "Фрагмент склада 48×48   /   первые 12 тактов Transit до сокращения плана",
        )
        region = (0, 22, 14, 14)
        pt = grid(d, rows, (78, 220), 41, region)
        active = set(info["flow"][i])
        pos = tween(seq, t)
        agents(d, pos, goals, pt, 41, active, region, False)
        label(d, (735, 308), "Свободная клетка идёт к пути", 32, ink, True)
        for j, s in enumerate(
            [
                "После обязательных обменов",
                "Transit использует оставшиеся пустоты.",
                "",
                "Оранжевый блокер делает шаг.",
                "Пустота смещается в обратную сторону.",
            ]
        ):
            label(d, (735, 392 + j * 45), s, 25, orange if j == 3 else text, j == 3)
        label(
            d,
            (735, 702),
            f"Подводов по всей карте за такт     {len(active)}",
            25,
            teal,
            True,
        )
        footer(d, p, int(t), 12)
        return im

    emit("05-flow", 252, flow)


def large():
    key = "scale-racks-384x384-t128-d090-s6101"
    sys.path.insert(0, str(ROOT / "datasets"))
    from generate import generate, index, encode

    case = generate(index()[key])
    path = ROOT / "build/warehouse384.hd"
    path.write_text(encode(case))
    payload = subprocess.check_output([ROOT / "build/transit", path]).rstrip()
    moves = payload.split(b'"moves":', 1)[1][:-1]
    with (ROOT / "experiments/results/parity.csv").open() as f:
        reference = next(
            row["moves_sha256"]
            for row in csv.DictReader(f)
            if row["case"] == key and row["solver"] == "transit_2000"
        )
    if hashlib.sha256(moves).hexdigest() != reference:
        raise ValueError("Transit output differs from the archived 384×384 run")
    # Numeric triples in the canonical moves-v1 encoding, one array per tick.
    ticks = payload.split(b'"moves":[', 1)[1][:-2].split(b"]],[[")

    def parse(part):
        a = part.replace(b"[", b"").replace(b"]", b"")
        return np.fromstring(a.decode(), sep=",", dtype=int).reshape(-1, 3)

    starts = np.array(case["starts"])
    goals = np.array(case["map"]["goals"])
    k = len(goals)
    pos = starts.copy()
    g = np.zeros((384, 384), dtype=np.uint8)
    x, y = np.array(case["map"]["walls"]).T
    g[y, x] = 1
    g[pos[:, 1], pos[:, 0]] = 2
    g[pos[:k, 1], pos[:k, 0]] = 3
    table = np.array(
        [[255, 255, 255], [16, 40, 64], [161, 183, 196], [28, 83, 225]], dtype="uint8"
    )
    focus = int(np.abs(pos[:k] - goals).sum(axis=1).argmax())
    cur = 0

    def draw(p):
        nonlocal cur
        t = int(p * len(ticks))
        while cur < t:
            ids, x, y = parse(ticks[cur]).T
            prev = pos[ids]
            g[prev[:, 1], prev[:, 0]] = 0
            pos[ids, 0] = x
            pos[ids, 1] = y
            g[y, x] = np.where(ids < k, 3, 2)
            cur += 1
        im, d = start(
            6,
            "Transit на складе 384×384",
            "86 011 агентов   /   128 целей   /   плотность 90%   /   seed 6101",
        )
        side = 568
        z = side / 384
        ox, oy = 62, 222
        im.paste(
            Image.fromarray(table[g]).resize((side, side), Image.Resampling.NEAREST),
            (ox, oy),
        )
        for x, y in pos[:k]:
            d.ellipse(box(ox + x * z, oy + y * z, 3), fill=blue)
        x, y = pos[focus]
        cx, cy = np.clip([x - 9, y - 9], 0, 366)
        d.rectangle(
            (ox + cx * z, oy + cy * z, ox + (cx + 18) * z, oy + (cy + 18) * z),
            outline=orange,
            width=4,
        )
        scale = 27
        u, v = 710, 287
        label(d, (u, 248), f"Фрагмент 18×18   /   агент {focus + 1}", 22, ink, True)
        d.rectangle((u, v, u + 18 * scale, v + 18 * scale), fill="white")
        for (j, i), cell in np.ndenumerate(g[cy : cy + 18, cx : cx + 18]):
            a, b = u + (i + 0.5) * scale, v + (j + 0.5) * scale
            if cell == 1:
                d.rectangle(box(a, b, 13.5), fill=ink)
            if cell >= 2:
                d.ellipse(
                    box(a, b, 8 if cell == 2 else 11), fill=gray if cell == 2 else blue
                )
        for i, j in goals:
            if cx <= i < cx + 18 and cy <= j < cy + 18:
                d.rectangle(
                    box(u + (i - cx + 0.5) * scale, v + (j - cy + 0.5) * scale, 12),
                    outline=teal,
                    width=3,
                )
        d.ellipse(
            box(u + (x - cx + 0.5) * scale, v + (y - cy + 0.5) * scale, 12),
            outline=orange,
            width=3,
        )
        hit = (pos[:k] == goals).all(axis=1).sum()
        label(d, (1260, 355), "На целях", 25, text)
        label(d, (1260, 421), f"{hit} / 128", 43, teal, True)
        label(d, (1260, 556), "Планирование", 25, text)
        label(d, (1260, 619), "5,74 с", 41, ink, True)
        if p == 1:
            assert hit == k and t == 1125
        footer(d, p, t, len(ticks))
        return im

    emit("06-warehouse", 510, draw)


if __name__ == "__main__":
    for i in [1, 2, 3]:
        small(i)
    traffic()
    if "--large" in sys.argv:
        large()
