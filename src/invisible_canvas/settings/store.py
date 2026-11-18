"""The user's settings (brain.md D96): chosen in the Settings app, saved at once in `data/settings.json` (git-ignored:
runtime state, like the boards), read when the home screen and the apps open. A missing or broken file means the
defaults; an unknown or wrong value is ignored (that setting keeps its default), so a bad file never stops the app.
`IC_SETTINGS_FILE` in the environment puts the file elsewhere (the tests: never the user's own).

A setting left at None (or "" for the AI) means "as configured": `.env` and `config/default.toml` decide, as before
the Settings app. A setting chosen here wins over them."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from ..style import THEMES

ENV = "IC_SETTINGS_FILE"
AI_MODES = ("auto", "gemini", "groq", "ollama")
PEN_COLOURS = ("black", "red", "blue", "green")     # Invisible Canvas's (canvas/toolbar.py COLOURS)
PEN_WIDTHS = ("thin", "medium", "thick")
DWELL_CHOICES = (0.6, 0.8, 1.0, 1.5)                 # seconds to hold the cursor on a button
CLICK_CHOICES = (0.6, 0.8, 1.0, 1.2)                 # D103: seconds to hold still to click a page of Astraa on the wall


@dataclass
class Settings:
    theme: str = "light"            # "light" | "dark" (D96: the interface; the boards stay white)
    wallpaper: str = "plain"        # the home screen's: a built-in id (`canvas/wallpapers.py`) or "file:<name>"
    browser_wallpaper: str = "mint"     # D102: Astraa's start page: a soft colour, "plain", a landscape, "file:<name>"
    ai_provider: str = ""           # "" = as configured (AI_PROVIDER in .env) | auto | gemini | groq | ollama
    ai_documents: bool | None = None    # an opened document's pages to the cloud AI; None = as configured
    weather: bool | None = None     # the temperature on the home screen; None = `[home] weather`
    clock_24h: bool = True
    place: dict | None = None       # {"name", "latitude", "longitude"} for the weather; None = `[home]`'s
    pen_colour: str = "black"       # Invisible Canvas's pen when it opens
    pen_width: str = "medium"
    dwell_s: float = 1.0            # holding the cursor on a button presses it after this long (CLEAR: 2 s)
    browser_click_s: float = 0.8    # D103: holding still on a page of Astraa on the wall clicks it after this long

    def valid(self, name: str, value) -> bool:
        if name == "theme":
            return value in THEMES
        if name in ("wallpaper", "browser_wallpaper"):
            return isinstance(value, str) and bool(value.strip())
        if name == "ai_provider":
            return value == "" or value in AI_MODES
        if name in ("ai_documents", "weather"):
            return value is None or isinstance(value, bool)
        if name == "clock_24h":
            return isinstance(value, bool)
        if name == "place":
            return value is None or (isinstance(value, dict) and isinstance(value.get("name"), str)
                                     and _number(value.get("latitude"), 90) and _number(value.get("longitude"), 180))
        if name == "pen_colour":
            return value in PEN_COLOURS
        if name == "pen_width":
            return value in PEN_WIDTHS
        if name == "dwell_s":
            return isinstance(value, (int, float)) and not isinstance(value, bool) and float(value) in DWELL_CHOICES
        if name == "browser_click_s":
            return isinstance(value, (int, float)) and not isinstance(value, bool) and float(value) in CLICK_CHOICES
        return False


def _number(value, limit: float) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and -limit <= float(value) <= limit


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
