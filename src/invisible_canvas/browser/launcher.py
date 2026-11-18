"""Invisible Canvas's side of its browser (D100): is it running, and start it.

- `browser_windows()`: the browser's windows: this laptop's Python showing a window titled with `APP_TITLE`.
- `start(layout, profile)`: `python -m invisible_canvas browser ...` with this very Python (`sys.executable`),
  started on its own, with no console window (it lives on after Invisible Canvas closes; its output goes to
  `paths.log_file()`). Never Chrome, Edge or the default browser: the command is checked (`command`).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from ..display import windows
from . import NAME, paths

APP_TITLE = NAME                   # D102: "Astraa" (D100: "Invisible Canvas Browser"); windows are found by it
PYTHON_EXES = ("python.exe", "pythonw.exe")
LAYOUTS = ("full", "window", "split")
LOG_LIMIT = 1_000_000              # bytes


def browser_windows(lister=windows.windows_of) -> list[int]:
    return lister(PYTHON_EXES, APP_TITLE)


def command(layout: str = "full", profile: str | None = None, python: str | None = None,
            display: str | None = None) -> list[str]:
    if layout not in LAYOUTS:
        raise ValueError(f"layout: {layout!r}")
    cmd = [python or sys.executable, "-m", "invisible_canvas", "browser", "--layout", layout]
    if profile is not None:
        if profile not in paths.PROFILES:
            raise ValueError(f"profile: {profile!r}")
        cmd += ["--profile", profile]
    if display:
        cmd += ["--display", display]
    for part in cmd:                                     # D100: never the laptop's own browsers
        name = Path(part).name.lower()
        if name in ("chrome.exe", "msedge.exe", "iexplore.exe", "firefox.exe"):
            raise ValueError(f"not Invisible Canvas's browser: {part}")
    return cmd


def start(layout: str = "full", profile: str | None = None, display: str | None = None,
          popen=subprocess.Popen) -> None:
    """Started on its own, in the background; returns at once (its window appears in about a second)."""
    cmd = command(layout, profile, display=display)
    log = paths.log_file()
    log.parent.mkdir(parents=True, exist_ok=True)
    # a hidden console, not none: live 2026-11-18, DETACHED_PROCESS made the venv's python.exe (a launcher) give the
    # real Python a NEW console, and a black terminal window opened over Invisible Canvas's half of the split
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    big = log.is_file() and log.stat().st_size > LOG_LIMIT
    with open(log, "wb" if big else "ab") as out:        # started afresh past LOG_LIMIT
        popen(cmd, creationflags=flags, close_fds=True, stdin=subprocess.DEVNULL, stdout=out,
              stderr=subprocess.STDOUT)
