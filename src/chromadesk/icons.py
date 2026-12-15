from __future__ import annotations
# AI generated
import ctypes
import os
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Generator, Iterable
from uuid import UUID

import chromadesk as cd
import chromadesk.collect as col

if TYPE_CHECKING:
    from PIL.Image import Image as PILImage


_WINFUNCTYPE = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)
_RPC_E_CHANGED_MODE = -2147417850
_DI_NORMAL = 0x0003
_DIB_RGB_COLORS = 0
_BI_RGB = 0
_SIIGBF_RESIZETOFIT = 0
_CLSCTX_INPROC_SERVER = 1
_SLGP_RAWPATH = 0x0004
_MAX_PATH = 32768

_IID_SHELL_ITEM_IMAGE_FACTORY = UUID("bcc18b79-ba16-442f-80c4-8a59c30c463b")
_CLSID_SHELL_LINK = UUID("00021401-0000-0000-c000-000000000046")
_IID_SHELL_LINK_W = UUID("000214f9-0000-0000-c000-000000000046")
_IID_PERSIST_FILE = UUID("0000010b-0000-0000-c000-000000000046")

failed_items: list[str] = []


@dataclass(frozen=True)
class IconOrigin:
    """Which API produced an icon, and at what source size."""

    method: str
    size: tuple[int, int]
    detail: str = ""

    def __str__(self) -> str:
        text = f"{self.method} {self.size[0]}x{self.size[1]}"
        return f"{text} {self.detail}" if self.detail else text


def _remember(
    origins: dict[str, IconOrigin] | None, path: str, origin: IconOrigin
) -> None:
    if origins is not None:
        origins[path] = origin


_desktop_files: set[str] | None = None


def desktop_files() -> set[str]:
    """Desktop shortcuts, scanned once on first use: importing must not touch the shell."""
    global _desktop_files
    if _desktop_files is None:
        _desktop_files = col.scan()
    return _desktop_files


def __getattr__(name: str) -> object:
    if name == "files":  # keep the old module-level name working, but lazy
        return desktop_files()
    raise AttributeError(name)


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_uuid(cls, value: UUID) -> _GUID:
        return cls.from_buffer_copy(value.bytes_le)


class _SIZE(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.c_uint32),
        ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long),
        ("biPlanes", ctypes.c_uint16),
        ("biBitCount", ctypes.c_uint16),
        ("biCompression", ctypes.c_uint32),
        ("biSizeImage", ctypes.c_uint32),
        ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", ctypes.c_uint32),
        ("biClrImportant", ctypes.c_uint32),
    ]


class _BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", _BITMAPINFOHEADER),
        ("bmiColors", ctypes.c_uint32 * 1),
    ]


class _BITMAP(ctypes.Structure):
    _fields_ = [
        ("bmType", ctypes.c_long),
        ("bmWidth", ctypes.c_long),
        ("bmHeight", ctypes.c_long),
        ("bmWidthBytes", ctypes.c_long),
        ("bmPlanes", ctypes.c_uint16),
        ("bmBitsPixel", ctypes.c_uint16),
        ("bmBits", ctypes.c_void_p),
    ]


class _ICONINFO(ctypes.Structure):
    _fields_ = [
        ("fIcon", ctypes.c_bool),
        ("xHotspot", ctypes.c_uint32),
        ("yHotspot", ctypes.c_uint32),
        ("hbmMask", ctypes.c_void_p),
        ("hbmColor", ctypes.c_void_p),
    ]


def _win32_apis() -> tuple[ctypes.CDLL, ctypes.CDLL, ctypes.CDLL, ctypes.CDLL]:
    if os.name != "nt":
        raise OSError("Windows icon extraction is only available on Windows")

    ole32 = ctypes.WinDLL("ole32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

    ole32.CoInitialize.argtypes = [ctypes.c_void_p]
    ole32.CoInitialize.restype = ctypes.c_long
    ole32.CoUninitialize.argtypes = []
    ole32.CoUninitialize.restype = None
    ole32.CoCreateInstance.argtypes = [
        ctypes.POINTER(_GUID), ctypes.c_void_p, ctypes.c_uint32,
        ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p),
    ]
    ole32.CoCreateInstance.restype = ctypes.c_long

    shell32.SHCreateItemFromParsingName.argtypes = [
        ctypes.c_wchar_p, ctypes.c_void_p, ctypes.POINTER(_GUID),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    shell32.SHCreateItemFromParsingName.restype = ctypes.c_long
    shell32.ExtractIconExW.argtypes = [
        ctypes.c_wchar_p, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint,
    ]
    shell32.ExtractIconExW.restype = ctypes.c_uint

    user32.GetDC.argtypes = [ctypes.c_void_p]
    user32.GetDC.restype = ctypes.c_void_p
    user32.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    user32.ReleaseDC.restype = ctypes.c_int
    user32.DestroyIcon.argtypes = [ctypes.c_void_p]
    user32.DestroyIcon.restype = ctypes.c_bool
    user32.DrawIconEx.argtypes = [
        ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_void_p,
        ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint,
    ]
    user32.DrawIconEx.restype = ctypes.c_bool
    user32.CreateIconIndirect.argtypes = [ctypes.POINTER(_ICONINFO)]
    user32.CreateIconIndirect.restype = ctypes.c_void_p

    gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
    gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
    gdi32.DeleteDC.argtypes = [ctypes.c_void_p]
    gdi32.DeleteDC.restype = ctypes.c_bool
    gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    gdi32.SelectObject.restype = ctypes.c_void_p
    gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
    gdi32.DeleteObject.restype = ctypes.c_bool
    gdi32.CreateDIBSection.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(_BITMAPINFO), ctypes.c_uint,
        ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, ctypes.c_uint32,
    ]
    gdi32.CreateDIBSection.restype = ctypes.c_void_p
    gdi32.CreateBitmap.argtypes = [
        ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p,
    ]
    gdi32.CreateBitmap.restype = ctypes.c_void_p
    gdi32.GetObjectW.argtypes = [
        ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
    ]
    gdi32.GetObjectW.restype = ctypes.c_int
    return ole32, shell32, user32, gdi32


def _check_hresult(result: int, operation: str) -> None:
    if result < 0:
        raise OSError(
            f"{operation} failed (HRESULT 0x{result & 0xFFFFFFFF:08X})"
        )


@contextmanager
def _com_apartment() -> Generator[None, None, None]:
    ole32, _, _, _ = _win32_apis()
    result = int(ole32.CoInitialize(None))
    if result != _RPC_E_CHANGED_MODE:
        _check_hresult(result, "CoInitialize")
    try:
        yield
    finally:
        if result != _RPC_E_CHANGED_MODE:
            ole32.CoUninitialize()


def _com_method(pointer: ctypes.c_void_p, index: int, result_type: type,
                argument_types: list[type]):
    vtable = ctypes.cast(
        pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))
    ).contents
    return ctypes.cast(
        vtable[index],
        _WINFUNCTYPE(result_type, ctypes.c_void_p, *argument_types),
    )


@contextmanager
def _owned_com_pointer(
    pointer: ctypes.c_void_p,
) -> Generator[ctypes.c_void_p, None, None]:
    try:
        yield pointer
    finally:
        if pointer:
            _com_method(pointer, 2, ctypes.c_ulong, [])(pointer)


def _shell_item_hicon(item_path: str) -> tuple[ctypes.c_void_p, tuple[int, int]]:
    _, shell32, user32, gdi32 = _win32_apis()
    iid = _GUID.from_uuid(_IID_SHELL_ITEM_IMAGE_FACTORY)
    item = ctypes.c_void_p()
    result = shell32.SHCreateItemFromParsingName(
        item_path, None, ctypes.byref(iid), ctypes.byref(item)
    )
    _check_hresult(result, f"SHCreateItemFromParsingName({item_path!r})")

    with _owned_com_pointer(item):
        bitmap = ctypes.c_void_p()
        get_image = _com_method(
            item, 3, ctypes.c_long,
            [_SIZE, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p)],
        )
        _check_hresult(
            get_image(item, _SIZE(256, 256), _SIIGBF_RESIZETOFIT,
                      ctypes.byref(bitmap)),
            f"IShellItemImageFactory.GetImage({item_path!r})",
        )
        if not bitmap:
            raise OSError("Shell image factory returned a null bitmap")
        try:
            dimensions = _BITMAP()
            if not gdi32.GetObjectW(bitmap, ctypes.sizeof(dimensions),
                                    ctypes.byref(dimensions)):
                raise ctypes.WinError(ctypes.get_last_error())
            mask_stride = ((dimensions.bmWidth + 15) // 16) * 2
            mask_data = (ctypes.c_ubyte * (mask_stride * dimensions.bmHeight))()
            mask = gdi32.CreateBitmap(
                dimensions.bmWidth, dimensions.bmHeight, 1, 1,
                ctypes.byref(mask_data),
            )
            if not mask:
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                info = _ICONINFO(True, 0, 0, mask, bitmap)
                icon = user32.CreateIconIndirect(ctypes.byref(info))
                if not icon:
                    raise ctypes.WinError(ctypes.get_last_error())
                return icon, (dimensions.bmWidth, dimensions.bmHeight)
            finally:
                gdi32.DeleteObject(mask)
        finally:
            gdi32.DeleteObject(bitmap)


def _hicon_to_pil(icon: ctypes.c_void_p) -> PILImage:
    from PIL import Image

    _, _, user32, gdi32 = _win32_apis()
    screen_dc = user32.GetDC(None)
    if not screen_dc:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        memory_dc = gdi32.CreateCompatibleDC(screen_dc)
        if not memory_dc:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            width = height = 256
            info = _BITMAPINFO(
                _BITMAPINFOHEADER(
                    ctypes.sizeof(_BITMAPINFOHEADER), width, -height,
                    1, 32, _BI_RGB, 0, 0, 0, 0, 0,
                ),
                (ctypes.c_uint32 * 1)(0),
            )
            bits = ctypes.c_void_p()
            dib = gdi32.CreateDIBSection(
                screen_dc, ctypes.byref(info), _DIB_RGB_COLORS,
                ctypes.byref(bits), None, 0,
            )
            if not dib or not bits:
                if dib:
                    gdi32.DeleteObject(dib)
                raise ctypes.WinError(ctypes.get_last_error())
            old_bitmap = gdi32.SelectObject(memory_dc, dib)
            if not old_bitmap or old_bitmap == ctypes.c_void_p(-1).value:
                gdi32.DeleteObject(dib)
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                ctypes.memset(bits, 0, width * height * 4)
                if not user32.DrawIconEx(
                    memory_dc, 0, 0, icon, width, height, 0, None, _DI_NORMAL
                ):
                    raise ctypes.WinError(ctypes.get_last_error())
                pixels = ctypes.string_at(bits, width * height * 4)
                return Image.frombuffer(
                    "RGBA", (width, height), pixels, "raw", "BGRA", 0, 1
                ).copy()
            finally:
                gdi32.SelectObject(memory_dc, old_bitmap)
                gdi32.DeleteObject(dib)
        finally:
            gdi32.DeleteDC(memory_dc)
    finally:
        user32.ReleaseDC(None, screen_dc)


def _shortcut_metadata(shortcut_path: str) -> tuple[str, int, str]:
    ole32, _, _, _ = _win32_apis()
    clsid = _GUID.from_uuid(_CLSID_SHELL_LINK)
    link_iid = _GUID.from_uuid(_IID_SHELL_LINK_W)
    link = ctypes.c_void_p()
    result = ole32.CoCreateInstance(
        ctypes.byref(clsid), None, _CLSCTX_INPROC_SERVER,
        ctypes.byref(link_iid), ctypes.byref(link),
    )
    _check_hresult(result, "CoCreateInstance(CLSID_ShellLink)")
    with _owned_com_pointer(link):
        persist_iid = _GUID.from_uuid(_IID_PERSIST_FILE)
        persist = ctypes.c_void_p()
        query_interface = _com_method(
            link, 0, ctypes.c_long,
            [ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)],
        )
        _check_hresult(
            query_interface(link, ctypes.byref(persist_iid), ctypes.byref(persist)),
            "IShellLinkW.QueryInterface(IPersistFile)",
        )
        with _owned_com_pointer(persist):
            load = _com_method(
                persist, 5, ctypes.c_long, [ctypes.c_wchar_p, ctypes.c_uint]
            )
            _check_hresult(load(persist, shortcut_path, 0), "IPersistFile.Load")

            icon_buffer = ctypes.create_unicode_buffer(_MAX_PATH)
            icon_index = ctypes.c_int()
            get_icon_location = _com_method(
                link, 16, ctypes.c_long,
                [ctypes.POINTER(ctypes.c_wchar), ctypes.c_int,
                 ctypes.POINTER(ctypes.c_int)],
            )
            _check_hresult(
                get_icon_location(
                    link, icon_buffer, len(icon_buffer), ctypes.byref(icon_index)
                ),
                "IShellLinkW.GetIconLocation",
            )

            target_buffer = ctypes.create_unicode_buffer(_MAX_PATH)
            get_path = _com_method(
                link, 3, ctypes.c_long,
                [ctypes.POINTER(ctypes.c_wchar), ctypes.c_int,
                 ctypes.c_void_p, ctypes.c_uint],
            )
            _check_hresult(
                get_path(link, target_buffer, len(target_buffer), None, _SLGP_RAWPATH),
                "IShellLinkW.GetPath",
            )
            return icon_buffer.value, icon_index.value, target_buffer.value


def _image_from_extracted_icon(
    icon_path: str, icon_index: int
) -> tuple[PILImage | None, str]:
    _, shell32, user32, _ = _win32_apis()
    large_icon = ctypes.c_void_p()
    small_icon = ctypes.c_void_p()
    count = shell32.ExtractIconExW(
        icon_path, icon_index, ctypes.byref(large_icon),
        ctypes.byref(small_icon), 1,
    )
    if not count:
        return None, ""
    try:
        if large_icon:
            return _hicon_to_pil(large_icon), "large"
        if small_icon:
            return _hicon_to_pil(small_icon), "small"
        return None, ""
    finally:
        if large_icon:
            user32.DestroyIcon(large_icon)
        if small_icon:
            user32.DestroyIcon(small_icon)


def extract_icon(
    item_path: str | os.PathLike[str],
    origins: dict[str, IconOrigin] | None = None,
) -> PILImage | None:
    """Extract one Windows shell icon into a detached RGBA Pillow image.

    When `origins` is given, the API and source size behind the image land there:
    a 32px fallback painted onto a 256px canvas is invisible in the pixels alone.
    """
    path = os.fspath(item_path)
    if os.name != "nt":
        cd.log.error("Cannot extract icon for %r: Windows is required", path)
        if path not in failed_items:
            failed_items.append(path)
        return None

    try:
        with _com_apartment():
            try:
                image, size = _hicon_image(path)
            except OSError as exc:
                cd.log.debug("Shell image factory failed for %r: %s", path, exc)
            else:
                _remember(origins, path, IconOrigin("shell-item-image", size))
                return image

            if Path(path).suffix.lower() == ".lnk":
                try:
                    icon_location, icon_index, target = _shortcut_metadata(path)
                except OSError as exc:
                    cd.log.warning(
                        "Could not read shortcut metadata for %r: %s", path, exc
                    )
                else:
                    candidates: list[str] = []
                    if icon_location:
                        candidates.append(icon_location)
                    if target and target not in candidates:
                        candidates.append(target)
                    for candidate in candidates:
                        try:
                            image, which = _image_from_extracted_icon(candidate, icon_index)
                        except OSError as exc:
                            cd.log.debug(
                                "ExtractIconEx failed for %r (icon %d): %s",
                                candidate, icon_index, exc,
                            )
                        else:
                            if image is not None:
                                _remember(
                                    origins, path,
                                    IconOrigin(
                                        "extracticon", (0, 0),
                                        f"{Path(candidate).name}#{icon_index} {which}",
                                    ),
                                )
                                return image

            if path.lower().startswith("shell:appsfolder"):
                cd.log.warning(
                    "Could not extract UWP icon for %r (shell:AppsFolder item)",
                    path,
                )
            else:
                cd.log.warning("Could not extract icon for %r", path)
    except OSError as exc:
        cd.log.error("Icon extraction failed for %r: %s", path, exc)

    if path not in failed_items:
        failed_items.append(path)
    return None


def _hicon_image(item_path: str) -> tuple[PILImage, tuple[int, int]]:
    _, _, user32, _ = _win32_apis()
    icon, size = _shell_item_hicon(item_path)
    try:
        return _hicon_to_pil(icon), size
    finally:
        user32.DestroyIcon(icon)


def extract_icons(
    item_paths: Iterable[str | os.PathLike[str]] | None = None,
    origins: dict[str, IconOrigin] | None = None,
) -> dict[str, PILImage]:
    """Extract icons for supplied paths, defaulting to collected desktop links."""
    paths = desktop_files() if item_paths is None else item_paths
    images: dict[str, PILImage] = {}
    for item_path in paths:
        path = os.fspath(item_path)
        image = extract_icon(path, origins)
        if image is not None:
            images[path] = image
    return images

