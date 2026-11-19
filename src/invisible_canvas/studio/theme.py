"""Document Studio's look (D107, the user's prompt: "deep navy and charcoal background, a subtle dotted grid, purple
accents for AI-related actions, teal for active tools and workspace switching"). Colours are BGR (`style.rgb`).

Dark is safe for the hand here: measured on this wall (brain.md §9.20, M1 run 3, 2026-11-17), with the light on the
hand the hand was found on a near-black navy (RGB 12, 15, 28) and a deep navy (30, 36, 62) as well as on white
(96.9 / 96.8 % against 97.6 %). What dark costs: the setup watch cannot see the projection's edge on it (it found it
on white only), so Document Studio, like Virtual Lab, has no watch of its own (C on the home screen checks again)."""

from __future__ import annotations

from ..style import rgb

BG = rgb(16, 21, 36)                 # deep navy (luma ~21, between the two measured navies)
DOT = rgb(40, 50, 78)                # the dotted grid
# Lighter than first drawn: on the wall in room light (live 2026-11-19) the panels, their edges and the grey text
# nearly vanished into the wall; slate tones up to luma 72 were measured safe for the hand (M1)
PANEL = rgb(34, 42, 68)              # charcoal-navy panels
PANEL_2 = rgb(46, 56, 90)            # cards and buttons on a panel
EDGE = rgb(92, 106, 150)             # borders
TEXT = rgb(244, 246, 252)
MUTED = rgb(200, 208, 230)
OFF = rgb(140, 148, 176)             # what cannot be used now
AI = rgb(160, 120, 255)              # purple: the AI's actions
AI_TINT = rgb(74, 58, 136)
TOOL = rgb(32, 201, 178)             # teal: the active tool, the workspace switch
TOOL_TINT = rgb(18, 70, 72)
ON_TOOL = rgb(8, 28, 32)             # text on the teal
PAGE = rgb(250, 250, 252)            # a document page (phase 2)
BOARD = rgb(38, 48, 76)              # the dictation board: a dark notebook ...
RULE = rgb(66, 80, 118)              # ... with ruled lines
TOAST = rgb(236, 239, 247)           # a notice: light, dark text on it
TOAST_TEXT = rgb(16, 21, 36)

UI, SEMI, BOLD, ICON, SYMBOL = "segoeui.ttf", "seguisb.ttf", "segoeuib.ttf", "SegoeIcons.ttf", "seguisym.ttf"
GLYPH = {"analyse": "", "summarise": "", "deep": "", "practice": "", "select": "",
         "pen": "", "eraser": "", "switch": "", "voice": "", "upload": "",
         "home": "", "document": ""}
SPARK = "✦"                     # the AI's four-point spark (Segoe UI Symbol): the icon font's was a lightning bolt
