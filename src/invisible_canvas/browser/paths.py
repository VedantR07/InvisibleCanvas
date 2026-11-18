"""Where the built-in browser keeps its data (D100): a folder of Invisible Canvas's own, never the laptop's Chrome
profile.

- `home()`: `%LOCALAPPDATA%\\InvisibleCanvas\\Browser` (`IC_BROWSER_HOME` overrides it: the tests use a fresh one).
  Outside the project folder on purpose: cookies and sign-ins are never next to the code (or in a commit).
- Personal: `home()/Personal`: Chromium's storage (cookies, sign-ins, site data: `Storage`), its cache (`Cache`),
  and ours (`bookmarks.json`, `history.json`, `session.json`).
- Guest: no folder at all (`profile_dir` is None): an off-the-record profile kept in memory, gone when it closes.
- `settings_file()`: the browser's settings (the home page, the search engine, the zoom, which profile starts):
  no browsing data in it.
- Downloads go to the user's own Downloads folder, after asking (`window`), from either profile.
"""

from __future__ import annotations

import os
from pathlib import Path

HOME_ENV = "IC_BROWSER_HOME"
DOWNLOADS_ENV = "IC_BROWSER_DOWNLOADS"             # the tests' own Downloads folder
PERSONAL, GUEST = "personal", "guest"
PROFILES = (PERSONAL, GUEST)
LABELS = {PERSONAL: "Personal", GUEST: "Guest"}


def home() -> Path:
    override = os.environ.get(HOME_ENV)
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "InvisibleCanvas" / "Browser"


def profile_dir(profile: str) -> Path | None:
    """Personal's folder (made if missing); None for Guest: nothing of Guest is ever written to disk."""
    if profile != PERSONAL:
        return None
    folder = home() / "Personal"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def settings_file() -> Path:
    return home() / "browser.json"


def log_file() -> Path:
    return home() / "browser.log"


def downloads_dir() -> Path:
    override = os.environ.get(DOWNLOADS_ENV)
    return Path(override) if override else Path.home() / "Downloads"
