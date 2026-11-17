"""The look's two palettes (brain.md D95, D96): LIGHT (D95: white, one ink-blue accent) and DARK (D96, the user's
choice: the interface dark, the boards one writes on stay white, since the projector's light is what lets the camera
find the hand, D34). Colours are BGR (OpenCV); `rgb(r, g, b)` writes them as RGB. Every screen reads its colours
from the palette in use (`palette(name)`)."""

from __future__ import annotations

from dataclasses import dataclass

THEMES = ("light", "dark")


def rgb(r: int, g: int, b: int) -> tuple[int, int, int]:
    return (b, g, r)


@dataclass(frozen=True)
class Palette:
    name: str
    bg: tuple            # the screen behind everything (bars, Settings, the plain home screen)
    surface: tuple       # cards, buttons, panels on it
    surface_2: tuple     # quiet fills (a track, an unselected row)
    edge: tuple          # thin lines and borders
    text: tuple
    muted: tuple
    off: tuple           # what cannot be pressed now
    accent: tuple        # what is in use, the main action, the progress
    accent_tint: tuple   # behind what is in use
    on_accent: tuple     # text on the accent
    toast: tuple         # a notice: its fill (white text on it)


LIGHT = Palette("light", bg=rgb(246, 247, 249), surface=rgb(255, 255, 255), surface_2=rgb(239, 242, 246),
                edge=rgb(200, 206, 216), text=rgb(27, 34, 48), muted=rgb(91, 100, 116), off=rgb(174, 181, 192),
                accent=rgb(30, 79, 163), accent_tint=rgb(221, 230, 246), on_accent=rgb(255, 255, 255),
                toast=rgb(27, 34, 48))
# D96: charcoal, not black; the accent a lighter blue that reads on it (ink blue is too dark there)
DARK = Palette("dark", bg=rgb(27, 31, 39), surface=rgb(36, 42, 51), surface_2=rgb(45, 52, 62),
               edge=rgb(64, 72, 84), text=rgb(236, 240, 244), muted=rgb(154, 164, 176), off=rgb(90, 98, 110),
               accent=rgb(110, 168, 254), accent_tint=rgb(38, 56, 84), on_accent=rgb(11, 18, 32),
               toast=rgb(236, 240, 244))
PALETTES = {"light": LIGHT, "dark": DARK}


def palette(name: str) -> Palette:
    return PALETTES.get(name, LIGHT)
