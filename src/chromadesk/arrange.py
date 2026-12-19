"""chromadesk.arrange -- pack the icons onto the desktop grid.

Vertical axis carries hue: rows are contiguous hue bands, and the hue circle is
cut at its widest empty arc so no band straddles a gap. Horizontal
axis carries lightness: inside a row the icons run from dark to light. Grays
have no hue, so they keep their own band at the top.

Width comes from the number of columns the caller allows, not from how many icons
there happen to be: first take the rows needed at full width, then shrink the
width to what those rows actually hold, so the block is a filled rectangle instead
of a full row followed by a long ragged tail. The gray band is never split, so
the width never drops below the number of grays.
"""
from __future__ import annotations

import math
from collections import Counter

from chromadesk import log
from chromadesk.color import Oklch, colors_for
from chromadesk.icons import IconOrigin, extract_icons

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


def split_columns(gray: int, colored: int, width: int) -> tuple[int, int]:
    """(gray columns, hued columns) of a block `width` columns wide.

    The two bands only line up when their row counts match, so minimise
    |gray/n - colored/(width-n)|. That error is zero at n* = width*gray/(gray+colored),
    i.e. column width is proportional to icon count, so comparing floor and ceil
    is enough and no search is needed.
    """
    if gray <= 0:
        return 0, width
    if colored <= 0:
        return width, 0
    if width <= 1:
        return 1, 0
    ideal = width * gray / (gray + colored)
    candidates = {
        max(1, min(width - 1, int(ideal))),
        max(1, min(width - 1, math.ceil(ideal))),
    }
    best = min(candidates, key=lambda n: abs(gray / n - colored / (width - n)))
    return best, width - best


def block_size(count: int, gray: int, cols: int) -> tuple[int, int]:
    """(width, rows) of the smallest rectangle holding `count` icons within `cols`.

    Fewest rows first, then narrow the block to what those rows hold, so it is a
    filled rectangle instead of a full row followed by a ragged tail. Columns are
    then split between the two bands in proportion to their counts, so both bands
    end up the same height instead of one being a thin strip.
    """
    if count <= 0:
        return 0, 0
    rows = math.ceil(count / cols)
    width = min(cols, math.ceil(count / rows))
    colored = max(0, count - gray)
    gray_cols, color_cols = split_columns(gray, colored, width)
    rows = max(
        math.ceil(gray / gray_cols) if gray_cols else 0,
        math.ceil(colored / color_cols) if color_cols else 0,
    )
    return width, rows


def band_widths(count: int, gray: int, cols: int,
                rows: int) -> tuple[int, int]:
    """(gray columns, hued columns) for a block that uses up to `rows`.

    Unlike the single-width rectangle, the two stacked bands may have slightly
    different widths so they can fill the available height: 43 icons on a
    19x7 area become 3 gray rows of 6 columns plus 4 hued rows of 7 columns,
    i.e. exactly 7 rows, with only 3 padding cells. Each band's width is capped
    at `cols`; among the candidates that use the most rows, prefer the fewest
    padding cells plus the smallest width difference between the bands.
    """
    if count <= 0:
        return 0, 0
    colored = max(0, count - gray)
    limit = max(1, cols)
    gray_range = range(1, limit + 1) if gray else (0,)
    color_range = range(1, limit + 1) if colored else (0,)
    best: tuple[tuple, int, int] | None = None
    for gray_cols in gray_range:
        gray_rows = math.ceil(gray / gray_cols) if gray else 0
        for color_cols in color_range:
            color_rows = math.ceil(colored / color_cols) if colored else 0
            total = gray_rows + color_rows
            if total > rows:
                continue
            padding = gray_rows * gray_cols + color_rows * color_cols - count
            difference = abs(gray_cols - color_cols)
            key = (-total, padding + difference, padding, difference,
                   max(gray_cols, color_cols))
            if best is None or key < best[0]:
                best = (key, gray_cols, color_cols)
    if best is not None:
        return best[1], best[2]
    width, _ = block_size(count, gray, limit)
    return split_columns(gray, colored, width)


def pack(items: list[str], width: int, colors: dict[str, Oklch]) -> list[list[str]]:
    """Cut a band into rows of `width`, each row sorted by L, dark to light."""
    if not items or width <= 0:
        return []
    rows = [items[i:i + width] for i in range(0, len(items), width)]
    for row in rows:
        row.sort(key=lambda path: colors[path][0])
    return rows


def build(colors: dict[str, Oklch], width: int) -> list[list[str]]:
    """Lay the icons out as two bands sharing one block width, grays first.

    The gray columns and the hued columns sit side by side on the same rows:
    each returned row is `gray_cols` gray cells followed by `color_cols` hued
    cells. A band that runs out early is padded with empty strings so every
    row has the same width and the block stays a rectangle.
    """
    if width <= 0:
        raise ValueError(f"width must be positive, got {width}")
    gray, huey = split(colors)
    gray_cols, color_cols = split_columns(len(gray), len(huey), width)
    gray_rows = pack(gray, gray_cols, colors)
    hue_rows = pack([p for p, _ in huey], color_cols, colors)
    rect: list[list[str]] = []
    for index in range(max(len(gray_rows), len(hue_rows))):
        gray_row = gray_rows[index] if index < len(gray_rows) else []
        hue_row = hue_rows[index] if index < len(hue_rows) else []
        rect.append(
            gray_row + [""] * (gray_cols - len(gray_row))
            + hue_row + [""] * (color_cols - len(hue_row))
        )
    return rect


def build_bands(colors: dict[str, Oklch], gray_cols: int,
                color_cols: int) -> list[list[str]]:
    """Stack the gray band above the hued rows (each band its own width)."""
    gray, huey = split(colors)
    return (pack(gray, gray_cols, colors)
            + pack([p for p, _ in huey], color_cols, colors))


def arrange(cols: int = 12, *, rows: int | None = None) -> list[list[str]]:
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
    gray, _ = split(colors)
    if rows is None:
        width, height = block_size(len(colors), len(gray), cols)
        gray_cols, color_cols = split_columns(
            len(gray), len(colors) - len(gray), width)
        rect = build(colors, width)
    else:
        gray_cols, color_cols = band_widths(
            len(colors), len(gray), cols, rows)
        width = max(gray_cols, color_cols)
        gray_rows = math.ceil(len(gray) / gray_cols) if gray_cols else 0
        hued_rows = (math.ceil((len(colors) - len(gray)) / color_cols)
                     if color_cols else 0)
        height = gray_rows + hued_rows
        rect = build_bands(colors, gray_cols, color_cols)
    log.info("arranged %d icons (%d gray): %dx%d block within %d columns"
             "%s (%d gray cols + %d hued cols)",
             len(colors), len(gray), width, height, cols,
             f" and {rows} rows" if rows is not None else "",
             gray_cols, color_cols)
    log.info(repr(rect))
    return rect


if __name__ == "__main__":
    arrange()
