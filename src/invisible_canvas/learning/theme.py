"""AI Learning's look (brain.md §9.20). Colours are BGR (OpenCV); `bgr(r, g, b)` writes them as RGB.

D91 (the user's picture, 2026-11-17): a WHITE board card with dark blue ink on a dark navy workspace, dark bars,
filled blue for what is selected and for the main actions, and a white AI panel of cards with coloured callouts.
White replaces D87's dark slate: the hand was found on white at every target in M1 run 3, and the in-session setup
watch (D58) can see a bright board again (M1: white seen 6/6, corners 3.7-5.1 camera px).

D95 (the user, 2026-11-18: "make the interface look visually good and not ai generated, use proper colour and stay
with white"; ink blue chosen from three previews): white throughout. Off-white bars and a light grey workspace with
thin grey lines, no dark bars; one accent, a deep ink blue, only for what is in use (a light tint with blue icon and
label), the one main action (Understand, filled) and the press progress; near-black text. Green, red and amber keep
meaning right, wrong and partly right. The whole projection is bright, so the setup watch watches its outline, as in
Invisible Canvas (`tools/learn.py` `watched`). Tints are a little stronger than a monitor needs: a projector washes
pale colours out."""

from __future__ import annotations


def bgr(r: int, g: int, b: int) -> tuple[int, int, int]:
    return (b, g, r)


# -- the workspace, the bars and the board ----------------------------------------------------------------------------
BOARD = bgr(255, 255, 255)           # D91: the board card
WORK = bgr(228, 231, 236)            # D95: the light grey workspace round the board and the AI panel
CHROME = bgr(246, 247, 249)          # D95: the top bar, the sidebar and the bottom row: off-white
PANEL = bgr(255, 255, 255)           # raised parts on the bars (the tool groups, the plain top-bar buttons)
EDGE = bgr(200, 206, 216)            # thin borders and separators
TEXT = bgr(27, 34, 48)               # near-black ink-blue text
MUTED = bgr(91, 100, 116)
DISABLED = bgr(174, 181, 192)
BLUE = bgr(30, 79, 163)              # D95: the one accent (ink blue): in use, Understand, the cursor
BLUE_LIGHT = bgr(221, 230, 246)      # its tint: what is in use, the selected level, the current board
ACCENT = BLUE                        # the selection, the hold-to-press progress
ACCENT_2 = bgr(61, 111, 196)
SELECTED_FILL = BLUE
TINT = BLUE_LIGHT                    # D96: behind what is in use ON THE BARS (BLUE_LIGHT: on the white panels)
SELECTED_TEXT = BLUE                 # D96: the icon and label of what is in use on the bars
SELECTION_GLOW = bgr(211, 224, 245)  # behind selected strokes on the white board
WARN = bgr(194, 65, 12)
TOAST = bgr(27, 34, 48)              # D95: a notice on the board: dark, white text (it reads over white ink space)

# -- the AI panel (white, sections on hairlines) ---------------------------------------------------------------------
SHEET = bgr(255, 255, 255)
SHEET_TEXT = bgr(27, 34, 48)
SHEET_MUTED = bgr(91, 100, 116)
CARD_HEAD = bgr(239, 242, 246)       # quiet fills: the scroll track, RECENT's rows
CARD_EDGE = bgr(216, 221, 229)       # hairlines between sections, button and box edges
BOX = bgr(238, 243, 250)             # formulas and code: a faint blue
BOX_TEXT = bgr(22, 59, 122)
BAD_BG, BAD = bgr(252, 232, 232), bgr(180, 35, 24)        # a wrong answer: light red, red title
GOOD_BG, GOOD = bgr(227, 244, 234), bgr(26, 127, 69)      # a right answer
PARTLY_BG, PARTLY = bgr(253, 241, 216), bgr(154, 91, 5)   # partly right; "Revise"

# -- ink ------------------------------------------------------------------------------------------------------------
INKS = {                             # D91: dark ink by default, then marking colours that read on white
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

# -- D96: the dark theme ----------------------------------------------------------------------------------------------
# The user's choice: the interface dark, the boards one writes on white (the projector's light is what lets the camera
# find the hand, D34). Dark here: the bars, the workspace and the buttons on them (much as D91's picture); the board
# card, the AI panel and the pop-ups stay white. `use(name)` switches before an app draws (`tools/learn.py`).
_SWITCHED = ("WORK", "CHROME", "PANEL", "EDGE", "TEXT", "MUTED", "DISABLED", "BLUE", "ACCENT", "ACCENT_2",
             "SELECTED_FILL", "TINT", "SELECTED_TEXT")
_LIGHT = {name: globals()[name] for name in _SWITCHED}
_DARK = {"WORK": bgr(30, 35, 44), "CHROME": bgr(21, 25, 32), "PANEL": bgr(38, 44, 54), "EDGE": bgr(62, 70, 82),
         "TEXT": bgr(236, 240, 244), "MUTED": bgr(154, 164, 176), "DISABLED": bgr(88, 96, 108),
         "BLUE": bgr(61, 123, 224), "ACCENT": bgr(61, 123, 224), "ACCENT_2": bgr(110, 168, 254),
         "SELECTED_FILL": bgr(61, 123, 224), "TINT": bgr(36, 54, 84), "SELECTED_TEXT": bgr(150, 190, 255)}
CURRENT = "light"


def use(name: str) -> None:
    """D96: the light (D95) or the dark theme for what is drawn from now on."""
    global CURRENT
    CURRENT = "dark" if name == "dark" else "light"
    globals().update(_DARK if CURRENT == "dark" else _LIGHT)


# -- type -----------------------------------------------------------------------------------------------------------
UI_FONT, UI_BOLD, UI_SEMIBOLD, UI_LIGHT = "segoeui.ttf", "segoeuib.ttf", "seguisb.ttf", "segoeuisl.ttf"
CHALK_FONT = "Inkfree.ttf"           # handwriting-style, for the board's own titles
ICON_FONT = "SegoeIcons.ttf"         # Segoe Fluent Icons (Windows 11)
MONO_FONT = "CascadiaMono.ttf"
