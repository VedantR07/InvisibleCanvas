"""The home screen's wallpapers (brain.md D96; the user: "some mountains scenery kind of"): mountain landscapes drawn
here (nothing downloaded: free and offline), the plain screen of each theme, and the user's own pictures put in
`data/wallpapers/` (PNG, JPG, BMP or WEBP).

A landscape is layers of ridges, far to near, each a jagged line (`_ridge`: random heights at a few scales, joined
by straight lines, so the peaks are sharp) filled below, its colour fading into the valley's mist further down; over a
sky gradient, with a sun or a moon, snow on the far peaks or a lake that mirrors them. Every one is the same each time
(fixed seeds) and drawn at the projector's size. D34: the projection is the hand's only light in a dark room, so the
light-theme landscapes keep their lower part, where the apps are pointed at, pale (`test_settings.py` checks it);
"Night peaks" is for the dark theme and is dark.

D102: Astraa's start page has its own choice (`browser_choices`): the soft colours (`SOFT`, Mint first, from the
user's picture), the plain screen, these landscapes and the user's pictures."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from ..style import palette

PICTURES = (".png", ".jpg", ".jpeg", ".bmp", ".webp")
THUMB = (216, 122)                 # px: a wallpaper's thumbnail in Settings (16:9)


@dataclass(frozen=True)
class Scene:
    id: str
    name: str
    sky: tuple                     # RGB colours from the top of the screen down
    layers: tuple                  # (RGB, the highest peak's height, how far the ridge drops, peaks, seed), far first
    fog: tuple                     # RGB: what the valleys fade into
    fog_amount: float = 0.6
    sun: tuple | None = None       # (x, y, radius as fractions of the screen, RGB): a sun or a moon
    stars: int = 0
    snow: float = 0.0              # the snow line on the farthest layer (fraction of the height); 0: none
    lake: float = 0.0              # the lake's shore (fraction of the height); 0: none
    dark: bool = False             # for the dark theme


SCENES = (
    Scene("dawn", "Dawn peaks", sky=((250, 214, 196), (252, 230, 214), (253, 242, 232)),
          layers=(((206, 188, 216), 0.32, 0.16, 3, 11), ((180, 164, 204), 0.42, 0.14, 4, 12),
                  ((158, 146, 192), 0.53, 0.12, 5, 13), ((140, 132, 182), 0.64, 0.10, 6, 14)),
          fog=(248, 236, 240), sun=(0.72, 0.30, 0.042, (255, 240, 214))),
    Scene("alpine", "Alpine day", sky=((132, 184, 234), (184, 216, 242), (228, 241, 250)),
          layers=(((196, 210, 228), 0.20, 0.26, 5, 21), ((156, 180, 206), 0.42, 0.14, 4, 22),
                  ((128, 156, 186), 0.53, 0.12, 5, 23), ((112, 146, 170), 0.65, 0.09, 6, 24)),
          fog=(236, 244, 250), fog_amount=0.55, snow=0.31),
    Scene("misty", "Misty valley", sky=((214, 226, 222), (232, 238, 236), (243, 246, 245)),
          layers=(((188, 206, 198), 0.34, 0.14, 3, 31), ((162, 186, 176), 0.44, 0.13, 4, 32),
                  ((140, 168, 156), 0.55, 0.12, 5, 33), ((122, 152, 140), 0.66, 0.10, 6, 34)),
          fog=(242, 246, 244), fog_amount=0.7),
    Scene("lake", "Mountain lake", sky=((168, 204, 236), (206, 226, 244), (236, 244, 250)),
          layers=(((182, 200, 224), 0.24, 0.22, 4, 41), ((146, 170, 202), 0.42, 0.12, 4, 42),
                  ((124, 152, 184), 0.52, 0.10, 6, 43)),
          fog=(232, 240, 248), fog_amount=0.5, snow=0.33, lake=0.64),
    Scene("sunset", "Sunset ridge", sky=((244, 176, 146), (250, 204, 174), (253, 228, 206)),
          layers=(((218, 166, 164), 0.38, 0.14, 3, 51), ((200, 148, 152), 0.48, 0.12, 4, 52),
                  ((184, 134, 144), 0.58, 0.11, 5, 53), ((170, 124, 138), 0.68, 0.08, 6, 54)),
          fog=(252, 226, 214), sun=(0.30, 0.42, 0.06, (255, 242, 218))),
    Scene("night", "Night peaks", sky=((14, 22, 40), (26, 38, 64), (40, 54, 84)),
          layers=(((38, 52, 82), 0.36, 0.16, 3, 61), ((30, 42, 68), 0.46, 0.13, 4, 62),
                  ((24, 34, 56), 0.56, 0.12, 5, 63), ((18, 26, 44), 0.66, 0.10, 6, 64)),
          fog=(46, 60, 90), fog_amount=0.4, sun=(0.78, 0.18, 0.028, (236, 232, 214)), stars=260, dark=True),
)
BY_ID = {s.id: s for s in SCENES}


@dataclass(frozen=True)
class Soft:
    """D102: a soft colour wallpaper for Astraa's start page (the user's picture: a pale mint wash): a diagonal
    blend from `start` (top left) to `end` (bottom right), a light `glow` at the top left and a `deep` tone at the
    bottom right. The page draws it in CSS (`start_page.soft_css`); `soft_image` draws the same for the thumbnails."""
    id: str
    name: str
    start: tuple                   # RGB
    end: tuple
    glow: tuple
    deep: tuple
    dark: bool = False             # light text over it


SOFT = (
    Soft("mint", "Mint", (234, 248, 240), (208, 239, 223), (247, 253, 250), (190, 232, 211)),
    Soft("sky", "Sky", (236, 244, 252), (210, 227, 246), (248, 251, 255), (192, 216, 242)),
    Soft("peach", "Peach", (253, 242, 234), (248, 220, 203), (255, 250, 245), (244, 205, 184)),
    Soft("lavender", "Lavender", (243, 240, 252), (223, 215, 245), (251, 249, 255), (208, 198, 240)),
    Soft("sand", "Sand", (249, 245, 234), (237, 225, 202), (255, 252, 246), (228, 212, 183)),
    Soft("midnight", "Midnight", (26, 38, 54), (13, 21, 35), (44, 66, 90), (12, 44, 52), dark=True),
)
SOFT_BY_ID = {s.id: s for s in SOFT}
BROWSER_DEFAULT = "mint"


def _bgr(c) -> np.ndarray:
    return np.array(c[::-1], np.float32)


def _ridge(w: int, peaks: int, seed: int, rough: float = 0.45) -> np.ndarray:
    """0..1 per column (1: the highest peak): random heights at four scales joined by straight lines."""
    rng = np.random.default_rng(seed)
    x = np.arange(w, dtype=np.float64)
    y, total = np.zeros(w), 0.0
    for k in range(4):
        n = peaks * 2 ** k + 1
        weight = rough ** k
        y += weight * np.interp(x, np.linspace(0, w - 1, n + 1), rng.uniform(0.0, 1.0, n + 1))
        total += weight
    y /= total
    return (y - y.min()) / max(y.max() - y.min(), 1e-9)


def scene_image(scene: Scene, size: tuple[int, int]) -> np.ndarray:
    """The landscape at `size` (BGR)."""
    w, h = size
    stops = [_bgr(c) for c in scene.sky]
    t = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None] * (len(stops) - 1)
    k = np.minimum(t.astype(int), len(stops) - 2)
    f = (t - k)[..., None]
    sky = np.stack(stops)
    img = np.repeat((sky[k] * (1 - f) + sky[k + 1] * f), w, axis=1)            # (h, w, 3)
    rng = np.random.default_rng(7)
    for _ in range(scene.stars):                         # dim and bright stars in the upper sky
        x, y = int(rng.uniform(0, w)), int(rng.uniform(0, h * 0.55))
        img[y, x] = img[y, x] + (255 - img[y, x]) * rng.uniform(0.35, 0.9)
    if scene.sun is not None:
        sx, sy, sr, colour = scene.sun
        cx, cy, r = sx * w, sy * h, sr * h
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        d = np.hypot(xx - cx, yy - cy)
        glow = np.exp(-(d / (r * 5)) ** 2)[..., None] * 0.45
        img = img + (_bgr(colour) - img) * glow
        disc = np.clip(r - d + 0.5, 0, 1)[..., None]
        img = img * (1 - disc) + _bgr(colour) * disc
    rows = np.arange(h, dtype=np.float32)[:, None]
    fog = _bgr(scene.fog)
    for i, (colour, top, drop, peaks, seed) in enumerate(scene.layers):
        height = _ridge(w, peaks, seed)
        ridge = h * (top + drop * (1 - height))                                   # the ridge's row per column
        below = rows - ridge[None, :]
        alpha = np.clip(below + 0.5, 0, 1)[..., None]                             # anti-aliased edge
        # the mist follows the terrain's broad shape, not each column's (that drew vertical streaks)
        broad = cv2.GaussianBlur(ridge.reshape(1, -1).astype(np.float32), (0, 0), w / 40.0).ravel()
        mist = (np.clip((rows - broad[None, :]) / (h * 0.26), 0, 1) ** 1.4 * scene.fog_amount)[..., None]
        layer = _bgr(colour) * (1 - mist) + fog * mist
        if i == 0 and scene.snow:                         # snow caps: from each peak down to a jagged snow line
            jag = _ridge(w, peaks * 6, seed + 100)
            line = h * scene.snow + h * 0.035 * (jag - 0.5)
            snow = (np.clip((line[None, :] - rows) / 2.0, 0, 1) * np.clip(below / 2.0, 0, 1))[..., None] * 0.9
            layer = layer * (1 - snow) + np.float32(248) * snow
        img = img * (1 - alpha) + layer * alpha
    if scene.lake:                                        # the lake mirrors what is above its shore, paler
        shore = int(h * scene.lake)
        depth = h - shore
        mirror = img[max(shore - depth, 0):shore][::-1]
        if mirror.shape[0] < depth:
            mirror = np.concatenate([mirror, np.repeat(mirror[-1:], depth - mirror.shape[0], axis=0)])
        water = mirror * 0.55 + _bgr(scene.sky[-1]) * 0.45
        ripple = (np.sin(np.arange(depth, dtype=np.float32) * 0.9) > 0.92)[:, None, None] * 0.12
        img[shore:] = water * (1 - ripple) + np.float32(255) * ripple
        img[shore:shore + 2] = img[shore:shore + 2] * 0.85 + np.float32(255) * 0.15
    return np.clip(img, 0, 255).astype(np.uint8)


def image_wallpaper(path: Path, size: tuple[int, int]) -> np.ndarray | None:
    """An image file scaled to cover the screen (cropped at the centre), or None when it cannot be read (D82)."""
    data = np.fromfile(str(path), np.uint8) if Path(path).is_file() else None
    img = None if data is None or not len(data) else cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        return None
    w, h = size
    scale = max(w / img.shape[1], h / img.shape[0])
    img = cv2.resize(img, (max(round(img.shape[1] * scale), w), max(round(img.shape[0] * scale), h)),
                     interpolation=cv2.INTER_AREA)
    y0, x0 = (img.shape[0] - h) // 2, (img.shape[1] - w) // 2
    return np.ascontiguousarray(img[y0:y0 + h, x0:x0 + w])


def plain_image(size: tuple[int, int], theme: str = "light") -> np.ndarray:
    w, h = size
    return np.full((h, w, 3), palette(theme).bg, np.uint8)


def soft_image(soft: Soft, size: tuple[int, int]) -> np.ndarray:
    """The soft wallpaper at `size` (BGR), as the start page's CSS draws it (`start_page.soft_css`)."""
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    t = np.clip((xx / max(w, 1)) * 0.36 + (yy / max(h, 1)) * 0.94, 0, 1.3)[..., None] / 1.3   # ~160 degrees
    img = _bgr(soft.start) * (1 - t) + _bgr(soft.end) * t
    glow = np.clip(1 - np.hypot((xx - 0.12 * w) / (0.86 * w), (yy + 0.08 * h) / (0.62 * 1.6 * h)), 0, 1)[..., None]
    img = img + (_bgr(soft.glow) - img) * glow
    deep = np.clip(1 - np.hypot((xx - 1.05 * w) / (0.7 * w), (yy - 1.08 * h) / (0.64 * 1.6 * h)), 0, 1)[..., None]
    img = img + (_bgr(soft.deep) - img) * deep
    return np.clip(img, 0, 255).astype(np.uint8)


def browser_choices(root) -> list[tuple[str, str]]:
    """D102: (id, name) of Astraa's start-page wallpapers: the soft colours, the plain screen, the landscapes, then
    the user's pictures (the same `data/wallpapers/` as the home screen's)."""
    return ([(s.id, s.name) for s in SOFT] + [("plain", "Plain")] + [(s.id, s.name) for s in SCENES]
            + [(f"file:{name}", Path(name).stem) for name in pictures(root)])


def user_dir(root) -> Path:
    return Path(root) / "data" / "wallpapers"


def pictures(root) -> list[str]:
    """The user's pictures (file names), sorted."""
    d = user_dir(root)
    if not d.is_dir():
        return []
    return sorted(p.name for p in d.iterdir() if p.is_file() and p.suffix.lower() in PICTURES)


def choices(root) -> list[tuple[str, str]]:
    """(id, name) of every wallpaper: the plain screen, the landscapes, then the user's pictures."""
    return ([("plain", "Plain")] + [(s.id, s.name) for s in SCENES]
            + [(f"file:{name}", Path(name).stem) for name in pictures(root)])


@lru_cache(maxsize=16)
def _scene_cached(scene_id: str, size: tuple[int, int]) -> np.ndarray:
    return scene_image(BY_ID[scene_id], size)


def make(wallpaper: str, size: tuple[int, int], root, theme: str = "light") -> np.ndarray:
    """The wallpaper `wallpaper` at `size`; the theme's plain screen when it is "plain", unknown or unreadable."""
    size = (int(size[0]), int(size[1]))
    if wallpaper in BY_ID:
        return _scene_cached(wallpaper, size).copy()
    if wallpaper in SOFT_BY_ID:
        return soft_image(SOFT_BY_ID[wallpaper], size)
    if wallpaper.startswith("file:"):
        img = image_wallpaper(user_dir(root) / wallpaper[5:], size)
        if img is not None:
            return img
    return plain_image(size, theme)


def thumbnail(wallpaper: str, root, theme: str = "light", size: tuple[int, int] = THUMB,
              full: tuple[int, int] = (1280, 720)) -> np.ndarray:
    return cv2.resize(make(wallpaper, full, root, theme), size, interpolation=cv2.INTER_AREA)


def luma(img: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
