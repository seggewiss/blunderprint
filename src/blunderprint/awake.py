"""Keep the screen on and the PC unlocked while Blunderprint is open (Settings › Screen lock).

Windows locks a PC after a time without keyboard or mouse input, and moves on the Pegasus aren't input to Windows.
While the app is open it holds a power request for the display and the system, as a video player does: Windows then
doesn't turn the screen off, put the PC to sleep or lock it on its own. Windows+L, the lid and the power button still
work. The request ends when the app releases it or its process ends in any way, a crash included.

Other systems: not supported yet; nothing is held.
"""
from __future__ import annotations

import ctypes
import os
from collections.abc import Callable
from typing import Protocol

REASON = "Blunderprint is open"  # what `powercfg /requests` shows
DISPLAY, SYSTEM = 0, 1  # POWER_REQUEST_TYPE: PowerRequestDisplayRequired, PowerRequestSystemRequired


def supported() -> bool:
    return os.name == "nt"


class PowerApi(Protocol):
    """The Windows calls a power request needs; the tests stand in for Windows with their own."""

    def create(self, reason: str) -> int | None: ...
    def set(self, handle: int, kind: int) -> bool: ...
    def clear(self, handle: int, kind: int) -> bool: ...
    def close(self, handle: int) -> None: ...
    def last_error(self) -> int: ...


class WindowsPower:
    """PowerCreateRequest, PowerSetRequest, PowerClearRequest and CloseHandle from kernel32 (Windows 7 and later)."""

    def __init__(self) -> None:
        import ctypes.wintypes as wt

        class Detailed(ctypes.Structure):
            _fields_ = [("LocalizedReasonModule", wt.HMODULE), ("LocalizedReasonId", wt.ULONG),
                        ("ReasonStringCount", wt.ULONG), ("ReasonStrings", ctypes.POINTER(wt.LPWSTR))]

        class Reason(ctypes.Union):
            _fields_ = [("Detailed", Detailed), ("SimpleReasonString", wt.LPWSTR)]

        class Context(ctypes.Structure):  # REASON_CONTEXT
            _fields_ = [("Version", wt.ULONG), ("Flags", wt.DWORD), ("Reason", Reason)]

        k = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        k.PowerCreateRequest.argtypes = [ctypes.POINTER(Context)]
        k.PowerCreateRequest.restype = wt.HANDLE
        for f in (k.PowerSetRequest, k.PowerClearRequest):
            f.argtypes = [wt.HANDLE, ctypes.c_int]
            f.restype = wt.BOOL
        k.CloseHandle.argtypes = [wt.HANDLE]
        k.CloseHandle.restype = wt.BOOL
        self._k = k
        self._context = Context

    def create(self, reason: str) -> int | None:
        ctx = self._context(0, 0x1)  # POWER_REQUEST_CONTEXT_VERSION, POWER_REQUEST_CONTEXT_SIMPLE_STRING
        ctx.Reason.SimpleReasonString = reason
        handle = self._k.PowerCreateRequest(ctypes.byref(ctx))
        return handle if handle and handle != ctypes.c_void_p(-1).value else None  # INVALID_HANDLE_VALUE

    def set(self, handle: int, kind: int) -> bool:
        return bool(self._k.PowerSetRequest(handle, kind))

    def clear(self, handle: int, kind: int) -> bool:
        return bool(self._k.PowerClearRequest(handle, kind))

    def close(self, handle: int) -> None:
        self._k.CloseHandle(handle)

    def last_error(self) -> int:
        return ctypes.get_last_error()  # type: ignore[attr-defined]


class KeepAwake:
    """The app's one power request. `error` is the Windows error number when the last try to hold it failed."""

    def __init__(self, api: Callable[[], PowerApi] = WindowsPower) -> None:
        self._make_api = api
        self._api: PowerApi | None = None
        self._handle: int | None = None
        self.error: int | None = None

    @property
    def held(self) -> bool:
        return self._handle is not None

    def hold(self) -> bool:
        """Hold the request; True when it's held. Does nothing on other systems than Windows."""
        if self._handle is not None:
            return True
        if not supported():
            return False
        self.error = None
        api = self._api = self._api or self._make_api()
        handle = api.create(REASON)
        if handle is None:
            self.error = api.last_error()
            return False
        for done, kind in enumerate((DISPLAY, SYSTEM)):
            if not api.set(handle, kind):
                self.error = api.last_error()
                for k in (DISPLAY, SYSTEM)[:done]:
                    api.clear(handle, k)
                api.close(handle)
                return False
        self._handle = handle
        return True

    def release(self) -> None:
        handle, self._handle = self._handle, None
        if handle is None or self._api is None:
            return
        for kind in (DISPLAY, SYSTEM):
            self._api.clear(handle, kind)
        self._api.close(handle)

    def follow(self, on: bool) -> bool:
        """Hold the request when the Settings box is ticked, release it when it isn't; True when it's held."""
        if on:
            return self.hold()
        self.release()
        self.error = None
        return False


_request: KeepAwake | None = None


def request() -> KeepAwake:
    """The one request the whole app shares (the main window and Settings)."""
    global _request
    if _request is None:
        _request = KeepAwake()
    return _request
