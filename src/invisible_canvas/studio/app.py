"""Document Studio's screen and what the hand does there (brain.md D107, phase 1: the application and its interface).
Pure: no camera, no window; `tools/studio.py` runs it inside the home screen's loop (or alone), with the home
screen's hand cursor and light, as Virtual Lab is run.

- The top bar: its icon and name, the workspace shown (Document / Dictation board), UPLOAD, HOME (back to the home
  screen).
- Left, AI TOOLS: ANALYSE, SUMMARISE, DEEP LEARNING, PRACTICE (an icon, a title, a line each), then SELECTION (what is
  selected) and USE SELECTION. Centre: the workspace (the document, or the dictation board). Right: AI RESULTS. At the
  bottom: SELECT, PEN, ERASER (the tools: one active, teal), SWITCH (document <-> dictation board), VOICE.
- The hand: hold the cursor on a button (`toolbar.DWELL_S`, as every Invisible Canvas button): pressed once, then
  the cursor leaves it before it can be pressed again. The laptop: Esc HOME, Tab SWITCH, s / p / e the tools, v VOICE,
  u UPLOAD, 1-4 the AI tools; a click on the projector's window presses as the hand does.
- Phase 1 builds the application and its interface: what comes in a later phase says so when it is pressed (the
  user's rule: nothing that does not work shown as working). The two workspaces are kept apart from the start:
  switching never clears either."""

from __future__ import annotations

import cv2
import numpy as np

from ..canvas import app_icons, toolbar
from ..canvas import text as typeset
from ..learning.layout import Rect
from . import theme as T

TITLE = "Document Studio"
TAGLINE = "Upload documents, explore concepts and learn with AI."
TOP = 64
LEFT = Rect(16, TOP + 12, 264, 544)
RIGHT = Rect(964, TOP + 12, 300, 544)
CENTRE = Rect(LEFT.right + 12, TOP + 12, RIGHT.x - 12 - (LEFT.right + 12), 544)
HOME = Rect(1132, 10, 132, 44)
UPLOAD = Rect(986, 10, 134, 44)
BAR_Y, BUTTON_W, BUTTON_H = CENTRE.bottom + 10, 136, 74
AI_TOOLS = (("analyse", "ANALYSE", "Ideas, facts and terms"),
            ("summarise", "SUMMARISE", "Overview and key points"),
            ("deep", "DEEP LEARNING", "Learn it in depth"),
            ("practice", "PRACTICE", "Test yourself"))
TOOLS = (("select", "SELECT"), ("pen", "PEN"), ("eraser", "ERASER"))
CARD_H, CARD_GAP = 72, 8
NOTICE_S = 4.5
CURSOR_RADIUS = 38
GRID_PX = 24
MODES = {"document": "Document", "board": "Dictation board"}
LATER = {   # what a later phase brings, said when it is asked for now
    "upload": "Opening documents comes in phase 2: PDF, then Word, PowerPoint, text files and pictures.",
    "voice": "Voice dictation comes in phase 4.",
    "select": "Selecting text comes in phase 3.",
    "pen": "Writing with the pen comes in phase 4.",
    "eraser": "The eraser comes in phase 4.",
    "ai": "The AI tools work on what you select: selecting comes in phase 3.",
    "use_selection": "Nothing is selected yet.",
}


class Target:
    def __init__(self, name: str, rect: Rect, label: str = "", glyph: str = ""):
        self.name, self.rect, self.label, self.glyph = name, rect, label, glyph

    def contains(self, p) -> bool:
        return p is not None and self.rect.contains(p)


def toolbar_rects() -> list[tuple[str, Rect]]:
    """SELECT, PEN, ERASER, then a wider gap, SWITCH, VOICE: centred under the screen."""
    names = [n for n, _ in TOOLS] + ["switch", "voice"]
    gaps = [14, 14, 34, 14]
    total = BUTTON_W * len(names) + sum(gaps)
    x = 640 - total // 2
    out = []
    for k, name in enumerate(names):
        out.append((name, Rect(x, BAR_Y, BUTTON_W, BUTTON_H)))
        x += BUTTON_W + (gaps[k] if k < len(gaps) else 0)
    return out


def ai_rects() -> list[tuple[str, Rect]]:
    return [(cid, Rect(LEFT.x + 12, LEFT.y + 44 + k * (CARD_H + CARD_GAP), LEFT.w - 24, CARD_H))
            for k, (cid, _, _) in enumerate(AI_TOOLS)]


USE_SELECTION = Rect(LEFT.x + 12, LEFT.bottom - 54, LEFT.w - 24, 42)
SELECTION_BOX = Rect(LEFT.x + 12, ai_rects()[-1][1].bottom + 46, LEFT.w - 24, 0)
SELECTION_BOX = Rect(SELECTION_BOX.x, SELECTION_BOX.y, SELECTION_BOX.w, USE_SELECTION.y - 10 - SELECTION_BOX.y)


class DocumentStudio:
    def __init__(self, size, root):
        self.size = (int(size[0]), int(size[1]))
        self.root = root
        self.mode = "document"
        self.tool = "select"
        self.selection = None                           # phase 3: {text, document, page, region}
        self.results: list = []                         # phase 3: the AI's answers this session
        # each workspace's own state, never cleared by SWITCH (phase 2: the document's page and scroll; phase 4: the
        # board's text and ink)
        self.workspaces = {"document": {"document": None, "page": 0, "scroll": 0.0},
                           "board": {"text": "", "strokes": []}}
        self.notice, self.notice_until = "", 0.0
        self.held, self.held_since, self.done = None, None, None
        self.progress = 0.0
        self.now = 0.0
        self.log: list[str] = []
        self._static: tuple | None = None
        self._backdrop: np.ndarray | None = None
        self.redraws = 0

    # -- what is where ---------------------------------------------------------------------------------------------

    def targets(self) -> list[Target]:
        out = [Target("home", HOME, "Home", T.GLYPH["home"]), Target("upload", UPLOAD, "Upload", T.GLYPH["upload"])]
        out += [Target(f"ai:{cid}", r, next(t for c, t, _ in AI_TOOLS if c == cid), T.GLYPH[cid])
                for cid, r in ai_rects()]
        out.append(Target("use_selection", USE_SELECTION, "Use Selection"))
        labels = dict(TOOLS) | {"switch": "SWITCH", "voice": "VOICE"}
        out += [Target(name, r, labels[name], T.GLYPH[name]) for name, r in toolbar_rects()]
        return out

    def target_at(self, p) -> Target | None:
        return next((t for t in self.targets() if t.contains(p)), None)

    # -- what the buttons do ---------------------------------------------------------------------------------------

    def say(self, text: str) -> None:
        self.notice, self.notice_until = text, self.now + NOTICE_S

    def press(self, name: str) -> str | None:
        """Do what `name` does; "home" when Document Studio should close."""
        self.log.append(name)
        if name == "home":
            return "home"
        if name == "switch":
            self.mode = "board" if self.mode == "document" else "document"
            self.say(f"{MODES[self.mode]}: the other workspace is kept as it was.")
        elif name in dict(TOOLS):
            self.tool = name
            self.say(LATER[name])
        elif name.startswith("ai:"):
            self.say(LATER["ai"])                       # phase 3: the tool on the selection
        elif name in LATER:
            self.say(LATER[name])
        return None

    def key(self, code: int) -> str | None:
        """The laptop: Esc HOME, Tab SWITCH, s / p / e the tools, v VOICE, u UPLOAD, 1-4 the AI tools."""
        if code == 27:
            return "home"
        keys = {9: "switch", ord("s"): "select", ord("p"): "pen", ord("e"): "eraser", ord("v"): "voice",
                ord("u"): "upload"}
        keys |= {ord(str(k + 1)): f"ai:{cid}" for k, (cid, _, _) in enumerate(AI_TOOLS)}
        if ord("A") <= code <= ord("Z"):
            code += 32                                  # S, P, E... as s, p, e
        name = keys.get(code)
        return self.press(name) if name else None

    def click(self, p) -> str | None:
        target = self.target_at(p)
        return self.press(target.name) if target is not None else None

    def update(self, t: float, cursor, two: bool = False) -> str | None:
        """Every frame: the hand on the buttons. "home" when HOME was pressed."""
        self.now = t
        p = None if cursor is None else (float(cursor[0]), float(cursor[1]))
        target = self.target_at(p)
        name = None if target is None else target.name
        if name != self.held:
            self.held, self.held_since = name, (t if name is not None else None)
            if name != self.done:
                self.done = None
        self.progress = 0.0 if self.held_since is None or self.done == self.held else (
            (t - self.held_since) / toolbar.DWELL_S)
        if self.held is not None and self.progress >= 1.0:
            self.done, self.progress = self.held, 0.0
            return self.press(self.held)
        return None

    # -- drawing -----------------------------------------------------------------------------------------------------

    def backdrop(self) -> np.ndarray:
        """The deep navy with its dotted grid (made once)."""
        if self._backdrop is None:
            w, h = self.size
            img = np.full((h, w, 3), T.BG, np.uint8)
            half = GRID_PX // 2
            for dy in (0, 1):
                for dx in (0, 1):
                    img[half + dy::GRID_PX, half + dx::GRID_PX] = T.DOT
            self._backdrop = img
        return self._backdrop

    def _bar(self, ops: list) -> None:
        f = typeset.font
        ops += [("text", (76, TOP // 2), TITLE, f(T.BOLD, 24), T.TEXT, "lm"),
                ("text", (int(76 + typeset.width(TITLE, f(T.BOLD, 24)) + 16), TOP // 2 + 1),
                 f"›  {MODES[self.mode]}", f(T.UI, 19), T.MUTED, "lm")]
        for rect, glyph, label, colour in ((UPLOAD, T.GLYPH["upload"], "Upload", T.TOOL),
                                           (HOME, T.GLYPH["home"], "Home", T.TEXT)):
            ops += [("rrect", (rect.x, rect.y, rect.right - 1, rect.bottom - 1), 10, T.PANEL_2, T.EDGE),
                    ("text", (rect.x + 28, rect.y + rect.h // 2), glyph, f(T.ICON, 19), colour, "mm"),
                    ("text", (rect.x + 50, rect.y + rect.h // 2), label, f(T.SEMI, 17), T.TEXT, "lm")]

    def _left(self, ops: list) -> None:
        from ..learning.sheet import wrap
        f = typeset.font
        ops += [("rrect", (LEFT.x, LEFT.y, LEFT.right - 1, LEFT.bottom - 1), 16, T.PANEL, T.EDGE),
                ("text", (LEFT.x + 16, LEFT.y + 24), "AI TOOLS", f(T.SEMI, 15), T.AI, "lm")]
        for (cid, title, line), (_, r) in zip(AI_TOOLS, ai_rects()):
            ops += [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 12, T.PANEL_2, T.EDGE),
                    ("rrect", (r.x + 12, r.y + 14, r.x + 56, r.y + 58), 12, T.AI_TINT, None),
                    ("text", (r.x + 34, r.y + 36), T.GLYPH[cid], f(T.ICON, 22), T.AI, "mm"),
                    ("text", (r.x + 70, r.y + 26), title, f(T.BOLD, 17), T.TEXT, "lm"),
                    ("text", (r.x + 70, r.y + 50), typeset.fit(line, f(T.UI, 14), r.w - 82), f(T.UI, 14), T.MUTED,
                     "lm")]
        box = SELECTION_BOX
        ops += [("rrect", (LEFT.x + 12, box.y - 26, LEFT.right - 13, box.y - 26), 0, T.EDGE, None),
                ("text", (LEFT.x + 16, box.y - 12), "SELECTION", f(T.SEMI, 15), T.TOOL, "lm"),
                ("rrect", (box.x, box.y, box.right - 1, box.bottom - 1), 10, T.BG, T.EDGE)]
        if self.selection is None:
            ops.append(("text", (box.x + 12, box.y + 20), "Nothing selected", f(T.SEMI, 16), T.MUTED, "lm"))
            for i, line in enumerate(wrap("SELECT, then drag across the document or the board.", f(T.UI, 14),
                                          box.w - 24)[:3]):
                ops.append(("text", (box.x + 12, box.y + 44 + 20 * i), line, f(T.UI, 14), T.OFF, "lm"))
        r, on = USE_SELECTION, self.selection is not None
        ops += [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 10, T.TOOL if on else T.PANEL_2,
                 None if on else T.EDGE),
                ("text", (r.x + r.w // 2, r.y + r.h // 2), "Use Selection", f(T.SEMI, 17),
                 T.ON_TOOL if on else T.OFF, "mm")]

    def _centre(self, img: np.ndarray, ops: list) -> None:
        f = typeset.font
        c = CENTRE
        cx = c.x + c.w // 2
        if self.mode == "document":
            ops += [("rrect", (c.x, c.y, c.right - 1, c.bottom - 1), 16, T.PANEL, T.EDGE),
                    ("text", (cx, c.y + 190), T.GLYPH["document"], f(T.ICON, 72), T.MUTED, "mm"),
                    ("text", (cx, c.y + 270), "No document open", f(T.BOLD, 26), T.TEXT, "mm"),
                    ("text", (cx, c.y + 306), "PDF, Word, PowerPoint, text files and pictures", f(T.UI, 17), T.MUTED,
                     "mm"),
                    ("text", (cx, c.y + 340), "UPLOAD at the top right (phase 2)", f(T.UI, 15), T.OFF, "mm")]
            return
        typeset.draw(img, ops)                          # the board: its ruled lines go over the panel
        ops.clear()
        typeset.draw(img, [("rrect", (c.x, c.y, c.right - 1, c.bottom - 1), 16, T.BOARD, T.EDGE)])
        for y in range(c.y + 92, c.bottom - 20, 40):
            cv2.line(img, (c.x + 28, y), (c.right - 28, y), T.RULE, 1, cv2.LINE_AA)
        ops += [("text", (c.x + 28, c.y + 36), "Dictation board", f(T.BOLD, 22), T.TEXT, "lm"),
                ("text", (c.x + 28, c.y + 64), "VOICE: speak, and your words are written here (phase 4).",
                 f(T.UI, 15), T.MUTED, "lm")]

    def _right(self, ops: list) -> None:
        from ..learning.sheet import wrap
        f = typeset.font
        r = RIGHT
        ops += [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 16, T.PANEL, T.EDGE),
                ("text", (r.x + 16, r.y + 24), "AI RESULTS", f(T.SEMI, 15), T.AI, "lm")]
        if not self.results:
            cx = r.x + r.w // 2
            ops += [("text", (cx, r.y + 200), T.SPARK, f(T.SYMBOL, 54), T.AI, "mm"),
                    ("text", (cx, r.y + 256), "Results appear here", f(T.SEMI, 19), T.TEXT, "mm")]
            for i, line in enumerate(wrap("Select some content, then choose a tool on the left.", f(T.UI, 15),
                                          r.w - 48)):
                ops.append(("text", (cx, r.y + 288 + 21 * i), line, f(T.UI, 15), T.MUTED, "mm"))

    def _toolbar(self, ops: list) -> None:
        f = typeset.font
        for target in self.targets():
            name = target.name
            if name not in dict(TOOLS) and name not in ("switch", "voice"):
                continue
            r = target.rect
            active = name == self.tool
            fill = T.TOOL if active else T.TOOL_TINT if name == "switch" else T.PANEL_2
            outline = None if active else T.TOOL if name == "switch" else T.EDGE
            ink = T.ON_TOOL if active else T.TOOL if name == "switch" else T.TEXT
            ops += [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 14, fill, outline, 2 if name == "switch" else 1),
                    ("text", (r.x + r.w // 2, r.y + 26), target.glyph, f(T.ICON, 24), ink, "mm"),
                    ("text", (r.x + r.w // 2, r.y + 56), target.label, f(T.BOLD, 15), ink, "mm")]

    def static(self) -> np.ndarray:
        key = (self.mode, self.tool, self.selection is None, len(self.results))
        if self._static is not None and self._static[0] == key:
            return self._static[1]
        img = self.backdrop().copy()
        ops: list = []
        self._bar(ops)
        self._left(ops)
        self._centre(img, ops)
        self._right(ops)
        self._toolbar(ops)
        typeset.draw(img, ops)
        app_icons.paste(img, "studio", (20, 10, 64, 54))
        self._static = (key, img)
        self.redraws += 1
        return img

    def _notice(self, img: np.ndarray) -> None:
        from ..learning.sheet import wrap
        if not self.notice or self.now > self.notice_until:
            return
        f = typeset.font(T.SEMI, 16)
        lines = wrap(self.notice, f, CENTRE.w - 80)[:2]
        width = max(int(typeset.width(line, f)) for line in lines) + 36
        x0 = CENTRE.x + (CENTRE.w - width) // 2
        y1 = CENTRE.bottom - 18
        y0 = y1 - 20 - 24 * len(lines)
        typeset.draw(img, [("rrect", (x0, y0, x0 + width, y1), 14, T.TOAST, None)]
                     + [("text", (x0 + 18, y0 + 22 + 24 * i), line, f, T.TOAST_TEXT, "lm")
                        for i, line in enumerate(lines)])

    def frame(self, cursor=None, light=None) -> np.ndarray:
        img = self.static().copy()
        held = next((t for t in self.targets() if t.name == self.held), None)
        if held is not None and self.progress > 0.02:
            r = held.rect
            cv2.line(img, (r.x + 10, r.bottom - 5), (r.x + 10 + int((r.w - 20) * min(self.progress, 1.0)), r.bottom - 5),
                     T.TOOL, 4, cv2.LINE_AA)
        self._notice(img)
        if light is not None:
            from ..display.handlight import paint
            paint(img, light)
        if cursor is not None:
            c = (int(round(cursor[0])), int(round(cursor[1])))
            cv2.circle(img, c, CURSOR_RADIUS, (0, 0, 0), 5, cv2.LINE_AA)
            cv2.circle(img, c, CURSOR_RADIUS, T.TEXT, 3, cv2.LINE_AA)
        return img
