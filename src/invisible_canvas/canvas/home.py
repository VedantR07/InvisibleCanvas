"""The home screen (brain.md D82, the user's smart-board picture): a wallpaper, the clock and the date (this laptop's
clock), the temperature of a place, and the apps (D84: nothing else, nothing at the bottom): Invisible Canvas, and
since §9.20 AI Learning beside it, each opened by pointing at it and holding (as a toolbar button), with a key, or
with a click. Pure: no camera, no window; `tools/home.py` runs it.

- D95 (the user: "visually good and not ai generated ... stay with white"): the screen off-white (AI Learning's
  bars), the clock, the date and the names near-black, the temperature grey, the apps flat ink-blue tiles with white
  icons, the hold-to-open ring ink blue. Bright, as it must be: the projection is the hand's only light, and a dark
  canvas stopped hand detection (D34: grey 40 -> 0 %, 80+ -> 100 %).
- An image file (`[home] wallpaper`) instead: white text over a soft shadow, as before (D82); the soft blue-to-pink
  gradient of D82 is kept (`gradient_wallpaper`) but no longer the default.
- D96 (the user): a third app, Settings (a gear); the theme (`style.py`: the dark theme's plain screen charcoal) and
  the wallpaper chosen there (`wallpapers.py`: mountain landscapes, the user's pictures). The clock, the date and the
  names are dark on a light picture and white over a soft shadow on a dark one (`text_is_dark`); the tiles stay ink
  blue.
- Everything but the cursor and the hold-to-open ring is drawn once a minute (or when the weather or the status
  changes) and copied over each frame.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from ..style import palette
from ..weather import Weather, weather_kind
from . import text as typeset
from .wallpapers import image_wallpaper  # noqa: F401  (D82's, now beside the other wallpapers)

APP_NAME = "Invisible Canvas"
LEARN_NAME = "AI Learning"                 # §9.20: the second app
SETTINGS_NAME = "Settings"                 # D96
CHROME_NAME = "Chrome"                     # D98: the browser on the laptop, on its own
SPLIT_NAME = "Split Screen"                # D98: the laptop split: the board left, Chrome right
APPS = (APP_NAME, LEARN_NAME, CHROME_NAME, SPLIT_NAME, SETTINGS_NAME)
APP_GAP = 260                              # px between the apps' centres
CLOCK_FONT, TEXT_FONT, LABEL_FONT = "segoeuisl.ttf", "segoeui.ttf", "seguisb.ttf"
WHITE = (255, 255, 255)
SHADOW = 0.45                      # how much the soft shadow darkens the wallpaper under white text
# D95: AI Learning's palette (BGR)
PAPER = (249, 247, 246)            # the screen: off-white (RGB 246, 247, 249)
INK = (48, 34, 27)                 # the clock, the date, the apps' names (RGB 27, 34, 48)
GREY = (116, 100, 91)              # the temperature and its icon (RGB 91, 100, 116)
ACCENT = (163, 79, 30)             # ink blue (RGB 30, 79, 163): the apps' tiles, the hold-to-open ring
ACCENT_TINT = (246, 230, 221)      # the stroke on the board icon
TOAST = INK
TILE = 112                         # px: the app icon's side
TILE_REACH = 24                    # px around the icon (and over its name) that still opens it: easy to point at
CURSOR_RADIUS = 38                 # the ring cursor, as the app's (D50 RING_RADIUS): outside the light
ICON_FONT, CAP, GEAR, GLOBE = "SegoeIcons.ttf", "", "", ""   # Segoe Fluent Icons (D98: a globe)
DARK_TEXT_ABOVE = 140              # D96: mean grey behind the text above which the text is dark
# The gradient's four corners (RGB), pastel and bright (D34): the mean luma ~165
CORNERS_RGB = {"tl": (150, 172, 232), "tr": (92, 122, 214), "bl": (238, 182, 200), "br": (176, 150, 226)}


def plain_wallpaper(size: tuple[int, int], theme: str = "light") -> np.ndarray:
    """D95: the default screen, off-white (BGR); D96: charcoal in the dark theme."""
    w, h = size
    return np.full((h, w, 3), palette(theme).bg, np.uint8)


def text_is_dark(img: np.ndarray, box) -> bool:
    """D96: whether text over `box` (x0, y0, x1, y1) of the wallpaper should be dark (the picture light there)."""
    x0, y0, x1, y1 = box
    region = img[max(y0, 0):y1, max(x0, 0):x1]
    return region.size > 0 and float(cv2.cvtColor(region, cv2.COLOR_BGR2GRAY).mean()) > DARK_TEXT_ABOVE


def gradient_wallpaper(size: tuple[int, int]) -> np.ndarray:
    """A soft blue-to-pink gradient with a light glow at the lower left (BGR)."""
    w, h = size
    v, u = np.mgrid[0:h, 0:w].astype(np.float32)
    u, v = u / max(w - 1, 1), v / max(h - 1, 1)
    c = {k: np.array(rgb[::-1], np.float32) for k, rgb in CORNERS_RGB.items()}
    top = c["tl"] * (1 - u[..., None]) + c["tr"] * u[..., None]
    bottom = c["bl"] * (1 - u[..., None]) + c["br"] * u[..., None]
    img = top * (1 - v[..., None]) + bottom * v[..., None]
    glow = np.exp(-(((u - 0.18) / 0.32) ** 2 + ((v - 0.92) / 0.38) ** 2))[..., None]
    sweep = np.exp(-(((u + v - 1.05) / 0.22) ** 2))[..., None] * 0.35
    img = img + (255.0 - img) * (0.35 * glow + 0.25 * sweep)
    return np.clip(img, 0, 255).astype(np.uint8)


def date_text(now: datetime) -> str:
    return f"{now:%d/%m/%Y}   {now:%A}"


def temperature_text(place: str, weather: Weather | None) -> str:
    return "" if weather is None else f"{place}   {round(weather.temperature_c)}°C"


def weather_icon(img: np.ndarray, kind: str, cx: int, cy: int, colour=WHITE) -> None:
    """A small weather icon (about 30 px) centred on (cx, cy)."""
    aa = cv2.LINE_AA

    def cloud(x, y, scale=1.0):
        for dx, dy, r in ((-7, 2, 7), (2, -3, 9), (10, 3, 6)):
            cv2.circle(img, (int(x + dx * scale), int(y + dy * scale)), int(r * scale), colour, -1, aa)
        cv2.rectangle(img, (int(x - 7 * scale), int(y + 2 * scale)), (int(x + 10 * scale), int(y + 9 * scale)),
                      colour, -1)

    if kind == "clear":
        cv2.circle(img, (cx, cy), 7, colour, -1, aa)
        for a in np.linspace(0, 2 * np.pi, 8, endpoint=False):
            cv2.line(img, (int(cx + 10 * np.cos(a)), int(cy + 10 * np.sin(a))),
                     (int(cx + 14 * np.cos(a)), int(cy + 14 * np.sin(a))), colour, 2, aa)
    elif kind == "partly":
        cv2.circle(img, (cx - 5, cy - 5), 6, colour, -1, aa)
        for a in np.linspace(np.pi * 0.75, np.pi * 1.75, 4):
            cv2.line(img, (int(cx - 5 + 9 * np.cos(a)), int(cy - 5 + 9 * np.sin(a))),
                     (int(cx - 5 + 12 * np.cos(a)), int(cy - 5 + 12 * np.sin(a))), colour, 2, aa)
        cloud(cx + 3, cy + 2, 0.9)
    elif kind in ("rain", "storm", "snow"):
        cloud(cx, cy - 5)
        if kind == "rain":
            for x in (cx - 6, cx + 1, cx + 8):
                cv2.line(img, (x, cy + 8), (x - 3, cy + 14), colour, 2, aa)
        elif kind == "storm":
            cv2.fillPoly(img, [np.array([(cx + 1, cy + 6), (cx - 5, cy + 15), (cx, cy + 15), (cx - 3, cy + 22),
                                         (cx + 6, cy + 11), (cx + 1, cy + 11)], np.int32)], colour, aa)
        else:
            for x in (cx - 6, cx + 2, cx + 9):
                cv2.circle(img, (x, cy + 12), 2, colour, -1, aa)
    elif kind == "fog":
        for dy, half in ((-6, 12), (0, 14), (6, 10)):
            cv2.line(img, (cx - half, cy + dy), (cx + half, cy + dy), colour, 2, aa)
    else:                                               # cloudy
        cloud(cx, cy)


class HomeScreen:
    """`frame(now, weather, status, cursor, progress)` -> the projector image of the home screen."""

    def __init__(self, size: tuple[int, int], place: str = "", wallpaper: np.ndarray | None = None,
                 apps: tuple[str, ...] = APPS, theme: str = "light", clock_24h: bool = True):
        self.size = (int(size[0]), int(size[1]))
        self.place = place
        self.apps = tuple(apps)
        self.theme = theme
        self.clock_24h = clock_24h                      # D96: Settings' "Clock"
        self.wallpaper = wallpaper if wallpaper is not None else plain_wallpaper(self.size, theme)
        w, h = self.size
        cy = int(h * 0.70)
        first = w // 2 - APP_GAP * (len(self.apps) - 1) // 2
        self.tiles = [(cx - TILE // 2, cy - TILE // 2, cx + TILE // 2, cy + TILE // 2)
                      for cx in (first + i * APP_GAP for i in range(len(self.apps)))]
        self.tile = self.tiles[0]                        # Invisible Canvas (D82's one app)
        self.label_y = self.tile[3] + 40
        # D96: dark text where the picture is light (the clock and date; the names), white over a shadow elsewhere
        self.clock_dark = text_is_dark(self.wallpaper, (w // 2 - 280, int(h * 0.30) - 80, w // 2 + 280,
                                                         int(h * 0.30) + 160))
        self.label_dark = text_is_dark(self.wallpaper, (self.tiles[0][0] - 60, self.label_y - 16,
                                                         self.tiles[-1][2] + 60, self.label_y + 16))
        self.light = self.clock_dark                     # D95's name: dark text on a light screen
        self._static: tuple | None = None
        self.redraws = 0

    # -- where the app is ------------------------------------------------------------------------------------------

    @property
    def tile_centre(self) -> tuple[int, int]:
        return self.centre_of(0)

    def centre_of(self, app: int) -> tuple[int, int]:
        x0, y0, x1, y1 = self.tiles[app]
        return (x0 + x1) // 2, (y0 + y1) // 2

    def app_at(self, point) -> int | None:
        """The app a point (projector px) opens: its icon, its name, and TILE_REACH px around them; else None."""
        if point is None:
            return None
        x, y = point
        for i, (x0, y0, x1, _) in enumerate(self.tiles):
            if x0 - TILE_REACH <= x <= x1 + TILE_REACH and y0 - TILE_REACH <= y <= self.label_y + 18:
                return i
        return None

    def on_app(self, point) -> bool:
        """Whether a point opens an app (any of them)."""
        return self.app_at(point) is not None

    # -- drawing ---------------------------------------------------------------------------------------------------

    @staticmethod
    def _with_shadow(img: np.ndarray, ops) -> None:
        """White text over a soft shadow (the text's own shape, blurred) so it reads on any wallpaper."""
        mask = np.zeros(img.shape[:2] + (3,), np.uint8)
        typeset.draw(mask, [op[:4] + ((255, 255, 255),) + op[5:] for op in ops])
        soft = cv2.GaussianBlur(mask[:, :, 0], (0, 0), 6).astype(np.float32)[..., None] / 255.0
        img[:] = (img.astype(np.float32) * (1.0 - SHADOW * np.clip(soft * 1.6, 0, 1))).astype(np.uint8)
        typeset.draw(img, ops)

    def _tile(self, img: np.ndarray, app: int = 0) -> None:
        """D95: a flat ink-blue tile (D82: a blue-violet gradient) with the app's white icon."""
        x0, y0, x1, y1 = self.tiles[app]
        typeset.draw(img, [("rrect", (x0, y0, x1 - 1, y1 - 1), 26, ACCENT, None)])
        cx, cy = self.centre_of(app)
        if self.apps[app] == SPLIT_NAME:                 # D98: two panes side by side, the left one filled
            typeset.draw(img, [("rrect", (cx - 34, cy - 24, cx - 4, cy + 24), 5, WHITE, None),
                               ("rrect", (cx + 4, cy - 24, cx + 34, cy + 24), 5, None, WHITE, 4)])
            return
        if self.apps[app] != APP_NAME:                   # AI Learning: a cap; D96 Settings: a gear; D98 Chrome: a globe
            icon = {SETTINGS_NAME: GEAR, CHROME_NAME: GLOBE}.get(self.apps[app], CAP)
            typeset.draw(img, [("text", (cx, cy + 2), icon, typeset.font(ICON_FONT, 60 if icon == GEAR else 64), WHITE,
                                "mm")])
            return
        # the icon: a board on its stand with a stroke on it
        cv2.rectangle(img, (cx - 32, cy - 30), (cx + 32, cy + 14), WHITE, -1, cv2.LINE_AA)
        cv2.line(img, (cx - 18, cy + 14), (cx - 26, cy + 34), WHITE, 4, cv2.LINE_AA)
        cv2.line(img, (cx + 18, cy + 14), (cx + 26, cy + 34), WHITE, 4, cv2.LINE_AA)
        xs = np.linspace(cx - 24, cx + 22, 40)
        ys = cy - 8 + 9 * np.sin((xs - xs[0]) / 7.5)
        cv2.polylines(img, [np.round(np.column_stack([xs, ys])).astype(np.int32).reshape(-1, 1, 2)], False,
                      ACCENT, 4, cv2.LINE_AA)

    def static(self, now: datetime, weather: Weather | None, status: dict) -> np.ndarray:
        """Everything but the cursor and the hold-to-open ring; drawn again only when it changes. D84 (user: "remove
        the unnecessary things at the bottom"): nothing at the bottom of the wall; `status` is shown on the laptop."""
        key = (now.strftime("%H:%M %d/%m/%Y"), None if weather is None else (round(weather.temperature_c),
               weather_kind(weather.code)))
        if self._static is not None and self._static[0] == key:
            return self._static[1]
        w, h = self.size
        img = self.wallpaper.copy()
        cx = w // 2
        ink, grey = (INK, GREY) if self.clock_dark else (WHITE, WHITE)    # D95 / D96: dark on a light picture
        clock = f"{now:%H:%M}" if self.clock_24h else f"{now:%I:%M}".lstrip("0")
        top = [("text", (cx, int(h * 0.30)), clock, typeset.font(CLOCK_FONT, 150), ink, "mm"),
               ("text", (cx, int(h * 0.30) + 98), date_text(now), typeset.font(TEXT_FONT, 30), ink, "mm")]
        temperature = temperature_text(self.place, weather)
        if temperature:
            f = typeset.font(TEXT_FONT, 26)
            tw = typeset.width(temperature, f)
            ty = int(h * 0.30) + 146
            top.append(("text", (cx + 22, ty), temperature, f, grey, "mm"))
        if not self.clock_24h:                           # D96: 12-hour: AM / PM beside the hour
            cw = typeset.width(clock, typeset.font(CLOCK_FONT, 150))
            top.append(("text", (int(cx + cw / 2 + 10), int(h * 0.30) + 40), f"{now:%p}", typeset.font(TEXT_FONT, 34),
                        ink, "ls"))
        name_ink = INK if self.label_dark else WHITE
        names = [("text", (self.centre_of(i)[0], self.label_y), name, typeset.font(LABEL_FONT, 24), name_ink, "mm")
                 for i, name in enumerate(self.apps)]
        for ops, dark in ((top, self.clock_dark), (names, self.label_dark)):
            if dark:
                typeset.draw(img, ops)
            else:
                self._with_shadow(img, ops)              # white text over a soft shadow (D82)
        if temperature:
            weather_icon(img, weather_kind(weather.code), int(cx + 22 - tw / 2 - 26), ty, grey)
        for i in range(len(self.apps)):
            self._tile(img, i)
        self._static = (key, img)
        self.redraws += 1
        return img

    def frame(self, now: datetime, weather: Weather | None, status: dict, cursor=None, progress: float = 0.0,
              light: np.ndarray | None = None, message: str = "", app: int = 0) -> np.ndarray:
        img = self.static(now, weather, status).copy()
        if message:                                      # e.g. the app could not start: on a dark pill
            f = typeset.font(TEXT_FONT, 22)
            half, y = int(typeset.width(message, f)) // 2 + 22, int(self.size[1] * 0.88)
            cx = self.size[0] // 2
            typeset.draw(img, [("rrect", (cx - half, y - 22, cx + half, y + 22), 8, TOAST, None),   # D95: a toast
                               ("text", (cx, y), message, f, WHITE, "mm")])
        cx, cy = self.centre_of(app)
        if progress > 0:                                 # the hold-to-open ring round the app being held
            cv2.ellipse(img, (cx, cy), (TILE // 2 + 16, TILE // 2 + 16), -90, 0, 360 * min(progress, 1.0),
                        ACCENT if self.label_dark else WHITE, 6, cv2.LINE_AA)
        if light is not None:                            # D50 / D70: the hand lit plain white, as in the app
            from ..display.handlight import paint
            paint(img, light)
        if cursor is not None:
            p = (int(round(cursor[0])), int(round(cursor[1])))
            cv2.circle(img, p, CURSOR_RADIUS, (60, 40, 30), 5, cv2.LINE_AA)    # outside the light on the finger
            cv2.circle(img, p, CURSOR_RADIUS, WHITE, 3, cv2.LINE_AA)
        return img
