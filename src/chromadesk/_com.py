"""chromadesk._com -- the COM boilerplate icons.py and move.py both need.

Raw ctypes on purpose: the package ships as a single PyInstaller exe, so a
dependency that only wraps vtable calls is weight the user pays for.

Vtable indices are hand-written, so each binding names the method it calls;
a wrong index would otherwise fail as a mysterious HRESULT.
"""
from __future__ import annotations

import ctypes
import os
from contextlib import contextmanager
from typing import Generator
from uuid import UUID

RPC_E_CHANGED_MODE = -2147417850
CLSCTX_INPROC_SERVER = 1
CLSCTX_LOCAL_SERVER = 4

_WINFUNCTYPE = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_uint32),
        ("Data2", ctypes.c_uint16),
        ("Data3", ctypes.c_uint16),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_uuid(cls, value: UUID) -> GUID:
        return cls.from_buffer_copy(value.bytes_le)


_ole32: ctypes.WinDLL | None = None


def ole32() -> ctypes.WinDLL:
    global _ole32
    if _ole32 is None:
        if os.name != "nt":
            raise OSError("COM is only available on Windows")
        module = ctypes.WinDLL("ole32", use_last_error=True)
        module.CoInitialize.argtypes = [ctypes.c_void_p]
        module.CoInitialize.restype = ctypes.c_long
        module.CoUninitialize.argtypes = []
        module.CoUninitialize.restype = None
        module.CoCreateInstance.argtypes = [
            ctypes.POINTER(GUID), ctypes.c_void_p, ctypes.c_uint32,
            ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p),
        ]
        module.CoCreateInstance.restype = ctypes.c_long
        module.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        module.CoTaskMemFree.restype = None
        _ole32 = module
    return _ole32


def check_hresult(result: int, operation: str) -> None:
    if result < 0:
        raise OSError(
            f"{operation} failed (HRESULT 0x{result & 0xFFFFFFFF:08X})"
        )


@contextmanager
def com_apartment() -> Generator[None, None, None]:
    module = ole32()
    result = int(module.CoInitialize(None))
    if result != RPC_E_CHANGED_MODE:
        check_hresult(result, "CoInitialize")
    try:
        yield
    finally:
        if result != RPC_E_CHANGED_MODE:
            module.CoUninitialize()


def com_method(pointer: ctypes.c_void_p, index: int, result_type: type,
               argument_types: list[type]):
    vtable = ctypes.cast(
        pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))
    ).contents
    return ctypes.cast(
        vtable[index],
        _WINFUNCTYPE(result_type, ctypes.c_void_p, *argument_types),
    )


@contextmanager
def owned_com_pointer(
    pointer: ctypes.c_void_p,
) -> Generator[ctypes.c_void_p, None, None]:
    try:
        yield pointer
    finally:
        if pointer:
            com_method(pointer, 2, ctypes.c_ulong, [])(pointer)


def query_interface(pointer: ctypes.c_void_p, interface: UUID) -> ctypes.c_void_p:
    """QueryInterface by uuid; the caller owns the returned pointer."""
    result = ctypes.c_void_p()
    call = com_method(
        pointer, 0, ctypes.c_long,
        [ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)],
    )
    identifier = GUID.from_uuid(interface)
    check_hresult(
        call(pointer, ctypes.byref(identifier), ctypes.byref(result)),
        f"QueryInterface({interface})",
    )
    return result


def task_mem_free(pointer: ctypes.c_void_p) -> None:
    """Free shell-allocated out-parameters (PIDLs, SIGDN names)."""
    if pointer:
        ole32().CoTaskMemFree(ctypes.cast(pointer, ctypes.c_void_p))
