"""AI Learning's screen geometry (brain.md §9.20). Pure: no drawing, no I/O.

    +------------------------------------------------------------------------------+
    | menu | Invisible Canvas · AI Learning     | UNDERSTAND | CHECK SETUP | HOME |   TOP
    +------+-----------------------------------------------------------------------+
    | LEARN|                                   |                                   |
    |RECENT|     the blackboard                |  the lesson sheet (D89)           |
    |      |                                   |                                   |
    +------+-----------------------------------------------------------------------+
    | [pen][size][colour][eraser][select][undo][redo][clear] | [CORE][DEEP][PRACTICE]|   BOTTOM
    +------------------------------------------------------------------------------+

Everything is in projector px. Strokes are kept in these (wall) coordinates; the bars, the sidebar and any open
panel cover the board and are never drawn on (as the Invisible Canvas toolbar, D56). Buttons are pressed by holding
the cursor on them (`DWELL_S`, CLEAR `CLEAR_DWELL_S`), as in Invisible Canvas (D46). Only controls that work are laid
out: the question bar and My Materials come in later phases (§9.20). D89 (the user's three modes): AI CORE CONCEPTS,
DEEP LEARNING and PRACTICE in their own framed group at the right of the bottom row, UNDERSTAND in the top bar (it
reads the board's topic), and the lesson sheet at the right of the board while a mode is shown."""

from __future__ import annotations

from dataclasses import dataclass

from ..canvas.toolbar import CLEAR_DWELL_S, DWELL_S

TOP, SIDE, BOTTOM = 56, 84, 76            # px: the top bar, the sidebar, the bottom row
TOOL_W, TOOL_H, TOOL_GAP = 74, 60, 6      # a bottom-row button
GROUP_PAD = 8                             # inside a framed group
SWATCH_R, SWATCH_STEP = 24, 64            # the colour palette above COLOUR
NAV_H = 80                                # a sidebar item
ROW_H, PANEL_W = 64, 420                  # the RECENT panel


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    w: int
    h: int

    @property
    def right(self) -> int:
        return self.x + self.w

    @property
    def bottom(self) -> int:
        return self.y + self.h

    @property
    def centre(self) -> tuple[float, float]:
        return (self.x + self.w / 2.0, self.y + self.h / 2.0)

    def contains(self, p) -> bool:
        return p is not None and self.x <= p[0] < self.right and self.y <= p[1] < self.bottom


@dataclass(frozen=True)
class Button:
    name: str
    label: str
    icon: str                              # a Segoe Fluent Icons code point, or "" (drawn by the renderer)
    rect: Rect
    dwell_s: float = DWELL_S
    round: bool = False                    # a colour swatch: a circle
    repeat_s: float = 0.0                  # D89: pressed again every repeat_s while still held (the sheet's arrows)

    def contains(self, p) -> bool:
        if not self.round:
            return self.rect.contains(p)
        cx, cy = self.rect.centre
        r = self.rect.w / 2.0 + 6.0                     # a little reach round a swatch
        return p is not None and (p[0] - cx) ** 2 + (p[1] - cy) ** 2 <= r * r

    @property
    def centre(self) -> tuple[float, float]:
        return self.rect.centre


ICONS = {"menu": "", "home": "", "learn": "", "recent": "", "pen": "",
         "eraser": "", "select": "", "undo": "", "redo": "", "clear": "",
         "colour": "", "new": "", "check": "", "understand": "",
         "mode:core": "", "mode:deep": "", "mode:practice": ""}
MODES = (("mode:core", "AI CORE CONCEPTS"), ("mode:deep", "DEEP LEARNING"), ("mode:practice", "PRACTICE"))
TOOLS = (("pen", "PEN"), ("size", "SIZE"), ("colour", "COLOUR"), ("eraser", "ERASER"), ("select", "SELECT"),
         ("undo", "UNDO"), ("redo", "REDO"), ("clear", "CLEAR"))
NAV = (("nav:learn", "LEARN", "learn"), ("nav:recent", "RECENT", "recent"))


class LearningLayout:
    def __init__(self, size: tuple[int, int] = (1280, 720)):
        self.size = (int(size[0]), int(size[1]))
        w, h = self.size
        if w < 900 or h < 500:
            raise ValueError(f"AI Learning needs at least 900 x 500 px, not {w} x {h}")
        self.top_bar = Rect(0, 0, w, TOP)
        self.bottom_bar = Rect(0, h - BOTTOM, w, BOTTOM)
        self.sidebar = Rect(0, TOP, SIDE, h - TOP - BOTTOM)
        self.menu = Button("menu", "", ICONS["menu"], Rect(0, 0, SIDE, TOP))
        self.home = Button("home", "HOME", ICONS["home"], Rect(w - 132, 0, 132, TOP))
        # D87: the setup checked again on request (the dark board hides the projection from the setup watch, R44);
        # held 2 s like CLEAR: a check by mistake would show the markers
        self.check = Button("check", "CHECK SETUP", ICONS["check"], Rect(w - 132 - 196, 0, 196, TOP), CLEAR_DWELL_S)
        # D89: reads the board (or the selection) for the topic of the three modes
        self.understand = Button("understand", "UNDERSTAND", ICONS["understand"],
                                 Rect(self.check.rect.x - 12 - 200, 0, 200, TOP))
        x0 = 12 + GROUP_PAD
        y0 = h - BOTTOM + (BOTTOM - TOOL_H) // 2
        self.tools = [Button(name, label, ICONS.get(name, ""), Rect(x0 + i * (TOOL_W + TOOL_GAP), y0, TOOL_W, TOOL_H),
                             CLEAR_DWELL_S if name == "clear" else DWELL_S) for i, (name, label) in enumerate(TOOLS)]
        last = self.tools[-1].rect
        self.tool_group = Rect(12, y0 - GROUP_PAD, last.right + GROUP_PAD - 12, TOOL_H + 2 * GROUP_PAD)
        self.nav = [Button(name, label, ICONS[icon], Rect(0, TOP + 8 + i * NAV_H, SIDE, NAV_H))
                    for i, (name, label, icon) in enumerate(NAV)]
        # D89: the three modes, equal and large, in their own framed group right of the drawing tools
        gx0, gx1 = self.tool_group.right + 16, w - 12
        mw = (gx1 - gx0 - 2 * GROUP_PAD - 2 * TOOL_GAP) // 3
        self.modes = [Button(name, label, ICONS[name], Rect(gx0 + GROUP_PAD + i * (mw + TOOL_GAP), y0, mw, TOOL_H))
                      for i, (name, label) in enumerate(MODES)]
        self.mode_group = Rect(gx0, self.tool_group.y, gx1 - gx0, self.tool_group.h)

    def board(self, sidebar_open: bool) -> Rect:
        """The part of the wall that is the blackboard (the sidebar, when open, covers its left)."""
        w, h = self.size
        x = SIDE if sidebar_open else 0
        return Rect(x, TOP, w - x, h - TOP - BOTTOM)

    def tool(self, name: str) -> Button:
        return next(b for b in self.tools if b.name == name)

    def palette(self, inks) -> tuple[Rect, list[Button]]:
        """The colour swatches in a row above COLOUR (kept on the wall), and the frame round them."""
        anchor = self.tool("colour").rect
        n = len(inks)
        width = n * SWATCH_STEP + 16
        x = int(min(max(anchor.centre[0] - width / 2, 8), self.size[0] - width - 8))
        y = self.bottom_bar.y - 12 - SWATCH_STEP
        frame = Rect(x, y, width, SWATCH_STEP)
        swatches = [Button(f"ink:{name}", name.upper(), "",
                           Rect(x + 8 + i * SWATCH_STEP + SWATCH_STEP // 2 - SWATCH_R, y + SWATCH_STEP // 2 - SWATCH_R,
                                2 * SWATCH_R, 2 * SWATCH_R), round=True)
                    for i, name in enumerate(inks)]
        return frame, swatches

    def recent_panel(self, projects) -> tuple[Rect, list[Button]]:
        """The RECENT panel beside the sidebar: NEW BOARD, then one row per project (newest first) while they fit.
        `projects`: (id, title) pairs."""
        h = self.size[1]
        panel = Rect(SIDE, TOP, PANEL_W, h - TOP - BOTTOM)
        top = panel.y + 52                              # under the panel's title
        rows = [Button("project:new", "NEW BOARD", ICONS["new"], Rect(panel.x + 12, top, PANEL_W - 24, ROW_H - 8))]
        fits = (panel.bottom - 8 - top) // ROW_H - 1
        for i, (pid, title) in enumerate(list(projects)[:max(fits, 0)]):
            rows.append(Button(f"project:{pid}", title, "", Rect(panel.x + 12, top + (i + 1) * ROW_H, PANEL_W - 24,
                                                                  ROW_H - 8)))
        return panel, rows
