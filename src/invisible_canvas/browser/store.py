"""The browser's own lists (D100): bookmarks, history, the open tabs, and its settings.

Each list is a JSON file in the Personal profile's folder, written whole and atomically (a temporary file, then
replaced: a crash never leaves half a file); with `path=None` (Guest) it lives in memory only and is gone when Guest
closes. A damaged file is set aside (`.bad`) and the list starts empty, never a crash. Passwords and form contents
are never stored here (nor anywhere: the sites keep their own sign-ins in their cookies).
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import paths, start_page, urls

HISTORY_LIMIT = 5000
ZOOMS = (80, 90, 100, 110, 125, 150, 175, 200)


def _read(path: Path | None, default):
    if path is None or not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        try:
            path.replace(path.with_suffix(path.suffix + ".bad"))
        except OSError:
            pass
        return default


def _write(path: Path | None, data) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _keepable(url: str) -> bool:
    return urls.security(url) in ("secure", "insecure")      # http(s) only: no about:, data:, view-source:


class Bookmarks:
    def __init__(self, path: Path | None):
        self.path = path
        raw = _read(path, [])
        self._items = [{"title": str(b.get("title") or b["url"]), "url": str(b["url"])}
                       for b in raw if isinstance(b, dict) and b.get("url")] if isinstance(raw, list) else []

    def items(self) -> list[dict]:
        return list(self._items)

    def has(self, url: str) -> bool:
        return any(b["url"] == url for b in self._items)

    def add(self, url: str, title: str = "") -> bool:
        if not _keepable(url) or self.has(url):
            return False
        self._items.append({"title": title.strip() or url, "url": url})
        _write(self.path, self._items)
        return True

    def remove(self, url: str) -> bool:
        before = len(self._items)
        self._items = [b for b in self._items if b["url"] != url]
        if len(self._items) != before:
            _write(self.path, self._items)
            return True
        return False

    def toggle(self, url: str, title: str = "") -> bool:
        """Added (True) or removed (False)."""
        if self.has(url):
            self.remove(url)
            return False
        return self.add(url, title)


class History:
    def __init__(self, path: Path | None, limit: int = HISTORY_LIMIT, clock=time.time):
        self.path, self.limit, self._clock = path, limit, clock
        raw = _read(path, [])
        self._items = [{"title": str(h.get("title") or h["url"]), "url": str(h["url"]), "t": float(h.get("t", 0))}
                       for h in raw if isinstance(h, dict) and h.get("url")] if isinstance(raw, list) else []

    def items(self) -> list[dict]:
        """Newest first."""
        return list(reversed(self._items))

    def add(self, url: str, title: str = "") -> None:
        if not _keepable(url):
            return
        if self._items and self._items[-1]["url"] == url:      # the same page again (a reload): its title kept fresh
            self._items[-1].update(title=title.strip() or url, t=self._clock())
        else:
            self._items.append({"title": title.strip() or url, "url": url, "t": self._clock()})
            del self._items[:-self.limit]
        _write(self.path, self._items)

    def retitle(self, url: str, title: str) -> None:
        if self._items and self._items[-1]["url"] == url and title.strip():
            self._items[-1]["title"] = title.strip()
            _write(self.path, self._items)

    def clear(self) -> None:
        self._items = []
        _write(self.path, self._items)


class Session:
    """The open tabs (Personal: back after a restart; Guest: never saved)."""

    def __init__(self, path: Path | None):
        self.path = path

    def save(self, tabs: list[str], active: int) -> None:
        kept = [u for u in tabs if _keepable(u)]
        if not kept:
            active = 0
        _write(self.path, {"tabs": kept, "active": max(0, min(active, len(kept) - 1)) if kept else 0})

    def load(self) -> tuple[list[str], int]:
        raw = _read(self.path, {})
        if not isinstance(raw, dict):
            return [], 0
        tabs = [str(u) for u in raw.get("tabs", []) if isinstance(u, str) and _keepable(u)]
        active = raw.get("active", 0)
        active = active if isinstance(active, int) and 0 <= active < len(tabs) else 0
        return tabs, active


@dataclass
class BrowserSettings:
    home_page: str = start_page.START_URL      # D101: the start page (or an http(s) page)
    search_engine: str = urls.DEFAULT_ENGINE
    zoom: int = 100                          # percent: larger reads better on the wall
    start_profile: str = paths.PERSONAL
    extra: dict = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path | None) -> BrowserSettings:
        raw = _read(path, {})
        s = cls()
        if not isinstance(raw, dict):
            return s
        home = raw.get("home_page")
        if isinstance(home, str) and (home == start_page.START_URL or urls.security(home) in ("secure", "insecure")):
            s.home_page = home
        if raw.get("search_engine") in urls.SEARCH_ENGINES:
            s.search_engine = raw["search_engine"]
        if raw.get("zoom") in ZOOMS:
            s.zoom = raw["zoom"]
        if raw.get("start_profile") in paths.PROFILES:
            s.start_profile = raw["start_profile"]
        return s

    def save(self, path: Path | None) -> None:
        data = asdict(self)
        data.pop("extra", None)
        _write(path, data)


def for_profile(profile: str) -> tuple[Bookmarks, History, Session]:
    """The profile's lists: Personal's on disk, Guest's in memory only."""
    folder = paths.profile_dir(profile)
    if folder is None:
        return Bookmarks(None), History(None), Session(None)
    return Bookmarks(folder / "bookmarks.json"), History(folder / "history.json"), Session(folder / "session.json")
