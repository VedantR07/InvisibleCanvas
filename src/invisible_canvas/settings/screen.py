"""The Settings app's screen (brain.md D96): the sections at the left, the chosen section's choices at the right,
everything pressed by holding the cursor on it (as the toolbar), by a click, or with the laptop's keys. Pure: no
camera, no window; `tools/settings_app.py` runs it inside the home screen's loop.

- Appearance: the theme, Light or Dark, each shown as a small picture of the screen. Dark makes the interface dark;
  the boards one writes on stay white (the user's choice: the projector's light is what lets the camera find the
  hand, D34).
- Wallpaper: the home screen's, as thumbnails four by two, page by page: the plain screen, the mountain landscapes,
  then the user's pictures (`data/wallpapers/`).
- Astraa (D102, the user: "in normal setting app add an option for browser wallpaper"): the wallpaper of the
  browser's start page, the same way: the soft colours (Mint first, the user's picture's), the plain screen, the
  landscapes, the user's pictures. The browser reads it for every new tab. D103 (the user's choice): how long the
  hand holds still to click a page of Astraa on the wall (0.6-1.2 s; `browser_wall.set_click_hold`).
- AI: which AI answers (Auto: Gemini, then Groq, then the local AI; or one alone) and whether an opened document's
  pages may go to the cloud AI; whether each key is set (never the key).
- Home screen: the weather on or off, a 24- or 12-hour clock, the place for the weather (typed on the laptop, looked
  up by Open-Meteo's place search: only the typed name is sent).
- Drawing: Invisible Canvas's pen colour and width when it opens; how long to hold the cursor on a button.
- System: the camera, the local AI and the microphone as the home screen sees them; the keys; CHECK THE SETUP AGAIN.

A choice is saved at once (`store.save`); a choice not made shows what `.env` and the config decide (`effective`).
Drawn once per state and copied over each frame with the hold progress and the cursor."""

from __future__ import annotations

import cv2
import numpy as np

from ..canvas import text as typeset
from ..canvas import wallpapers
from ..learning.layout import Rect
from ..style import Palette, palette
from . import store

UI_FONT, UI_SEMIBOLD, UI_BOLD, ICON_FONT = "segoeui.ttf", "seguisb.ttf", "segoeuib.ttf", "SegoeIcons.ttf"
ICONS = {"settings": "", "home": "", "appearance": "", "wallpaper": "", "ai": "",
         "homescreen": "", "drawing": "", "system": "", "light": "", "dark": "",
         "check": "", "prev": "", "next": "", "edit": ""}
ICONS["browser"] = ""         # D102: Astraa (Segoe's globe)
SECTIONS = (("appearance", "Appearance"), ("wallpaper", "Wallpaper"), ("browser", "Astraa"), ("ai", "AI"),
            ("homescreen", "Home screen"), ("drawing", "Drawing"), ("system", "System"))
GRIDS = {"wallpaper": "wallpaper", "browser": "browser_wallpaper"}     # sections of thumbnails -> their setting
SWATCHES = {"black": (25, 25, 25), "red": (40, 40, 210), "blue": (200, 90, 20), "green": (40, 150, 40)}   # BGR
# (setting, label, ((value, text), ...), note) per section
OPTIONS = {
    "ai": (("ai_provider", "Which AI answers", (("auto", "Auto"), ("gemini", "Gemini only"), ("groq", "Groq only"),
                                                ("ollama", "Local only")),
            "Auto: Gemini first, then Groq, then the local AI on this laptop (it also works without internet)."),
           ("ai_documents", "Opened documents (PDF, slides) may go to the cloud AI", ((False, "No"), (True, "Yes")),
            "No keeps them on this laptop: the local AI reads them.")),
    "homescreen": (("weather", "Weather on the home screen", ((True, "On"), (False, "Off")), ""),
                   ("clock_24h", "Clock", ((True, "24-hour"), (False, "12-hour")), "")),
    "drawing": (("pen_colour", "Pen colour when Invisible Canvas opens", tuple((c, c.capitalize())
                                                                              for c in store.PEN_COLOURS), ""),
                ("pen_width", "Pen width when it opens", (("thin", "Thin"), ("medium", "Medium"), ("thick", "Thick")),
                 ""),
                ("dwell_s", "Hold to press a button", tuple((s, f"{s:g} s") for s in store.DWELL_CHOICES),
                 "Shorter is quicker but presses more by accident. Clear always needs 2 s.")),
    # D103: under Astraa's wallpapers (`click_rect`), not in the groups' places
    "browser": (("browser_click_s", "Hold still to click on the wall",
                 tuple((s, f"{s:g} s") for s in store.CLICK_CHOICES), ""),),
}
TOP = 64                            # px: the top bar
NAV_X, NAV_W, ROW_H, ROW_GAP = 16, 248, 56, 4
CONTENT_X = 296
COLS, ROWS = 4, 2                   # wallpapers per page
CELL_GAP_X, CELL_GAP_Y, NAME_H = 20, 18, 30
GROUP_H, CHIP_H, CHIP_W, CHIP_GAP = 128, 52, 200, 14
CURSOR_RADIUS = 38                  # as the apps' ring cursor (D50)
PLACE_MAX = 40                      # characters of a typed place
WHITE = (255, 255, 255)
THEME_NOTE = ("Dark changes the bars, the menus, Settings and the home screen. The boards you write on stay white: "
              "the projector's light is what lets the camera find your hand.")
PICTURES_NOTE = "Your own pictures: put PNG or JPG files in data\\wallpapers, then open Settings again."
STATE_COLOURS = {"ready": "good", "set": "good", "checking": "warn", "missing": "bad", "not set": "warn"}


class Target:
    """Something pressable: its name and its rectangle on the wall."""

    def __init__(self, name: str, rect: Rect):
        self.name, self.rect = name, rect

    def contains(self, p) -> bool:
        return p is not None and self.rect.contains(p)


class SettingsScreen:
    """`effective`: what a setting left unchosen means now (from `.env` and the config): ai_provider, ai_documents,
    weather, place (its name), keys ({"Gemini": bool, "Groq": bool}). `status`: the home screen's live states
    (Camera, AI, Mic). `geocode(name)`: the place lookup (`weather.geocode`)."""

    def __init__(self, size: tuple[int, int], root, path, settings: store.Settings | None = None,
                 effective: dict | None = None, status: dict | None = None, geocode=None):
        self.size = (int(size[0]), int(size[1]))
        self.root, self.path = root, path
        self.settings = settings if settings is not None else store.load(path)
        self.effective = effective or {}
        self.status = status if status is not None else {}
        self.geocode = geocode
        self.section = SECTIONS[0][0]
        self.page = 0
        self.home_choices = wallpapers.choices(root)
        self.browser_choices = wallpapers.browser_choices(root)          # D102
        self.typing, self.typed, self.message = False, "", ""
        self._thumbs: dict = {}
        self._static: tuple | None = None
        self.redraws = 0

    # -- what is where ---------------------------------------------------------------------------------------------

    @property
    def pal(self) -> Palette:
        return palette(self.settings.theme)

    @property
    def choices(self) -> list[tuple[str, str]]:
        """The thumbnails of the section shown (the home screen's wallpapers, or Astraa's: D102)."""
        return self.browser_choices if self.section == "browser" else self.home_choices

    @property
    def grid_setting(self) -> str:
        return GRIDS.get(self.section, "wallpaper")

    @property
    def pages(self) -> int:
        return max(1, -(-len(self.choices) // (COLS * ROWS)))

    def value(self, name: str):
        """The setting as it is used now: chosen here, else what `.env` and the config decide."""
        v = getattr(self.settings, name)
        if (v is None or v == "") and name in self.effective:
            return self.effective[name]
        return v

    def home_rect(self) -> Rect:
        return Rect(self.size[0] - 12 - 128, 8, 128, 48)

    def nav_rect(self, k: int) -> Rect:
        return Rect(NAV_X, TOP + 16 + k * (ROW_H + ROW_GAP), NAV_W, ROW_H)

    def theme_rect(self, k: int) -> Rect:
        return Rect(CONTENT_X + k * 340, TOP + 112, 320, 214)

    def wall_rect(self, k: int) -> Rect:
        """The k-th thumbnail on the page (its picture; its name below it)."""
        tw, th = wallpapers.THUMB
        col, row = k % COLS, k // COLS
        return Rect(CONTENT_X + col * (tw + CELL_GAP_X), TOP + 112 + row * (th + NAME_H + CELL_GAP_Y), tw, th)

    def page_rects(self) -> tuple[Rect, Rect]:
        y = self.wall_rect(COLS * ROWS - 1).bottom + NAME_H + 24
        return Rect(CONTENT_X, y, 170, 50), Rect(CONTENT_X + 3 * 236 + 46, y, 170, 50)

    def click_rect(self, k: int) -> Rect:
        """D103: Astraa's "Hold still to click on the wall" choices, under its wallpapers."""
        return Rect(CONTENT_X + k * (CHIP_W + CHIP_GAP), self.page_rects()[0].bottom + 44, CHIP_W, CHIP_H)

    def group_y(self, k: int) -> int:
        return TOP + 74 + k * GROUP_H

    def chip_rect(self, group: int, k: int) -> Rect:
        return Rect(CONTENT_X + k * (CHIP_W + CHIP_GAP), self.group_y(group) + 32, CHIP_W, CHIP_H)

    def place_rect(self) -> Rect:
        """Home screen: CHANGE beside the place (the third group)."""
        return Rect(CONTENT_X + 520, self.group_y(2) + 32, 200, CHIP_H)

    def check_rect(self) -> Rect:
        return Rect(CONTENT_X, TOP + 74 + 6 * 46 + 40, 300, CHIP_H)

    def on_page(self) -> list[tuple[str, str]]:
        n = COLS * ROWS
        return self.choices[self.page * n:(self.page + 1) * n]

    def targets(self) -> list[Target]:
        out = [Target("home", self.home_rect())]
        out += [Target(f"nav:{sid}", self.nav_rect(k)) for k, (sid, _) in enumerate(SECTIONS)]
        if self.section == "appearance":
            out += [Target(f"theme:{t}", self.theme_rect(k)) for k, t in enumerate(("light", "dark"))]
        elif self.section in GRIDS:
            for k, (wid, _) in enumerate(self.on_page()):
                r = self.wall_rect(k)
                out.append(Target(f"wall:{wid}", Rect(r.x, r.y, r.w, r.h + NAME_H)))
            if self.pages > 1:
                prev, nxt = self.page_rects()
                if self.page > 0:
                    out.append(Target("page:prev", prev))
                if self.page < self.pages - 1:
                    out.append(Target("page:next", nxt))
            if self.section == "browser":
                out += [Target(f"opt:browser_click_s:{k}", self.click_rect(k)) for k in range(len(store.CLICK_CHOICES))]
        elif self.section in OPTIONS:
            for g, (name, _, options, _) in enumerate(OPTIONS[self.section]):
                out += [Target(f"opt:{name}:{k}", self.chip_rect(g, k)) for k in range(len(options))]
            if self.section == "homescreen" and not self.typing:
                out.append(Target("place:edit", self.place_rect()))
        elif self.section == "system":
            out.append(Target("system:check", self.check_rect()))
        return out

    def target_at(self, point) -> str | None:
        return next((t.name for t in self.targets() if t.contains(point)), None)

    # -- pressing --------------------------------------------------------------------------------------------------

    def _set(self, name: str, value) -> None:
        if getattr(self.settings, name) != value:
            setattr(self.settings, name, value)
            store.save(self.path, self.settings)

    def press(self, name: str) -> str | None:
        """Do what `name` does; "home" when Settings should close, "check" to check the setup (and close)."""
        if name == "home":
            return "home"
        if name == "system:check":
            return "check"
        kind, _, value = name.partition(":")
        if kind == "nav" and value in dict(SECTIONS):
            if value != self.section:
                self.page = 0                            # each grid starts at its first page
            self.section, self.typing, self.message = value, False, ""
        elif kind == "theme" and value in ("light", "dark"):
            self._set("theme", value)
        elif kind == "wall" and self.section in GRIDS and any(w == value for w, _ in self.choices):
            self._set(self.grid_setting, value)
        elif kind == "page":
            self.page = min(max(self.page + (1 if value == "next" else -1), 0), self.pages - 1)
        elif kind == "opt":
            setting, _, k = value.rpartition(":")
            group = next((g for g in OPTIONS.get(self.section, ()) if g[0] == setting), None)
            if group is not None and k.isdigit() and int(k) < len(group[2]):
                self._set(setting, group[2][int(k)][0])
        elif name == "place:edit":
            self.typing, self.typed, self.message = True, "", ""
        return None

    def key(self, code: int) -> str | None:
        """The laptop's keys. Typing a place: letters, Backspace, Enter (look it up), Esc (cancel). Else Esc back
        home; Tab the next section; the arrows the wallpaper pages."""
        if self.typing:
            if code == 27:
                self.typing = False
            elif code in (13, 10):
                self._look_up()
            elif code == 8:
                self.typed = self.typed[:-1]
            elif 32 <= code < 127 and len(self.typed) < PLACE_MAX:
                self.typed += chr(code)
            return None
        if code == 27:
            return "home"
        if code == 9:
            ids = [sid for sid, _ in SECTIONS]
            self.section, self.page = ids[(ids.index(self.section) + 1) % len(ids)], 0
        elif code in (0x250000, 0x270000) and self.section in GRIDS:             # left / right
            return self.press("page:" + ("prev" if code == 0x250000 else "next"))
        return None

    def _look_up(self) -> None:
        name = self.typed.strip()
        self.typing = False
        if not name:
            return
        found = self.geocode(name) if self.geocode is not None else None
        if found is None:
            self.message = f"“{name}” was not found (it needs the internet): try another spelling."
            return
        self._set("place", {"name": found["name"], "latitude": round(found["latitude"], 4),
                            "longitude": round(found["longitude"], 4)})
        self.message = f"Found: {found.get('label') or found['name']}."

    # -- drawing ---------------------------------------------------------------------------------------------------

    def _thumb(self, wid: str) -> np.ndarray:
        key = (wid, self.settings.theme if wid == "plain" else "")
        if key not in self._thumbs:
            self._thumbs[key] = wallpapers.thumbnail(wid, self.root, self.settings.theme)
        return self._thumbs[key]

    def static(self) -> np.ndarray:
        key = (self.section, self.page, repr(self.settings), tuple(self.choices), self.typing, self.typed,
               self.message, tuple(sorted(self.status.items())), repr(sorted(self.effective.items())))
        if self._static is not None and self._static[0] == key:
            return self._static[1]
        w, h = self.size
        p = self.pal
        img = np.full((h, w, 3), p.bg, np.uint8)
        f = typeset.font
        home = self.home_rect()
        ops = [("text", (30, TOP // 2), ICONS["settings"], f(ICON_FONT, 24), p.text, "mm"),
               ("text", (54, TOP // 2), "Settings", f(UI_BOLD, 22), p.text, "lm"),
               ("rrect", (0, TOP - 1, w - 1, TOP - 1), 0, p.edge, None),
               ("rrect", (home.x, home.y, home.right - 1, home.bottom - 1), 8, p.surface, p.edge),
               ("text", (home.x + 34, home.y + home.h // 2), ICONS["home"], f(ICON_FONT, 20), p.text, "mm"),
               ("text", (home.x + 54, home.y + home.h // 2), "Home", f(UI_SEMIBOLD, 17), p.text, "lm")]
        for k, (sid, label) in enumerate(SECTIONS):
            r, on = self.nav_rect(k), sid == self.section
            colour = p.accent if on else p.text
            if on:
                ops.append(("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 8, p.accent_tint, None))
            ops += [("text", (r.x + 30, r.y + r.h // 2), ICONS[sid], f(ICON_FONT, 22), colour, "mm"),
                    ("text", (r.x + 58, r.y + r.h // 2), label, f(UI_SEMIBOLD, 18), colour, "lm")]
        ops.append(("rrect", (NAV_X + NAV_W + 15, TOP + 16, NAV_X + NAV_W + 15, h - 16), 0, p.edge, None))
        ops.append(("text", (CONTENT_X, TOP + 42), dict(SECTIONS)[self.section], f(UI_BOLD, 28), p.text, "lm"))
        subtitle = {"appearance": "Theme", "wallpaper": "On the home screen",
                    "browser": "Wallpaper of the browser's start page (a new tab)"}.get(self.section)
        if subtitle:
            ops.append(("text", (CONTENT_X, TOP + 84), subtitle, f(UI_SEMIBOLD, 18), p.muted, "lm"))
        typeset.draw(img, ops)
        if self.section == "appearance":
            self._draw_themes(img, p)
        elif self.section in GRIDS:
            self._draw_wallpapers(img, p)
        elif self.section in OPTIONS:
            self._draw_options(img, p)
        else:
            self._draw_system(img, p)
        self._static = (key, img)
        self.redraws += 1
        return img

    def _note(self, img, p: Palette, text: str, y: int, colour=None) -> None:
        from ..learning.sheet import wrap
        font = typeset.font(UI_FONT, 17)
        lines = wrap(text, font, self.size[0] - CONTENT_X - 40)
        typeset.draw(img, [("text", (CONTENT_X, y + 24 * k), line, font, colour or p.muted, "lm")
                           for k, line in enumerate(lines)])

    def _chip(self, ops, p: Palette, r: Rect, label: str, on: bool, swatch=None) -> None:
        f = typeset.font
        ops.append(("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 8, p.accent_tint if on else p.surface,
                    p.accent if on else p.edge, 2 if on else 1))
        colour = p.accent if on else p.text
        if swatch is not None:
            ops.append(("rrect", (r.x + 18, r.y + r.h // 2 - 11, r.x + 40, r.y + r.h // 2 + 11), 11, swatch, p.edge))
            ops.append(("text", (r.x + 54, r.y + r.h // 2), label, f(UI_SEMIBOLD, 17), colour, "lm"))
        else:
            ops.append(("text", (r.x + r.w // 2, r.y + r.h // 2), label, f(UI_SEMIBOLD, 17), colour, "mm"))

    def _draw_options(self, img: np.ndarray, p: Palette) -> None:
        f = typeset.font
        ops = []
        notes = []
        for g, (name, label, options, note) in enumerate(OPTIONS[self.section]):
            y = self.group_y(g)
            ops.append(("text", (CONTENT_X, y + 14), label, f(UI_SEMIBOLD, 18), p.text, "lm"))
            current = self.value(name)
            for k, (value, text) in enumerate(options):
                self._chip(ops, p, self.chip_rect(g, k), text, value == current,
                           SWATCHES.get(value) if name == "pen_colour" else None)
            if note:
                notes.append((note, self.chip_rect(g, 0).bottom + 16))
        if self.section == "ai":
            keys = self.effective.get("keys", {})
            text = "Keys (in .env): " + "   ".join(f"{k} {'set' if v else 'not set'}" for k, v in keys.items())
            notes.append((text, self.group_y(2) + 24))
        if self.section == "homescreen":
            y = self.group_y(2)
            ops.append(("text", (CONTENT_X, y + 14), "Place for the weather", f(UI_SEMIBOLD, 18), p.text, "lm"))
            if self.typing:
                box = Rect(CONTENT_X, y + 32, 500, CHIP_H)
                ops += [("rrect", (box.x, box.y, box.right - 1, box.bottom - 1), 8, p.surface, p.accent, 2),
                        ("text", (box.x + 16, box.y + box.h // 2), typeset.fit_end(self.typed + "_", f(UI_FONT, 19),
                                                                                    box.w - 32), f(UI_FONT, 19),
                         p.text, "lm")]
                notes.append(("Type the place on the laptop: Enter looks it up (on the internet: only the name is "
                              "sent), Esc cancels.", box.bottom + 16))
            else:
                place = self.settings.place["name"] if self.settings.place else self.effective.get("place", "")
                ops.append(("text", (CONTENT_X, y + 32 + CHIP_H // 2), place or "-", f(UI_SEMIBOLD, 20), p.text, "lm"))
                r = self.place_rect()
                ops += [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 8, p.surface, p.edge),
                        ("text", (r.x + 30, r.y + r.h // 2), ICONS["edit"], f(ICON_FONT, 18), p.text, "mm"),
                        ("text", (r.x + 52, r.y + r.h // 2), "Change", f(UI_SEMIBOLD, 17), p.text, "lm")]
                if self.message:
                    notes.append((self.message, r.bottom + 16))
        typeset.draw(img, ops)
        for text, y in notes:
            self._note(img, p, text, y)

    def _draw_system(self, img: np.ndarray, p: Palette) -> None:
        f = typeset.font
        good, warn, bad = (60, 150, 40), (20, 140, 230), (40, 50, 200)
        names = {"Camera": "Camera and setup", "AI": "Local AI (Ollama)", "Mic": "Microphone"}
        rows = [(names.get(k, k), v) for k, v in self.status.items()]
        rows += [(f"{k} key", "set" if v else "not set") for k, v in self.effective.get("keys", {}).items()]
        ops = []
        for k, (label, state) in enumerate(rows):
            y = TOP + 96 + k * 46
            dot = {"good": good, "warn": warn, "bad": bad}[STATE_COLOURS.get(state, "warn")]
            ops += [("rrect", (CONTENT_X, y - 6, CONTENT_X + 12, y + 6), 6, dot, None),
                    ("text", (CONTENT_X + 28, y), label, f(UI_SEMIBOLD, 18), p.text, "lm"),
                    ("text", (CONTENT_X + 360, y), state, f(UI_FONT, 18), p.muted, "lm")]
        r = self.check_rect()
        ops += [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 8, p.accent, None),
                ("text", (r.x + r.w // 2, r.y + r.h // 2), "Check the setup again", f(UI_SEMIBOLD, 18), p.on_accent,
                 "mm")]
        typeset.draw(img, ops)
        self._note(img, p, "Shows the markers and checks the camera and projector, as C on the laptop does. "
                           f"Settings are saved in {self.path}.", r.bottom + 22)

    def _draw_themes(self, img: np.ndarray, p: Palette) -> None:
        f = typeset.font
        for k, name in enumerate(("light", "dark")):
            r, on, q = self.theme_rect(k), self.settings.theme == name, palette(name)
            ops = [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 10, p.surface, p.accent if on else p.edge,
                    3 if on else 1)]
            # a small picture of the screen in that theme: the bars, a white board, an accent button
            x0, y0, x1, y1 = r.x + 14, r.y + 14, r.right - 15, r.y + 150
            ops += [("rrect", (x0, y0, x1, y1), 6, q.bg, q.edge),
                    ("rrect", (x0 + 1, y0 + 1, x1 - 1, y0 + 16), 0, q.surface_2 if name == "light" else q.surface, None),
                    ("rrect", (x0 + 10, y0 + 26, x1 - 92, y1 - 26), 3, (255, 255, 255), q.edge),
                    ("rrect", (x1 - 82, y0 + 26, x1 - 10, y1 - 26), 3, q.surface, q.edge),
                    ("rrect", (x1 - 74, y0 + 34, x1 - 18, y0 + 48), 3, q.accent, None),
                    ("rrect", (x0 + 10, y1 - 18, x1 - 10, y1 - 8), 3, q.surface, q.edge),
                    ("rrect", (x0 + 18, y0 + 46, x0 + 120, y0 + 50), 2, (68, 42, 26), None)]
            colour = p.accent if on else p.text
            label = "Light" if name == "light" else "Dark"
            ops += [("text", (r.x + 30, r.bottom - 32), ICONS[name], f(ICON_FONT, 20), colour, "mm"),
                    ("text", (r.x + 50, r.bottom - 32), label, f(UI_SEMIBOLD, 19), colour, "lm")]
            if on:
                ops.append(("text", (r.right - 30, r.bottom - 32), ICONS["check"], f(ICON_FONT, 20), p.accent, "mm"))
            typeset.draw(img, ops)
        self._note(img, p, THEME_NOTE, self.theme_rect(0).bottom + 36)

    def _draw_wallpapers(self, img: np.ndarray, p: Palette) -> None:
        f = typeset.font
        chosen = getattr(self.settings, self.grid_setting)
        for k, (wid, name) in enumerate(self.on_page()):
            r, on = self.wall_rect(k), wid == chosen
            img[r.y:r.bottom, r.x:r.right] = self._thumb(wid)
            ops = [("rrect", (r.x - (4 if on else 1), r.y - (4 if on else 1), r.right - 1 + (4 if on else 1),
                              r.bottom - 1 + (4 if on else 1)), 8 if on else 4, None, p.accent if on else p.edge,
                    3 if on else 1),
                   ("text", (r.x + 2, r.bottom + NAME_H // 2 + 2), typeset.fit(name, f(UI_SEMIBOLD, 16), r.w - 30),
                    f(UI_SEMIBOLD, 16), p.accent if on else p.text, "lm")]
            if on:
                ops.append(("text", (r.right - 12, r.bottom + NAME_H // 2 + 2), ICONS["check"], f(ICON_FONT, 18),
                            p.accent, "mm"))
            typeset.draw(img, ops)
        ops = []
        if self.pages > 1:
            prev, nxt = self.page_rects()
            for r, name, label, icon, enabled in ((prev, "prev", "Previous", ICONS["prev"], self.page > 0),
                                                  (nxt, "next", "Next", ICONS["next"], self.page < self.pages - 1)):
                colour = p.text if enabled else p.off
                ops.append(("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 8, p.surface, p.edge))
                if name == "prev":
                    ops += [("text", (r.x + 26, r.y + r.h // 2), icon, f(ICON_FONT, 16), colour, "mm"),
                            ("text", (r.x + 46, r.y + r.h // 2), label, f(UI_SEMIBOLD, 17), colour, "lm")]
                else:
                    ops += [("text", (r.right - 26, r.y + r.h // 2), icon, f(ICON_FONT, 16), colour, "mm"),
                            ("text", (r.right - 46, r.y + r.h // 2), label, f(UI_SEMIBOLD, 17), colour, "rm")]
            mid = (prev.right + nxt.x) // 2
            ops.append(("text", (mid, prev.y + prev.h // 2), f"Page {self.page + 1} of {self.pages}",
                        f(UI_FONT, 17), p.muted, "mm"))
        note_y = self.page_rects()[0].bottom + 34
        if self.section == "browser":                   # D103: the click's hold time, under the wallpapers
            name, label, options, _ = OPTIONS["browser"][0]
            first = self.click_rect(0)
            ops.append(("text", (CONTENT_X, first.y - 18), label, f(UI_SEMIBOLD, 18), p.text, "lm"))
            for k, (value, text) in enumerate(options):
                self._chip(ops, p, self.click_rect(k), text, value == self.value(name))
            note_y = first.bottom + 22
        typeset.draw(img, ops)
        self._note(img, p, PICTURES_NOTE, note_y)

    def frame(self, cursor=None, held: str | None = None, progress: float = 0.0, light=None) -> np.ndarray:
        img = self.static().copy()
        p = self.pal
        target = next((t for t in self.targets() if t.name == held), None)
        if target is not None and progress > 0.02:      # the hold progress along the bottom of what is held
            r = target.rect
            cv2.line(img, (r.x + 8, r.bottom - 4), (r.x + 8 + int((r.w - 16) * min(progress, 1.0)), r.bottom - 4),
                     p.accent, 4, cv2.LINE_AA)
        if light is not None:                            # D50: the hand lit plain white, as in the apps
            from ..display.handlight import paint
            paint(img, light)
        if cursor is not None:
            c = (int(round(cursor[0])), int(round(cursor[1])))
            cv2.circle(img, c, CURSOR_RADIUS, p.text, 5, cv2.LINE_AA)
            cv2.circle(img, c, CURSOR_RADIUS, WHITE if p.name == "light" else p.bg, 3, cv2.LINE_AA)
            if progress > 0.02:
                cv2.ellipse(img, c, (CURSOR_RADIUS, CURSOR_RADIUS), -90, 0, 360 * min(progress, 1.0), p.accent, 6,
                            cv2.LINE_AA)
        return img
