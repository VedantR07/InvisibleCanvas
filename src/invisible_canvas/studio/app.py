"""Document Studio's screen and what the hand does there (brain.md D107, phase 1: the application and its interface).
Pure: no camera, no window; `tools/studio.py` runs it inside the home screen's loop (or alone), with the home
screen's hand cursor and light, as Virtual Lab is run.

Laid out like a document app (the user: "make it look good, non-AI-generated, visible, attractive"):
- The top bar: its icon and name, which workspace is shown, OPEN FILE (the upload) and HOME (back to the home screen).
- Left, the AI tools as a plain list (Analyse, Summarise, Deep learning, Practice: an icon, a name, a line each), then
  the selection (a quote) and Use selection. Centre, the desk: a white page on it (the document), or an exercise-book
  page (the dictation board). Right, Results. At the bottom of the desk a floating toolbar: Select, Pen, Eraser (one
  active), Switch (document <-> dictation board), Voice.
- The hand: hold the cursor on a button (`toolbar.DWELL_S`, as every Invisible Canvas button): pressed once, then the
  cursor leaves it before it can be pressed again. The laptop: Esc HOME, Tab SWITCH, s / p / e the tools, v VOICE,
  u OPEN FILE, 1-4 the AI tools; a click on the projector's window presses as the hand does.
- Phase 1 builds the application and its interface: what comes in a later phase says so when it is pressed (the
  user's rule: nothing that does not work shown as working). The two workspaces are kept apart from the start:
  switching never clears either."""

from __future__ import annotations

from datetime import datetime

import cv2
import numpy as np

from ..canvas import app_icons, toolbar
from ..canvas import text as typeset
from ..learning.layout import Rect
from . import theme as T

TITLE = "Document Studio"
TAGLINE = "Upload documents, explore concepts and learn with AI."
W, H = 1280, 720
TOP = 60
LEFT = Rect(0, TOP, 252, H - TOP)                       # the AI tools: a sidebar
RIGHT = Rect(W - 288, TOP, 288, H - TOP)                # the results
CENTRE = Rect(LEFT.right, TOP, RIGHT.x - LEFT.right, H - TOP)   # the desk
PAGE_AREA = Rect(CENTRE.x + 24, TOP + 16, CENTRE.w - 48, 540)   # where the page lies (above the toolbar)
HOME = Rect(W - 132, 9, 120, 42)
UPLOAD = Rect(HOME.x - 150, 9, 140, 42)
BUTTON_W, BUTTON_H, BAR_PAD, DIVIDER = 120, 64, 6, 18
BAR_Y = H - BUTTON_H - BAR_PAD - 12
AI_TOOLS = (("analyse", "Analyse", "Main ideas, facts and terms"),
            ("summarise", "Summarise", "A short overview"),
            ("deep", "Deep learning", "The concept in depth"),
            ("practice", "Practice", "Questions to test yourself"))
TOOLS = (("select", "Select"), ("pen", "Pen"), ("eraser", "Eraser"))
ITEM_H, ITEM_GAP = 66, 6
NOTICE_S = 4.5
CURSOR_RADIUS = 38
MODES = {"document": "Document", "board": "Dictation board"}
LATER = {   # what a later phase brings, said when it is asked for now
    "upload": "Opening files comes in phase 2: PDF, then Word, PowerPoint, text files and pictures.",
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
    """Select, Pen, Eraser | Switch, Voice: one floating bar centred on the desk."""
    names = [n for n, _ in TOOLS] + ["switch", "voice"]
    width = BUTTON_W * 5 + 4 * 4 + DIVIDER
    x = CENTRE.x + (CENTRE.w - width) // 2
    out = []
    for k, name in enumerate(names):
        out.append((name, Rect(x, BAR_Y, BUTTON_W, BUTTON_H)))
        x += BUTTON_W + 4 + (DIVIDER if k == 2 else 0)
    return out


def bar_rect() -> Rect:
    rects = [r for _, r in toolbar_rects()]
    return Rect(rects[0].x - BAR_PAD, BAR_Y - BAR_PAD, rects[-1].right - rects[0].x + 2 * BAR_PAD,
                BUTTON_H + 2 * BAR_PAD)


def ai_rects() -> list[tuple[str, Rect]]:
    return [(cid, Rect(LEFT.x + 12, TOP + 50 + k * (ITEM_H + ITEM_GAP), LEFT.w - 24, ITEM_H))
            for k, (cid, _, _) in enumerate(AI_TOOLS)]


SELECTION_BOX = Rect(LEFT.x + 12, ai_rects()[-1][1].bottom + 46, LEFT.w - 24, 128)
USE_SELECTION = Rect(LEFT.x + 12, SELECTION_BOX.bottom + 12, LEFT.w - 24, 44)
SHEET_H = 500                                            # the empty document: an A4 sheet on the desk
SHEET = Rect(PAGE_AREA.x + (PAGE_AREA.w - int(SHEET_H / 1.414)) // 2, PAGE_AREA.y + 8, int(SHEET_H / 1.414), SHEET_H)
OPEN_BUTTON = Rect(SHEET.x + (SHEET.w - 170) // 2, SHEET.y + 318, 170, 48)
NOTEBOOK = Rect(PAGE_AREA.x, PAGE_AREA.y, PAGE_AREA.w, PAGE_AREA.h)


def _rounded_mask(shape, box, radius: int) -> np.ndarray:
    x0, y0, x1, y1 = box
    m = np.zeros(shape, np.uint8)
    cv2.rectangle(m, (x0 + radius, y0), (x1 - radius, y1), 255, -1)
    cv2.rectangle(m, (x0, y0 + radius), (x1, y1 - radius), 255, -1)
    for cx, cy in ((x0 + radius, y0 + radius), (x1 - radius, y0 + radius), (x0 + radius, y1 - radius),
                   (x1 - radius, y1 - radius)):
        cv2.circle(m, (cx, cy), radius, 255, -1, cv2.LINE_AA)
    return m


def soft_shadow(img: np.ndarray, box, radius: int = 8, drop: int = 6, blur: float = 10.0,
                strength: float = T.SHADOW) -> None:
    """A soft shadow under a rounded box (drawn before the box), in place."""
    x0, y0, x1, y1 = box
    mask = _rounded_mask(img.shape[:2], (x0, y0 + drop, x1, y1 + drop), radius).astype(np.float32) / 255.0
    mask = cv2.GaussianBlur(mask, (0, 0), blur)
    img[:] = (img.astype(np.float32) * (1.0 - strength * mask[..., None])).astype(np.uint8)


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
        self.redraws = 0

    # -- what is where ---------------------------------------------------------------------------------------------

    def targets(self) -> list[Target]:
        out = [Target("home", HOME, "Home", T.GLYPH["home"]), Target("upload", UPLOAD, "Open file", T.GLYPH["upload"])]
        out += [Target(f"ai:{cid}", r, next(t for c, t, _ in AI_TOOLS if c == cid), T.GLYPH[cid])
                for cid, r in ai_rects()]
        out.append(Target("use_selection", USE_SELECTION, "Use selection"))
        labels = dict(TOOLS) | {"switch": "Switch", "voice": "Voice"}
        out += [Target(name, r, labels[name], T.GLYPH[name]) for name, r in toolbar_rects()]
        if self.mode == "document" and self.workspaces["document"]["document"] is None:
            out.append(Target("upload", OPEN_BUTTON, "Open file", T.GLYPH["upload"]))   # on the empty page too
        return out

    def target_at(self, p) -> Target | None:
        return next((t for t in self.targets() if t.contains(p)), None)

    def hold_key(self, p):
        """What the hand is held on: a button's name and place (Open file is on the bar and on the empty page)."""
        t = self.target_at(p)
        return None if t is None else (t.name, t.rect.x, t.rect.y)

    def ignore_hand_at(self, p, t: float) -> None:
        """The hand that opened the app: nothing pressed under it until it moves off."""
        self.held = self.done = self.hold_key(p)
        self.held_since = t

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
        """The laptop: Esc HOME, Tab SWITCH, s / p / e the tools, v VOICE, u OPEN FILE, 1-4 the AI tools."""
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
        name = self.hold_key(p)
        if name != self.held:
            self.held, self.held_since = name, (t if name is not None else None)
            if name != self.done:
                self.done = None
        self.progress = 0.0 if self.held_since is None or self.done == self.held else (
            (t - self.held_since) / toolbar.DWELL_S)
        if self.held is not None and self.progress >= 1.0:
            self.done, self.progress = self.held, 0.0
            return self.press(self.held[0])
        return None

    # -- drawing -----------------------------------------------------------------------------------------------------

    def _bar(self, ops: list) -> None:
        f = typeset.font
        ops += [("rrect", (0, 0, W - 1, TOP - 1), 0, T.SURFACE, None),
                ("rrect", (0, TOP - 1, W - 1, TOP - 1), 0, T.EDGE, None),
                ("text", (66, TOP // 2), TITLE, f(T.SEMI, 22), T.TEXT, "lm")]
        x = int(66 + typeset.width(TITLE, f(T.SEMI, 22)) + 18)
        label = MODES[self.mode]
        lw = int(typeset.width(label, f(T.SEMI, 14)))
        ops += [("rrect", (x, TOP // 2 - 14, x + lw + 24, TOP // 2 + 14), 14, T.SURFACE_2, None),
                ("text", (x + 12, TOP // 2), label, f(T.SEMI, 14), T.MUTED, "lm")]
        r = UPLOAD
        ops += [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 10, T.ACCENT, None),
                ("text", (r.x + 26, r.y + r.h // 2), T.GLYPH["upload"], f(T.ICON, 17), T.ON_ACCENT, "mm"),
                ("text", (r.x + 46, r.y + r.h // 2), "Open file", f(T.SEMI, 16), T.ON_ACCENT, "lm")]
        r = HOME
        ops += [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 10, T.SURFACE, T.EDGE),
                ("text", (r.x + 30, r.y + r.h // 2), T.GLYPH["home"], f(T.ICON, 17), T.TEXT, "mm"),
                ("text", (r.x + 52, r.y + r.h // 2), "Home", f(T.SEMI, 16), T.TEXT, "lm")]

    def _left(self, ops: list) -> None:
        from ..learning.sheet import wrap
        f = typeset.font
        ops += [("rrect", (LEFT.x, LEFT.y, LEFT.right - 1, LEFT.bottom - 1), 0, T.SURFACE, None),
                ("rrect", (LEFT.right - 1, LEFT.y, LEFT.right - 1, LEFT.bottom - 1), 0, T.EDGE, None),
                ("text", (LEFT.x + 22, TOP + 28), "AI tools", f(T.SEMI, 15), T.MUTED, "lm")]
        for k, ((cid, title, line), (_, r)) in enumerate(zip(AI_TOOLS, ai_rects())):
            ops += [("text", (r.x + 24, r.y + r.h // 2), T.GLYPH[cid], f(T.ICON, 22), T.ACCENT, "mm"),
                    ("text", (r.x + 50, r.y + 22), title, f(T.SEMI, 17), T.TEXT, "lm"),
                    ("text", (r.x + 50, r.y + 45), typeset.fit(line, f(T.UI, 14), r.w - 58), f(T.UI, 14), T.MUTED,
                     "lm")]
            if k < len(AI_TOOLS) - 1:
                y = r.bottom + ITEM_GAP // 2
                ops.append(("rrect", (r.x + 50, y, r.right - 4, y), 0, T.SURFACE_2, None))
        box = SELECTION_BOX
        ops += [("rrect", (LEFT.x + 12, box.y - 30, LEFT.right - 13, box.y - 30), 0, T.EDGE, None),
                ("text", (LEFT.x + 22, box.y - 12), "Selection", f(T.SEMI, 15), T.MUTED, "lm"),
                ("rrect", (box.x, box.y, box.right - 1, box.bottom - 1), 10, T.SURFACE_2, None),
                ("rrect", (box.x, box.y + 10, box.x + 3, box.bottom - 11), 0, T.ACCENT, None)]
        if self.selection is None:
            ops.append(("text", (box.x + 16, box.y + 22), "Nothing selected yet", f(T.SEMI, 15), T.TEXT, "lm"))
            for i, line in enumerate(wrap("Choose Select below the page, then drag across the text you want.",
                                          f(T.UI, 14), box.w - 30)[:4]):
                ops.append(("text", (box.x + 16, box.y + 48 + 20 * i), line, f(T.UI, 14), T.MUTED, "lm"))
        r, on = USE_SELECTION, self.selection is not None
        ops += [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 10, T.ACCENT if on else T.SURFACE,
                 None if on else T.EDGE),
                ("text", (r.x + r.w // 2, r.y + r.h // 2), "Use selection", f(T.SEMI, 16),
                 T.ON_ACCENT if on else T.OFF, "mm")]

    def _desk(self, img: np.ndarray) -> None:
        """The desk and what lies on it: the empty sheet, or the exercise book."""
        from ..learning.sheet import wrap
        f = typeset.font
        img[CENTRE.y:CENTRE.bottom, CENTRE.x:CENTRE.right] = T.DESK
        if self.mode == "document":
            s = SHEET
            soft_shadow(img, (s.x, s.y, s.right, s.bottom), radius=4)
            ops = [("rrect", (s.x, s.y, s.right - 1, s.bottom - 1), 4, T.PAGE, None)]
            d = (s.x + 28, s.y + 28, s.right - 29, s.bottom - 29)
            typeset.draw(img, ops)
            for x in range(d[0], d[2], 14):             # a dashed frame: where the document will lie
                cv2.line(img, (x, d[1]), (min(x + 7, d[2]), d[1]), T.EDGE, 2)
                cv2.line(img, (x, d[3]), (min(x + 7, d[2]), d[3]), T.EDGE, 2)
            for y in range(d[1], d[3], 14):
                cv2.line(img, (d[0], y), (d[0], min(y + 7, d[3])), T.EDGE, 2)
                cv2.line(img, (d[2], y), (d[2], min(y + 7, d[3])), T.EDGE, 2)
            cx = s.x + s.w // 2
            r = OPEN_BUTTON
            ops = [("text", (cx, s.y + 172), T.GLYPH["document"], f(T.ICON, 54), T.MUTED, "mm"),
                   ("text", (cx, s.y + 246), "Open a document", f(T.SERIF, 25), T.TEXT, "mm"),
                   ("text", (cx, s.y + 280), "PDF, Word, PowerPoint, text or a picture", f(T.UI, 15), T.MUTED, "mm"),
                   ("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 10, T.ACCENT, None),
                   ("text", (r.x + 30, r.y + r.h // 2), T.GLYPH["upload"], f(T.ICON, 17), T.ON_ACCENT, "mm"),
                   ("text", (r.x + 52, r.y + r.h // 2), "Open file", f(T.SEMI, 17), T.ON_ACCENT, "lm")]
            typeset.draw(img, ops)
            return
        n = NOTEBOOK
        soft_shadow(img, (n.x, n.y, n.right, n.bottom), radius=4)
        typeset.draw(img, [("rrect", (n.x, n.y, n.right - 1, n.bottom - 1), 4, T.PAPER, None)])
        for y in range(n.y + 96, n.bottom - 12, 34):
            cv2.line(img, (n.x + 10, y), (n.right - 10, y), T.RULE, 1, cv2.LINE_AA)
        cv2.line(img, (n.x + 76, n.y), (n.x + 76, n.bottom - 1), T.MARGIN, 2, cv2.LINE_AA)
        today = datetime.now()
        date = f"{today.strftime('%A')} {today.day} {today.strftime('%B')}"
        ops = [("text", (n.x + 96, n.y + 40), "Dictation board", f(T.SERIF, 24), T.TEXT, "lm"),
               ("text", (n.right - 24, n.y + 42), date, f(T.UI, 15), T.MUTED, "rm")]
        for i, line in enumerate(wrap("Press Voice and speak: your words will be written on these lines.",
                                      f(T.ITALIC, 16), n.w - 130)[:2]):
            ops.append(("text", (n.x + 96, n.y + 96 + 34 * i - 9), line, f(T.ITALIC, 16), T.MUTED, "lm"))
        typeset.draw(img, ops)

    def _right(self, ops: list) -> None:
        from ..learning.sheet import wrap
        f = typeset.font
        r = RIGHT
        ops += [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 0, T.SURFACE, None),
                ("rrect", (r.x, r.y, r.x, r.bottom - 1), 0, T.EDGE, None),
                ("text", (r.x + 22, TOP + 28), "Results", f(T.SEMI, 15), T.MUTED, "lm")]
        if self.results:
            return
        ops.append(("text", (r.x + 22, TOP + 70), "Nothing here yet", f(T.SERIF, 22), T.TEXT, "lm"))
        y = TOP + 100
        for line in wrap("The AI's answers about what you select will appear here.", f(T.UI, 15), r.w - 44):
            ops.append(("text", (r.x + 22, y), line, f(T.UI, 15), T.MUTED, "lm"))
            y += 22
        y += 22
        steps = ("Select text in the document or on the board.",
                 "Choose Analyse, Summarise, Deep learning or Practice.",
                 "Read the answer here, and ask a follow-up.")
        for k, step in enumerate(steps, start=1):
            ops += [("rrect", (r.x + 22, y - 13, r.x + 48, y + 13), 13, T.ACCENT_TINT, None),
                    ("text", (r.x + 35, y), str(k), f(T.SEMI, 14), T.ACCENT, "mm")]
            for i, line in enumerate(wrap(step, f(T.UI, 15), r.w - 86)):
                ops.append(("text", (r.x + 60, y + 21 * i), line, f(T.UI, 15), T.TEXT, "lm"))
            y += 21 * len(wrap(step, f(T.UI, 15), r.w - 86)) + 22

    def _toolbar(self, img: np.ndarray) -> None:
        f = typeset.font
        b = bar_rect()
        soft_shadow(img, (b.x, b.y, b.right, b.bottom), radius=16, drop=5, blur=9, strength=0.22)
        ops = [("rrect", (b.x, b.y, b.right - 1, b.bottom - 1), 16, T.SURFACE, T.EDGE)]
        rects = dict(toolbar_rects())
        gap_x = rects["eraser"].right + 2 + DIVIDER // 2
        ops.append(("rrect", (gap_x, b.y + 14, gap_x, b.bottom - 15), 0, T.EDGE, None))
        labels = dict(TOOLS) | {"switch": "Switch", "voice": "Voice"}
        for name, r in rects.items():
            active = name == self.tool
            ink = T.ACCENT if active else T.TEXT
            if active:
                ops.append(("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 12, T.ACCENT_TINT, None))
            ops += [("text", (r.x + r.w // 2, r.y + 24), T.GLYPH[name], f(T.ICON, 22), ink, "mm"),
                    ("text", (r.x + r.w // 2, r.y + 50), labels[name], f(T.SEMI, 15), ink, "mm")]
        typeset.draw(img, ops)

    def static(self) -> np.ndarray:
        key = (self.mode, self.tool, self.selection is None, len(self.results),
               datetime.now().date() if self.mode == "board" else None)
        if self._static is not None and self._static[0] == key:
            return self._static[1]
        w, h = self.size
        img = np.full((h, w, 3), T.BG, np.uint8)
        self._desk(img)
        self._toolbar(img)
        ops: list = []
        self._bar(ops)
        self._left(ops)
        self._right(ops)
        typeset.draw(img, ops)
        app_icons.paste(img, "studio", (14, 8, 58, 52))
        self._static = (key, img)
        self.redraws += 1
        return img

    def _notice(self, img: np.ndarray) -> None:
        from ..learning.sheet import wrap
        if not self.notice or self.now > self.notice_until:
            return
        f = typeset.font(T.SEMI, 16)
        lines = wrap(self.notice, f, CENTRE.w - 120)[:2]
        width = max(int(typeset.width(line, f)) for line in lines) + 40
        x0 = CENTRE.x + (CENTRE.w - width) // 2
        y1 = bar_rect().y - 14
        y0 = y1 - 22 - 24 * len(lines)
        typeset.draw(img, [("rrect", (x0, y0, x0 + width, y1), 16, T.TOAST, None)]
                     + [("text", (x0 + 20, y0 + 23 + 24 * i), line, f, T.ON_ACCENT, "lm")
                        for i, line in enumerate(lines)])

    def frame(self, cursor=None, light=None) -> np.ndarray:
        img = self.static().copy()
        held = next((t for t in self.targets() if self.held is not None and t.name == self.held[0]
                     and (t.rect.x, t.rect.y) == self.held[1:]), None)
        if held is not None and self.progress > 0.02:
            r = held.rect
            cv2.line(img, (r.x + 10, r.bottom - 4), (r.x + 10 + int((r.w - 20) * min(self.progress, 1.0)), r.bottom - 4),
                     T.ACCENT, 4, cv2.LINE_AA)
        self._notice(img)
        if light is not None:
            from ..display.handlight import paint
            paint(img, light)
        if cursor is not None:
            c = (int(round(cursor[0])), int(round(cursor[1])))
            cv2.circle(img, c, CURSOR_RADIUS, T.TEXT, 5, cv2.LINE_AA)
            cv2.circle(img, c, CURSOR_RADIUS, (255, 255, 255), 3, cv2.LINE_AA)
        return img
