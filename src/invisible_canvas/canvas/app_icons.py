"""The home screen's app icons (brain.md D103; the user: "the home screen apps icons looks dull give it good icons and
make it non ai generated icons"; the choice "A colour per app"). Drawn here, not taken from a font or a file: each
app its own colour and a symbol of what it does, with a gentle light from the top and a soft shadow under the tile.

- Invisible Canvas: a white board on its stand with a coral marker stroke and a pen, on blue.
- AI Learning: a graduation cap with its tassel, on amber (the user, after D107: the book with sparkles "looks like
  ai generated"; three designs shown, this one chosen).
- Astraa: its mark, a bold A with a planet's ring through it, white and amber on deep navy (chosen the same way; the
  start page and the window draw the same mark).
- Settings: a silver gear on graphite.
- Virtual Lab (D104): a conical flask with a liquid and bubbles, on teal.
- Document Studio (D107): a page with a line marked in yellow and the highlighter that marked it, on red (chosen).

Drawn `SS` times larger and scaled down (smooth edges with OpenCV alone); `icon(name, size)` gives the picture with
its shadow and an alpha channel, made once per size (`lru_cache`); `paste` lays it on the screen.
"""

from __future__ import annotations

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
    "learning": ((255, 186, 64), (232, 124, 28)),
    "astraa": ((32, 52, 104), (16, 26, 58)),             # deep navy (was white with a green mark)
    "settings": ((96, 108, 126), (50, 58, 72)),
    "vlab": ((32, 176, 160), (12, 120, 116)),            # D104: Virtual Lab
    "studio": ((232, 76, 66), (176, 34, 44)),            # D107: Document Studio (a document app's red)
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
    pad.fill(cv2.subtract(edge, inner), (0, 0, 0), 0.10)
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
    """A graduation cap (a mortarboard seen at an angle) with its tassel."""
    band = pad.mask()                                    # the cap's band, under the board
    pad.poly(band, [(0.31, 0.47), (0.69, 0.47), (0.69, 0.66), (0.5, 0.73), (0.31, 0.66)])
    pad.fill(band, (26, 36, 66))
    board = pad.mask()                                   # the flat square top
    pad.poly(board, [(0.5, 0.22), (0.86, 0.39), (0.5, 0.56), (0.14, 0.39)])
    pad.fill(board, (36, 50, 90))
    top = pad.mask()
    pad.poly(top, [(0.5, 0.25), (0.8, 0.39), (0.5, 0.52), (0.2, 0.39)])
    pad.fill(top, (48, 66, 116))
    button = pad.mask()
    cv2.circle(button, pad.p(0.5, 0.385), pad.s(0.028), 255, -1, cv2.LINE_AA)
    pad.fill(button, (255, 214, 120))
    cord = pad.mask()                                    # the tassel's cord and its end
    pad.line(cord, [(0.5, 0.385), (0.74, 0.47), (0.74, 0.66)], 0.022)
    pad.fill(cord, (255, 214, 120))
    tassel = pad.mask()
    pad.poly(tassel, [(0.715, 0.64), (0.765, 0.64), (0.785, 0.76), (0.695, 0.76)])
    pad.fill(tassel, (255, 214, 120))


def _ring(pad: _Pad, mask, cx: float, cy: float, rx: float, ry: float, angle: float, thick: float) -> None:
    cv2.ellipse(mask, pad.p(cx, cy), (pad.s(rx), pad.s(ry)), angle, 0, 360, 255, pad.s(thick), cv2.LINE_AA)


def _astraa(pad: _Pad) -> None:
    """Astraa's mark: a bold A, a planet's ring through it (behind the A above its middle, in front below)."""
    from ..browser.start_page import MARK
    ring, a_pts, bar = MARK["ring"], MARK["a"], MARK["bar"]
    cx, cy, rx, ry, angle, thick = (v / 64 if k not in (4,) else v for k, v in enumerate(ring))
    back, front = pad.mask(), pad.mask()
    _ring(pad, back, cx, cy, rx, ry, angle, thick)
    _ring(pad, front, cx, cy, rx, ry, angle, thick)
    above, below = pad.mask(), pad.mask()
    cv2.rectangle(above, pad.p(0, 0), pad.p(1, cy), 255, -1)
    cv2.rectangle(below, pad.p(0, cy), pad.p(1, 1), 255, -1)
    amber = (255, 176, 52)
    pad.fill(cv2.bitwise_and(back, above), amber)
    a = pad.mask()
    pad.poly(a, [(x / 64, y / 64) for x, y in a_pts])
    (bx0, by), (bx1, _), bw = bar[0], bar[1], bar[2]
    pad.line(a, [(bx0 / 64, by / 64), (bx1 / 64, by / 64)], bw / 64)
    pad.fill(a, (255, 255, 255))
    pad.fill(cv2.bitwise_and(front, below), amber)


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
    """D107 Document Studio: a page, a line on it marked in yellow, and the highlighter that marked it."""
    page = pad.mask()
    pad.poly(page, [(0.22, 0.15), (0.58, 0.15), (0.72, 0.29), (0.72, 0.85), (0.22, 0.85)])
    pad.fill(page, (255, 255, 255))
    fold = pad.mask()
    pad.poly(fold, [(0.58, 0.15), (0.58, 0.29), (0.72, 0.29)])
    pad.fill(fold, (236, 210, 206))
    lines = pad.mask()
    for k, end in enumerate((0.5, 0.64, 0.64, 0.56, 0.62)):
        y = 0.33 + k * 0.1
        pad.line(lines, [(0.3, y), (end, y)], 0.03)
    mark = pad.mask()                                    # the marked line, a little rough, as by hand
    pad.poly(mark, [(0.27, 0.48), (0.68, 0.465), (0.69, 0.545), (0.28, 0.56)])
    pad.fill(mark, (255, 222, 60))
    pad.fill(lines, (110, 118, 134))
    body = pad.mask()                                    # the highlighter, across the page's corner
    pad.line(body, [(0.62, 0.62), (0.86, 0.38)], 0.11)
    pad.fill(body, (40, 44, 58))
    cap = pad.mask()
    pad.line(cap, [(0.78, 0.46), (0.86, 0.38)], 0.11)
    pad.fill(cap, (255, 222, 60))
    tip = pad.mask()
    pad.poly(tip, [(0.585, 0.6), (0.64, 0.655), (0.6, 0.69), (0.555, 0.645)])
    pad.poly(tip, [(0.555, 0.645), (0.6, 0.69), (0.545, 0.705)])
    pad.fill(tip, (255, 222, 60))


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
