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

from dataclasses import dataclass, field

from ..canvas import toolbar as _toolbar
from ..canvas.toolbar import CLEAR_DWELL_S

TOP, SIDE, BOTTOM = 56, 84, 76            # px: the top bar, the sidebar, the bottom row
TOOL_W, TOOL_H, TOOL_GAP = 70, 60, 6      # a bottom-row button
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
    dwell_s: float = field(default_factory=lambda: _toolbar.DWELL_S)    # D96: Settings' hold time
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


ICONS = {"menu": "\ue700", "home": "\ue80f", "learn": "\ue7be", "recent": "\ue81c", "pen": "\ue70f",
         "eraser": "\ue75c", "select": "\uef20", "undo": "\ue7a7", "redo": "\ue7a6", "clear": "\ue74d",
         "colour": "\ue790", "new": "\ue710", "check": "\ue713", "understand": "\ue945", "close": "\ue711",
         "mode:core": "\uea80", "mode:deep": "\ue736", "mode:practice": "\ue8fd", "mode:research": "\ue774"}
MODES = (("mode:core", "AI Core Concepts"), ("mode:deep", "Deep Learning"), ("mode:practice", "Practice"),
         ("mode:research", "Web Research"))          # D97: on demand, the topic typed on the laptop
TOOLS = (("pen", "Pen"), ("size", "Size"), ("colour", "Colour"), ("eraser", "Eraser"), ("select", "Select"),
         ("undo", "Undo"), ("redo", "Redo"), ("clear", "Clear"))
TOOL_BREAKS = (1, 5)       # D91 (the user's picture): a separator before Size and before Undo
NAV = (("nav:learn", "Learn", "learn"), ("nav:recent", "Recent", "recent"))
GAP = 12                   # D91: the workspace's margin round the board card and the AI panel
SEP = 12                   # px of a separator between groups of buttons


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
        self.home = Button("home", "Home", ICONS["home"], Rect(w - GAP - 128, 0, 128, TOP))
        # D87: the setup checked again on request; held 2 s like CLEAR: a check by mistake would show the markers
        self.check = Button("check", "Check Setup", ICONS["check"], Rect(self.home.rect.x - 10 - 176, 0, 176, TOP),
                            CLEAR_DWELL_S)
        # D89: reads the board (or the selection) for the topic of the three modes
        self.understand = Button("understand", "Understand", ICONS["understand"],
                                 Rect(self.check.rect.x - 10 - 172, 0, 172, TOP))
        x = 12 + GROUP_PAD
        y0 = h - BOTTOM + (BOTTOM - TOOL_H) // 2
        self.tools, self.tool_separators = [], []
        for i, (name, label) in enumerate(TOOLS):
            if i in TOOL_BREAKS:
                self.tool_separators.append(x + SEP // 2 - TOOL_GAP // 2)
                x += SEP
            self.tools.append(Button(name, label, ICONS.get(name, ""), Rect(x, y0, TOOL_W, TOOL_H),
                                     CLEAR_DWELL_S if name == "clear" else _toolbar.DWELL_S))
            x += TOOL_W + TOOL_GAP
        last = self.tools[-1].rect
        self.tool_group = Rect(12, y0 - GROUP_PAD, last.right + GROUP_PAD - 12, TOOL_H + 2 * GROUP_PAD)
        self.nav = [Button(name, label, ICONS[icon], Rect(0, TOP + 8 + i * NAV_H, SIDE, NAV_H))
                    for i, (name, label, icon) in enumerate(NAV)]
        # D89: the three modes, equal and large, in their own framed group right of the drawing tools (D91: with
        # separators between them, as in the user's picture)
        gx0, gx1 = self.tool_group.right + 16, w - 12
        mw = (gx1 - gx0 - 2 * GROUP_PAD - (len(MODES) - 1) * SEP) // len(MODES)
        self.modes = [Button(name, label, ICONS[name], Rect(gx0 + GROUP_PAD + i * (mw + SEP), y0, mw, TOOL_H))
                      for i, (name, label) in enumerate(MODES)]
        self.mode_separators = [m.rect.right + SEP // 2 for m in self.modes[:-1]]
        self.mode_group = Rect(gx0, self.tool_group.y, gx1 - gx0, self.tool_group.h)

    def board(self, sidebar_open: bool) -> Rect:
        """The workspace between the bars (and the sidebar, when open): the board card and the AI panel lie in it."""
        w, h = self.size
        x = SIDE if sidebar_open else 0
        return Rect(x, TOP, w - x, h - TOP - BOTTOM)

    @staticmethod
    def card(board: Rect, panel_x: int | None = None) -> Rect:
        """D91: the white board card in the workspace `board`, up to the AI panel at `panel_x` when it is shown. Only
        here is anything drawn; the card is also what the setup watch sees as the bright region."""
        right = (panel_x - GAP) if panel_x is not None else board.right - GAP
        return Rect(board.x + GAP, board.y + GAP, right - board.x - GAP, board.h - 2 * GAP)

    def tool(self, name: str) -> Button:
        return next(b for b in self.tools if b.name == name)

    def palette(self, inks) -> tuple[Rect, list[Button]]:
        """The colour swatches in a row above COLOUR (kept on the wall), and the frame round them."""
        anchor = self.tool("colour").rect
        n = len(inks)
        width = n * SWATCH_STEP + 16
        x = int(min(max(anchor.centre[0] - width / 2, 8), self.size[0] - width - 8))
        y = self.bottom_bar.y - 20 - SWATCH_STEP
        frame = Rect(x, y, width, SWATCH_STEP)
        swatches = [Button(f"ink:{name}", name.upper(), "",
                           Rect(x + 8 + i * SWATCH_STEP + SWATCH_STEP // 2 - SWATCH_R, y + SWATCH_STEP // 2 - SWATCH_R,
                                2 * SWATCH_R, 2 * SWATCH_R), round=True)
                    for i, name in enumerate(inks)]
        return frame, swatches

    def recent_panel(self, projects) -> tuple[Rect, list[Button]]:
        """The RECENT panel beside the sidebar: NEW BOARD, then one row per project (newest first) while they fit,
        and (D91, the user) an x at the end of each row that deletes that board (held 2 s, like CLEAR). `projects`:
        (id, label) pairs. The rows come first in the list, then the x buttons."""
        h = self.size[1]
        panel = Rect(SIDE + GAP, TOP + GAP, PANEL_W, h - TOP - BOTTOM - 2 * GAP)
        top = panel.y + 52                              # under the panel's title
        width = PANEL_W - 24
        rows = [Button("project:new", "New board", ICONS["new"], Rect(panel.x + 12, top, width, ROW_H - 8))]
        deletes = []
        fits = (panel.bottom - 8 - top) // ROW_H - 1
        for i, (pid, label) in enumerate(list(projects)[:max(fits, 0)]):
            y = top + (i + 1) * ROW_H
            rows.append(Button(f"project:{pid}", label, "", Rect(panel.x + 12, y, width - 58, ROW_H - 8)))
            deletes.append(Button(f"delete:{pid}", "", ICONS["close"], Rect(panel.x + 12 + width - 52, y, 52, ROW_H - 8),
                                  CLEAR_DWELL_S))
        return panel, rows + deletes
