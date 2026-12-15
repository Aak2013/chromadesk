"""chromadesk.arrange -- pack the icons onto the desktop grid.

Vertical axis carries hue: rows are contiguous hue bands, and the hue circle is
cut at its widest empty arc so no band straddles a gap. Horizontal
axis carries lightness: inside a row the icons run from dark to light. Grays
have no hue, so they keep their own band at the top.

Width comes from the desktop grid (chromadesk.screen), not from how many icons
there happen to be: first take the rows needed at full grid width, then shrink
the width to what those rows actually hold, so the block is a filled rectangle
instead of a full row followed by a long ragged tail. The gray band is never
split, so the width never drops below the number of grays.
"""
from __future__ import annotations

import math
from collections import Counter

from chromadesk import log
from chromadesk.color import Oklch, colors_for
from chromadesk.icons import IconOrigin, extract_icons
from chromadesk.screen import grid_size

def ring_cut(hues: list[float]) -> float:
    """Hue where the circle is cut: the middle of the widest empty arc.

    Counting empty 10 degree buckets does not work: a sparse list leaves most of
    them empty, so the first one always wins and every layout starts at 0 degrees.
    The gap between consecutive occupied hues is the real signal.
    """
    if not hues:
        return 0.0
    ordered = sorted(hue % 360 for hue in hues)
    widest, cut = -1.0, 0.0
    for i, hue in enumerate(ordered):
        following = ordered[(i + 1) % len(ordered)] + (360 if i + 1 == len(ordered) else 0)
        gap = following - hue
        if gap > widest:
            widest, cut = gap, (hue + gap / 2) % 360
    return cut


def split(colors: dict[str, Oklch]) -> tuple[list[str], list[tuple[str, float]]]:
    """(grays, (path, hue) pairs) in hue-ring order."""
    gray = [p for p, (_, _, h) in colors.items() if h < 0]
    huey = [(p, h) for p, (_, _, h) in colors.items() if h >= 0]
    if huey:
        cut = ring_cut([h for _, h in huey])
        huey.sort(key=lambda item: (item[1] - cut) % 360)
    return gray, huey


def block_size(count: int, gray: int, cols: int) -> tuple[int, int]:
    """(width, rows) of the smallest block holding `count` icons within `cols`."""
    if count <= 0:
        return 0, 0
    rows = math.ceil(count / cols)
    width = min(cols, max(gray, math.ceil(count / rows)))
    return width, rows


def pack(items: list[str], width: int, colors: dict[str, Oklch]) -> list[list[str]]:
    """Cut a band into rows of `width`, each row sorted by L, dark to light."""
    rows = [items[i:i + width] for i in range(0, len(items), width)]
    for row in rows:
        row.sort(key=lambda path: colors[path][0])
    return rows


def build(colors: dict[str, Oklch], width: int) -> list[list[str]]:
    """Lay the icons out as rows of `width` paths, grays first."""
    if width <= 0:
        raise ValueError(f"width must be positive, got {width}")
    gray, huey = split(colors)
    return pack(gray, width, colors) + pack([p for p, _ in huey], width, colors)


def arrange() -> list[list[str]]:
    origins: dict[str, IconOrigin] = {}
    icons = extract_icons(origins=origins)
    colors = colors_for(icons, origins)
    if origins:
        log.info("icon sources: %s", dict(Counter(o.method for o in origins.values())))
    if not colors:
        log.warning("No colored icons to arrange")
        return []
    if len(colors) < len(icons):
        log.warning("%d of %d icons have no color and would be left out",
                    len(icons) - len(colors), len(icons))
    cols, rows = grid_size()
    gray, _ = split(colors)
    width, height = block_size(len(colors), len(gray), cols)
    rect = build(colors, width)
    if height > rows:
        log.warning("Layout needs %d rows, the desktop only has %d", height, rows)
    log.info("arranged %d icons (%d gray): %dx%d block, grid up to %dx%d",
             len(colors), len(gray), width, height, cols, rows)
    log.info(repr(rect))
    return rect


if __name__ == "__main__":
    arrange()
