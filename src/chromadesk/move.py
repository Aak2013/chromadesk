"""chromadesk.move -- put the desktop icons where arrange.build put them.

The desktop is an Explorer view, so icon positions belong to the shell, not the
filesystem: IShellWindows -> IServiceProvider -> IShellBrowser -> IShellView ->
IFolderView2. The view knows nothing about the paths collect.scan produced, so
items are matched through SIGDN_FILESYSPATH; virtual items (UWP tiles, Recycle
Bin, This PC) have no file path and are recognised by SIGDN_NORMALDISPLAY.

SelectAndPositionItems takes view pixels, not cells: a cell is
spacing * (column, row) from the grid origin. Spacing and origin both come from
the view, so icon size, DPI and the listview's inset are already accounted for.

Two groups of icons get placed:
  * the layout block (the colored .lnk icons) fills rows 0..len(rect)-1;
  * every other desktop item (folders, documents, virtual items) is parked in
    free cells that are actually on screen: rows under the block first, then the
    columns to the right of the block. Otherwise those items would sit inside
    the block and be covered by it, or land in a row below the visible desktop.
"""
from __future__ import annotations

import ctypes
import math
import os
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Iterable, Iterator
from uuid import UUID

import chromadesk as cd
from chromadesk import _com
from chromadesk._com import GUID, check_hresult, com_method, owned_com_pointer

# shell32 / ole32: IShellWindows -> IServiceProvider -> IShellBrowser ->
# IShellView -> IFolderView2
_IID_ISHELL_WINDOWS = UUID("85CB6900-4D95-11CF-960C-0080C7F4EE85")
_CLSID_SHELL_WINDOWS = UUID("9BA05972-F6A8-11CF-A442-00A0C90A8F39")
_IID_ISERVICE_PROVIDER = UUID("6D5140C1-7436-11CE-8034-00AA006009FA")
_SID_STOP_LEVEL_BROWSER = UUID("4C96BE40-915C-11CF-99D3-00AA004AE837")
_IID_ISHELL_BROWSER = UUID("000214E2-0000-0000-C000-000000000046")
_IID_IFOLDER_VIEW2 = UUID("1AF3A467-214F-4298-908E-06B03E0B39F9")

# FindWindowSW: CSIDL_DESKTOP, SWC_DESKTOP, SWFO_NEEDDISPATCH
_CSIDL_DESKTOP = 0
_SWC_DESKTOP = 8
_SWFO_NEEDDISPATCH = 1
_VT_I4 = 3
_VT_EMPTY = 0

# FOLDERFLAGS / SVGIO / SIGDN / SVSIF
_FWF_AUTOARRANGE = 0x00000001
_FWF_SNAPTOGRID = 0x00000004
_SVGIO_ALLVIEW = 0x00000002
_SIGDN_NORMALDISPLAY = 0x00000000
_SIGDN_FILESYSPATH = 0x80058000
_SVSI_POSITIONITEM = 0x00000080

_SM_CXVIRTUALSCREEN = 78
_SM_CYVIRTUALSCREEN = 79


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long), ("top", ctypes.c_long),
        ("right", ctypes.c_long), ("bottom", ctypes.c_long),
    ]


class _VARIANT(ctypes.Structure):
    """Enough of VARIANT for FindWindowSW: type tag plus a 16-byte payload.

    The real struct is 16 bytes on x86 and 24 on x64; a larger struct is safe
    here because only pointers to it are passed, never the value by copy.
    """

    _fields_ = [
        ("vt", ctypes.c_ushort),
        ("reserved", ctypes.c_ushort * 3),
        ("value", ctypes.c_byte * 16),
    ]


def _variant_i4(value: int) -> _VARIANT:
    variant = _VARIANT()
    variant.vt = _VT_I4
    ctypes.cast(variant.value, ctypes.POINTER(ctypes.c_long))[0] = value
    return variant


_shell32: ctypes.WinDLL | None = None


def _shell32_module() -> ctypes.WinDLL:
    global _shell32
    if _shell32 is None:
        module = ctypes.WinDLL("shell32", use_last_error=True)
        module.SHGetNameFromIDList.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_wchar_p),
        ]
        module.SHGetNameFromIDList.restype = ctypes.c_long
        _shell32 = module
    return _shell32


_user32: ctypes.WinDLL | None = None


def _user32_module() -> ctypes.WinDLL:
    global _user32
    if _user32 is None:
        module = ctypes.WinDLL("user32", use_last_error=True)
        module.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
        module.FindWindowW.restype = ctypes.c_void_p
        module.FindWindowExW.argtypes = [
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p,
        ]
        module.FindWindowExW.restype = ctypes.c_void_p
        module.GetClientRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(_RECT)]
        module.GetClientRect.restype = ctypes.c_bool
        module.GetSystemMetrics.argtypes = [ctypes.c_int]
        module.GetSystemMetrics.restype = ctypes.c_int
        _user32 = module
    return _user32


# ---- shell plumbing --------------------------------------------------------

def _query_service(provider: ctypes.c_void_p, service: UUID,
                   interface: UUID) -> ctypes.c_void_p:
    result = ctypes.c_void_p()
    call = com_method(
        provider, 3, ctypes.c_long,
        [ctypes.POINTER(GUID), ctypes.POINTER(GUID),
         ctypes.POINTER(ctypes.c_void_p)],
    )
    service_id = GUID.from_uuid(service)
    interface_id = GUID.from_uuid(interface)
    check_hresult(
        call(provider, ctypes.byref(service_id), ctypes.byref(interface_id),
             ctypes.byref(result)),
        f"IServiceProvider.QueryService({service})",
    )
    return result


def _active_shell_view(browser: ctypes.c_void_p) -> ctypes.c_void_p:
    view = ctypes.c_void_p()
    call = com_method(browser, 15, ctypes.c_long, [ctypes.POINTER(ctypes.c_void_p)])
    check_hresult(call(browser, ctypes.byref(view)),
                  "IShellBrowser.QueryActiveShellView")
    return view


def _desktop_folder_view() -> ctypes.c_void_p:
    """IFolderView2 of the desktop view; caller releases the pointer."""
    ole32 = _com.ole32()
    shell_windows = ctypes.c_void_p()
    class_id = GUID.from_uuid(_CLSID_SHELL_WINDOWS)
    interface_id = GUID.from_uuid(_IID_ISHELL_WINDOWS)
    # ShellWindows lives in explorer.exe, so this is a local-server activation
    # with a marshalled proxy, not an in-proc object.
    check_hresult(
        ole32.CoCreateInstance(
            ctypes.byref(class_id), None, _com.CLSCTX_LOCAL_SERVER,
            ctypes.byref(interface_id), ctypes.byref(shell_windows),
        ),
        "CoCreateInstance(ShellWindows)",
    )

    folder_view = ctypes.c_void_p()
    with owned_com_pointer(shell_windows):
        location = _variant_i4(_CSIDL_DESKTOP)
        root = _VARIANT()
        root.vt = _VT_EMPTY
        dispatch = ctypes.c_void_p()
        find = com_method(shell_windows, 15, ctypes.c_long, [
            ctypes.POINTER(_VARIANT), ctypes.POINTER(_VARIANT), ctypes.c_int,
            ctypes.POINTER(ctypes.c_long), ctypes.c_int,
            ctypes.POINTER(ctypes.c_void_p),
        ])
        # phwnd is typed LONG* in the IDL (4 bytes even on x64) and the
        # marshaller rejects NULL, so hand it a scratch long we then ignore.
        window = ctypes.c_long()
        check_hresult(
            find(shell_windows, ctypes.byref(location), ctypes.byref(root),
                 _SWC_DESKTOP, ctypes.byref(window), _SWFO_NEEDDISPATCH,
                 ctypes.byref(dispatch)),
            "IShellWindows.FindWindowSW(CSIDL_DESKTOP)",
        )
        with owned_com_pointer(dispatch):
            provider = _com.query_interface(dispatch, _IID_ISERVICE_PROVIDER)
            with owned_com_pointer(provider):
                browser = _query_service(
                    provider, _SID_STOP_LEVEL_BROWSER, _IID_ISHELL_BROWSER
                )
                with owned_com_pointer(browser):
                    view = _active_shell_view(browser)
                    with owned_com_pointer(view):
                        folder_view = _com.query_interface(view, _IID_IFOLDER_VIEW2)
    return folder_view


@contextmanager
def _items(
    view: ctypes.c_void_p,
) -> Iterator[list[tuple[ctypes.c_void_p, int]]]:
    """Every (child PIDL, view index), freed when the block exits."""
    count = ctypes.c_int()
    item_count = com_method(
        view, 7, ctypes.c_long, [ctypes.c_uint, ctypes.POINTER(ctypes.c_int)]
    )
    check_hresult(item_count(view, _SVGIO_ALLVIEW, ctypes.byref(count)),
                  "IFolderView.ItemCount")
    item = com_method(
        view, 6, ctypes.c_long, [ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)]
    )
    pidls: list[tuple[ctypes.c_void_p, int]] = []
    try:
        for index in range(count.value):
            pidl = ctypes.c_void_p()
            check_hresult(item(view, index, ctypes.byref(pidl)),
                          f"IFolderView.Item({index})")
            pidls.append((pidl, index))
        yield pidls
    finally:
        for pidl, _ in pidls:
            _com.task_mem_free(pidl)


def _item_position(view: ctypes.c_void_p, pidl: ctypes.c_void_p) -> tuple[int, int]:
    point = _POINT()
    call = com_method(
        view, 11, ctypes.c_long, [ctypes.c_void_p, ctypes.POINTER(_POINT)]
    )
    check_hresult(call(view, pidl, ctypes.byref(point)),
                  "IFolderView.GetItemPosition")
    return point.x, point.y


def _spacing(view: ctypes.c_void_p) -> tuple[int, int]:
    point = _POINT(0, 0)
    call = com_method(view, 12, ctypes.c_long, [ctypes.POINTER(_POINT)])
    check_hresult(call(view, ctypes.byref(point)), "IFolderView.GetSpacing")
    return point.x, point.y


def _name_from_pidl(pidl: ctypes.c_void_p, form: int) -> str:
    name = ctypes.c_wchar_p()
    result = _shell32_module().SHGetNameFromIDList(pidl, form, ctypes.byref(name))
    if result < 0 or not name.value:
        return ""
    try:
        return name.value
    finally:
        _com.task_mem_free(name)


def _folder_flags(view: ctypes.c_void_p) -> int:
    flags = ctypes.c_uint()
    call = com_method(view, 25, ctypes.c_long, [ctypes.POINTER(ctypes.c_uint)])
    try:
        check_hresult(call(view, ctypes.byref(flags)),
                      "IFolderView2.GetCurrentFolderFlags")
    except OSError as exc:
        cd.log.warning("Could not read desktop folder flags: %s", exc)
        return 0
    return int(flags.value)


def _set_folder_flags(view: ctypes.c_void_p, mask: int, flags: int) -> None:
    call = com_method(view, 24, ctypes.c_long, [ctypes.c_uint, ctypes.c_uint])
    check_hresult(call(view, mask, flags),
                  f"IFolderView2.SetCurrentFolderFlags({mask:#x}, {flags:#x})")


def _desktop_listview() -> int:
    """HWND of the desktop icon list, or 0 if Explorer's window chain moved.

    SHELLDLL_DefView lives under Progman normally and under a WorkerW when a
    wallpaper slideshow is active, so both parents are searched.
    """
    user32 = _user32_module()
    parents: list[int] = []
    progman = user32.FindWindowW("Progman", None) or 0
    if progman:
        parents.append(progman)
    worker = None
    while True:
        worker = user32.FindWindowExW(None, worker, "WorkerW", None) or 0
        if not worker:
            break
        parents.append(worker)
    for parent in parents:
        defview = user32.FindWindowExW(parent, None, "SHELLDLL_DefView", None)
        if defview:
            listview = user32.FindWindowExW(defview, None, "SysListView32", None)
            if listview:
                return int(listview)
    return 0


@contextmanager
def _physical_pixels() -> Iterator[None]:
    """Measure Win32 geometry in physical pixels for the duration of the block.

    A DPI-unaware host sees GetClientRect as 1440x900 on a 2880x1800 display at
    200%, while the shell reports icon positions in physical pixels (x up to
    2728). Thread-scoped awareness fixes the measurement without changing the
    rest of the host process.
    """
    user32 = _user32_module()
    set_context = getattr(user32, "SetThreadDpiAwarenessContext", None)
    previous = None
    if set_context is not None:
        set_context.argtypes = [ctypes.c_void_p]
        set_context.restype = ctypes.c_void_p
        previous = set_context(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
    try:
        yield
    finally:
        if previous:
            set_context(previous)


def _grid_size(origin: tuple[int, int],
               spacing: tuple[int, int]) -> tuple[int, int]:
    """(columns, rows) of cells that fit on screen, in physical pixels."""
    width = height = 0
    with _physical_pixels():
        listview = _desktop_listview()
        if listview:
            rect = _RECT()
            if _user32_module().GetClientRect(listview, ctypes.byref(rect)):
                width = rect.right - rect.left
                height = rect.bottom - rect.top
        if width <= 0 or height <= 0:
            user32 = _user32_module()
            width = user32.GetSystemMetrics(_SM_CXVIRTUALSCREEN)
            height = user32.GetSystemMetrics(_SM_CYVIRTUALSCREEN)
    return (columns_for(width, origin, spacing),
            rows_for(height, origin, spacing))


def grid_columns(origin: tuple[int, int], spacing: tuple[int, int]) -> int:
    return _grid_size(origin, spacing)[0]


def grid_rows(origin: tuple[int, int], spacing: tuple[int, int]) -> int:
    return _grid_size(origin, spacing)[1]


def columns_for(width: int, origin: tuple[int, int],
                spacing: tuple[int, int]) -> int:
    """Cells fitting in `width` pixels, counting from the grid origin."""
    if width <= 0 or spacing[0] <= 0:
        return 1
    return max(1, (width - origin[0]) // spacing[0])


def rows_for(height: int, origin: tuple[int, int],
             spacing: tuple[int, int]) -> int:
    """Cells fitting in `height` pixels, counting from the grid origin."""
    if height <= 0 or spacing[1] <= 0:
        return 1
    return max(1, (height - origin[1]) // spacing[1])


def desktop_grid() -> tuple[tuple[int, int], tuple[int, int], int, int]:
    """(origin, spacing, columns, rows) of the visible desktop grid, read-only."""
    if os.name != "nt":
        raise OSError("The desktop view is only available on Windows")
    with _com.com_apartment():
        view = _desktop_folder_view()
        with owned_com_pointer(view):
            spacing = _spacing(view)
            positions: list[tuple[int, int]] = []
            with _items(view) as pidls:
                for pidl, _ in pidls:
                    try:
                        positions.append(_item_position(view, pidl))
                    except OSError:
                        pass
            origin = grid_origin(positions, spacing)
            columns, rows = _grid_size(origin, spacing)
            return origin, spacing, columns, rows


# ---- public model ----------------------------------------------------------

@dataclass(frozen=True)
class DesktopItem:
    """One icon in the desktop view: what it is and where it sits."""

    name: str               # what the user sees (SIGDN_NORMALDISPLAY)
    path: str               # filesystem path; "" for virtual items
    position: tuple[int, int]

    def __str__(self) -> str:
        return self.path or self.name


@dataclass(frozen=True)
class DesktopSnapshot:
    """Read-only picture of the desktop view."""

    items: list[DesktopItem]
    spacing: tuple[int, int]
    flags: int

    @property
    def auto_arrange(self) -> bool:
        return bool(self.flags & _FWF_AUTOARRANGE)

    @property
    def snap_to_grid(self) -> bool:
        return bool(self.flags & _FWF_SNAPTOGRID)


@dataclass(frozen=True)
class Placement:
    """Where one icon lands, in grid terms and in view pixels."""

    label: str                                # file name or display name
    path: str                                 # "" for virtual items
    row: int
    column: int
    point: tuple[int, int]
    parked: bool = False                      # True: leftover strip, not the block

    def __str__(self) -> str:
        return self.path or self.label


@dataclass
class MoveReport:
    """What the shell accepted, what it refused, and what was missing."""

    placed: list[Placement] = field(default_factory=list)   # layout block
    parked: list[Placement] = field(default_factory=list)   # leftover strip
    planned: list[Placement] = field(default_factory=list)  # dry run only
    missing: list[str] = field(default_factory=list)
    failed: list[tuple[str, str]] = field(default_factory=list)
    spacing: tuple[int, int] = (0, 0)
    origin: tuple[int, int] = (0, 0)
    columns: int = 0
    rows: int = 0
    flags_before: int = 0
    flags_after: int = 0


@dataclass
class _Located:
    """An item of the view, alive only while its PIDL is."""

    pidl: ctypes.c_void_p
    index: int
    path: str
    name: str
    position: tuple[int, int] | None


def _key(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def cells(rect: list[list[str]]) -> dict[str, tuple[int, int]]:
    """Normalised path -> (row, column) for every icon the layout mentions.

    Empty strings are padding cells from a short band and keep their column
    position without becoming an icon.
    """
    return {
        _key(path): (row, column)
        for row, paths in enumerate(rect)
        for column, path in enumerate(paths)
        if path
    }


def grid_origin(positions: Iterable[tuple[int, int]],
                spacing: tuple[int, int]) -> tuple[int, int]:
    """Top-left cell of the icon grid, in view pixels.

    The listview insets its first cell instead of starting at (0, 0) (27, 3 on
    this machine), so the origin has to be read back from icons that are already
    on the grid. The most common remainder wins, so a few hand-dragged icons
    cannot shift the whole block off the grid.
    """
    if spacing[0] <= 0 or spacing[1] <= 0:
        return (0, 0)
    remainders = Counter(
        (x % spacing[0], y % spacing[1]) for x, y in positions
    )
    return remainders.most_common(1)[0][0] if remainders else (0, 0)


def grid_point(row: int, column: int, spacing: tuple[int, int],
               origin: tuple[int, int] = (0, 0)) -> tuple[int, int]:
    """View pixel for a grid cell; (+1 column) goes right, (+1 row) goes down."""
    return (
        origin[0] + column * spacing[0],
        origin[1] + row * spacing[1],
    )


def parking_cells(block_width: int, block_rows: int, count: int,
                  columns: int, rows: int) -> list[tuple[int, int]]:
    """Cells for the items that are not part of the layout block.

    Free cells are taken in this order:
      1. rows under the block, left to right, but only rows on screen;
      2. columns to the right of the block, top to bottom (a block that fills
         the desktop height still has room beside it instead of spilling into
         an invisible row below);
      3. below the visible grid, only if the desktop is too small for everything.
    The caller checks the last case and warns: rows >= `rows` are off screen.
    """
    if count <= 0:
        return []
    columns = max(1, columns)
    result: list[tuple[int, int]] = []

    for row in range(block_rows, max(block_rows, rows)):
        for column in range(columns):
            if len(result) < count:
                result.append((row, column))

    for column in range(max(block_width, 0), columns):
        for row in range(block_rows):
            if len(result) < count:
                result.append((row, column))

    row = max(rows, block_rows)
    while len(result) < count:
        for column in range(columns):
            if len(result) < count:
                result.append((row, column))
        row += 1
    return result


def snapshot() -> DesktopSnapshot:
    """Read items, spacing and folder flags from the desktop. Changes nothing."""
    if os.name != "nt":
        raise OSError("The desktop view is only available on Windows")
    with _com.com_apartment():
        view = _desktop_folder_view()
        with owned_com_pointer(view):
            items: list[DesktopItem] = []
            with _items(view) as pidls:
                for pidl, index in pidls:
                    try:
                        position = _item_position(view, pidl)
                    except OSError as exc:
                        cd.log.warning("Desktop item %d has no position: %s",
                                       index, exc)
                        continue
                    path = _name_from_pidl(pidl, _SIGDN_FILESYSPATH)
                    name = _name_from_pidl(pidl, _SIGDN_NORMALDISPLAY)
                    items.append(DesktopItem(name=name or path, path=path,
                                             position=position))
            return DesktopSnapshot(items=items, spacing=_spacing(view),
                                   flags=_folder_flags(view))


def move(rect: list[list[str]], *, origin: tuple[int, int] | None = None,
         dry_run: bool = False) -> MoveReport:
    """Place the layout block, then park every other desktop item below it.

    Icons the layout does not mention are not left where they are: they would
    sit under the block. They move to the free strip on the row under the block
    and are listed in `report.parked`. With `dry_run`, positions are computed
    and logged but nothing changes, folder flags included.
    """
    if os.name != "nt":
        raise OSError("Moving desktop icons is only available on Windows")
    wanted = cells(rect)
    report = MoveReport()
    with _com.com_apartment():
        view = _desktop_folder_view()
        with owned_com_pointer(view):
            report.spacing = _spacing(view)
            report.flags_before = _folder_flags(view)
            if not dry_run and report.flags_before & _FWF_AUTOARRANGE:
                # Auto arrange owns the positions: whatever we set is reverted
                # on the next refresh. Snap-to-grid is left alone because the
                # points we pass are already exact grid cells.
                cd.log.warning(
                    "Auto arrange was on (flags %#x); turning it off so icons "
                    "can be placed", report.flags_before,
                )
                try:
                    _set_folder_flags(view, _FWF_AUTOARRANGE, 0)
                except OSError as exc:
                    cd.log.warning("Could not turn off auto arrange: %s", exc)
            _walk(view, wanted, max((len(row) for row in rect), default=0),
                  len(rect), report, origin, dry_run)
            report.flags_after = _folder_flags(view)
            if not dry_run and report.flags_after & _FWF_AUTOARRANGE:
                cd.log.warning(
                    "Auto arrange is still on; the shell will undo the new "
                    "positions on its next refresh",
                )

    moved = report.placed + report.parked
    seen = {_key(placement.path) for placement in moved if placement.path}
    seen.update(_key(placement.path) for placement in report.planned
                if placement.path)
    report.missing = [
        path for row in rect for path in row
        if path and _key(path) not in seen
    ]
    _log(report, len(wanted), dry_run)
    return report


def _locate(view: ctypes.c_void_p,
            pidls: list[tuple[ctypes.c_void_p, int]]) -> list[_Located]:
    located: list[_Located] = []
    for pidl, index in pidls:
        path = _name_from_pidl(pidl, _SIGDN_FILESYSPATH)
        name = _name_from_pidl(pidl, _SIGDN_NORMALDISPLAY)
        try:
            position: tuple[int, int] | None = _item_position(view, pidl)
        except OSError as exc:
            cd.log.warning("Desktop item %d has no position: %s", index, exc)
            position = None
        located.append(_Located(pidl=pidl, index=index, path=path,
                                name=name or path or f"item {index}",
                                position=position))
    return located


def _place_one(view: ctypes.c_void_p, place, pidl: ctypes.c_void_p,
               placement: Placement, report: MoveReport) -> None:
    point = _POINT(*placement.point)
    array = (ctypes.c_void_p * 1)()
    array[0] = pidl
    try:
        check_hresult(
            place(view, 1, array, ctypes.byref(point), _SVSI_POSITIONITEM),
            f"SelectAndPositionItems({placement.label!r})",
        )
    except OSError as exc:
        report.failed.append((placement.label, str(exc)))
        cd.log.warning("Could not place %r at %s: %s", placement.label,
                       placement.point, exc)
    else:
        if placement.parked:
            report.parked.append(placement)
        else:
            report.placed.append(placement)


def _walk(view: ctypes.c_void_p, wanted: dict[str, tuple[int, int]],
          block_width: int, block_rows: int, report: MoveReport,
          origin: tuple[int, int] | None, dry_run: bool) -> None:
    with _items(view) as pidls:
        located = _locate(view, pidls)

        if origin is None:
            origin = grid_origin(
                (item.position for item in located if item.position is not None),
                report.spacing,
            )
        report.origin = origin
        report.columns, report.rows = _grid_size(origin, report.spacing)
        if block_rows > report.rows or block_width > report.columns:
            cd.log.warning(
                "Layout block is %dx%d but the desktop only fits %dx%d cells; "
                "some icons will be off screen", block_width, block_rows,
                report.columns, report.rows,
            )

        block: list[tuple[_Located, tuple[int, int]]] = []
        leftovers: list[_Located] = []
        for item in located:
            cell = wanted.get(_key(item.path)) if item.path else None
            if cell is None:
                leftovers.append(item)
            else:
                block.append((item, cell))

        # Keep the leftovers in the order the user sees them: top to bottom,
        # left to right. Items without a position go last.
        leftovers.sort(key=lambda item: (
            item.position is None, item.position or (0, 0),
        ))
        park_cells = parking_cells(block_width, block_rows, len(leftovers),
                                   report.columns, report.rows)
        off_screen = sum(1 for row, _ in park_cells if row >= report.rows)
        if off_screen:
            cd.log.warning(
                "%d icons do not fit on the %dx%d desktop grid and are placed "
                "below the visible rows", off_screen, report.columns, report.rows,
            )

        place = com_method(view, 16, ctypes.c_long, [
            ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(_POINT), ctypes.c_uint,
        ])

        for item, (row, column) in block:
            x, y = grid_point(row, column, report.spacing, origin)
            placement = Placement(
                label=os.path.basename(item.path), path=item.path,
                row=row, column=column, point=(x, y),
            )
            if dry_run:
                report.planned.append(placement)
            else:
                _place_one(view, place, item.pidl, placement, report)

        for item, (row, column) in zip(leftovers, park_cells):
            x, y = grid_point(row, column, report.spacing, origin)
            placement = Placement(
                label=os.path.basename(item.path) if item.path else item.name,
                path=item.path, row=row, column=column, point=(x, y),
                parked=True,
            )
            if dry_run:
                report.planned.append(placement)
            else:
                _place_one(view, place, item.pidl, placement, report)


def _names(labels: list[str], limit: int = 8) -> str:
    shown = ", ".join(labels[:limit])
    return shown + (f" ... (+{len(labels) - limit})" if len(labels) > limit else "")


def _log(report: MoveReport, wanted: int, dry_run: bool) -> None:
    cx, cy = report.spacing
    if dry_run:
        layout_count = sum(1 for item in report.planned if not item.parked)
        parked_count = len(report.planned) - layout_count
    else:
        layout_count, parked_count = len(report.placed), len(report.parked)
    cd.log.info(
        "%s %d icons (%d layout + %d parked) at origin (%d, %d); "
        "spacing %dx%d, grid %dx%d, flags %#x -> %#x",
        "DRY RUN: would place" if dry_run else "placed",
        layout_count + parked_count, layout_count, parked_count,
        report.origin[0], report.origin[1], cx, cy,
        report.columns, report.rows, report.flags_before, report.flags_after,
    )
    for placement in report.planned:
        cd.log.info("  %-4s %-30s r%d c%d -> (%d, %d)",
                    "park" if placement.parked else "grid",
                    placement.label, placement.row, placement.column,
                    *placement.point)
    if report.missing:
        cd.log.warning("%d layout icons are not on the desktop: %s",
                       len(report.missing),
                       _names([os.path.basename(p) for p in report.missing]))
    if report.failed:
        cd.log.warning("%d icons could not be placed: %s",
                       len(report.failed),
                       _names([label for label, _ in report.failed]))
        for label, message in report.failed:
            cd.log.warning("  %s: %s", label, message)


def parking_rows_for(count: int, columns: int) -> int:
    """Rows needed to park `count` leftovers below a block `columns` wide."""
    if count <= 0:
        return 0
    return math.ceil(count / max(1, columns))


def fits_on_desktop(block_rows: int, leftovers: int, columns: int,
                    rows: int) -> bool:
    """True when the block plus a full-width parking strip fits on screen."""
    return block_rows + parking_rows_for(leftovers, columns) <= rows


def _leftover_count(items: list[DesktopItem],
                    rect: list[list[str]]) -> int:
    wanted = cells(rect)
    on_block = sum(
        1 for item in items if item.path and _key(item.path) in wanted
    )
    return len(items) - on_block


def _fitting_layout(arrange, start_cols: int, desktop_columns: int,
                    desktop_rows: int,
                    items: list[DesktopItem]) -> list[list[str]]:
    """Arrange into the rows left over after parking space is reserved.

    On an 8-row desktop with 12 leftovers, one row is parked items and the
    shortcut block may use 7 rows; the layout fills those 7 rows (43 icons
    become a 7x7 block) instead of collapsing into a wide 15x3 strip. If the
    requested column limit is too narrow to reach the needed height, widen up
    to the desktop width. If no width fits, keep the probe layout and let the
    parking fall back to columns beside the block.
    """
    start_cols = max(1, start_cols)
    probe = arrange(start_cols)
    if not probe:
        return probe
    leftovers = _leftover_count(items, probe)
    parking_rows = parking_rows_for(leftovers, desktop_columns)
    max_block_rows = desktop_rows - parking_rows

    if max_block_rows >= 1:
        widths = [start_cols]
        if desktop_columns > start_cols:
            widths += list(range(start_cols + 1, desktop_columns + 1))
        for width in widths:
            rect = arrange(width, rows=max_block_rows)
            if not rect:
                return rect
            if len(rect) <= max_block_rows:
                block_width = max((len(row) for row in rect), default=0)
                if width != start_cols:
                    cd.log.info(
                        "Layout widened from %d to %d columns to use %d rows",
                        start_cols, width, len(rect),
                    )
                cd.log.info(
                    "layout block %dx%d; %d row(s) kept below for parking "
                    "%d items",
                    block_width, len(rect), desktop_rows - len(rect),
                    leftovers,
                )
                return rect

    cd.log.warning(
        "No layout leaves a clear row for all leftovers on the %d-row "
        "desktop; parking will use columns beside the block",
        desktop_rows,
    )
    return probe


def run(cols: int | None = None, *, dry_run: bool = False,
        backup: bool = True) -> MoveReport:
    """Arrange the desktop icons by color, then move them onto the grid.

    `cols` defaults to the number of grid columns that actually fit on the
    desktop. The layout reserves the rows needed to park the non-layout items
    and fills the rows that remain, so an 8-row desktop becomes a 7-row block
    plus the parking row instead of pushing leftovers below the screen. A real
    run saves the current layout to JSON first, so
    `python -m chromadesk.backup restore` can put every icon back.
    """
    from chromadesk.arrange import arrange

    _, _, desktop_columns, desktop_rows = desktop_grid()
    items = snapshot().items
    start_cols = cols if cols is not None else desktop_columns
    rect = _fitting_layout(arrange, start_cols, desktop_columns,
                           desktop_rows, items)
    if not rect:
        cd.log.warning("Nothing to move: the layout is empty")
        return MoveReport()
    if backup and not dry_run:
        from chromadesk.backup import save

        saved = save()
        cd.log.info("layout saved before moving: %s", saved)
        print(f"layout backup: {saved}")
    return move(rect, dry_run=dry_run)


if __name__ == "__main__":
    import sys

    run(dry_run="--dry-run" in sys.argv)
