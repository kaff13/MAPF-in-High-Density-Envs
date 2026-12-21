"""Fresh control geometries. Only build large wall sets when a map is requested."""

from collections.abc import Mapping
from functools import lru_cache

from benchmark.maps import GridMap, rectangles

LEVELS = ((48, 16), (72, 24), (96, 32), (144, 48), (192, 64), (288, 96), (384, 128), (512, 192))
FAMILIES = ("posts", "racks")
LAYOUTS = {
    f"scale-{kind}-{n}x{n}-t{targets}": (kind, n, targets)
    for n, targets in LEVELS
    for kind in FAMILIES
}


def rim_goals(n, targets):
    """Equally spaced picking points, starting at the bottom-left corner."""
    ring = (
        [(x, 0) for x in range(n - 1)]
        + [(n - 1, y) for y in range(n - 1)]
        + [(x, n - 1) for x in range(n - 1, 0, -1)]
        + [(0, y) for y in range(n - 1, 0, -1)]
    )
    return tuple(ring[i * len(ring) // targets] for i in range(targets))


@lru_cache(maxsize=2)
def layout(name):
    kind, n, targets = LAYOUTS[name]
    # Four-cell boundary. Shelves have staggered cross-aisles, so aisle
    # changes require lateral moves. Posts leave continuous through routes.
    if kind == "posts":
        walls = rectangles((x, y, 3, 3) for x in range(5, n - 6, 8) for y in range(5, n - 6, 8))
    else:
        walls = rectangles(
            (x, y, 4, 12)
            for column, x in enumerate(range(4, n - 7, 8))
            for y in range(4 + 8 * (column % 2), n - 15, 16)
        )
    return GridMap(name, n, n, walls, rim_goals(n, targets))


class ScaleCatalog(Mapping):
    def __iter__(self):
        return iter(LAYOUTS)

    def __len__(self):
        return len(LAYOUTS)

    def __getitem__(self, name):
        return layout(name)
