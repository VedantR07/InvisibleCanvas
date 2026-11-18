"""Chrome beside Invisible Canvas on the laptop (brain.md D98; the user: "if we want to use only chrome individual i
can use and there is a option if i want to use both at same time like in split screen ... left side canvas or ai
learning and in right side chrome"; Chrome is opened by pointing at the home screen and used with the laptop's
mouse and keyboard, not by hand on the projection).

- `find_browser()`: Chrome from Windows' App Paths (the current user's, then the machine's), then its usual folders
  (Program Files, Program Files (x86), the user's AppData); else Microsoft Edge the same way; else None (the default
  browser is opened with `os.startfile`).
- `SplitScreen.open_browser()`: an open browser window is brought forward (restored if minimised); only when none is
  open is the browser started, detached (closing Invisible Canvas never closes it). `toggle()`: the laptop split in
  two, the Invisible Canvas window (the board as the projector shows it: `display/operator.py`) on the left half and
  the browser on the right; again: the laptop window back as it was (the browser stays where it is).
- The laptop display is the one that is not the projector (`laptop_display`); its work area (without the taskbar) is
  halved. With the projector duplicated or no projector (one display), the split is refused: resizing the projected
  board would break the calibration. The projector's window is never moved or resized (`place` refuses any window
  on the projector's display), nothing is made topmost, and both windows can be resized and maximised as usual.
- Windows' invisible resize borders (DWM's extended frame) are allowed for, so the two windows' visible edges meet
  in the middle. A window that cannot be placed (another app refused it) is reported, never fatal.
- A browser just started has no window for a moment: `tick()` (every frame, cheap) places it when it appears, for at
  most `LAUNCH_WAIT_S`, so nothing ever waits for it.
Windows only (ctypes, winreg: nothing installed); elsewhere every call is a no-op that says so."""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

LAUNCH_WAIT_S = 15.0               # how long a started browser's window is waited for (placed when it appears)
TOLERANCE_PX = 12                  # a window placed within this of its target counts as placed
BROWSERS = (("chrome.exe", "Chrome", (r"Google\Chrome\Application\chrome.exe",)),
            ("msedge.exe", "Edge", (r"Microsoft\Edge\Application\msedge.exe",)))
WINDOWS = sys.platform == "win32"


@dataclass(frozen=True)
class Browser:
    name: str                      # "Chrome" | "Edge"
    exe: str                       # its file name, to find its windows
    path: str


# -- finding the browser -----------------------------------------------------------------------------------------------

def _app_path(exe: str) -> str | None:
    """Windows' App Paths entry for `exe` (the current user's, then the machine's), if its file exists."""
    if not WINDOWS:
        return None
    import winreg
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}") as key:
                value = str(winreg.QueryValue(key, None)).strip().strip('"')
        except OSError:
            continue
        if value and Path(value).is_file():
            return value
    return None


def _folders() -> list[str]:
    return [v for v in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
                        os.environ.get("LOCALAPPDATA")) if v]


def find_browser(app_path=_app_path, folders=_folders, exists=os.path.isfile) -> Browser | None:
    for exe, name, relatives in BROWSERS:
        path = app_path(exe)
        if path is None:
            path = next((str(Path(f) / r) for f in folders() for r in relatives if exists(str(Path(f) / r))), None)
        if path is not None:
            return Browser(name, exe, path)
    return None


def launch(browser: Browser) -> None:
    """Started on its own (detached): it lives on after Invisible Canvas closes."""
    flags = (getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    subprocess.Popen([browser.path], creationflags=flags, close_fds=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def open_default_browser(url: str = "https://www.google.com") -> None:
    if WINDOWS:
        os.startfile(url)                                # noqa: S606  (the user's own default browser)


# -- windows -----------------------------------------------------------------------------------------------------------

if WINDOWS:
    from ctypes import wintypes
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    try:
        _dwmapi = ctypes.WinDLL("dwmapi")
    except OSError:                                      # pragma: no cover
        _dwmapi = None
    _ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    _user32.EnumWindows.argtypes = [_ENUM, wintypes.LPARAM]
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.GetWindow.argtypes = [wintypes.HWND, ctypes.c_uint]
    _user32.GetWindow.restype = wintypes.HWND
    _user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                     ctypes.c_int, ctypes.c_uint]
    _user32.FindWindowW.restype = wintypes.HWND
    _user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    _user32.MonitorFromPoint.restype = wintypes.HMONITOR
    _user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    _user32.MonitorFromWindow.restype = wintypes.HMONITOR
    _kernel32.OpenProcess.restype = wintypes.HANDLE

    class _MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD)]

GW_OWNER, SW_RESTORE, SW_SHOW = 4, 9, 5
SWP_NOZORDER, SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x0004, 0x0010, 0x0040
DWMWA_EXTENDED_FRAME_BOUNDS = 9
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def _process_name(hwnd) -> str:
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    handle = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not handle:
        return ""
    try:
        buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        ok = _kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
        return Path(buf.value).name.lower() if ok else ""
    finally:
        _kernel32.CloseHandle(handle)


def windows_of(exe: str) -> list[int]:
    """The visible top-level windows (with a title, not owned by another) of the program `exe`, front first."""
    if not WINDOWS:
        return []
    found = []

    def each(hwnd, _):
        if (_user32.IsWindowVisible(hwnd) and not _user32.GetWindow(hwnd, GW_OWNER)
                and _user32.GetWindowTextLengthW(hwnd) > 0 and _process_name(hwnd) == exe.lower()):
            found.append(int(hwnd))
        return True

    _user32.EnumWindows(_ENUM(each), 0)
    return found


def client_size(hwnd) -> tuple[int, int] | None:
    """The window's drawing area (w, h)."""
    if not WINDOWS or not hwnd:
        return None
    r = wintypes.RECT()
    if not _user32.GetClientRect(wintypes.HWND(hwnd), ctypes.byref(r)):
        return None
    return (r.right - r.left, r.bottom - r.top) if r.right > r.left and r.bottom > r.top else None


def find_window(title: str) -> int:
    return int(_user32.FindWindowW(None, title) or 0) if WINDOWS else 0


def window_rect(hwnd) -> tuple[int, int, int, int] | None:
    """The window's visible bounds (x, y, w, h): DWM's, without the invisible resize borders."""
    if not WINDOWS or not hwnd:
        return None
    r = wintypes.RECT()
    if _dwmapi is None or _dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), DWMWA_EXTENDED_FRAME_BOUNDS,
                                                         ctypes.byref(r), ctypes.sizeof(r)) != 0:
        if not _user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r)):
            return None
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def outer_for(visible: tuple, target: tuple, outer: tuple) -> tuple[int, int, int, int]:
    """The outer rectangle to give a window whose outer rectangle is `outer` and visible one `visible`, so that its
    visible one becomes `target` (the invisible borders added back). All (x, y, w, h)."""
    left, top = visible[0] - outer[0], visible[1] - outer[1]
    right = (outer[0] + outer[2]) - (visible[0] + visible[2])
    bottom = (outer[1] + outer[3]) - (visible[1] + visible[3])
    x, y, w, h = target
    return x - left, y - top, w + left + right, h + top + bottom


def _outer_rect(hwnd) -> tuple[int, int, int, int] | None:
    r = wintypes.RECT()
    if not _user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r)):
        return None
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def place(hwnd, target: tuple, forbidden: tuple | None = None) -> bool:
    """Put a window's visible bounds at `target` (x, y, w, h): restored first if minimised or maximised; never
    topmost, not activated. Refused (False) when the window is the one on `forbidden` (the projector's display) or
    the target overlaps it. True when it ends within TOLERANCE_PX."""
    if not WINDOWS or not hwnd:
        return False
    if forbidden is not None and (_overlaps(target, forbidden) or _overlaps(window_rect(hwnd) or target, forbidden)):
        return False
    h = wintypes.HWND(hwnd)
    if _user32.IsIconic(h) or _user32.IsZoomed(h):
        _user32.ShowWindow(h, SW_RESTORE)
    visible, outer = window_rect(hwnd), _outer_rect(hwnd)
    x, y, w, hh = outer_for(visible, target, outer) if visible and outer else target
    if not _user32.SetWindowPos(h, None, x, y, w, hh, SWP_NOZORDER | SWP_NOACTIVATE | SWP_SHOWWINDOW):
        return False
    now = window_rect(hwnd)
    if now is not None and (now[0] > target[0] or now[1] > target[1]):
        # live 2026-11-18: OpenCV's window will not go left of x = 0, so its 9-px invisible border keeps its visible
        # edge at x = 9: narrowed instead, so that its right edge still stops at the middle (no overlap)
        target = shrink_to(now, target)
        x, y, w, hh = outer_for(now, target, _outer_rect(hwnd))
        _user32.SetWindowPos(h, None, x, y, w, hh, SWP_NOZORDER | SWP_NOACTIVATE | SWP_SHOWWINDOW)
        now = window_rect(hwnd)
    return now is not None and all(abs(a - b) <= TOLERANCE_PX for a, b in zip(now, target))


def shrink_to(now: tuple, target: tuple) -> tuple[int, int, int, int]:
    """`target` (x, y, w, h) starting where the window could go (`now`'s x, y) and ending where `target` ends."""
    x, y = max(now[0], target[0]), max(now[1], target[1])
    return x, y, target[0] + target[2] - x, target[1] + target[3] - y


def bring_forward(hwnd) -> None:
    """Shown in front of the other windows (restored if minimised); Windows may keep the focus where it is."""
    if not WINDOWS or not hwnd:
        return
    h = wintypes.HWND(hwnd)
    if _user32.IsIconic(h):
        _user32.ShowWindow(h, SW_RESTORE)
    _user32.ShowWindow(h, SW_SHOW)
    _user32.SetForegroundWindow(h)


def _overlaps(a: tuple, b: tuple) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


def work_area(display) -> tuple[int, int, int, int] | None:
    """The display's work area (x, y, w, h): its bounds without the taskbar."""
    if not WINDOWS or display is None:
        return None
    info = _MONITORINFO()
    info.cbSize = ctypes.sizeof(info)
    monitor = _user32.MonitorFromPoint(wintypes.POINT(display.x + 1, display.y + 1), 2)
    if not monitor or not _user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return display.x, display.y, display.width, display.height
    r = info.rcWork
    return r.left, r.top, r.right - r.left, r.bottom - r.top


# -- the layout --------------------------------------------------------------------------------------------------------

def laptop_display(displays, projector):
    """The laptop's display: the primary one unless it is the projector, else another one that is not; None when
    the projector is the only display (duplicated, or none: no laptop screen of its own)."""
    def same(d):
        return projector is not None and (d.x, d.y, d.width, d.height) == (projector.x, projector.y, projector.width,
                                                                          projector.height)
    others = [d for d in displays if not same(d)]
    if not others:
        return None
    return next((d for d in others if getattr(d, "primary", False)), others[0])


def halves(area: tuple) -> tuple[tuple, tuple]:
    """The work area split in two side by side, (x, y, w, h) each; the right one takes an odd pixel."""
    x, y, w, h = area
    left = w // 2
    return (x, y, left, h), (x + left, y, w - left, h)


class SplitScreen:
    """The laptop's layout. `operator`: the Invisible Canvas window on the laptop (`set_layout(rect | None)`);
    `projector`: the projector's Display (never touched); `displays()`: the displays now (`monitors.list_displays`)."""

    def __init__(self, operator, projector, displays, *, finder=find_browser, launcher=launch, lister=windows_of,
                 placer=place, area_of=work_area, forward=bring_forward, default_browser=open_default_browser,
                 clock=time.monotonic, rect_of=window_rect):
        self.operator, self.projector, self._displays = operator, projector, displays
        self._find, self._launch, self._windows, self._place = finder, launcher, lister, placer
        self._area, self._forward, self._default, self._clock = area_of, forward, default_browser, clock
        self._rect_of = rect_of
        self.on = False
        self.browser: Browser | None = None
        self._waiting: tuple[str, float] | None = None   # (what to do with the window: "split" | "alone", until)
        self.log: list[str] = []

    def _laptop(self) -> tuple | None:
        d = laptop_display(self._displays(), self.projector)
        return None if d is None else self._area(d)

    def _forbidden(self) -> tuple | None:
        p = self.projector
        return None if p is None else (p.x, p.y, p.width, p.height)

    def _browser_window(self, launch_if_none: bool, purpose: str) -> int | None:
        self.browser = self.browser or self._find()
        if self.browser is None:
            return None
        existing = self._windows(self.browser.exe)
        if existing:
            return existing[0]
        if launch_if_none:
            self._launch(self.browser)
            self._waiting = (purpose, self._clock() + LAUNCH_WAIT_S)
            self.log.append(f"launched {self.browser.name}")
        return None

    def open_browser(self) -> str:
        """The browser on its own: an open window brought forward, else the browser started."""
        hwnd = self._browser_window(True, "alone")
        if self.browser is None:
            self._default()
            return "Chrome was not found: the default browser was opened on the laptop."
        if hwnd is None:
            return f"{self.browser.name} is opening on the laptop."
        self._show_alone(hwnd)
        return f"{self.browser.name} is on the laptop."

    def _show_alone(self, hwnd) -> None:
        forbidden = self._forbidden()
        rect = self._rect_of(hwnd)
        area = self._laptop()
        if area is not None and rect is not None and forbidden is not None and _overlaps(rect, forbidden):
            self._place(hwnd, area, forbidden)           # it was on the projector: onto the laptop
        self._forward(hwnd)

    def toggle(self) -> str:
        return self.stop() if self.on else self.start()

    def start(self) -> str:
        area = self._laptop()
        if area is None:
            return ("Split screen needs the laptop's own screen beside the projector (Windows display: Extend). "
                    "The projector is left as it is.")
        left, right = halves(area)
        self.on = True
        self.operator.set_layout(left)
        self.log.append(f"split on: laptop {area}, left {left}, right {right}")
        hwnd = self._browser_window(True, "split")
        if self.browser is None:
            self._default()
            return "Split screen on: the board on the left. Chrome was not found: the default browser was opened."
        name = self.browser.name
        if hwnd is None:
            return f"Split screen on: the board on the left; {name} opens on the right."
        placed = self._place(hwnd, right, self._forbidden())
        self.log.append(f"{name} placed: {placed}")
        return (f"Split screen on: the board on the left, {name} on the right." if placed else
                f"Split screen on: the board on the left; {name} could not be moved to the right half.")

    def stop(self) -> str:
        self.on = False
        self._waiting = None if self._waiting and self._waiting[0] == "split" else self._waiting
        self.operator.set_layout(None)
        self.log.append("split off")
        if self.browser is None:
            return "Split screen off."
        return f"Split screen off: {self.browser.name} stays open on the laptop."

    def tick(self) -> None:
        """Every frame: a browser just started is placed (split) or brought forward (alone) when its window appears."""
        if self._waiting is None or self.browser is None:
            return
        purpose, until = self._waiting
        if self._clock() > until:
            self._waiting = None
            self.log.append(f"{self.browser.name}: no window within {LAUNCH_WAIT_S:.0f} s")
            return
        found = self._windows(self.browser.exe)
        if not found:
            return
        self._waiting = None
        if purpose == "split" and self.on:
            area = self._laptop()
            if area is not None:
                placed = self._place(found[0], halves(area)[1], self._forbidden())
                self.log.append(f"{self.browser.name} placed: {placed}")
        else:
            self._show_alone(found[0])

