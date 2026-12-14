"""chromadesk.screen -- the Windows desktop icon grid.

Every icon sits on a cell of a fixed grid: column/row pitch from
SPI_GETICONMETRICS, visible cells from SPI_GETWORKAREA divided by that pitch.
Everything that decides "how many per row" reads it from here, so the arranged
rectangle lands on real cells instead of a guessed width.

Deliberately not calling SetProcessDpiAwareness: both queries are virtualized by
the same scale factor, so the quotient is identical either way (19x11 here), and
flipping the process DPI state mid-run changes the size icons.py extracts, which
nudges borderline hues across the gray threshold.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

import chromadesk as cd

_SPI_GETICONMETRICS = 0x002D
_SPI_GETWORKAREA = 0x0030
_FALLBACK = (12, 6)  # 96 dpi, 1024x768; only used when the query fails


class _LOGFONTW(ctypes.Structure):
    _fields_ = [
        ("lfHeight", wintypes.LONG),
        ("lfWidth", wintypes.LONG),
        ("lfEscapement", wintypes.LONG),
        ("lfOrientation", wintypes.LONG),
        ("lfWeight", wintypes.LONG),
        ("lfItalic", ctypes.c_byte),
        ("lfUnderline", ctypes.c_byte),
        ("lfStrikeOut", ctypes.c_byte),
        ("lfCharSet", ctypes.c_byte),
        ("lfOutPrecision", ctypes.c_byte),
        ("lfClipPrecision", ctypes.c_byte),
        ("lfQuality", ctypes.c_byte),
        ("lfPitchAndFamily", ctypes.c_byte),
        ("lfFaceName", wintypes.WCHAR * 32),
    ]


class _ICONMETRICSW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("iHorzSpacing", ctypes.c_int),
        ("iVertSpacing", ctypes.c_int),
        ("iTitleWrap", ctypes.c_int),
        ("lfFont", _LOGFONTW),
    ]


def _user32() -> ctypes.WinDLL:
    return ctypes.WinDLL("user32", use_last_error=True)


def icon_spacing() -> tuple[int, int]:
    """(horizontal, vertical) pitch of the desktop grid."""
    user32 = _user32()
    metrics = _ICONMETRICSW()
    metrics.cbSize = ctypes.sizeof(_ICONMETRICSW)
    if not user32.SystemParametersInfoW(_SPI_GETICONMETRICS, metrics.cbSize,
                                        ctypes.byref(metrics), 0):
        cd.log.warning("SPI_GETICONMETRICS failed, error %d", ctypes.get_last_error())
        return 0, 0
    return metrics.iHorzSpacing, metrics.iVertSpacing


def work_area() -> tuple[int, int]:
    """(width, height) of the desktop work area."""
    user32 = _user32()
    rect = wintypes.RECT()
    if not user32.SystemParametersInfoW(_SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
        cd.log.warning("SPI_GETWORKAREA failed, error %d", ctypes.get_last_error())
        return 0, 0
    return rect.right - rect.left, rect.bottom - rect.top


def grid_size() -> tuple[int, int]:
    """(columns, rows) of icon cells that fit on the desktop."""
    pitch_x, pitch_y = icon_spacing()
    width, height = work_area()
    if pitch_x <= 0 or pitch_y <= 0 or width <= 0 or height <= 0:
        cd.log.warning("Cannot measure the desktop grid, falling back to %dx%d", *_FALLBACK)
        return _FALLBACK
    cols, rows = width // pitch_x, height // pitch_y
    cd.log.info("desktop grid %dx%d cells (pitch %dx%d, work area %dx%d)",
                cols, rows, pitch_x, pitch_y, width, height)
    return cols, rows
