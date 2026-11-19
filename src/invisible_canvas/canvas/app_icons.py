"""The home screen's app icons (brain.md D103; the user: "the home screen apps icons looks dull give it good icons and
make it non ai generated icons"; the choice "A colour per app"). Drawn here, not taken from a font or a file: each
app its own colour and a symbol of what it does, with a gentle light from the top and a soft shadow under the tile.

- Invisible Canvas: a white board on its stand with a coral marker stroke and a pen, on blue.
- AI Learning: an open book with a spark over it, on amber.
- Astraa: its mark (the start page's: an A whose left leg runs into a swoosh, a star), in greens, on white.
- Settings: a silver gear on graphite.
- Virtual Lab (D104): a conical flask with a liquid and bubbles, on teal.

Drawn `SS` times larger and scaled down (smooth edges with OpenCV alone); `icon(name, size)` gives the picture with
its shadow and an alpha channel, made once per size (`lru_cache`); `paste` lays it on the screen.
"""

from __future__ import annotations

import re
from functools import lru_cache

import cv2
import numpy as np

SS = 4                              # drawn this many times larger, then scaled down
MARGIN = 0.32                       # around the tile, for its shadow (fraction of the tile; less cut the blur off)
RADIUS = 0.25                       # the tile's corners (fraction of the tile)


def _rgb(c) -> np.ndarray:
    return np.array(c[::-1], np.float32)                 # RGB -> BGR


TILES = {                           # top colour, bottom colour (RGB), edge
    "canvas": ((52, 118, 222), (27, 76, 170)),
    "learning": ((250, 178, 52), (228, 120, 22)),
    "astraa": ((255, 255, 255), (238, 243, 240)),
    "settings": ((96, 108, 126), (50, 58, 72)),
    "vlab": ((32, 176, 160), (12, 120, 116)),            # D104: Virtual Lab
    "studio": ((132, 96, 240), (76, 46, 178)),           # D107: Document Studio (its purple: the AI)
}


class _Pad:
    """A square drawing area of `n` px (the tile is `t` px of it, centred): masks are drawn into, colours filled."""

    def __init__(self, size: int):
        self.t = size * SS
        self.m = int(round(size * MARGIN)) * SS
        self.n = self.t + 2 * self.m
        self.rgb = np.zeros((self.n, self.n, 3), np.float32)
        self.alpha = np.zeros((self.n, self.n), np.float32)

    def p(self, x: float, y: float) -> tuple[int, int]:
        """A point given in the tile's 0..1 space -> pad px."""
        return int(round(self.m + x * self.t)), int(round(self.m + y * self.t))

    def s(self, v: float) -> int:
        return max(1, int(round(v * self.t)))

    def mask(self) -> np.ndarray:
        return np.zeros((self.n, self.n), np.uint8)

    def fill(self, mask: np.ndarray, colour, alpha: float = 1.0) -> None:
        a = (mask.astype(np.float32) / 255.0 * alpha)[..., None]
        c = colour if isinstance(colour, np.ndarray) and colour.ndim == 3 else _rgb(colour)
        self.rgb = self.rgb * (1 - a) + c * a
        self.alpha = np.maximum(self.alpha, a[..., 0])

    def gradient(self, top, bottom, angle_deg: float = 90.0, x0=0.0, y0=0.0, x1=1.0, y1=1.0) -> np.ndarray:
        """A colour image fading from `top` to `bottom` across the box (x0, y0)-(x1, y1) of the tile, along the angle
        (90: top to bottom; 45: bottom left to top right)."""
        yy, xx = np.mgrid[0:self.n, 0:self.n].astype(np.float32)
        u = (xx - self.m) / self.t
        v = (yy - self.m) / self.t
        a = np.deg2rad(angle_deg)
        dx, dy = np.cos(a), np.sin(a)
        proj = (u - x0) * dx + (v - y0) * dy
        span = abs((x1 - x0) * dx) + abs((y1 - y0) * dy)
        t = np.clip(proj / max(span, 1e-6), 0, 1)[..., None]
        return _rgb(top) * (1 - t) + _rgb(bottom) * t

    def rounded(self, mask, x0, y0, x1, y1, r) -> None:
        (a, b), (c, d), rr = self.p(x0, y0), self.p(x1, y1), self.s(r)
        cv2.rectangle(mask, (a + rr, b), (c - rr, d), 255, -1)
        cv2.rectangle(mask, (a, b + rr), (c, d - rr), 255, -1)
        for cx, cy in ((a + rr, b + rr), (c - rr, b + rr), (a + rr, d - rr), (c - rr, d - rr)):
            cv2.circle(mask, (cx, cy), rr, 255, -1)

    def line(self, mask, pts, width: float) -> None:
        """A thick line through the points, with round ends and joints."""
        q = [self.p(x, y) for x, y in pts]
        w = self.s(width)
        for a, b in zip(q, q[1:]):
            cv2.line(mask, a, b, 255, w)
        for c in q:
            cv2.circle(mask, c, w // 2, 255, -1)

    def poly(self, mask, pts) -> None:
        cv2.fillPoly(mask, [np.array([self.p(x, y) for x, y in pts], np.int32)], 255)

    def done(self, size: int) -> np.ndarray:
        """BGRA (float 0..1 alpha) at `size` + its margin, the colour not premultiplied."""
        n = size + 2 * (self.m // SS)
        pre = cv2.resize(self.rgb * self.alpha[..., None], (n, n), interpolation=cv2.INTER_AREA)
        alpha = cv2.resize(self.alpha, (n, n), interpolation=cv2.INTER_AREA)
        rgb = pre / np.maximum(alpha, 1e-6)[..., None]
        return np.dstack([np.clip(rgb, 0, 255), np.clip(alpha, 0, 1)]).astype(np.float32)


def _bezier(path: str, scale: float, ox: float, oy: float, steps: int = 24) -> list[tuple[float, float]]:
    """An SVG path of absolute M / C / Z commands (the mark's) as points, mapped into the tile."""
    nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", path)]
    out: list[tuple[float, float]] = []
    x, y = nums[0], nums[1]
    out.append((x, y))
    i = 2
    while i + 6 <= len(nums):
        x1, y1, x2, y2, x3, y3 = nums[i:i + 6]
        for k in range(1, steps + 1):
            t = k / steps
            a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t ** 2, t ** 3
            out.append((a * x + b * x1 + c * x2 + d * x3, a * y + b * y1 + c * y2 + d * y3))
        x, y = x3, y3
        i += 6
    return [(ox + px * scale, oy + py * scale) for px, py in out]


def _tile(pad: _Pad, name: str) -> np.ndarray:
    """The tile's shape, its shadow, its colour and light; returns its mask."""
    tile = pad.mask()
    pad.rounded(tile, 0, 0, 1, 1, RADIUS)
    shadow = cv2.GaussianBlur(np.roll(tile, pad.s(0.05), axis=0).astype(np.float32), (0, 0), pad.s(0.06)) / 255.0
    pad.rgb[:] = _rgb((20, 28, 40))
    pad.alpha[:] = shadow * 0.30
    top, bottom = TILES[name]
    pad.fill(tile, pad.gradient(top, bottom))           # the light from the top: the colour fades down, no gloss band
    edge = pad.mask()
    pad.rounded(edge, 0, 0, 1, 1, RADIUS)
    inner = pad.mask()
    pad.rounded(inner, 0.008, 0.012, 0.992, 0.996, RADIUS - 0.008)
    pad.fill(cv2.subtract(edge, inner), (0, 0, 0) if name != "astraa" else (150, 165, 158),
             0.10 if name != "astraa" else 0.55)
    return tile


def _canvas(pad: _Pad) -> None:
    board = pad.mask()
    pad.rounded(board, 0.17, 0.2, 0.83, 0.64, 0.045)
    legs = pad.mask()
    pad.line(legs, [(0.36, 0.62), (0.29, 0.82)], 0.055)
    pad.line(legs, [(0.64, 0.62), (0.71, 0.82)], 0.055)
    pad.fill(legs, (226, 236, 252))
    pad.fill(board, pad.gradient((255, 255, 255), (232, 240, 252)))
    stroke = pad.mask()                                  # a marker's line being written on it
    xs = np.linspace(0.25, 0.56, 30)
    pad.line(stroke, list(zip(xs, 0.4 - 0.07 * np.sin((xs - 0.25) / 0.31 * 2 * np.pi))), 0.05)
    pad.fill(stroke, (255, 112, 74))
    dot = pad.mask()
    pad.line(dot, [(0.26, 0.53), (0.43, 0.53)], 0.035)
    pad.fill(dot, (120, 150, 200))
    pen = pad.mask()                                     # the pen, its tip at the end of the line
    pad.line(pen, [(0.6, 0.37), (0.78, 0.15)], 0.085)
    pad.fill(pen, (40, 48, 66))
    tip = pad.mask()
    pad.line(tip, [(0.565, 0.405), (0.59, 0.38)], 0.05)
    pad.fill(tip, (255, 112, 74))
    cap = pad.mask()
    pad.line(cap, [(0.755, 0.18), (0.78, 0.15)], 0.085)
    pad.fill(cap, (255, 112, 74))


def _learning(pad: _Pad) -> None:
    left, right = pad.mask(), pad.mask()
    pad.poly(left, [(0.5, 0.36), (0.42, 0.31), (0.3, 0.3), (0.17, 0.33), (0.17, 0.74), (0.3, 0.71), (0.42, 0.72),
                    (0.5, 0.77)])
    pad.poly(right, [(0.5, 0.36), (0.58, 0.31), (0.7, 0.3), (0.83, 0.33), (0.83, 0.74), (0.7, 0.71), (0.58, 0.72),
                     (0.5, 0.77)])
    under = pad.mask()                                   # the cover, a thin edge under the pages
    pad.poly(under, [(0.16, 0.36), (0.16, 0.765), (0.5, 0.795), (0.84, 0.765), (0.84, 0.36), (0.5, 0.79)])
    pad.fill(under, (206, 104, 18))
    pad.fill(left, pad.gradient((255, 255, 255), (255, 241, 222), 0.0, 0.17, 0, 0.5, 0))
    pad.fill(right, pad.gradient((255, 241, 222), (255, 255, 255), 0.0, 0.5, 0, 0.83, 0))
    lines = pad.mask()
    for k in range(4):
        y = 0.43 + k * 0.075
        pad.line(lines, [(0.24, y), (0.42, y + 0.012)], 0.022)
        pad.line(lines, [(0.58, y + 0.012), (0.76, y)], 0.022)
    pad.fill(lines, (240, 176, 96))
    spine = pad.mask()
    pad.line(spine, [(0.5, 0.37), (0.5, 0.76)], 0.014)
    pad.fill(spine, (214, 150, 84))
    spark = pad.mask()                                   # the AI: a four-point spark over the book
    pad.poly(spark, _bezier("M53 2 C 54 8, 56 10, 62 11 C 56 12, 54 14, 53 20 C 52 14, 50 12, 44 11 C 50 10, 52 8, "
                            "53 2 Z", 0.2 / 18, 0.5 - 53 * 0.2 / 18, 0.06))
    pad.fill(spark, (255, 255, 255))
    small = pad.mask()
    pad.poly(small, _bezier("M53 2 C 54 8, 56 10, 62 11 C 56 12, 54 14, 53 20 C 52 14, 50 12, 44 11 C 50 10, 52 8, "
                            "53 2 Z", 0.09 / 18, 0.66 - 53 * 0.09 / 18, 0.13))
    pad.fill(small, (255, 236, 200))


def _astraa(pad: _Pad) -> None:
    from ..browser.start_page import STAR, SWOOSH      # the start page's mark, one shape for both
    k, ox, oy = 0.66 / 64, 0.17, 0.15                 # the mark's 64-unit box -> the tile
    greens = pad.gradient((10, 92, 49), (61, 187, 114), -45.0, 0.17, 0.85, 0.83, 0.15)
    swoosh = pad.mask()
    pad.poly(swoosh, _bezier(SWOOSH, k, ox, oy))
    left, right = pad.mask(), pad.mask()
    pad.line(left, [(ox + 17 * k, oy + 43 * k), (ox + 30 * k, oy + 11 * k)], 9.5 * k)
    pad.line(right, [(ox + 30 * k, oy + 11 * k), (ox + 47.5 * k, oy + 55 * k)], 9.5 * k)
    gap = cv2.dilate(swoosh, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (pad.s(5.5 * k),) * 2))
    right = cv2.subtract(right, gap)                    # the swoosh passes in front of the right leg
    pad.fill(cv2.max(cv2.max(left, right), swoosh), greens)
    star = pad.mask()
    pad.poly(star, _bezier(STAR, k, ox, oy))
    pad.fill(star, (47, 174, 102))


def _settings(pad: _Pad) -> None:
    cx, cy = pad.p(0.5, 0.5)
    outer, inner, teeth = pad.s(0.3), pad.s(0.235), 8
    pts = []
    for i in range(teeth):                              # each tooth: a flat top, sloped sides
        a = 2 * np.pi * i / teeth
        for da, r in ((-0.26, inner), (-0.17, outer), (0.17, outer), (0.26, inner)):
            pts.append((cx + r * np.cos(a + da), cy + r * np.sin(a + da)))
    gear = pad.mask()
    cv2.fillPoly(gear, [np.round(np.array(pts)).astype(np.int32)], 255)
    cv2.circle(gear, (cx, cy), inner, 255, -1)
    hole = pad.mask()
    cv2.circle(hole, (cx, cy), pad.s(0.105), 255, -1)
    pad.fill(cv2.subtract(gear, hole), pad.gradient((248, 250, 252), (196, 204, 216)))
    ring = pad.mask()
    cv2.circle(ring, (cx, cy), pad.s(0.165), 255, pad.s(0.022))
    pad.fill(cv2.subtract(ring, hole), (160, 170, 186))


def _vlab(pad: _Pad) -> None:
    """D104 Virtual Lab: a conical flask with a liquid and bubbles."""
    glass = [(0.42, 0.18), (0.58, 0.18), (0.58, 0.40), (0.79, 0.77), (0.76, 0.82), (0.24, 0.82), (0.21, 0.77),
             (0.42, 0.40)]
    body = pad.mask()
    pad.poly(body, glass)
    pad.line(body, [(0.2, 0.795), (0.8, 0.795)], 0.05)    # round the bottom corners
    pad.fill(body, (235, 252, 248), 0.92)
    liquid = pad.mask()
    pad.poly(liquid, [(0.335, 0.555), (0.665, 0.555), (0.775, 0.765), (0.755, 0.80), (0.245, 0.80), (0.225, 0.765)])
    pad.fill(cv2.bitwise_and(liquid, body), pad.gradient((120, 232, 196), (40, 186, 150), 90.0, 0, 0.55, 1, 0.82))
    rim = pad.mask()
    pad.line(rim, [(0.39, 0.185), (0.61, 0.185)], 0.06)
    pad.fill(rim, (255, 255, 255))
    bubbles = pad.mask()
    for x, y, r in ((0.44, 0.69, 0.035), (0.56, 0.64, 0.025), (0.5, 0.48, 0.02), (0.6, 0.73, 0.02)):
        cv2.circle(bubbles, pad.p(x, y), pad.s(r), 255, -1)
    pad.fill(bubbles, (255, 255, 255), 0.85)
    shine = pad.mask()
    pad.line(shine, [(0.47, 0.25), (0.47, 0.38)], 0.025)
    pad.fill(shine, (255, 255, 255), 0.6)


def _studio(pad: _Pad) -> None:
    """D107 Document Studio: a page with a folded corner and lines of text, and the AI's spark."""
    page = pad.mask()
    pad.poly(page, [(0.25, 0.17), (0.6, 0.17), (0.75, 0.32), (0.75, 0.83), (0.25, 0.83)])
    pad.line(page, [(0.25, 0.82), (0.75, 0.82)], 0.03)
    pad.fill(page, pad.gradient((255, 255, 255), (236, 230, 255)))
    fold = pad.mask()
    pad.poly(fold, [(0.6, 0.17), (0.6, 0.32), (0.75, 0.32)])
    pad.fill(fold, (206, 192, 250))
    lines = pad.mask()
    for k, end in enumerate((0.52, 0.66, 0.66, 0.58, 0.66)):
        y = 0.34 + k * 0.09
        pad.line(lines, [(0.33, y), (end if k else 0.5, y)], 0.035)
    pad.fill(lines, (150, 120, 236))
    mark = pad.mask()                                    # a highlighted (selected) line
    pad.line(mark, [(0.33, 0.52), (0.66, 0.52)], 0.06)
    pad.fill(mark, (255, 214, 92), 0.75)
    spark = pad.mask()
    pad.poly(spark, _bezier("M53 2 C 54 8, 56 10, 62 11 C 56 12, 54 14, 53 20 C 52 14, 50 12, 44 11 C 50 10, 52 8, "
                            "53 2 Z", 0.24 / 18, 0.76 - 53 * 0.24 / 18, 0.6))
    pad.fill(spark, (255, 255, 255))


DRAW = {"canvas": _canvas, "learning": _learning, "astraa": _astraa, "settings": _settings, "vlab": _vlab,
        "studio": _studio}


@lru_cache(maxsize=16)
def icon(name: str, size: int = 112) -> np.ndarray:
    """The app's icon with its shadow: BGRA float32, alpha 0..1, (size + 2 margins) square; the tile is centred."""
    pad = _Pad(size)
    _tile(pad, name)
    DRAW[name](pad)
    return pad.done(size)


def margin(size: int = 112) -> int:
    return int(round(size * MARGIN))


def paste(img: np.ndarray, name: str, box: tuple[int, int, int, int]) -> None:
    """The icon laid on `img` (BGR) with its tile in `box` (x0, y0, x1, y1), shadow and all, clipped to the image."""
    x0, y0, x1, _ = box
    size = x1 - x0
    pic = icon(name, size)
    m = margin(size)
    ax, ay = x0 - m, y0 - m
    h, w = img.shape[:2]
    sx0, sy0 = max(0, -ax), max(0, -ay)
    dx0, dy0 = max(0, ax), max(0, ay)
    dx1, dy1 = min(w, ax + pic.shape[1]), min(h, ay + pic.shape[0])
    if dx1 <= dx0 or dy1 <= dy0:
        return
    part = pic[sy0:sy0 + dy1 - dy0, sx0:sx0 + dx1 - dx0]
    a = part[..., 3:4]
    region = img[dy0:dy1, dx0:dx1].astype(np.float32)
    img[dy0:dy1, dx0:dx1] = np.clip(region * (1 - a) + part[..., :3] * a, 0, 255).astype(np.uint8)
