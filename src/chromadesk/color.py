"""chromadesk.color -- representative colors in Oklch.

Pipeline: RGBA image -> weighted quantized dominant cluster -> mean RGB -> Oklch.
Manual corrections live in overrides.json next to this file.
Requires: pip install coloraide
"""
# AI generated
from __future__ import annotations

import json
import math
import os
from collections import Counter
from pathlib import Path
from typing import Iterable, cast

import chromadesk as cd
from PIL import Image
from coloraide import Color

# ---- tunable decisions (business judgments, not formulas) ----
SAMPLE_SIZE = 64          # thumbnail edge for speed; dominant color doesn't need full res
ALPHA_THRESHOLD = 200     # ~79% opacity: below this a pixel is not trustworthy
EXTREME_LO = 30           # near-black (any channel min) ...
EXTREME_HI = 230          # ... or near-white: suspect background pixels
EXTREME_WEIGHT = 0.25     # how much an extreme pixel counts
OPAQUE_FALLBACK = 0.15    # if <15% pixels pass alpha filter, fall back to no filtering
QUANT_BITS = 4            # quantize channels to 4 bits -> 16^3 buckets

Oklch = tuple[float, float, float]  # (L 0~1, C, H; H=-1 for achromatic colors)

OVERRIDES_PATH = Path(__file__).parent / "overrides.json"


def _quantize(rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    shift = 8 - QUANT_BITS
    return (rgb[0] >> shift, rgb[1] >> shift, rgb[2] >> shift)


def representative_rgb(img: Image.Image) -> tuple[float, float, float] | None:
    """Weighted dominant cluster of an RGBA image, returned as mean RGB (0~1)."""
    img = img.convert("RGBA")
    img.thumbnail((SAMPLE_SIZE, SAMPLE_SIZE))
    pixels = cast(Iterable[tuple[int, int, int, int]], img.getdata())
    counter: Counter[tuple[int, int, int, int]] = Counter(pixels)

    total = sum(counter.values())
    if total == 0:
        cd.log.warning("Empty image, no color")
        return None

    opaque = sum(n for (_, _, _, a), n in counter.items() if a > ALPHA_THRESHOLD)
    use_alpha = opaque / total >= OPAQUE_FALLBACK
    if not use_alpha:
        cd.log.debug("Only %.0f%% opaque pixels, falling back to no alpha filter",
                     100 * opaque / total)

    weighted: dict[tuple[int, int, int], float] = {}
    for (r, g, b, a), n in counter.items():
        if use_alpha and a <= ALPHA_THRESHOLD:
            continue
        w = float(n)
        if min(r, g, b) > EXTREME_HI or max(r, g, b) < EXTREME_LO:
            w = n * EXTREME_WEIGHT
        bucket = _quantize((r, g, b))
        weighted[bucket] = weighted.get(bucket, 0.0) + w

    peak = max(weighted, key=weighted.__getitem__)

    # mean of the original pixels inside the peak bucket (quantized values distort)
    sum_r = sum_g = sum_b = sum_w = 0.0
    for (r, g, b, a), n in counter.items():
        if use_alpha and a <= ALPHA_THRESHOLD:
            continue
        if _quantize((r, g, b)) == peak:
            sum_r += r * n
            sum_g += g * n
            sum_b += b * n
            sum_w += n
    if sum_w == 0:
        return None
    return sum_r / sum_w / 255, sum_g / sum_w / 255, sum_b / sum_w / 255


def representative_color(img: Image.Image) -> Oklch | None:
    """Image -> (L, C, H). Achromatic colors use H=-1 because hue is undefined."""
    rgb = representative_rgb(img)
    if rgb is None:
        return None
    oklch = Color("srgb", rgb).convert("oklch")
    lightness, chroma, hue = oklch[0], oklch[1], oklch[2]
    if chroma < 0.04:
        hue = -1.0
    elif not math.isfinite(hue):
        cd.log.warning("Invalid Oklch hue for representative RGB %r", rgb)
        return None
    return lightness, chroma, hue


# ---- overrides -------------------------------------------------------------
def load_overrides() -> dict[str, Oklch]:
    if not OVERRIDES_PATH.exists():
        return {}
    data = json.loads(OVERRIDES_PATH.read_text(encoding="utf-8"))
    return {k: tuple(v) for k, v in data.items()}


def colors_for(icons: dict[str, Image.Image | None]) -> dict[str, Oklch]:
    overrides = load_overrides()
    result: dict[str, Oklch] = {}
    for path, img in icons.items():
        name = os.path.basename(path)
        if name in overrides:
            result[path] = overrides[name]
            continue
        if img is None:
            cd.log.warning("No icon extracted, no color: %r", path)
            continue
        c = representative_color(img)
        if c is None:
            cd.log.warning("No representative color for %r", path)
            continue
        result[path] = c
    return result


# ---- swatches preview -------------------------------------------------------
def show_swatches(colors: dict[str, Oklch]) -> None:
    for path, (L, C, H) in sorted(colors.items(), key=lambda kv: kv[1][2]):
        hue = "gray" if H < 0 else f"{H:5.1f}\N{DEGREE SIGN}"
        print(f"L={L:.2f} C={C:.3f} H={hue:>5}  {Path(path).stem}")