"""The Settings app's screen (brain.md D96): the sections at the left, the chosen section's choices at the right,
everything pressed by holding the cursor on it (as the toolbar), by a click, or with the laptop's keys. Pure: no
camera, no window; `tools/settings_app.py` runs it inside the home screen's loop.

- Appearance: the theme, Light or Dark, each shown as a small picture of the screen. Dark makes the interface dark;
  the boards one writes on stay white (the user's choice: the projector's light is what lets the camera find the
  hand, D34).
- Wallpaper: the home screen's, as thumbnails four by two, page by page: the plain screen, the mountain landscapes,
  then the user's pictures (`data/wallpapers/`).

A choice is saved at once (`store.save`) and the screen itself takes the new theme. Drawn once per state (the
section, the choices, the page) and copied over each frame with the hold progress and the cursor."""

from __future__ import annotations

import cv2
import numpy as np

from ..canvas import text as typeset
from ..canvas import wallpapers
from ..learning.layout import Rect
from ..style import Palette, palette
from . import store

UI_FONT, UI_SEMIBOLD, UI_BOLD, ICON_FONT = "segoeui.ttf", "seguisb.ttf", "segoeuib.ttf", "SegoeIcons.ttf"
ICONS = {"settings": "", "home": "", "appearance": "", "wallpaper": "", "light": "",
         "dark": "", "check": "", "prev": "", "next": ""}
SECTIONS = (("appearance", "Appearance"), ("wallpaper", "Wallpaper"))
TOP = 64                            # px: the top bar
NAV_X, NAV_W, ROW_H, ROW_GAP = 16, 248, 58, 6
CONTENT_X = 296
COLS, ROWS = 4, 2                   # wallpapers per page
CELL_GAP_X, CELL_GAP_Y, NAME_H = 20, 18, 30
CURSOR_RADIUS = 38                  # as the apps' ring cursor (D50)
WHITE = (255, 255, 255)
THEME_NOTE = ("Dark changes the bars, the menus, Settings and the home screen. The boards you write on stay white: "
              "the projector's light is what lets the camera find your hand.")
PICTURES_NOTE = "Your own pictures: put PNG or JPG files in data\\wallpapers, then open Settings again."


class Target:
    """Something pressable: its name and its rectangle on the wall."""

    def __init__(self, name: str, rect: Rect):
        self.name, self.rect = name, rect

    def contains(self, p) -> bool:
        return p is not None and self.rect.contains(p)


class SettingsScreen:
    def __init__(self, size: tuple[int, int], root, path, settings: store.Settings | None = None):
        self.size = (int(size[0]), int(size[1]))
        self.root, self.path = root, path
        self.settings = settings if settings is not None else store.load(path)
        self.section = SECTIONS[0][0]
        self.page = 0
        self.choices = wallpapers.choices(root)
        self._thumbs: dict = {}
        self._static: tuple | None = None
        self.redraws = 0

    # -- what is where ---------------------------------------------------------------------------------------------

    @property
    def pal(self) -> Palette:
        return palette(self.settings.theme)

    @property
    def pages(self) -> int:
        return max(1, -(-len(self.choices) // (COLS * ROWS)))

    def home_rect(self) -> Rect:
        return Rect(self.size[0] - 12 - 128, 8, 128, 48)

    def nav_rect(self, k: int) -> Rect:
        return Rect(NAV_X, TOP + 20 + k * (ROW_H + ROW_GAP), NAV_W, ROW_H)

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

    def on_page(self) -> list[tuple[str, str]]:
        n = COLS * ROWS
        return self.choices[self.page * n:(self.page + 1) * n]

    def targets(self) -> list[Target]:
        out = [Target("home", self.home_rect())]
        out += [Target(f"nav:{sid}", self.nav_rect(k)) for k, (sid, _) in enumerate(SECTIONS)]
        if self.section == "appearance":
            out += [Target(f"theme:{t}", self.theme_rect(k)) for k, t in enumerate(("light", "dark"))]
        else:
            for k, (wid, _) in enumerate(self.on_page()):
                r = self.wall_rect(k)
                out.append(Target(f"wall:{wid}", Rect(r.x, r.y, r.w, r.h + NAME_H)))
            if self.pages > 1:
                prev, nxt = self.page_rects()
                if self.page > 0:
                    out.append(Target("page:prev", prev))
                if self.page < self.pages - 1:
                    out.append(Target("page:next", nxt))
        return out

    def target_at(self, point) -> str | None:
        return next((t.name for t in self.targets() if t.contains(point)), None)

    # -- pressing --------------------------------------------------------------------------------------------------

    def press(self, name: str) -> str | None:
        """Do what `name` does; "home" when Settings should close."""
        if name == "home":
            return "home"
        kind, _, value = name.partition(":")
        if kind == "nav" and value in dict(SECTIONS):
            self.section = value
        elif kind == "theme" and value in ("light", "dark") and value != self.settings.theme:
            self.settings.theme = value
            store.save(self.path, self.settings)
        elif kind == "wall" and value != self.settings.wallpaper and any(w == value for w, _ in self.choices):
            self.settings.wallpaper = value
            store.save(self.path, self.settings)
        elif kind == "page":
            self.page = min(max(self.page + (1 if value == "next" else -1), 0), self.pages - 1)
        return None

    def key(self, code: int) -> str | None:
        """The laptop's keys: Esc back home; Tab the next section; the arrows the wallpaper pages."""
        if code == 27:
            return "home"
        if code == 9:
            ids = [sid for sid, _ in SECTIONS]
            self.section = ids[(ids.index(self.section) + 1) % len(ids)]
        elif code in (0x250000, 0x270000) and self.section == "wallpaper":      # left / right
            return self.press("page:" + ("prev" if code == 0x250000 else "next"))
        return None

    # -- drawing ---------------------------------------------------------------------------------------------------

    def _thumb(self, wid: str) -> np.ndarray:
        key = (wid, self.settings.theme if wid == "plain" else "")
        if key not in self._thumbs:
            self._thumbs[key] = wallpapers.thumbnail(wid, self.root, self.settings.theme)
        return self._thumbs[key]

    def static(self) -> np.ndarray:
        key = (self.section, self.page, self.settings.theme, self.settings.wallpaper, tuple(self.choices))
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
        title = dict(SECTIONS)[self.section]
        ops.append(("text", (CONTENT_X, TOP + 42), title, f(UI_BOLD, 28), p.text, "lm"))
        if self.section == "appearance":
            ops.append(("text", (CONTENT_X, TOP + 84), "Theme", f(UI_SEMIBOLD, 18), p.muted, "lm"))
        else:
            ops.append(("text", (CONTENT_X, TOP + 84), "On the home screen", f(UI_SEMIBOLD, 18), p.muted, "lm"))
        typeset.draw(img, ops)
        if self.section == "appearance":
            self._draw_themes(img, p)
        else:
            self._draw_wallpapers(img, p)
        self._static = (key, img)
        self.redraws += 1
        return img

    def _note(self, img, p: Palette, text: str, y: int) -> None:
        from ..learning.sheet import wrap
        font = typeset.font(UI_FONT, 17)
        lines = wrap(text, font, self.size[0] - CONTENT_X - 40)
        typeset.draw(img, [("text", (CONTENT_X, y + 24 * k), line, font, p.muted, "lm") for k, line in enumerate(lines)])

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
        for k, (wid, name) in enumerate(self.on_page()):
            r, on = self.wall_rect(k), wid == self.settings.wallpaper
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
        typeset.draw(img, ops)
        self._note(img, p, PICTURES_NOTE, self.page_rects()[0].bottom + 34)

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
