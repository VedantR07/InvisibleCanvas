"""The browser on Windows (brain.md D98, D99): finding it, its windows, placing a window, and a live picture of a
window (`capture`). Windows only (ctypes, winreg: nothing installed); elsewhere every call is a no-op.

- `find_browser()`: Chrome from Windows' App Paths (the current user's, then the machine's), then its usual folders
  (Program Files, Program Files (x86), the user's AppData); else Microsoft Edge the same way; else None.
- `launch()`: the browser started on its own (detached: closing Invisible Canvas never closes it).
- `windows_of(exe)`: its visible top-level windows; `place(hwnd, rect, forbidden)`: a window's visible bounds put at
  `rect`, Windows' invisible resize borders allowed for; never onto `forbidden` (the projector's display), never
  topmost; a window that will not go left of the screen is narrowed to end where asked (`shrink_to`).
- `capture(hwnd)`: the window as it is drawn now (PrintWindow with PW_RENDERFULLCONTENT: live 2026-11-18 the plain
  call gave Chrome all black; this one the whole window in 16-18 ms), without its invisible borders.
"""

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


# -- a live picture of a window ------------------------------------------------------------------------------------------

PW_RENDERFULLCONTENT = 2

if WINDOWS:
    _gdi32 = ctypes.WinDLL("gdi32")
    _VP = ctypes.c_void_p
    _user32.GetWindowDC.argtypes, _user32.GetWindowDC.restype = [wintypes.HWND], _VP
    _user32.ReleaseDC.argtypes = [wintypes.HWND, _VP]
    _user32.PrintWindow.argtypes = [wintypes.HWND, _VP, ctypes.c_uint]
    _gdi32.CreateCompatibleDC.argtypes, _gdi32.CreateCompatibleDC.restype = [_VP], _VP
    _gdi32.CreateCompatibleBitmap.argtypes, _gdi32.CreateCompatibleBitmap.restype = [_VP, ctypes.c_int, ctypes.c_int], _VP
    _gdi32.SelectObject.argtypes, _gdi32.SelectObject.restype = [_VP, _VP], _VP
    _gdi32.GetDIBits.argtypes = [_VP, _VP, ctypes.c_uint, ctypes.c_uint, _VP, _VP, ctypes.c_uint]
    _gdi32.DeleteObject.argtypes = [_VP]
    _gdi32.DeleteDC.argtypes = [_VP]

    class _BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                    ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


def capture(hwnd):
    """The window as it is drawn now (BGR, its visible bounds only), or None (gone, minimised, refused)."""
    import numpy as np
    if not WINDOWS or not hwnd or _user32.IsIconic(wintypes.HWND(hwnd)):
        return None
    outer, visible = _outer_rect(hwnd), window_rect(hwnd)
    if outer is None or outer[2] <= 0 or outer[3] <= 0:
        return None
    w, h = outer[2], outer[3]
    wdc = _user32.GetWindowDC(wintypes.HWND(hwnd))
    if not wdc:
        return None
    mdc = _gdi32.CreateCompatibleDC(wdc)
    bmp = _gdi32.CreateCompatibleBitmap(wdc, w, h)
    old = _gdi32.SelectObject(mdc, bmp)
    try:
        if not _user32.PrintWindow(wintypes.HWND(hwnd), mdc, PW_RENDERFULLCONTENT):
            return None
        info = _BITMAPINFOHEADER()
        info.biSize, info.biWidth, info.biHeight, info.biPlanes, info.biBitCount = ctypes.sizeof(info), w, -h, 1, 32
        pixels = np.empty((h, w, 4), np.uint8)
        _gdi32.SelectObject(mdc, old)
        if not _gdi32.GetDIBits(mdc, bmp, 0, h, _VP(pixels.ctypes.data), ctypes.byref(info), 0):
            return None
    finally:
        _gdi32.DeleteObject(bmp)
        _gdi32.DeleteDC(mdc)
        _user32.ReleaseDC(wintypes.HWND(hwnd), wdc)
    if visible is not None:                              # the invisible resize borders cut off
        x0, y0 = max(visible[0] - outer[0], 0), max(visible[1] - outer[1], 0)
        pixels = pixels[y0:y0 + visible[3], x0:x0 + visible[2]]
    return np.ascontiguousarray(pixels[:, :, :3])


def fit(image, size: tuple[int, int], fill=(255, 255, 255)):
    """`image` scaled to fit `size` (w, h), centred on `fill` (white: the hand stays lit, D34)."""
    import cv2
    import numpy as np
    w, h = size
    out = np.full((h, w, 3), fill, np.uint8)
    ih, iw = image.shape[:2]
    scale = min(w / iw, h / ih)
    nw, nh = max(int(round(iw * scale)), 1), max(int(round(ih * scale)), 1)
    x0, y0 = (w - nw) // 2, (h - nh) // 2
    out[y0:y0 + nh, x0:x0 + nw] = cv2.resize(image, (nw, nh), interpolation=cv2.INTER_AREA if scale < 1 else
                                             cv2.INTER_LINEAR)
    return out


def board_shaped(area: tuple, board: tuple[int, int], widest: int = 1920) -> tuple[int, int, int, int]:
    """A place on the laptop for the browser in the board's shape (16:9 for 1280 x 720), at most `widest` px wide
    (1920 x 1080 at 150 % scaling is a 1280 x 720 page: it fills the board 1:1 in size), at the top left."""
    x, y, w, h = area
    bw, bh = board
    width = min(w, widest)
    height = int(round(width * bh / bw))
    if height > h:
        height = h
        width = int(round(height * bw / bh))
    return x, y, width, height
