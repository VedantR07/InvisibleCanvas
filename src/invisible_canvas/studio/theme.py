"""Document Studio's look (D107). Colours are BGR (`style.rgb`).

First drawn dark (deep navy, a dotted grid, purple and teal, as the prompt asked); on the wall in room light the dark
panels and grey text nearly vanished (a projector cannot show darker than the lit wall), and the user found it
"looking AI generated" and asked for it to "look good, non-AI-generated, visible, attractive". Now the product's own
light look (D95: off-white, white panels, hairlines, one ink-blue accent), laid out like a real document app: a grey
desk with a white page on it, an exercise-book page for the dictation board, a floating toolbar. White is also the
tone the hand is found best on (D34)."""

from __future__ import annotations

from ..style import LIGHT, rgb

BG = LIGHT.bg                        # off-white (RGB 246, 247, 249): the bars
SURFACE = LIGHT.surface              # white panels
SURFACE_2 = LIGHT.surface_2          # quiet fills
EDGE = LIGHT.edge                    # hairlines
TEXT = LIGHT.text                    # ink (RGB 27, 34, 48)
MUTED = LIGHT.muted
OFF = LIGHT.off
ACCENT = LIGHT.accent                # ink blue: the one accent
ACCENT_TINT = LIGHT.accent_tint
ON_ACCENT = LIGHT.on_accent
TOAST = LIGHT.toast                  # a notice: ink, white text on it
DESK = rgb(226, 230, 237)            # the grey desk the page lies on
PAGE = rgb(255, 255, 255)            # a document page
SHADOW = 0.20                        # how dark a page's / the toolbar's soft shadow is
PAPER = rgb(253, 251, 244)           # the exercise book: cream paper ...
RULE = rgb(190, 210, 236)            # ... blue ruled lines ...
MARGIN = rgb(228, 140, 140)          # ... a red margin line
BALLPOINT = rgb(28, 64, 168)         # phase 4: the hand's writing on the board: a blue ballpoint
RED_PEN = rgb(206, 38, 38)           # phase 4: notes on a document's pages: a teacher's red pen
GREEN_PEN, BLACK_PEN = rgb(24, 130, 70), rgb(27, 34, 48)           # phase 5: more inks
HIGHLIGHTER = (90, 225, 255)         # phase 5: a highlighter (BGR yellow), drawn see-through under the text
HIGHLIGHTER_ALPHA = 0.8
GOOD_DOT, WAIT_DOT, BAD_DOT = rgb(30, 150, 80), rgb(220, 150, 20), rgb(200, 52, 52)   # dictation's state

UI, SEMI, BOLD, ITALIC = "segoeui.ttf", "seguisb.ttf", "segoeuib.ttf", "segoeuii.ttf"
SERIF, ICON = "georgia.ttf", "SegoeIcons.ttf"   # Georgia for the page's own headings
GLYPH = {"analyse": "", "summarise": "", "deep": "", "practice": "", "select": "",
         "pen": "", "eraser": "", "switch": "", "voice": "", "upload": "",
         "home": "", "document": "", "board": ""}
# phase 4: dictation and the board (Segoe Fluent Icons)
GLYPH.update({"pause": "", "play": "", "stop": "", "undo": "", "redo": "",
              "delete": "", "up": "", "down": "", "check": "", "error": ""})
