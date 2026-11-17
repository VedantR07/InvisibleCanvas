"""The user's settings (brain.md D96): chosen in the Settings app, saved at once in `data/settings.json` (git-ignored:
runtime state, like the boards), read when the home screen and the apps open. A missing or broken file means the
defaults; an unknown or wrong value is ignored (that setting keeps its default), so a bad file never stops the app.
`IC_SETTINGS_FILE` in the environment puts the file elsewhere (the tests: never the user's own)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from ..style import THEMES

ENV = "IC_SETTINGS_FILE"


@dataclass
class Settings:
    theme: str = "light"            # "light" | "dark" (D96: the interface; the boards stay white)
    wallpaper: str = "plain"        # the home screen's: a built-in id (`canvas/wallpapers.py`) or "file:<name>"

    def valid(self, name: str, value) -> bool:
        if name == "theme":
            return value in THEMES
        if name == "wallpaper":
            return isinstance(value, str) and bool(value.strip())
        return False


def path_for(root) -> Path:
    override = os.environ.get(ENV, "").strip()
    return Path(override) if override else Path(root) / "data" / "settings.json"


def load(path: Path) -> Settings:
    s = Settings()
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return s
    if not isinstance(data, dict):
        return s
    for f in fields(Settings):
        if f.name in data and s.valid(f.name, data[f.name]):
            setattr(s, f.name, data[f.name])
    return s


def save(path: Path, settings: Settings) -> None:
    """Written to a temporary file first, then moved over the old one: a crash never leaves half a file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(settings), indent=2), encoding="utf-8")
    os.replace(tmp, path)
