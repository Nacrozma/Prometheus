"""A system-wide keyboard shortcut (default Ctrl+Shift+Space) that works while another application has focus.

Backends, each with the operating system's own API and no extra dependency:

* Windows: RegisterHotKey on a dedicated thread with its own message loop. A combination another program owns
  fails with ERROR_HOTKEY_ALREADY_REGISTERED (1409), reported as a conflict.
* Linux on X11: XGrabKey on the root window through libX11, on a dedicated thread with its own display
  connection. A combination another client grabbed fails with BadAccess, reported as a conflict. NumLock and
  CapsLock variants are grabbed too, so the shortcut works whatever their state.
* Wayland (without X11), macOS: no backend. The status says so; the in-app shortcut still works while
  Prometheus has focus.

The callback runs on the backend's thread: the Qt side must re-emit it as a queued signal.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import select
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, FrozenSet, Optional, Tuple

DEFAULT_COMBO = "Ctrl+Shift+Space"
#: repeated presses closer than this are one press (key auto-repeat, bouncing)
DEBOUNCE_S = 0.35

_MODIFIER_NAMES = {"ctrl": "ctrl", "control": "ctrl", "shift": "shift", "alt": "alt", "option": "alt",
                   "win": "win", "super": "win", "meta": "win", "cmd": "win", "windows": "win"}
_NAMED_KEYS = {"space": "Space", "enter": "Enter", "return": "Enter", "tab": "Tab", "backspace": "Backspace",
               "insert": "Insert", "delete": "Delete", "home": "Home", "end": "End", "pageup": "PageUp",
               "pagedown": "PageDown", "pause": "Pause"}
_MOD_ORDER = ("ctrl", "alt", "shift", "win")


@dataclass(frozen=True)
class Combo:
    modifiers: FrozenSet[str]
    key: str                         # "Space", "A".."Z", "0".."9", "F1".."F24", or a _NAMED_KEYS value

    @property
    def text(self) -> str:
        mods = [m.capitalize() for m in _MOD_ORDER if m in self.modifiers]
        return "+".join(mods + [self.key])


def parse(text: str) -> Combo:
    """'Ctrl+Shift+Space' -> Combo. Raises ValueError with a sentence a person can act on."""
    parts = [p.strip() for p in (text or "").replace(" ", "").split("+") if p.strip()]
    if not parts:
        raise ValueError("Type a shortcut such as Ctrl+Shift+Space.")
    mods, key = set(), None
    for p in parts:
        low = p.lower()
        if low in _MODIFIER_NAMES:
            mods.add(_MODIFIER_NAMES[low])
        elif key is not None:
            raise ValueError(f"A shortcut has one main key; '{key}' and '{p}' were both given.")
        elif low in _NAMED_KEYS:
            key = _NAMED_KEYS[low]
        elif len(p) == 1 and p.isascii() and p.isalnum():
            key = p.upper()
        elif low.startswith("f") and low[1:].isdigit() and 1 <= int(low[1:]) <= 24:
            key = f"F{int(low[1:])}"
        else:
            raise ValueError(f"'{p}' is not a key Prometheus can register.")
    if key is None:
        raise ValueError("Add a main key after the modifiers, for example Space.")
    if not mods:
        raise ValueError("Use at least one of Ctrl, Alt, Shift or Win, so typing is never captured.")
    if mods == {"shift"}:
        raise ValueError("Shift alone with a key would capture ordinary typing; add Ctrl or Alt.")
    return Combo(frozenset(mods), key)


@dataclass
class HotkeyStatus:
    active: bool
    backend: str                     # "windows", "x11" or "none"
    combo: str
    error: str = ""
    conflict: bool = False
    note: str = ""
    presses: int = field(default=0)

    def sentence(self) -> str:
        if self.active:
            return f"{self.combo} works from any app."
        if self.conflict:
            return f"{self.combo} is already used by another app. Choose another shortcut."
        return self.error or f"{self.combo} works only while Prometheus is in front."


# ------------------------------------------------------------------------------------------------ mapping
_WIN_MODS = {"alt": 0x0001, "ctrl": 0x0002, "shift": 0x0004, "win": 0x0008}
MOD_NOREPEAT = 0x4000
_WIN_NAMED = {"Space": 0x20, "Enter": 0x0D, "Tab": 0x09, "Backspace": 0x08, "Insert": 0x2D, "Delete": 0x2E,
              "Home": 0x24, "End": 0x23, "PageUp": 0x21, "PageDown": 0x22, "Pause": 0x13}


def windows_codes(combo: Combo) -> Tuple[int, int]:
    """(fsModifiers including MOD_NOREPEAT, virtual-key code) for RegisterHotKey."""
    mods = MOD_NOREPEAT
    for m in combo.modifiers:
        mods |= _WIN_MODS[m]
    k = combo.key
    if k in _WIN_NAMED:
        vk = _WIN_NAMED[k]
    elif k.startswith("F") and k[1:].isdigit():
        vk = 0x70 + int(k[1:]) - 1
    else:
        vk = ord(k)                  # 'A'..'Z' and '0'..'9' are their own virtual-key codes
    return mods, vk


_X_MODS = {"shift": 1 << 0, "ctrl": 1 << 2, "alt": 1 << 3, "win": 1 << 6}   # ShiftMask ControlMask Mod1 Mod4
_X_LOCKS = (0, 1 << 1, 1 << 4, (1 << 1) | (1 << 4))                          # none, CapsLock, NumLock, both
_X_NAMED = {"Space": "space", "Enter": "Return", "Tab": "Tab", "Backspace": "BackSpace", "Insert": "Insert",
            "Delete": "Delete", "Home": "Home", "End": "End", "PageUp": "Prior", "PageDown": "Next", "Pause": "Pause"}


def x11_codes(combo: Combo) -> Tuple[int, str]:
    """(modifier mask, keysym name) for XGrabKey."""
    mask = 0
    for m in combo.modifiers:
        mask |= _X_MODS[m]
    k = combo.key
    return mask, _X_NAMED.get(k, k.lower() if len(k) == 1 else k)


# ------------------------------------------------------------------------------------------------ backends
def backend_name() -> Tuple[str, str]:
    """(backend, note). backend "none" means the system cannot register a global shortcut here."""
    if sys.platform == "win32":
        return "windows", ""
    if sys.platform.startswith("linux"):
        if not os.environ.get("DISPLAY"):
            if os.environ.get("WAYLAND_DISPLAY"):
                return "none", "Wayland does not let apps register a system-wide shortcut. Set one in your desktop's keyboard settings that runs Prometheus."
            return "none", "No X11 display, so no system-wide shortcut."
        if not ctypes.util.find_library("X11"):
            return "none", "libX11 is not installed, so no system-wide shortcut."
        note = ("On Wayland this shortcut works only while an X11 app has focus." if os.environ.get("WAYLAND_DISPLAY") else "")
        return "x11", note
    if sys.platform == "darwin":
        return "none", "System-wide shortcuts are not built for macOS yet."
    return "none", "No system-wide shortcut on this system."


class GlobalHotkey:
    """Register one shortcut for the whole desktop. start() returns once the system answered (or timed out)."""

    def __init__(self, combo: str, callback: Callable[[], None], backend: Optional[str] = None,
                 clock: Callable[[], float] = time.monotonic):
        self.combo = parse(combo)
        self._callback = callback
        self._backend, self._note = (backend, "") if backend else backend_name()
        self._clock = clock
        self._thread: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._stop = threading.Event()
        self._last = -1e9
        self._tid = 0
        self.status = HotkeyStatus(False, self._backend, self.combo.text, note=self._note)

    def start(self, timeout: float = 3.0) -> HotkeyStatus:
        if self._backend == "none":
            self.status.error = self._note or "No system-wide shortcut on this system."
            return self.status
        if self._thread is not None:
            return self.status
        target = {"windows": self._run_windows, "x11": self._run_x11}.get(self._backend)
        if target is None:
            self.status.error = f"Unknown shortcut backend {self._backend!r}."
            return self.status
        self._thread = threading.Thread(target=target, name=f"presence-hotkey-{self._backend}", daemon=True)
        self._thread.start()
        if not self._ready.wait(timeout):
            self.status.error = "The system did not answer the shortcut registration in time."
        return self.status

    def stop(self, timeout: float = 3.0) -> None:
        self._stop.set()
        if self._backend == "windows" and self._tid:
            try:
                ctypes.windll.user32.PostThreadMessageW(self._tid, 0x0012, 0, 0)   # WM_QUIT
            except Exception:
                pass
        t, self._thread = self._thread, None
        if t is not None:
            t.join(timeout)
        self.status.active = False

    def _fire(self) -> None:
        now = self._clock()
        if now - self._last < DEBOUNCE_S:
            return
        self._last = now
        self.status.presses += 1
        try:
            self._callback()
        except Exception:   # the shortcut thread must survive a failing handler
            pass

    # ----- Windows -----
    def _run_windows(self) -> None:  # pragma: no cover - exercised on the Windows CI runner
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32")
        user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        user32.RegisterHotKey.restype = wintypes.BOOL
        user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        user32.GetMessageW.restype = ctypes.c_int
        self._tid = kernel32.GetCurrentThreadId()
        mods, vk = windows_codes(self.combo)
        hid = 0x5052                                         # "PR": this thread's only hotkey
        if not user32.RegisterHotKey(None, hid, mods, vk):
            err = ctypes.get_last_error()
            self.status.conflict = err == 1409
            self.status.error = ("" if self.status.conflict else f"Windows refused the shortcut (error {err}).")
            self._ready.set()
            return
        self.status.active = True
        self._ready.set()
        msg = wintypes.MSG()
        try:
            while not self._stop.is_set():
                r = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if r <= 0:                                   # WM_QUIT (0) or error (-1)
                    break
                if msg.message == 0x0312 and msg.wParam == hid:   # WM_HOTKEY
                    self._fire()
        finally:
            user32.UnregisterHotKey(None, hid)
            self.status.active = False

    # ----- X11 -----
    def _run_x11(self) -> None:
        x = _xlib()
        if x is None:
            self.status.error = "libX11 could not be loaded."
            self._ready.set()
            return
        dpy = x.XOpenDisplay(None)
        if not dpy:
            self.status.error = "The X11 display could not be opened."
            self._ready.set()
            return
        root = x.XDefaultRootWindow(dpy)
        mask, sym = x11_codes(self.combo)
        keysym = x.XStringToKeysym(sym.encode())
        keycode = x.XKeysymToKeycode(dpy, keysym) if keysym else 0
        if not keycode:
            x.XCloseDisplay(dpy)
            self.status.error = f"This keyboard has no key for {self.combo.key}."
            self._ready.set()
            return
        with _X_ERROR_LOCK:
            _X_ERRORS.clear()
            old = x.XSetErrorHandler(_X_HANDLER)
            for lock in _X_LOCKS:
                x.XGrabKey(dpy, keycode, mask | lock, root, 1, 1, 1)     # owner_events, GrabModeAsync x2
            x.XSync(dpy, 0)
            refused = 10 in _X_ERRORS                                     # BadAccess
            x.XSetErrorHandler(old)
        if refused:
            for lock in _X_LOCKS:
                x.XUngrabKey(dpy, keycode, mask | lock, root)
            x.XCloseDisplay(dpy)
            self.status.conflict = True
            self._ready.set()
            return
        x.XSelectInput(dpy, root, 1 << 0)                                 # KeyPressMask (grabbed keys only)
        self.status.active = True
        self._ready.set()
        fd = x.XConnectionNumber(dpy)
        event = (ctypes.c_long * 24)()
        try:
            while not self._stop.is_set():
                if not x.XPending(dpy):
                    select.select([fd], [], [], 0.2)
                    continue
                x.XNextEvent(dpy, event)
                if ctypes.cast(event, ctypes.POINTER(ctypes.c_int))[0] == 2:   # KeyPress
                    self._fire()
        finally:
            for lock in _X_LOCKS:
                x.XUngrabKey(dpy, keycode, mask | lock, root)
            x.XCloseDisplay(dpy)
            self.status.active = False


# Xlib loading and its process-wide error handler (installed only around the grab, then restored)
class _XErrorEvent(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("display", ctypes.c_void_p), ("resourceid", ctypes.c_ulong),
                ("serial", ctypes.c_ulong), ("error_code", ctypes.c_ubyte), ("request_code", ctypes.c_ubyte),
                ("minor_code", ctypes.c_ubyte)]


_X_ERROR_LOCK = threading.Lock()
_X_ERRORS: list = []
_XHANDLER_T = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(_XErrorEvent))


def _record_x_error(_dpy, ev) -> int:
    _X_ERRORS.append(int(ev.contents.error_code))
    return 0


_X_HANDLER = _XHANDLER_T(_record_x_error)
_XLIB = None


def _xlib():
    global _XLIB
    if _XLIB is not None:
        return _XLIB
    path = ctypes.util.find_library("X11")
    if not path:
        return None
    x = ctypes.CDLL(path)
    vp, ul, ci = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int
    x.XOpenDisplay.argtypes, x.XOpenDisplay.restype = [ctypes.c_char_p], vp
    x.XCloseDisplay.argtypes = [vp]
    x.XDefaultRootWindow.argtypes, x.XDefaultRootWindow.restype = [vp], ul
    x.XStringToKeysym.argtypes, x.XStringToKeysym.restype = [ctypes.c_char_p], ul
    x.XKeysymToKeycode.argtypes, x.XKeysymToKeycode.restype = [vp, ul], ctypes.c_ubyte
    x.XGrabKey.argtypes = [vp, ci, ctypes.c_uint, ul, ci, ci, ci]
    x.XUngrabKey.argtypes = [vp, ci, ctypes.c_uint, ul]
    x.XSync.argtypes = [vp, ci]
    x.XSelectInput.argtypes = [vp, ul, ctypes.c_long]
    x.XPending.argtypes, x.XPending.restype = [vp], ci
    x.XNextEvent.argtypes = [vp, ctypes.c_void_p]
    x.XConnectionNumber.argtypes, x.XConnectionNumber.restype = [vp], ci
    x.XSetErrorHandler.argtypes, x.XSetErrorHandler.restype = [_XHANDLER_T], _XHANDLER_T
    _XLIB = x
    return x
