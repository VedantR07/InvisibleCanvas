"""AI Learning's look (brain.md §9.20). Colours are BGR (OpenCV); `bgr(r, g, b)` writes them as RGB.

D91 (the user's picture, 2026-11-17): a WHITE board card with dark blue ink on a dark navy workspace, dark bars,
filled blue for what is selected and for the main actions, and a white AI panel of cards with coloured callouts.
White replaces D87's dark slate: the hand was found on white at every target in M1 run 3, and the in-session setup
watch (D58) can see a bright board again (M1: white seen 6/6, corners 3.7-5.1 camera px)."""

from __future__ import annotations


def bgr(r: int, g: int, b: int) -> tuple[int, int, int]:
    return (b, g, r)


# -- the workspace, the bars and the board ----------------------------------------------------------------------------
BOARD = bgr(255, 255, 255)           # D91: the board card
WORK = bgr(22, 30, 46)               # the workspace round the board and the AI panel
CHROME = bgr(14, 20, 33)             # the top bar, the sidebar and the bottom row
PANEL = bgr(29, 38, 56)              # raised parts on the bars (the tool groups, unselected buttons)
EDGE = bgr(50, 62, 86)               # thin borders and separators on the dark parts
TEXT = bgr(236, 240, 247)            # text on the dark parts
MUTED = bgr(150, 162, 186)
DISABLED = bgr(84, 94, 116)
BLUE = bgr(31, 111, 219)             # D91: selected buttons, UNDERSTAND, the AI panel's main buttons
BLUE_LIGHT = bgr(190, 216, 250)      # the AI panel's selected tab, formula boxes
ACCENT = BLUE                        # the selection, the hold-to-press progress
ACCENT_2 = bgr(96, 165, 250)
SELECTED_FILL = BLUE
SELECTION_GLOW = bgr(191, 219, 254)  # behind selected strokes on the white board
WARN = bgr(234, 88, 12)

# -- the AI panel (white cards) -----------------------------------------------------------------------------------
SHEET = bgr(255, 255, 255)
SHEET_TEXT = bgr(24, 32, 52)
SHEET_MUTED = bgr(96, 106, 128)
CARD_HEAD = bgr(228, 233, 241)       # the grey header strip of a card ("Suggestion" in the picture)
CARD_EDGE = bgr(214, 220, 230)
BOX = bgr(226, 237, 253)             # formulas and code: light blue
BOX_TEXT = bgr(23, 50, 120)
BAD_BG, BAD = bgr(253, 228, 228), bgr(200, 30, 40)        # a wrong answer: light red, red title
GOOD_BG, GOOD = bgr(220, 246, 228), bgr(21, 128, 61)      # a right answer
PARTLY_BG, PARTLY = bgr(254, 243, 199), bgr(161, 98, 7)   # partly right; "Revise"

# -- ink ------------------------------------------------------------------------------------------------------------
INKS = {                             # D91: dark blue by default, then marking colours that read on white
    "navy": bgr(26, 42, 108),
    "red": bgr(214, 31, 38),
    "blue": bgr(29, 108, 214),
    "green": bgr(22, 140, 72),
    "purple": bgr(124, 58, 237),
    "orange": bgr(234, 88, 12),
}
DEFAULT_INK = "navy"
SIZES = {"thin": 4.0, "medium": 8.0, "thick": 14.0}      # px, as the Invisible Canvas widths
SIZE_ORDER = ("thin", "medium", "thick")
ERASER_RADIUS = {"thin": 16.0, "medium": 28.0, "thick": 44.0}

# -- type -----------------------------------------------------------------------------------------------------------
UI_FONT, UI_BOLD, UI_SEMIBOLD, UI_LIGHT = "segoeui.ttf", "segoeuib.ttf", "seguisb.ttf", "segoeuisl.ttf"
CHALK_FONT = "Inkfree.ttf"           # handwriting-style, for the board's own titles
ICON_FONT = "SegoeIcons.ttf"         # Segoe Fluent Icons (Windows 11)
MONO_FONT = "CascadiaMono.ttf"
