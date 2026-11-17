"""AI Learning's look (brain.md §9.20): dark bars, a blackboard in a measured tone, neon ink, Windows' own fonts.

Colours are BGR (OpenCV). The board's tone is the one chosen from the M1 wall measurement (§9.20): in a dark room the
projection is the hand's only light (D34), so the board cannot simply be black."""

from __future__ import annotations


def bgr(r: int, g: int, b: int) -> tuple[int, int, int]:
    return (b, g, r)


# -- the board and the bars ---------------------------------------------------------------------------------------
# D87 (the user, after M1 run 3, 2026-11-17): slate. In a room with daylight the hand was found on it at 6 of 6
# targets, 98.4 % of frames (white: 97.6-100 %); the setup watch cannot see it (R44): CHECK SETUP / C instead.
BOARD = bgr(62, 72, 98)
CHROME = bgr(10, 12, 22)             # the top bar, the sidebar and the bottom row
PANEL = bgr(20, 24, 40)              # raised parts on the bars (button faces, panels)
EDGE = bgr(46, 54, 84)               # thin borders
TEXT = bgr(236, 239, 246)
MUTED = bgr(148, 158, 184)
ACCENT = bgr(139, 92, 246)           # purple: selected tool, the selection
ACCENT_2 = bgr(59, 130, 246)         # blue: progress (hold to press), active items
SELECTED_FILL = bgr(52, 38, 96)      # behind a selected button
DISABLED = bgr(78, 86, 110)
WARN = bgr(251, 146, 60)

# -- ink ------------------------------------------------------------------------------------------------------------
INKS = {                             # white chalk by default, then neon
    "white": bgr(245, 245, 245),
    "cyan": bgr(34, 211, 238),
    "green": bgr(74, 222, 128),
    "yellow": bgr(250, 204, 21),
    "pink": bgr(244, 114, 182),
    "orange": bgr(251, 146, 60),
}
SIZES = {"thin": 4.0, "medium": 8.0, "thick": 14.0}      # px, as the Invisible Canvas widths
SIZE_ORDER = ("thin", "medium", "thick")
ERASER_RADIUS = {"thin": 16.0, "medium": 28.0, "thick": 44.0}

# -- type -----------------------------------------------------------------------------------------------------------
UI_FONT, UI_BOLD, UI_SEMIBOLD, UI_LIGHT = "segoeui.ttf", "segoeuib.ttf", "seguisb.ttf", "segoeuisl.ttf"
CHALK_FONT = "Inkfree.ttf"           # handwriting-style, for the board's own titles
ICON_FONT = "SegoeIcons.ttf"         # Segoe Fluent Icons (Windows 11)
MONO_FONT = "CascadiaMono.ttf"
