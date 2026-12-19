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
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Iterable, cast

import chromadesk as cd
from PIL import Image
from coloraide import Color

if TYPE_CHECKING:
    from chromadesk.icons import IconOrigin

# ---- tunable decisions (business judgments, not formulas) ----
SAMPLE_SIZE = 64          # thumbnail edge for speed; dominant color doesn't need full res
ALPHA_THRESHOLD = 200     # ~79% opacity: below this a pixel is not trustworthy
EXTREME_LO = 30           # near-black (any channel min) ...
EXTREME_HI = 230          # ... or near-white: suspect background pixels
EXTREME_WEIGHT = 0.25     # how much an extreme pixel counts
OPAQUE_FALLBACK = 0.15    # if <15% pixels pass alpha filter, fall back to no filtering
QUANT_BITS = 4            # quantize channels to 4 bits -> 16^3 buckets
FALLBACK_ALPHA_POWER = 3  # low-opacity images: favour the opaque core over soft shadows

Oklch = tuple[float, float, float]  # (L 0~1, C, H; H=-1 for achromatic colors)
ACHROMATIC = 0.04  # below this chroma a color has no usable hue
EDGE_LO, EDGE_HI = 0.030, 0.060  # chroma band worth flagging: one nudge flips it


@dataclass(frozen=True)
class Sample:
    """What the dominant-colour pass found, plus how much to trust it."""

    rgb: tuple[float, float, float]
    share: float   # winning quantized bucket's share of the total weight
    opaque: float  # share of pixels above ALPHA_THRESHOLD
    pixels: int    # pixels actually sampled

OVERRIDES_PATH = Path(__file__).parent / "overrides.json"


def _quantize(rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    shift = 8 - QUANT_BITS
    return (rgb[0] >> shift, rgb[1] >> shift, rgb[2] >> shift)


def _counts(alpha: int, use_alpha: bool) -> bool:
    """Fully transparent pixels carry no colour; in fallback mode fade by alpha."""
    if alpha == 0:
        return False
    return not use_alpha or alpha > ALPHA_THRESHOLD


def _weight(alpha: int, use_alpha: bool) -> float:
    """Pixel weight: opaque pixels count fully, fallback fades low alpha fast.

    A soft drop shadow can cover far more pixels than the artwork itself. With
    linear alpha weighting that shadow wins the dominant-colour vote and a
    colourful icon is reported as dark gray, so the fallback uses alpha cubed.
    """
    if use_alpha:
        return 1.0
    return (alpha / 255) ** FALLBACK_ALPHA_POWER


def sample_icon(img: Image.Image) -> Sample | None:
    """Weighted dominant cluster of an RGBA image: mean RGB plus its confidence."""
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
        if not _counts(a, use_alpha):
            continue
        w = float(n) * _weight(a, use_alpha)
        if min(r, g, b) > EXTREME_HI or max(r, g, b) < EXTREME_LO:
            w *= EXTREME_WEIGHT
        bucket = _quantize((r, g, b))
        weighted[bucket] = weighted.get(bucket, 0.0) + w

    if not weighted:
        cd.log.warning("No visible pixels in image, no color")
        return None
    peak = max(weighted, key=weighted.__getitem__)

    # mean of the original pixels inside the peak bucket (quantized values distort)
    sum_r = sum_g = sum_b = sum_w = 0.0
    for (r, g, b, a), n in counter.items():
        if not _counts(a, use_alpha):
            continue
        if _quantize((r, g, b)) == peak:
            weight = n * _weight(a, use_alpha)
            sum_r += r * weight
            sum_g += g * weight
            sum_b += b * weight
            sum_w += weight
    if sum_w == 0:
        return None
    weight = sum(weighted.values())
    return Sample(
        rgb=(sum_r / sum_w / 255, sum_g / sum_w / 255, sum_b / sum_w / 255),
        share=weighted[peak] / weight if weight else 0.0,
        opaque=opaque / total,
        pixels=total,
    )


def representative_rgb(img: Image.Image) -> tuple[float, float, float] | None:
    """Mean RGB (0~1) of the dominant cluster, without the extra statistics."""
    sample = sample_icon(img)
    return None if sample is None else sample.rgb


def representative_color(img: Image.Image) -> tuple[Oklch, Sample] | None:
    """Image -> ((L, C, H), sample). Achromatic colors use H=-1: no hue exists."""
    sample = sample_icon(img)
    if sample is None:
        return None
    oklch = Color("srgb", sample.rgb).convert("oklch")
    lightness, chroma, hue = oklch[0], oklch[1], oklch[2]
    if chroma < ACHROMATIC:
        hue = -1.0
    elif not math.isfinite(hue):
        cd.log.warning("Invalid Oklch hue for representative RGB %r", sample.rgb)
        return None
    return (lightness, chroma, hue), sample


# ---- overrides -------------------------------------------------------------
def load_overrides() -> dict[str, Oklch]:
    if not OVERRIDES_PATH.exists():
        return {}
    data = json.loads(OVERRIDES_PATH.read_text(encoding="utf-8"))
    return {k: tuple(v) for k, v in data.items()}


def colors_for(
    icons: dict[str, Image.Image | None],
    origins: dict[str, "IconOrigin"] | None = None,
) -> dict[str, Oklch]:
    overrides = load_overrides()
    result: dict[str, Oklch] = {}
    for path, img in icons.items():
        name = os.path.basename(path)
        if name in overrides:
            result[path] = overrides[name]
            log_color(path, overrides[name], None, origins, "override")
            continue
        if img is None:
            cd.log.warning("No icon extracted, no color: %r", path)
            continue
        found = representative_color(img)
        if found is None:
            cd.log.warning("No representative color for %r", path)
            continue
        lch, sample = found
        result[path] = lch
        log_color(path, lch, sample, origins)
    return result


def log_color(
    path: str,
    lch: Oklch,
    sample: Sample | None,
    origins: dict[str, "IconOrigin"] | None,
    note: str = "",
) -> None:
    """One line per icon: everything needed to explain where it landed."""
    lightness, chroma, hue = lch
    origin = str(origins[path]) if origins and path in origins else "unknown source"
    stats = (
        f"opaque={sample.opaque:.2f} cluster={sample.share:.2f} px={sample.pixels}"
        if sample is not None else "no sample"
    )
    edge = "  <- near achromatic cutoff" if EDGE_LO <= chroma <= EDGE_HI else ""
    cd.log.info(
        "color %-30s %-32s %s L=%.3f C=%.4f H=%-6s%s%s",
        os.path.splitext(os.path.basename(path))[0], origin, stats,
        lightness, chroma, "gray" if hue < 0 else f"{hue:.1f}",
        f" [{note}]" if note else "", edge,
    )


# ---- swatches preview -------------------------------------------------------
def show_swatches(colors: dict[str, Oklch]) -> None:
    for path, (L, C, H) in sorted(colors.items(), key=lambda kv: kv[1][2]):
        hue = "gray" if H < 0 else f"{H:5.1f}\N{DEGREE SIGN}"
        print(f"L={L:.2f} C={C:.3f} H={hue:>5}  {Path(path).stem}")