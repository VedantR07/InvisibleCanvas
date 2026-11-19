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
  switching never clears either.
- Phase 2, documents: OPEN FILE asks the runner for the laptop's Open dialog (`want_file`; `chooser`), then the file
  opens in the background (`documents.Loader`: a card says what is happening, or why it failed); the pages lie on
  the desk one under the other (`viewer.DocView`): two fingers apart (a V) over them scroll (and pan when zoomed in),
  the page bar above them: previous / next page, the page number, zoom out / in, fit width, Documents (the files
  opened this session: switch between them, each keeps its page and zoom). Keys: PgUp / PgDn, the arrows, Home /
  End, + / - zoom, f fit width, o OPEN FILE, d Documents. The sidebar's foot says whether the text can be selected
  (the file's own, or read by OCR).
- Phase 4, the dictation board: VOICE opens the board (the document is kept) and listens (`dictation.Dictation`: voice
  writing's own offline recognizer); what is said is written on the notebook's lines as it is recognised (`board.Board`),
  voice writing's commands edit it ("new line", "delete last word", "I mean ...", "scratch that", "undo"...). The bar
  over the notebook: the state (Listening, Processing, Transcription complete, Paused, Microphone unavailable,
  Recognition error), Start / Stop, Pause / Resume, Undo, Redo, Clear (pressed twice). PEN and ERASER write on the
  board, and on a document's pages as notes kept apart from the file (each page's own strokes, in its units, so they
  stay on the same words at any zoom; Undo on the page bar); the eraser takes only such ink, never the document.
  The hand writes with the pointing finger as in Invisible Canvas (D46, the interaction engine's strokes: `handle`).
  SELECT on the board selects dictated words as on a page; the AI tools read them, or the whole board (with a picture
  of it when there is handwriting). SWITCH keeps both workspaces as they were (dictation stops when the board is left).
  Keys: z / y undo / redo, v VOICE."""

from __future__ import annotations

import math
import os
import threading
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from ..canvas import app_icons, toolbar
from ..canvas import text as typeset
from ..canvas.model import Canvas, Stroke
from ..canvas.render import draw_stroke
from ..learning.layout import Rect
from . import board as B
from . import documents as docs
from . import theme as T
from .viewer import ZOOMS, DocView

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
SELECT_TIP = "Hold one finger still on a word to select its sentence; hold again to take the whole paragraph."
TOOL_TIP = {
    "pen": {"document": "Point one finger to write notes on the page (kept apart from the file). Pen again: "
                        "colours, highlighter.",
            "board": "Point one finger to write on the board. Press Pen again for colours and the highlighter."},
    "eraser": {"document": "Point one finger over your notes to rub them out; the document itself is never touched.",
               "board": "Point one finger over your writing to rub it out; the dictated text stays."},
}
DOC_PEN_PX = 3.0                       # a note's line on a document page (at the zoom it was written at)
# phase 5: the pen's inks (Pen pressed again: the palette over it); a highlighter is wide and see-through
INKS = (("red", "Red", T.RED_PEN), ("blue", "Blue", T.BALLPOINT), ("green", "Green", T.GREEN_PEN),
        ("black", "Black", T.BLACK_PEN), ("highlight", "Highlighter", T.HIGHLIGHTER))
HIGHLIGHTER_PX = 16.0
SWATCH_W, SWATCH_H, SWATCH_GAP = 56, 48, 6
DRAG_MIN_PX = 24.0                     # a pointing drag with Select this long selects the words along it
ERASER_PX = 26.0
CLEAR_CONFIRM_S = 5.0                  # Clear on the board: pressed again within this long
VOICE_CONFIRM_S = 6.0                  # "clear current line", said again within this long (as voice writing, D75)
SELECT_HOLD_S, SELECT_RADIUS, REARM_PX = 0.8, 16.0, 40.0     # as Virtual Lab's (D104)
HIGHLIGHT = (90, 225, 255)                                     # BGR: a highlighter's yellow
HIGHLIGHT_ALPHA = 0.8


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
USE_SELECTION = Rect(LEFT.x + 12, SELECTION_BOX.bottom + 12, (LEFT.w - 32) // 2, 44)
WHOLE_DOC = Rect(USE_SELECTION.right + 8, USE_SELECTION.y, USE_SELECTION.w, 44)
# phase 3: the results panel: the Cloud AI switch, the earlier / later result, scroll, Copy; the answer under them
CLOUD = Rect(W - 132, TOP + 7, 120, 42)                        # the switch's touch area (the hand: at least 42 px)
RES_NAV_Y, RES_BTN = TOP + 54, 44
# phase 5: the question box at the foot of the results: what it is about, the box (typed on the laptop), the mic
ASK_BOX = Rect(RIGHT.x + 12, H - 60, RIGHT.w - 82, 48)
ASK_MIC = Rect(ASK_BOX.right + 6, H - 60, 52, 48)
ASK_ABOUT_Y = H - 76
RESULTS_VIEW = Rect(RIGHT.x + 16, TOP + 106, RIGHT.w - 30, (H - 94) - (TOP + 106))
QUESTION_MAX = 300                     # characters of a typed question
VOICE_QUESTION_S = 12.0                # asking by voice: nothing heard in this long, it stops
CTX_W, CTX_H = 112, 42
SHEET_H = 500                                            # the empty document: an A4 sheet on the desk
SHEET = Rect(PAGE_AREA.x + (PAGE_AREA.w - int(SHEET_H / 1.414)) // 2, PAGE_AREA.y + 8, int(SHEET_H / 1.414), SHEET_H)
OPEN_BUTTON = Rect(SHEET.x + (SHEET.w - 170) // 2, SHEET.y + 318, 170, 48)
# phase 5: with recent documents the empty page lists them under a raised Open file
OPEN_BUTTON_UP = Rect(OPEN_BUTTON.x, SHEET.y + 216, OPEN_BUTTON.w, OPEN_BUTTON.h)
RECENT_Y, RECENT_ROW, RECENT_SHOWN = SHEET.y + 330, 46, 3
RECENT_CLEAR = Rect(SHEET.right - 36 - 132, SHEET.y + 279, 132, 42)
# phase 2: the page bar over the desk, the pages under it (above the toolbar), the cards, the Documents list
PAGE_BAR_Y, PAGE_BAR_H, ICON_W = TOP + 10, 46, 58
VIEWPORT = Rect(CENTRE.x, TOP + 64, CENTRE.w, BAR_Y - 6 - 8 - (TOP + 64))
# phase 4: the dictation board: its bar where the page bar is, the notebook page under it; the text and the hand's
# writing in TEXT_AREA (right of the red margin, under the heading), lines LINE_H apart on the ruled lines
NOTEBOOK = Rect(CENTRE.x + 24, VIEWPORT.y, CENTRE.w - 48, VIEWPORT.h)
TEXT_AREA = Rect(NOTEBOOK.x + 60, NOTEBOOK.y + 54, NOTEBOOK.w - 66, NOTEBOOK.h - 60)
MARGIN_X = NOTEBOOK.x + 48
CARD = Rect(CENTRE.x + 110, TOP + 150, CENTRE.w - 220, 236)
RETRY = Rect(CARD.x + (CARD.w - 220) // 2, CARD.bottom - 66, 220, 46)
DOC_ROW_H, DOC_ROWS = 50, 6
SCROLL_GAIN = 1.5                     # the page moves this much for the hand's movement (as the browser on the wall)
DEAD_PX = 6.0
MOVES = {0x220000: ("scroll", 1), 0x210000: ("scroll", -1), 0x280000: ("scroll", 60), 0x260000: ("scroll", -60),
         0x270000: ("pan", 60), 0x250000: ("pan", -60), 0x240000: ("end", -1), 0x230000: ("end", 1)}
# ... PgDn, PgUp (a screen less a tenth), down, up, right, left (60 px), Home, End (the first / last page)
EXTRA_GLYPH = {"prev": "", "next": "", "zoom_out": "", "zoom_in": "", "fit": "",
               "docs": "", "error": "", "check": ""}
BAR_GLYPH = {"page:prev": EXTRA_GLYPH["prev"], "page:next": EXTRA_GLYPH["next"], "zoom:out": EXTRA_GLYPH["zoom_out"],
             "zoom:in": EXTRA_GLYPH["zoom_in"], "zoom:fit": EXTRA_GLYPH["fit"], "docs": EXTRA_GLYPH["docs"],
             "notes:undo": T.GLYPH["undo"], "find": "\ue721"}
# phase 5: Find: the bar under the page bar while a word is looked for
FIND_W = (300, 104, 52, 52, 52)                          # the box, the count, previous, next, close
FIND_Y, FIND_H = VIEWPORT.y + 8, 44
FIND_MAX = 500                                           # matches kept
FIND_COLOUR = (60, 160, 255)                             # BGR: orange


def _bar_parts(parts) -> list[tuple[str, Rect, str]]:
    width = sum(w for _, w, _ in parts) + 12
    x = CENTRE.x + (CENTRE.w - width) // 2 + 6
    out = []
    for name, w, label in parts:
        out.append((name, Rect(x, PAGE_BAR_Y, w, PAGE_BAR_H), label))
        x += w
    return out


def page_bar() -> list[tuple[str, Rect, str]]:
    """(name, rect, label) of the page bar's parts: a label ("label") is not pressed. Phase 4: Undo for the notes
    written on the document."""
    return _bar_parts([("page:prev", ICON_W, ""), ("label", 120, ""), ("page:next", ICON_W, ""), ("gap", 12, ""),
                       ("zoom:out", ICON_W, ""), ("zoom:in", ICON_W, ""), ("zoom:fit", ICON_W, ""),
                       ("gap", 12, ""), ("docs", 120, "Documents"), ("find", 88, "Find"), ("gap", 12, ""),
                       ("notes:undo", ICON_W, "")])


def find_bar() -> list[tuple[str, Rect]]:
    """Phase 5: the find bar's parts: the box (typed on the laptop), the count (not pressed), previous, next, close."""
    names = ("find:type", "find:count", "find:prev", "find:next", "find:close")
    width = sum(FIND_W) + 4 * 4
    x = CENTRE.x + (CENTRE.w - width) // 2
    out = []
    for name, w in zip(names, FIND_W):
        out.append((name, Rect(x, FIND_Y, w, FIND_H)))
        x += w + 4
    return out


def board_bar() -> list[tuple[str, Rect, str]]:
    """Phase 4: the dictation board's bar: the state ("state", not pressed), Start / Stop, Pause / Resume, Undo, Redo,
    Clear."""
    return _bar_parts([("state", 240, ""), ("dict:toggle", 100, ""), ("dict:pause", 116, ""), ("gap", 12, ""),
                       ("board:undo", ICON_W, ""), ("board:redo", ICON_W, ""), ("gap", 12, ""),
                       ("board:clear", 96, "Clear")])


def bar_box(parts) -> Rect:
    return Rect(parts[0][1].x - 6, PAGE_BAR_Y - 4, parts[-1][1].right - parts[0][1].x + 12, PAGE_BAR_H + 8)


def page_bar_rect() -> Rect:
    return bar_box(page_bar())


def _recent_line(rec: dict) -> str:
    """A recent document's second line: its kind, pages and when it was last opened."""
    when = ""
    try:
        t = datetime.fromtimestamp(float(rec.get("opened", 0)))
        when = t.strftime("%H:%M") if t.date() == datetime.now().date() else f"{t.day} {t.strftime('%b')}"
    except (TypeError, ValueError, OSError):
        pass
    pages = rec.get("pages")
    parts = [str(rec.get("kind", "")), f"{pages} page{'s' if pages != 1 else ''}" if pages else "", when]
    return " · ".join(x for x in parts if x)


def rgb_red():
    from ..style import rgb
    return rgb(200, 52, 52)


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


class _PageMap:
    """`draw_stroke`'s view for a note on a document page: page units -> viewport px at the current zoom."""

    def __init__(self, view: DocView, page: int):
        pw, ph = view.document.size(page)
        self.sx, self.sy = view.page_width / pw, view.heights()[page] / ph
        self.left, self.top = view.page_left(), view.tops()[page] - view.scroll
        self.scale = self.sx

    def to_wall(self, a):
        return a * np.array([self.sx, self.sy]) + np.array([self.left, self.top])


class DocumentStudio:
    def __init__(self, size, root, chooser=None, opener=docs.open_document, ai=None, clipboard=None, voice=None,
                 session=None):
        self.mode = "document"
        self._whole = {"document": False, "board": False}   # the AI tools on the whole document / board
        self.size = (int(size[0]), int(size[1]))
        self.root = root
        self.data_dir = Path(root) / "data" / "studio"
        self.chooser = chooser                          # () -> a Path or None: the laptop's Open dialog (the runner's)
        self.opener = opener
        self.want_file = False                          # OPEN FILE pressed: the runner opens the dialog
        self.loader: docs.Loader | None = None          # the file being opened
        self.loaders: dict[int, docs.Loader] = {}       # each opened document's loader (it reads the words after)
        self.error = ""                                 # why the last file could not be opened
        self.opened: list[docs.Document] = []           # this session's documents, the latest first
        self.views: dict[int, DocView] = {}             # each document's page, scroll and zoom
        self.docs_open = False                          # the Documents list shown
        self._v = None                                  # the V on the pages: where it was
        self.tool = "select"
        self.selection = None                           # phase 3: a selection.Selection
        self.results: list = []                         # phase 3: the AI's answers this session (results.Result)
        self.ai = ai                                    # phase 3: a studio.ai.StudioAI (the runner's; tests: a stand-in)
        self.clipboard = clipboard                      # (text) -> None: Copy (the runner's: the laptop's clipboard)
        self.cloud = False                              # the Cloud AI switch (the user's choice: off, local AI first)
        self.shown_result = -1                          # which result the panel shows
        self.result_scroll = 0.0
        self._result_cache: tuple | None = None
        self._layouts: dict = {}                        # (document, page) -> selection.Layout
        self.area_start = None                          # (page, x, y): an area's first corner
        self._hold = {"anchor": None, "since": 0.0, "fired": None}
        self.select_progress = 0.0
        self._rv = None                                 # the V on the results: where it was
        # phase 4: the dictation board, dictation, the hand's writing (the board's, and notes on documents)
        self.board = B.Board((TEXT_AREA.x, TEXT_AREA.y, TEXT_AREA.right, TEXT_AREA.bottom))
        self.board_sel = None                           # a selection of dictated words (studio.selection)
        self.voice = voice                              # a dictation.Dictation (the runner's), or None: no voice
        self.voice_log: list[dict] = []                 # every utterance and what it did
        self._seen: set[int] = set()                    # utterance numbers already used
        self._voice_confirm = None                      # "clear current line" said once: until when it counts
        self._clear_until = 0.0                         # Clear pressed once: until when pressing again clears
        self.notes: dict[int, dict[int, Canvas]] = {}   # id(document) -> page -> its notes (page units)
        self.notes_undo: dict[int, list] = {}           # id(document) -> [(page, the strokes before)]
        self.notes_redo: dict[int, list] = {}
        self.inking = None                              # the pen or eraser under way: {"where", "page", ...}
        self.ink = {"document": "red", "board": "blue"}  # phase 5: each workspace's pen
        self.palette_open = False
        self.dragging = None                            # phase 5: a pointing drag selecting words
        self.find = None                                # phase 5: {"query", "matches": [(page, a, b)], "at", "typing"}
        self.blocked = False                            # the stroke reached a button / left its place: until a lift
        self._bv = None                                 # the V on the board: where it was
        self._board_cache: tuple | None = None
        # each workspace's own state, never cleared by SWITCH (phase 2: the document's page and scroll, kept in its
        # DocView; phase 4: the board's text and ink, its scroll, its selection)
        self.workspaces = {"document": {"document": None, "page": 0, "scroll": 0.0}, "board": {"board": self.board}}
        # phase 5: questions: typed on the laptop or said; about the answer on show, or the content when it changed
        self.typing_question = False
        self.question = ""
        self.voice_question = None                      # {"since", "opened"}: the next utterance is a question
        self.ask_about = "content"                      # "result": the answer on show; "content": what is selected
        self._ask_sig = None
        self.notice, self.notice_until = "", 0.0
        self.held, self.held_since, self.done = None, None, None
        self.progress = 0.0
        self.now = 0.0
        self.log: list[str] = []
        self._static: tuple | None = None
        self.redraws = 0
        # phase 5: the session kept on the laptop (`session.Session`, the runner's; None: nothing kept)
        self.session = session
        self.recent: list[dict] = []                    # recent documents, the latest first (session records)
        self._save_sig, self._saved_t = None, float("-inf")
        self._clear_session_until = 0.0
        if session is not None:
            self._restore_session(session.load())

    # -- what is where ---------------------------------------------------------------------------------------------

    def targets(self) -> list[Target]:
        out = [Target("home", HOME, "Home", T.GLYPH["home"]), Target("upload", UPLOAD, "Open file", T.GLYPH["upload"])]
        out += [Target(f"ai:{cid}", r, next(t for c, t, _ in AI_TOOLS if c == cid), T.GLYPH[cid])
                for cid, r in ai_rects()]
        out += [Target("use_selection", USE_SELECTION, "Use selection"),
                Target("whole", WHOLE_DOC, "Whole board" if self.mode == "board" else "Whole document"),
                Target("cloud", CLOUD, "Cloud AI")]
        labels = dict(TOOLS) | {"switch": "Switch", "voice": "Voice"}
        out += [Target(name, r, labels[name], T.GLYPH[name]) for name, r in toolbar_rects()]
        out = self.result_targets() + [Target("ask:type", ASK_BOX, "Ask"), Target("ask:voice", ASK_MIC, "Ask by voice")] + out
        if self.palette_open:
            out = self.palette_targets() + out
        if self.mode != "document":
            return self.ctx_targets() + self.board_targets() + out
        out = self.ctx_targets() + out
        if self.document is not None and self.loading is None and not self.error:
            if self.find is not None:
                out = [Target(name, r) for name, r in find_bar() if name != "find:count"] + out
            if self.docs_open:
                out = self.doc_rows() + out                # the list over everything under it
            out += [Target(name, r, label, BAR_GLYPH[name]) for name, r, label in page_bar() if name in BAR_GLYPH]
        elif self.error:
            retry, back = self.error_buttons()
            out.append(Target("upload", retry, "Open another file", T.GLYPH["upload"]))
            if back is not None:
                out.append(Target("error:back", back, "Back"))
        elif self.loading is None:
            out.append(Target("upload", self.open_button(), "Open file", T.GLYPH["upload"]))   # on the empty page too
            out += self.recent_targets()
        return out

    def palette_targets(self) -> list[Target]:
        """Phase 5: the pen's inks, over the toolbar above Pen."""
        pen = dict(toolbar_rects())["pen"]
        width = len(INKS) * (SWATCH_W + SWATCH_GAP) - SWATCH_GAP
        x = pen.x + pen.w // 2 - width // 2
        y = BAR_Y - BAR_PAD - 14 - SWATCH_H
        return [Target(f"ink:{key}", Rect(x + k * (SWATCH_W + SWATCH_GAP), y, SWATCH_W, SWATCH_H), label)
                for k, (key, label, _) in enumerate(INKS)]

    def board_targets(self) -> list[Target]:
        """Phase 4: the board's bar, and the scroll column's arrows while the text is longer than the page."""
        out = [Target(name, r, label) for name, r, label in board_bar() if name not in ("state", "gap")]
        if self.board.column_shown():
            for name, (x0, y0, x1, y1) in (("board:up", self.board.layout.up), ("board:down", self.board.layout.down)):
                out.append(Target(name, Rect(x0, y0, x1 - x0, y1 - y0)))
        return out

    @property
    def whole(self) -> bool:
        """The AI tools on the whole document (document mode) or the whole board (the board): each its own."""
        return self._whole[self.mode]

    @whole.setter
    def whole(self, value: bool) -> None:
        self._whole[self.mode] = bool(value)

    @property
    def current_selection(self):
        """The selection of the workspace shown: the document's, or the board's while its words are unchanged."""
        if self.mode == "document":
            return self.selection
        if self.board_sel is not None and not self.board.valid(self.board_sel):
            self.board_sel = None                       # the words it selected were edited away
        return self.board_sel

    # -- phase 3: the results panel's and the selection's buttons ----------------------------------------------------

    @property
    def result(self):
        return self.results[self.shown_result] if 0 <= self.shown_result < len(self.results) else None

    def nav_rects(self) -> list[tuple[str, Rect, str]]:
        x, out = RIGHT.x + 16, []
        for name, glyph in (("res:prev", EXTRA_GLYPH["prev"]), ("res:next", EXTRA_GLYPH["next"]),
                            ("res:up", ""), ("res:down", "")):
            out.append((name, Rect(x, RES_NAV_Y, RES_BTN, 42), glyph))
            x += RES_BTN + 4
        out.append(("res:copy", Rect(RIGHT.right - 12 - 66, RES_NAV_Y, 66, 42), ""))
        return out

    def _result_items(self):
        """The shown result laid out (cached until it changes)."""
        from .results import layout
        r = self.result
        working = [t for t in r.turns if t.status == "working"]
        key = (id(r), r.version, r.status, int(self.now - r.started) if r.status == "working" else 0,
               int(time.perf_counter() - working[-1].started) if working else 0)
        if self._result_cache is None or self._result_cache[0] != key:
            self._result_cache = (key, *layout(r, RESULTS_VIEW.w))
        return self._result_cache[1], self._result_cache[2]

    def result_targets(self) -> list[Target]:
        r = self.result
        if r is None:
            return []
        out = [Target(name, rect, "", glyph) for name, rect, glyph in self.nav_rects()]
        items, _ = self._result_items()
        for it in items:
            if it[0] != "target":
                continue
            _, name, x0, y0, x1, y1, label, _ = it
            top = RESULTS_VIEW.y + y0 - self.result_scroll
            bottom = RESULTS_VIEW.y + y1 - self.result_scroll
            if top >= RESULTS_VIEW.y - 2 and bottom <= RESULTS_VIEW.bottom + 2:   # wholly in view only
                out.append(Target(name, Rect(RESULTS_VIEW.x + x0, int(top), x1 - x0, y1 - y0), label))
        return out

    def ctx_targets(self) -> list[Target]:
        """Beside a selection in view: Analyse, Summarise, Clear (the prompt's contextual toolbar); on the board also
        Delete (the selected words)."""
        r = self._selection_box_on_screen()
        if r is None:
            return []
        items = [("ctx:analyse", "Analyse"), ("ctx:summarise", "Summarise"), ("ctx:clear", "Clear")]
        area = VIEWPORT
        if self.mode == "board":
            items.insert(2, ("ctx:delete", "Delete"))
            area = NOTEBOOK
        x0, y0, x1, y1 = r
        y = y1 + 8 if y1 + 8 + CTX_H <= area.bottom else y0 - 8 - CTX_H
        if y < area.y:
            return []
        width = len(items) * (CTX_W + 4) - 4
        x = int(min(max(x0, area.x + 8), area.right - 8 - width))
        return [Target(name, Rect(x + k * (CTX_W + 4), int(y), CTX_W, CTX_H), label)
                for k, (name, label) in enumerate(items)]

    def _selection_box_on_screen(self):
        if self.mode == "board":
            sel = self.current_selection
            if sel is None:
                return None
            a = TEXT_AREA
            rects = [b for b in self.board.selection_boxes(sel) if b[3] > a.y and b[1] < a.bottom]
            if not rects:
                return None
            return (min(b[0] for b in rects), max(min(b[1] for b in rects), a.y),
                    max(b[2] for b in rects), min(max(b[3] for b in rects), a.bottom))
        sel, view = self.selection, self.view
        if sel is None or view is None or self.loading is not None or self.error or self.docs_open:
            return None
        if self.document is None or sel.document != self.document.name:
            return None
        from .selection import boxes
        rects = [view.to_viewport(sel.page, b) for b in boxes(sel, self.page_layout(sel.page))]
        if not rects:
            return None
        x0 = min(r[0] for r in rects) + VIEWPORT.x
        y0 = min(r[1] for r in rects) + VIEWPORT.y
        x1 = max(r[2] for r in rects) + VIEWPORT.x
        y1 = max(r[3] for r in rects) + VIEWPORT.y
        if y1 < VIEWPORT.y or y0 > VIEWPORT.bottom:
            return None
        return x0, max(y0, VIEWPORT.y), x1, min(y1, VIEWPORT.bottom)

    def error_buttons(self):
        """Open another file, and (a document already open) Back to it, side by side under the error."""
        if self.document is None:
            return RETRY, None
        y = RETRY.y
        return Rect(CARD.x + CARD.w // 2 - 234, y, 220, 46), Rect(CARD.x + CARD.w // 2 + 14, y, 220, 46)

    def doc_rows(self) -> list[Target]:
        """The Documents list: this session's files (the latest first), then Open another file."""
        anchor = next(r for name, r, _ in page_bar() if name == "docs")
        x1 = anchor.right
        x0 = x1 - 340
        rows = [Target(f"doc:{k}", Rect(x0, anchor.bottom + 10 + k * DOC_ROW_H, 340, DOC_ROW_H), d.name)
                for k, d in enumerate(self.opened[:DOC_ROWS])]
        from .session import doc_key
        open_keys = {doc_key(d.path) for d in self.opened}
        for k, rec in enumerate(self.recent):              # phase 5: recent documents not open now
            if len(rows) >= DOC_ROWS:
                break
            if doc_key(rec["path"]) not in open_keys:
                rows.append(Target(f"recent:{k}", Rect(x0, anchor.bottom + 10 + len(rows) * DOC_ROW_H, 340, DOC_ROW_H),
                                   rec.get("name", "")))
        y = anchor.bottom + 10 + len(rows) * DOC_ROW_H
        rows.append(Target("doc:open", Rect(x0, y, 340, DOC_ROW_H), "Open another file", T.GLYPH["upload"]))
        if self.session is not None:
            rows.append(Target("session:clear", Rect(x0, y + DOC_ROW_H, 340, DOC_ROW_H), "Clear session"))
        return rows

    # -- the document ------------------------------------------------------------------------------------------------

    @property
    def document(self):
        return self.workspaces["document"]["document"]

    @property
    def loading(self):
        """The file being opened, until its result is taken (`_poll_loader`): finished between two looks within one
        frame, it left the desk blank for that frame."""
        return self.loader

    @property
    def view(self) -> DocView | None:
        d = self.document
        return None if d is None else self.views.get(id(d))

    def open_path(self, path) -> None:
        """Open a chosen file in the background (one already opened this session: shown again)."""
        path = Path(path)
        key = os.path.normcase(os.path.abspath(path))
        for d in self.opened:
            if os.path.normcase(os.path.abspath(d.path)) == key:
                self.show(d)
                self.say(f"{d.name} is open again.")
                return
        self.error = ""
        self.loader = docs.Loader(path, self.data_dir, self.opener)
        self.log.append(f"open:{path.name}")

    def show(self, d) -> None:
        if id(d) not in self.views:
            self.views[id(d)] = DocView(d, (VIEWPORT.w, VIEWPORT.h))
        if d in self.opened:
            self.opened.remove(d)
        self.opened.insert(0, d)
        self.workspaces["document"]["document"] = d
        self.error, self.docs_open = "", False
        self._remember(d)

    def _poll_loader(self) -> None:
        loader = self.loader
        if loader is None or loader.state == "loading":
            return
        self.loader = None
        if loader.state == "failed":
            self.error = loader.error
            self.log.append("failed")
            return
        d = loader.document
        self.loaders[id(d)] = loader
        from .session import doc_key
        old = next((r for r in self.recent if doc_key(r["path"]) == doc_key(d.path)), None)
        old = None if old is None else dict(old)
        self.show(d)
        self.log.append(f"opened:{d.name}")
        if old is not None:
            self._restore_doc(d, old)

    def choose_file(self) -> None:
        """The runner calls this after showing a frame that says to look at the laptop: the Open dialog."""
        self.want_file = False
        path = self.chooser() if self.chooser is not None else None
        if path is None:
            self.say("No file chosen.")
            return
        self.open_path(path)

    # -- phase 3: selecting ---------------------------------------------------------------------------------------

    def page_layout(self, page: int):
        from .selection import layout
        key = (id(self.document), page)
        if key not in self._layouts:
            self._layouts[key] = layout(self.document.text(page).words)
        return self._layouts[key]

    def select_at(self, vx: float, vy: float) -> None:
        """A hold on the pages (viewport px): a sentence, a paragraph, a longer range, or an area's corner."""
        from . import selection as S
        view, d = self.view, self.document
        hit = view.page_at(vx, vy)
        if hit is None:
            return
        page, px, py = hit
        lay = self.page_layout(page)
        if self.area_start is not None:
            p0, ax, ay = self.area_start
            self.area_start = None
            if p0 == page and abs(px - ax) > 4 and abs(py - ay) > 4:
                sel = S.area_selection(lay, d.name, page, (ax, ay, px, py))
                sel.png = self._area_png(page, sel.area)
                self.selection, self.whole = sel, False
                self.log.append("select:area")
                self.say("Area selected" + (": its words and its picture." if sel.text else ": its picture."))
                return
        units_per_px = d.size(page)[0] / view.page_width
        i = lay.word_at(px, py, slack=10 * units_per_px)
        if i is None:
            self.area_start = (page, px, py)
            self.say("One corner of an area: now hold still on the opposite corner.")
            return
        sel = self.selection
        if sel is not None and sel.unit != "area" and sel.document == d.name and sel.page == page:
            self.selection = S.grow(sel, lay, i)
        else:
            self.selection = S.select_unit(lay, d.name, page, i)
        self.whole = False
        self.log.append(f"select:{self.selection.unit}")

    def _area_png(self, page: int, area) -> bytes | None:
        d = self.document
        width = 1600
        img = d.render(page, width)
        s = width / d.size(page)[0]
        x0, y0, x1, y1 = (int(round(v * s)) for v in area)
        crop = img[max(0, y0):max(0, y1), max(0, x0):max(0, x1)]
        if crop.size == 0:
            return None
        ok, buf = cv2.imencode(".png", crop)
        return buf.tobytes() if ok else None

    def _hold_on_pages(self, t: float, p) -> None:
        """One finger held still on the pages with SELECT (`SELECT_HOLD_S` within `SELECT_RADIUS`)."""
        h = self._hold
        self.select_progress = 0.0
        if p is None:
            h["anchor"], h["fired"] = None, None
            return
        if h["fired"] is not None:
            if math.dist(p, h["fired"]) <= REARM_PX:
                return
            h["fired"] = None
        if h["anchor"] is None or math.dist(p, h["anchor"]) > SELECT_RADIUS:
            h["anchor"], h["since"] = p, t
        self.select_progress = (t - h["since"]) / SELECT_HOLD_S
        if self.select_progress >= 1.0:
            h["fired"], h["anchor"], self.select_progress = p, None, 0.0
            if self.mode == "board":
                self.select_on_board(p)
            else:
                self.select_at(p[0] - VIEWPORT.x, p[1] - VIEWPORT.y)

    def select_on_board(self, p) -> None:
        """Phase 4: a hold on the board's dictated words: a sentence, again the paragraph, elsewhere a range."""
        sel = self.board.select_at(p, self.current_selection)
        if sel is None:
            self.say("Hold on a dictated word to select its sentence.")
            return
        self.board_sel, self.whole = sel, False
        self.log.append(f"board:select:{sel.unit}")

    # -- phase 3: the AI ---------------------------------------------------------------------------------------------

    def content_for_ai(self):
        """(text, picture, source) the AI tools read: the whole document, the selection, else the page shown. On the
        board: the selected words, else the whole board (with its picture when the hand wrote on it: the handwriting
        is only in the picture)."""
        if self.mode == "board":
            b = self.board
            if not b.has_content:
                return None
            sel = self.current_selection
            if sel is not None and not self.whole:
                return sel.text, None, f"{B.NAME} (the selected words)"
            png = b.picture() if b.ink.strokes else None
            return b.plain_text(), png, f"{B.NAME} (the whole board{', with handwriting' if png else ''})"
        d = self.document
        if d is None or self.view is None:
            return None
        if self.whole:
            loader = self.loaders.get(id(d))
            done = loader.text_done if loader is not None else d.count
            text = "\n\n".join(self.page_layout(i).text(0, len(self.page_layout(i).words) - 1)
                               for i in range(done) if self.page_layout(i).words)
            more = "" if done == d.count else f", pages 1-{done} read so far"
            return text, None, f"{d.name} (the whole document{more})"
        sel = self.selection
        if sel is not None and sel.document == d.name:
            return sel.text, sel.png, f"{sel.source} ({'an area' if sel.unit == 'area' else 'the selection'})"
        page = self.view.current
        lay = self.page_layout(page)
        text = lay.text(0, len(lay.words) - 1) if lay.words else ""
        png = None if text.strip() else self._area_png(page, (0, 0, *d.size(page)))
        return text, png, f"{d.name}, page {page + 1} (the whole page)"

    def run_tool(self, tool: str, detailed: bool = False, level: str = "medium", like=None) -> None:
        from .results import Result
        if self.ai is None:
            self.say("The AI is not available here.")
            return
        if like is not None:                            # the same content again (a length, a level, Try again)
            text, png, source = like.content, like.png, like.source
        else:
            got = self.content_for_ai()
            if got is None:
                self.say("Dictate or write on the board first." if self.mode == "board" else
                         "Open a document first (or dictate on the board).")
                return
            text, png, source = got
        if not text.strip() and png is None:
            self.say("There is nothing to read here yet.")
            return
        r = Result(tool, source, text, png, self.cloud, detailed, level)
        self.results.append(r)
        self.shown_result, self.result_scroll = len(self.results) - 1, 0.0
        self.ask_about, self._ask_sig = "result", self._content_sig()
        self.log.append(f"ask:{tool}")
        self._start(r)

    def _start(self, r) -> None:
        r.status, r.started, r.error = "working", time.perf_counter(), ""
        r.touch()

        def work():
            ai = self.ai
            try:
                if r.tool == "analyse":
                    out = ai.analyse(r.content, r.source, png=r.png, cloud=r.cloud)
                elif r.tool == "summarise":
                    out = ai.summarise(r.content, r.source, detailed=r.detailed, png=r.png, cloud=r.cloud)
                elif r.tool == "deep":
                    out = ai.deep(r.content, r.source, png=r.png, cloud=r.cloud)
                else:
                    out = ai.practice(r.content, r.source, level=r.level, png=r.png, cloud=r.cloud)
            except Exception as e:                          # never a crash: said in the panel
                out = {"ok": False, "error": f"The AI request failed ({type(e).__name__})."}
            r.seconds = time.perf_counter() - r.started
            r.provider = out.get("provider", "") or ""
            if out.get("ok"):
                r.data, r.cut, r.status = out["data"], bool(out.get("cut")), "done"
                r.answers, r.shown = {}, set()
            else:
                r.error, r.status = out.get("error") or "The AI could not answer.", "failed"
            r.touch()
        threading.Thread(target=work, daemon=True).start()

    def _evaluate(self, r, n: int, answer: str) -> None:
        q = r.data["questions"][n]
        r.marking.add(n)
        r.typing, r.draft = None, ""
        r.touch()

        def work():
            try:
                out = self.ai.evaluate(q, answer, r.content, r.source, cloud=r.cloud)
            except Exception as e:
                out = {"ok": False, "error": f"The AI request failed ({type(e).__name__})."}
            mark = (out["data"] if out.get("ok") else {"verdict": "not marked", "feedback": out.get("error", "")})
            r.answers[n] = dict(mark, typed=answer)
            r.marking.discard(n)
            r.touch()
        threading.Thread(target=work, daemon=True).start()

    def _press_result(self, name: str) -> None:
        from .ai import mark_choice
        r = self.result
        if r is None:
            return
        if name == "res:prev":
            self.shown_result, self.result_scroll = max(0, self.shown_result - 1), 0.0
            self.ask_about = "result"
        elif name == "res:next":
            self.shown_result, self.result_scroll = min(len(self.results) - 1, self.shown_result + 1), 0.0
            self.ask_about = "result"
        elif name.startswith("turn:") and name.endswith(":retry"):
            n = int(name.split(":")[1])
            if n < len(r.turns) and r.turns[n].status == "failed":
                self._start_turn(r, r.turns[n], r.history()[:n])
        elif name in ("res:up", "res:down"):
            self.result_scroll += (-1 if name == "res:up" else 1) * RESULTS_VIEW.h * 0.8
            self._clamp_results()
        elif name == "res:copy":
            from .results import plain
            if r.status != "done":
                self.say("Nothing to copy yet.")
            elif self.clipboard is None:
                self.say("Copy works from the laptop's Document Studio.")
            else:
                self.clipboard(plain(r))
                self.say("Copied: paste it on the laptop (Ctrl+V).")
        elif name.startswith("length:"):
            self.run_tool("summarise", detailed=name.endswith("detailed"), like=r)
        elif name.startswith("level:"):
            self.run_tool("practice", level=name.split(":")[1], like=r)
        elif name == "retry":
            self._start(r)
        elif name.startswith("q:") and r.status == "done":
            _, n, action, *rest = name.split(":")
            n = int(n)
            if action == "opt" and n not in r.answers:
                r.answers[n] = mark_choice(r.data["questions"][n], int(rest[0]))
            elif action == "type":
                r.typing, r.draft = n, ""
                self.say("Type the answer on the laptop's keyboard, then Enter.")
            elif action == "show":
                r.shown ^= {n}
            r.touch()

    def _clamp_results(self) -> None:
        if self.result is None:
            self.result_scroll = 0.0
            return
        _, height = self._result_items()
        self.result_scroll = min(max(self.result_scroll, 0.0), max(0.0, height - RESULTS_VIEW.h))

    def text_status(self) -> tuple[str, str]:
        """(a heading, a line) about the current document's words."""
        d = self.document
        if d is None:
            return "", ""
        loader = self.loaders.get(id(d))
        done = loader.text_done if loader is not None else d.count
        if done < d.count:
            return "Reading the text", f"Page {done + 1} of {d.count}..."
        sources = {d.text(i).source for i in range(d.count)}
        if sources == {"none"}:
            return "No text found", "Its pages are pictures without words."
        how = "read by OCR" if "ocr" in sources else "the file's own text"
        return "Text ready", f"{d.count} page{'s' if d.count != 1 else ''}, {how}"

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

    # -- phase 4: the pen and the eraser (the interaction engine's strokes: the pointing finger, D46) ---------------

    def handle(self, events) -> None:
        """The engine's events this frame: a stroke starts, goes on, ends (the pen lifts)."""
        for e in events:
            if e.kind == "stroke_start":
                self._ink_start(e.point)
            elif e.kind == "stroke_point":
                self._ink_point(e.point)
            elif e.kind == "stroke_end":
                self._ink_finish()
                self._drag_end()
                self.blocked = False

    def _ink_place(self, p):
        """Where a stroke at `p` writes: ("board", None), ("doc", page), or None (a button, a panel, the desk)."""
        if p is None or self.target_at(p) is not None:
            return None
        if self.mode == "board":
            return ("board", None) if self.board.writes_at(p, self.board.column_shown()) else None
        view = self.view
        if view is None or self.loading is not None or self.error or self.docs_open or not VIEWPORT.contains(p):
            return None
        hit = view.page_at(p[0] - VIEWPORT.x, p[1] - VIEWPORT.y)
        return None if hit is None else ("doc", hit[0])

    def _page_point(self, p, page: int):
        hit = self.view.page_at(p[0] - VIEWPORT.x, p[1] - VIEWPORT.y)
        return None if hit is None or hit[0] != page else (hit[1], hit[2])

    def _drag_start(self, p) -> None:
        """Phase 5: a pointing drag with Select: the first word under the finger (on a page, or the board)."""
        self.dragging = None
        if p is None or self.target_at(p) is not None:
            return
        if self.mode == "board":
            if not self.board.writes_at(p, self.board.column_shown()):
                return
            lay = self.board.word_layout()
            i = lay.word_at(*self.board.to_content(p), slack=10.0)
            if i is not None:
                self.dragging = {"where": "board", "first": i, "start": p, "far": 0.0}
            return
        view = self.view
        if view is None or self.loading is not None or self.error or self.docs_open or not VIEWPORT.contains(p):
            return
        hit = view.page_at(p[0] - VIEWPORT.x, p[1] - VIEWPORT.y)
        if hit is None:
            return
        page, px, py = hit
        i = self.page_layout(page).word_at(px, py, slack=10 * self._units_per_px(page))
        if i is not None:
            self.dragging = {"where": "doc", "page": page, "first": i, "start": p, "far": 0.0}

    def _drag_point(self, p) -> None:
        from . import selection as S
        g = self.dragging
        if p is None or g is None:
            return
        g["far"] = max(g["far"], math.dist(p, g["start"]))
        if g["far"] < DRAG_MIN_PX:
            return
        if g["where"] == "board":
            lay = self.board.word_layout()
            j = lay.word_at(*self.board.to_content(p), slack=14.0)
            if j is not None:
                a, b = min(g["first"], j), max(g["first"], j)
                sel = S.Selection(B.NAME, 0, a, b, "range", text=lay.text(a, b))
                self.board_sel, self.whole = self.board.keep(sel, lay), False
                g["done"] = True
            return
        hit = self.view.page_at(p[0] - VIEWPORT.x, p[1] - VIEWPORT.y)
        if hit is None or hit[0] != g["page"]:
            return
        lay = self.page_layout(g["page"])
        j = lay.word_at(hit[1], hit[2], slack=14 * self._units_per_px(g["page"]))
        if j is not None:
            a, b = min(g["first"], j), max(g["first"], j)
            self.selection = S.Selection(self.document.name, g["page"], a, b, "range", text=lay.text(a, b))
            self.whole, self.area_start = False, None
            g["done"] = True

    def _drag_end(self) -> None:
        g, self.dragging = self.dragging, None
        if g is not None and g.get("done"):
            self.log.append("select:drag")
            self._hold["fired"] = self._hold.get("anchor") or g["start"]   # no hold-select where the drag ended

    def page_notes(self, d, page: int) -> Canvas:
        pages = self.notes.setdefault(id(d), {})
        if page not in pages:
            pw, ph = d.size(page)
            pages[page] = Canvas((int(pw), int(ph)))
        return pages[page]

    def _units_per_px(self, page: int) -> float:
        return self.document.size(page)[0] / self.view.page_width

    def _pen(self) -> tuple:
        """The workspace's ink: (colour, width in wall px)."""
        key = self.ink[self.mode]
        colour = next(c for k, _, c in INKS if k == key)
        if key == "highlight":
            return tuple(colour), HIGHLIGHTER_PX
        return tuple(colour), (DOC_PEN_PX if self.mode == "document" else B.PEN_PX)

    def _ink_start(self, p) -> None:
        self.blocked = False
        self.inking = None
        if self.tool == "select":                       # phase 5: a pointing drag selects the words along it
            self._drag_start(p)
            return
        if self.tool not in ("pen", "eraser"):
            return
        where = self._ink_place(p)
        if where is None:
            self.blocked = True                         # started on a button or off the page: nothing until a lift
            self.log.append("ink:refused")
            return
        kind, page = where
        colour, width = self._pen()
        if kind == "board":
            if self.tool == "pen":
                self.inking = {"where": "board", "stroke": B.new_stroke(self.board, p, colour, width)}
            else:
                self.board.begin_erase()
                self.inking = {"where": "board", "erase": True}
                self.board.erase_at(self.board.to_content(p), ERASER_PX)
            return
        d = self.document
        notes = self.page_notes(d, page)
        q = self._page_point(p, page)
        if self.tool == "pen":
            st = Stroke(notes.new_id(), colour, width * self._units_per_px(page))
            st.append(q)
            self.inking = {"where": "doc", "page": page, "document": d, "stroke": st}
        else:
            self.inking = {"where": "doc", "page": page, "document": d, "erase": True,
                           "before": dict(notes.strokes)}
            notes.erase(q, ERASER_PX * self._units_per_px(page))

    def _ink_point(self, p) -> None:
        if self.dragging is not None:
            self._drag_point(p)
            return
        ink = self.inking
        if self.blocked or ink is None or p is None:
            return
        where = self._ink_place(p)
        if where is None or where[0] != ink["where"] or where[1] != ink.get("page"):
            self._ink_finish()                          # it reached a button or left its page: ends there (D56)
            self.blocked = True
            return
        if ink["where"] == "board":
            q = self.board.to_content(p)
            if "stroke" in ink:
                ink["stroke"].append(q)
            else:
                self.board.erase_at(q, ERASER_PX)
            return
        if ink["document"] is not self.document:
            return
        q = self._page_point(p, ink["page"])
        if "stroke" in ink:
            ink["stroke"].append(q)
        else:
            self.page_notes(ink["document"], ink["page"]).erase(q, ERASER_PX * self._units_per_px(ink["page"]))

    def _ink_finish(self) -> None:
        ink, self.inking = self.inking, None
        if ink is None:
            return
        if ink["where"] == "board":
            if "stroke" in ink:
                if self.board.add_stroke(ink["stroke"]):
                    self.log.append("board:stroke")
            elif self.board.end_erase():
                self.log.append("board:erase")
            return
        d, page = ink["document"], ink["page"]
        notes = self.page_notes(d, page)
        before = dict(notes.strokes) if "stroke" in ink else ink["before"]
        if "stroke" in ink:
            if not ink["stroke"].points:
                return
            notes.add(ink["stroke"])
            self.log.append("notes:stroke")
        elif before.keys() == notes.strokes.keys():
            return
        else:
            self.log.append("notes:erase")
        stack = self.notes_undo.setdefault(id(d), [])
        stack.append((page, before))
        del stack[:-B.UNDO_LIMIT]
        self.notes_redo[id(d)] = []

    def notes_step(self, back: bool = True) -> bool:
        """Undo (or redo) the last note written or rubbed out on the document shown."""
        d = self.document
        if d is None:
            return False
        src = (self.notes_undo if back else self.notes_redo).get(id(d)) or []
        if not src:
            return False
        page, strokes = src.pop()
        notes = self.page_notes(d, page)
        (self.notes_redo if back else self.notes_undo).setdefault(id(d), []).append((page, dict(notes.strokes)))
        notes.strokes = dict(strokes)
        notes._next_id = max([notes._next_id] + [i + 1 for i in strokes])
        notes.version += 1
        return True

    def has_notes(self, d=None) -> bool:
        d = d or self.document
        return d is not None and any(c.strokes for c in self.notes.get(id(d), {}).values())

    # -- phase 4: dictation ------------------------------------------------------------------------------------------

    @property
    def dictating(self) -> bool:
        return self.voice is not None and self.voice.active

    def _poll_voice(self, t: float) -> None:
        if self.voice is None:
            return
        vq = self.voice_question
        quiet = self.voice.state not in ("hearing", "writing")
        if vq is not None and quiet and (t - vq["since"] > VOICE_QUESTION_S or not self.voice.active):
            self._end_voice_question()                   # nothing heard (or the microphone failed)
            self.say("No question heard: press the mic and speak, or type it on the laptop.")
        for number, text, latency in self.voice.poll(t):
            self.voice_result(number, text, latency)
        kind, label, detail = self.voice.display(t)
        if kind == "bad" and (label, detail) != getattr(self, "_said_bad", None):
            self._said_bad = (label, detail)          # the bar's box is short: the whole reason once, as a notice
            self.say(f"{label}: {detail}")
            self.log.append("voice:" + ("unavailable" if "Microphone" in label else "error"))
        elif kind != "bad":
            self._said_bad = None

    def voice_result(self, number: int, text: str, latency_ms: float | None = None) -> None:
        """A recognised utterance (each once): a voice writing command edits the board, else it is written."""
        from ..voice.commands import correction, match
        if number in self._seen:
            return
        self._seen.add(number)
        if self.voice_question is not None:              # phase 5: asked by voice: this is the question
            self._end_voice_question()
            self.voice_log.append({"t": round(self.now, 2), "n": number, "text": text, "latency_ms": latency_ms,
                                   "command": "question"})
            self.ask(text)
            return
        b = self.board
        entry = {"t": round(self.now, 2), "n": number, "text": text, "latency_ms": latency_ms}
        paused = self.voice is not None and self.voice.paused
        command = match(text)
        fix = correction(text) if command is None else None
        if fix is not None:
            entry["command"] = "correct"
            if paused:
                entry["ignored"] = "paused"
            elif b.change(lambda: b.text.replace_last(fix)):
                b.scroll = 0
        elif command is not None:
            entry["command"] = command
            if paused and command != "resume":
                entry["ignored"] = "paused"
            else:
                self._voice_command(command)
        elif paused:
            entry["ignored"] = "paused"
        else:
            b.write(text)
        self.voice_log.append(entry)
        self.log.append("voice:" + entry.get("command", "text") + (":ignored" if "ignored" in entry else ""))

    def _voice_command(self, command: str) -> None:
        from ..voice.commands import MARKS
        b = self.board
        if command == "pause":
            self.voice.pause()
            return
        if command == "resume":
            self.voice.resume()
            return
        if command == "undo":
            b.undo()
            return
        if command == "redo":
            b.redo()
            return
        if command == "delete_selection":
            self.delete_board_selection()
            return
        if command == "clear_line":
            c = self._voice_confirm
            if not (c and self.now <= c):
                self._voice_confirm = self.now + VOICE_CONFIRM_S
                self.say('Say "clear current line" again to clear the line being written.')
                return
            self._voice_confirm = None
        t = b.text
        if command in MARKS:
            b.change(lambda: t.punctuate(MARKS[command]))
        else:
            b.change({"new_line": t.new_line, "new_paragraph": t.new_paragraph, "delete_word": t.delete_last_word,
                      "delete_sentence": t.delete_last_sentence, "clear_line": t.clear_line,
                      "scratch": t.scratch}[command])
        b.scroll = 0

    def delete_board_selection(self) -> None:
        sel = self.current_selection if self.mode == "board" else (
            self.board_sel if self.board.valid(self.board_sel) else None)
        if sel is None:
            self.say("Select dictated words first (Select, then hold on a word).")
            return
        a, b, _ = sel.tokens
        if self.board.delete_tokens(a, b):
            self.board_sel = None
            self.log.append("board:delete")
            self.say("Deleted. Undo brings the words back.")

    def toggle_voice(self) -> None:
        if self.voice is None:
            self.say("Voice dictation is not available: voice is switched off in the settings.")
            return
        if self.voice.active:
            self.voice.stop()
            self.log.append("voice:stop")
            self.say("Dictation stopped: the text stays on the board.")
        else:
            self.voice.start()
            self.log.append("voice:start")
            self.say("Speak, and pause after each sentence: your words are written on the board.")

    def close(self) -> None:
        """Leaving Document Studio: the microphone closed (in the background), a stroke under way finished."""
        self._ink_finish()
        if self.voice is not None:
            self.voice.close()
        self._save_tick(self.now, force=True)

    # -- phase 5: Find ------------------------------------------------------------------------------------------------

    def run_find(self) -> None:
        """Every place the typed word (or words, in a row) is on the pages read so far: a word that contains it."""
        import re
        f, d = self.find, self.document
        if f is None or d is None:
            return
        norm = lambda w: re.sub(r"[^\w]+", "", w.lower())   # noqa: E731
        query = [norm(w) for w in f["query"].split() if norm(w)]
        f["matches"], f["at"], f["searched"] = [], -1, f["query"]
        if not query:
            return
        loader = self.loaders.get(id(d))
        done = loader.text_done if loader is not None else d.count
        for page in range(done):
            words = [norm(w.text) for w in self.page_layout(page).words]
            for i in range(len(words) - len(query) + 1):
                if len(query) == 1:
                    hit = query[0] in words[i]
                else:
                    hit = (all(words[i + k] == query[k] for k in range(len(query) - 1))
                           and words[i + len(query) - 1].startswith(query[-1]))
                if hit:
                    f["matches"].append((page, i, i + len(query) - 1))
                    if len(f["matches"]) >= FIND_MAX:
                        break
        self.log.append(f"find:{len(f['matches'])}")
        if f["matches"]:
            here = self.view.current                     # the first at or after the page shown
            f["at"] = next((k for k, m in enumerate(f["matches"]) if m[0] >= here), 0)
            self._show_match()
        else:
            more = "" if done == d.count else f" (pages 1-{done} read so far)"
            self.say(f"\"{f['query']}\" is not in {d.name}{more}.")

    def find_step(self, step: int) -> None:
        f = self.find
        if not f or not f["matches"]:
            return
        f["at"] = (f["at"] + step) % len(f["matches"])
        self._show_match()

    def _show_match(self) -> None:
        """The current match a third of the way down the pages."""
        page, a, b = self.find["matches"][self.find["at"]]
        lay = self.page_layout(page)
        x0, y0, x1, y1 = self.view.to_viewport(page, lay.words[a].box)
        self.view.scroll_by(y0 - self.view.vh / 3)

    # -- phase 5: the session: recent documents, their notes, the board and the answers, kept on the laptop ---------

    def open_button(self) -> Rect:
        return OPEN_BUTTON_UP if self.recent else OPEN_BUTTON

    def recent_targets(self) -> list[Target]:
        """The empty page's recent documents (the latest few) and Clear session."""
        if not self.recent:
            return []
        out = [Target(f"recent:{k}", Rect(SHEET.x + 36, RECENT_Y + k * RECENT_ROW, SHEET.w - 72, RECENT_ROW - 4),
                      rec.get("name", "")) for k, rec in enumerate(self.recent[:RECENT_SHOWN])]
        if self.session is not None:
            out.append(Target("session:clear", RECENT_CLEAR, "Clear session"))
        return out

    def _remember(self, d) -> dict:
        from .session import RECENT_MAX, doc_key, file_stamp
        key = doc_key(d.path)
        rec = next((r for r in self.recent if doc_key(r["path"]) == key), None)
        if rec is None:
            rec = {"path": str(d.path), "notes": {}}
        else:
            self.recent.remove(rec)
        rec.update(name=d.name, kind=d.kind_name, pages=d.count, opened=time.time(), stamp=file_stamp(d.path))
        self.recent.insert(0, rec)
        del self.recent[RECENT_MAX:]
        return rec

    def _restore_doc(self, d, rec: dict) -> None:
        """A document opened again: its page, zoom and notes as they were (notes only on the same file)."""
        from .session import file_stamp, strokes_in
        view = self.views[id(d)]
        try:
            view.set_zoom(float(rec.get("zoom", 1.0)))
            view.go_to(min(max(int(rec.get("page", 0)), 0), d.count - 1))
        except (TypeError, ValueError):
            pass
        notes = rec.get("notes") or {}
        if not notes:
            return
        if rec.get("stamp") != file_stamp(d.path):
            self.say(f"{d.name} has changed since: its notes were not put back.")
            return
        for page, items in notes.items():
            if str(page).isdigit() and int(page) < d.count:
                canvas = self.page_notes(d, int(page))
                for st in strokes_in(items):
                    if st.id not in canvas.strokes:
                        canvas.add(st)
        self.log.append("notes:restored")

    def _restore_session(self, data: dict) -> None:
        from .session import RECENT_MAX, RESULTS_MAX, result_in, strokes_in
        b = data.get("board") or {}
        tokens = [str(t) for t in b.get("tokens", []) if isinstance(t, str)]
        if tokens:
            self.board.text.tokens = tokens
            self.board.text.version += 1
        for st in strokes_in(b.get("strokes")):
            if st.id not in self.board.ink.strokes:
                self.board.ink.add(st)
        results = [r for r in (result_in(x) for x in data.get("results") or []) if r is not None][-RESULTS_MAX:]
        self.results = results
        self.shown_result = len(results) - 1
        self.recent = [r for r in data.get("recent") or [] if isinstance(r, dict) and r.get("path")][:RECENT_MAX]
        self.ask_about = "result" if results else "content"
        if tokens or self.board.ink.strokes or results or self.recent:
            self.log.append("session:restored")

    def _session_sig(self) -> tuple:
        notes = tuple((k, p, c.version) for k, pages in self.notes.items() for p, c in pages.items())
        views = tuple((id(d), self.views[id(d)].current, self.views[id(d)].zoom) for d in self.opened
                      if id(d) in self.views)
        return (self.board.version, tuple((id(r), r.version, r.status) for r in self.results), notes, views,
                tuple((r["path"], r.get("opened")) for r in self.recent))

    def session_data(self) -> dict:
        from .session import RESULTS_MAX, doc_key, result_out, strokes_out
        for d in self.opened:                            # the open documents' page, zoom and notes now
            rec = next((r for r in self.recent if doc_key(r["path"]) == doc_key(d.path)), None)
            if rec is None:
                continue
            v = self.views.get(id(d))
            if v is not None:
                rec["page"], rec["zoom"] = v.current, v.zoom
            rec["notes"] = {str(p): strokes_out(c) for p, c in self.notes.get(id(d), {}).items() if c.strokes}
        return {"recent": self.recent,
                "board": {"tokens": list(self.board.text.tokens), "strokes": strokes_out(self.board.ink)},
                "results": [result_out(r) for r in self.results[-RESULTS_MAX:]]}

    def _save_tick(self, t: float, force: bool = False) -> None:
        """Saved when something changed, at most every 2 s (and when Document Studio closes)."""
        if self.session is None:
            return
        sig = self._session_sig()
        if sig == self._save_sig or (not force and t - self._saved_t < 2.0):
            return
        self._save_sig, self._saved_t = sig, t
        if not self.session.save(self.session_data()):
            self.say(self.session.error)

    def clear_session(self) -> None:
        """Everything kept forgotten (here and on the laptop's disk); the user's own files untouched."""
        if self.dictating:
            self.voice.stop()
        self._end_voice_question()
        self._ink_finish()
        self.typing_question, self.question = False, ""
        self.results, self.shown_result, self.result_scroll = [], -1, 0.0
        self.board = B.Board((TEXT_AREA.x, TEXT_AREA.y, TEXT_AREA.right, TEXT_AREA.bottom))
        self.workspaces["board"]["board"] = self.board
        self.board_sel, self._board_cache = None, None
        self.notes, self.notes_undo, self.notes_redo = {}, {}, {}
        self.recent = []
        self.opened, self.views, self.loaders, self._layouts = [], {}, {}, {}
        self.workspaces["document"]["document"] = None
        self.selection = self.area_start = None
        self.docs_open, self.error = False, ""
        self._whole = {"document": False, "board": False}
        removed = self.session.clear() if self.session is not None else 0
        self._save_sig = self._session_sig()             # nothing to write until something new happens
        self.log.append("session:cleared")
        self.say(f"Session cleared ({removed} file{'s' if removed != 1 else ''} removed). Your own files are untouched.")

    # -- phase 5: questions and follow-ups ---------------------------------------------------------------------------

    def content_source(self) -> str | None:
        """What the AI tools (and a question) would read now, said as `content_for_ai` says it, without reading it."""
        if self.mode == "board":
            if not self.board.has_content:
                return None
            if self.current_selection is not None and not self.whole:
                return f"{B.NAME} (the selected words)"
            return f"{B.NAME} (the whole board)"
        d = self.document
        if d is None or self.view is None:
            return None
        if self.whole:
            return f"{d.name} (the whole document)"
        sel = self.selection
        if sel is not None and sel.document == d.name:
            return f"{sel.source} ({'an area' if sel.unit == 'area' else 'the selection'})"
        return f"{d.name}, page {self.view.current + 1} (the whole page)"

    def _content_sig(self) -> tuple:
        return (self.mode, id(self.current_selection), self.whole, id(self.document))

    def ask_target(self):
        """(the result a question follows up, or None for a new one about the content; what the box says it is
        about)."""
        from .results import TITLES
        r = self.result
        if r is not None and self.ask_about == "result":
            what = "your questions on " if r.tool == "ask" else f"the {TITLES[r.tool].lower()} of "
            return r, "About " + what + r.source
        source = self.content_source()
        return None, ("About " + source) if source else "Open a document or dictate first"

    def ask(self, question: str) -> None:
        """A question: a follow-up of the answer on show, or a new one about what is selected (the prompt: "allow
        follow-up questions without requiring the user to select content again")."""
        from .results import Result, Turn
        q = " ".join(str(question).split())[:QUESTION_MAX]
        if not q:
            return
        if self.ai is None:
            self.say("The AI is not available here.")
            return
        r, _ = self.ask_target()
        if r is None:
            got = self.content_for_ai()
            if got is None:
                self.say("Open a document or dictate on the board first: questions are about them.")
                return
            text, png, source = got
            r = Result("ask", source, text, png, self.cloud)
            r.status = "done"
            self.results.append(r)
            self.shown_result, self.result_scroll = len(self.results) - 1, 0.0
        history = r.history()
        turn = Turn(q, cloud=self.cloud)
        r.turns.append(turn)
        r.follow = True                                  # the panel shows the new question
        r.touch()
        self.ask_about, self._ask_sig = "result", self._content_sig()
        self.log.append("ask:question")
        self._start_turn(r, turn, history)

    def _start_turn(self, r, turn, history) -> None:
        from .results import plain
        turn.status, turn.started, turn.error = "working", time.perf_counter(), ""
        r.touch()
        explanation = "" if r.tool == "ask" or r.status != "done" else plain(r, turns=False)

        def work():
            try:
                out = self.ai.ask(turn.question, r.content, r.source, history=history, explanation=explanation,
                                  png=r.png, cloud=turn.cloud)
            except Exception as e:                          # never a crash: said in the panel
                out = {"ok": False, "error": f"The AI request failed ({type(e).__name__})."}
            turn.seconds = time.perf_counter() - turn.started
            turn.provider = out.get("provider", "") or ""
            if out.get("ok"):
                turn.data, turn.status = out["data"], "done"
            else:
                turn.error, turn.status = out.get("error") or "The AI could not answer.", "failed"
            r.follow = True
            r.touch()
        threading.Thread(target=work, daemon=True).start()

    def ask_by_voice(self) -> None:
        if self.voice is None:
            self.say("Asking by voice is not available: voice is switched off in the settings.")
            return
        if self.voice_question is not None:              # pressed again: cancelled
            self._end_voice_question()
            self.say("Not listening for a question.")
            return
        self.typing_question = False
        opened = not self.dictating
        if opened:
            self.voice.start()
        self.voice_question = {"since": self.now, "opened": opened}
        self.log.append("ask:voice")
        self.say("Say your question, then pause.")

    def _end_voice_question(self) -> None:
        vq, self.voice_question = self.voice_question, None
        if vq is not None and vq["opened"] and self.dictating:
            self.voice.stop()

    # -- what the buttons do ---------------------------------------------------------------------------------------

    def say(self, text: str) -> None:
        self.notice, self.notice_until = text, self.now + NOTICE_S

    def press(self, name: str) -> str | None:
        """Do what `name` does; "home" when Document Studio should close."""
        self.log.append(name)
        if name == "home":
            self.close()
            return "home"
        view = self.view
        if name in ("upload", "doc:open"):
            if self.mode == "board":                    # a document opens on the document side
                self.press("switch")
            self.docs_open = False
            if self.loading is not None:
                self.say(f"Still opening {self.loading.path.name}...")
            else:
                self.want_file = True
                self.say("Choose the file in the window on the laptop.")
        elif name == "docs":
            self.docs_open = not self.docs_open
        elif name == "error:back":
            self.error = ""
        elif name.startswith("recent:"):
            k = int(name[7:])
            if k < len(self.recent):
                self.docs_open = False
                self.open_path(self.recent[k]["path"])
        elif name == "session:clear":
            if self.now <= self._clear_session_until:
                self._clear_session_until = 0.0
                self.clear_session()
            else:
                self._clear_session_until = self.now + CLEAR_CONFIRM_S
                self.say("Press Clear session again to forget the recent documents, notes, the board and the AI's "
                         "answers (your files are not touched).")
        elif name.startswith("doc:"):
            k = int(name[4:])
            if k < len(self.opened):
                self.show(self.opened[k])
        elif name.startswith(("page:", "zoom:")) and view is not None:
            {"page:prev": lambda: view.step(-1), "page:next": lambda: view.step(1), "zoom:out": lambda: view.zoom_step(-1),
             "zoom:in": lambda: view.zoom_step(1), "zoom:fit": view.fit_width}[name]()
        elif name == "switch":
            self._ink_finish()
            stopped = False
            if self.mode == "board" and self.dictating:   # the board is not seen: nothing is written unseen
                self.voice.stop()
                stopped = True
            self.mode = "board" if self.mode == "document" else "document"
            if self.mode == "board" and self.voice is not None:
                self.voice.preload()                    # the speech model ready before Voice is pressed
            self.say(f"{MODES[self.mode]}: the other workspace is kept as it was."
                     + (" Dictation stopped." if stopped else ""))
        elif name == "voice":
            if self.mode == "document":                 # the prompt: VOICE opens the board (the document kept)
                self._ink_finish()
                self.mode = "board"
                if self.dictating:
                    return None
            self.toggle_voice()
        elif name == "pen" and self.tool == "pen":     # phase 5: Pen again: its inks
            self.palette_open = not self.palette_open
        elif name.startswith("ink:"):
            self.ink[self.mode] = name[4:]
            self.palette_open = False
            label = next(label for key, label, _ in INKS if key == name[4:])
            self.say(f"{label}: point one finger to {'highlight' if name == 'ink:highlight' else 'write'}.")
        elif name in dict(TOOLS):
            self._ink_finish()
            self.palette_open = False
            self.tool = name
            self.say(SELECT_TIP if name == "select" and self.mode == "document" else
                     "Hold one finger still on a dictated word to select its sentence." if name == "select" else
                     TOOL_TIP[name][self.mode])
        elif name.startswith("ai:") or name in ("ctx:analyse", "ctx:summarise"):
            self.run_tool(name.split(":")[1])
        elif name == "ctx:clear":
            if self.mode == "board":
                self.board_sel = None
            else:
                self.selection = self.area_start = None
        elif name == "ctx:delete":
            self.delete_board_selection()
        elif name == "dict:toggle":
            self.toggle_voice()
        elif name == "dict:pause":
            if not self.dictating:
                self.say("Start dictation first (Start, or Voice).")
            elif self.voice.paused:
                self.voice.resume()
            else:
                self.voice.pause()
                self.say('Paused: nothing is written until you press Resume or say "resume listening".')
        elif name in ("board:undo", "board:redo"):
            if not (self.board.undo() if name == "board:undo" else self.board.redo()):
                self.say("Nothing to undo." if name == "board:undo" else "Nothing to redo.")
        elif name == "board:clear":
            if not self.board.has_content:
                self.say("The board is already empty.")
            elif self.now <= self._clear_until:
                self._clear_until = 0.0
                self.board.clear()
                self.board_sel = None
                self.say("The board is cleared. Undo brings it all back.")
            else:
                self._clear_until = self.now + CLEAR_CONFIRM_S
                self.say("Press Clear again to clear the whole board (Undo brings it back).")
        elif name in ("board:up", "board:down"):
            self.board.scroll_by(3 if name == "board:up" else -3)
        elif name == "find":
            self.docs_open = False
            if self.find is None:
                self.find = {"query": "", "matches": [], "at": -1, "typing": True, "searched": ""}
                self.say("Type a word to find on the laptop, then Enter.")
            else:
                self.find["typing"] = True
        elif name == "find:type" and self.find is not None:
            self.find["typing"] = True
        elif name in ("find:prev", "find:next") and self.find is not None:
            self.find_step(-1 if name == "find:prev" else 1)
        elif name == "find:close":
            self.find = None
        elif name == "notes:undo":
            if not self.notes_step(back=True):
                self.say("No notes to undo on this document.")
        elif name == "use_selection":
            self.whole = False
            board = self.mode == "board"
            self.say("The AI tools read the selection." if self.current_selection is not None else
                     "Nothing is selected: the AI tools read the whole board." if board else
                     "Nothing is selected: the AI tools read the page shown. " + SELECT_TIP)
        elif name == "whole":
            self.whole = not self.whole
            what = "board" if self.mode == "board" else "document"
            self.say(f"The AI tools read the whole {what}." if self.whole else "The AI tools read the selection "
                     + ("(or the whole board)." if self.mode == "board" else "(or the page shown)."))
        elif name == "cloud":
            self.cloud = not self.cloud
            self.say("Cloud AI on: the content you send may go to Gemini (Google), then Groq." if self.cloud else
                     "Cloud AI off: the content stays on this laptop (the local AI).")
        elif name.startswith(("res:", "length:", "level:", "q:", "turn:")) or name == "retry":
            self._press_result(name)
        elif name == "ask:type":
            if self.voice_question is not None:
                self._end_voice_question()
            r = self.result
            if r is not None and r.typing is not None:
                r.typing, r.draft = None, ""
                r.touch()
            self.typing_question = not self.typing_question
            if self.typing_question:
                self.say("Type your question on the laptop, then Enter (Esc: cancel).")
        elif name == "ask:voice":
            self.ask_by_voice()
        return None

    def key(self, code: int) -> str | None:
        """The laptop: Esc HOME, Tab SWITCH, s / p / e the tools, v VOICE, u OPEN FILE, 1-4 the AI tools."""
        f = self.find
        if f is not None and f["typing"]:                # phase 5: the word to find being typed
            if code == 27:
                f["typing"] = False
                if not f["matches"]:
                    self.find = None
            elif code in (13, 10):
                f["typing"] = False
                self.run_find()
            elif code == 8:
                f["query"] = f["query"][:-1]
            elif 32 <= code < 0x10000 and chr(code).isprintable() and len(f["query"]) < 60:
                f["query"] += chr(code)
            return None
        if code in (6, ord("/")) and self.mode == "document" and self.document is not None:   # Ctrl+F, /
            return self.press("find")
        if self.typing_question:                         # phase 5: a question being typed: the keys are its letters
            if code == 27:
                self.typing_question, self.question = False, ""
            elif code in (13, 10):
                question, self.question, self.typing_question = self.question, "", False
                self.ask(question)
            elif code == 8:
                self.question = self.question[:-1]
            elif 32 <= code < 0x10000 and chr(code).isprintable() and len(self.question) < QUESTION_MAX:
                self.question += chr(code)
            return None
        r = self.result
        if r is not None and r.typing is not None:      # a practice answer being typed: the keys are its letters
            if code == 27:
                r.typing, r.draft = None, ""
            elif code in (13, 10):
                if r.draft.strip():
                    self._evaluate(r, r.typing, r.draft)
            elif code == 8:
                r.draft = r.draft[:-1]
            elif 32 <= code < 0x10000 and chr(code).isprintable():
                r.draft += chr(code)
            r.touch()
            return None
        if code == 27:
            if self.docs_open:                          # Esc closes the Documents list first
                self.docs_open = False
                return None
            if self.find is not None:                   # then the find bar
                self.find = None
                return None
            self.close()
            return "home"
        if code in (ord("z"), ord("Z"), ord("y"), ord("Y")):   # phase 4: undo / redo (the board, or the notes)
            back = code in (ord("z"), ord("Z"))
            if self.mode == "board":
                return self.press("board:undo" if back else "board:redo")
            if not self.notes_step(back):
                self.say("No notes to undo on this document." if back else "No notes to redo.")
            return None
        if self.mode == "board" and code in MOVES and MOVES[code][0] == "scroll":
            amount = MOVES[code][1]
            self.board.scroll_by((-self.board.layout.rows + 1 if amount > 0 else self.board.layout.rows - 1)
                                 if abs(amount) == 1 else (-1 if amount > 0 else 1))
            return None
        view = self.view if self.mode == "document" else None
        if view is not None and code in MOVES:
            kind, amount = MOVES[code]
            if kind == "scroll":
                view.scroll_by(amount * (view.vh * 0.9 if abs(amount) == 1 else 1))
            elif kind == "pan":
                view.scroll_by(0, amount)
            else:
                view.go_to(0 if amount < 0 else view.document.count - 1)
            return None
        keys = {9: "switch", ord("s"): "select", ord("p"): "pen", ord("e"): "eraser", ord("v"): "voice",
                ord("u"): "upload", ord("o"): "upload", ord("d"): "docs", ord("f"): "zoom:fit", ord("+"): "zoom:in",
                ord("="): "zoom:in", ord("-"): "zoom:out"}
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
        self._poll_loader()
        self._poll_voice(t)
        self._save_tick(t)
        sig = self._content_sig()
        if sig != self._ask_sig:                         # a new selection, page / board, document: asked about it
            self._ask_sig = sig
            self.ask_about = "content"
        p = None if cursor is None else (float(cursor[0]), float(cursor[1]))
        name = self.hold_key(p)
        if self.mode == "board" and two and name is None and NOTEBOOK.contains(p):   # a V over the board: scroll
            if self._bv is None:
                self._bv = {"y": p[1], "acc": 0.0}
            else:
                self._bv["acc"] += (p[1] - self._bv["y"]) * SCROLL_GAIN       # the text follows the hand
                self._bv["y"] = p[1]
                lines = B.lines_for(self._bv["acc"], self.board.layout.line_height)
                if lines:
                    self.board.scroll_by(lines)
                    self._bv["acc"] -= lines * self.board.layout.line_height
        else:
            self._bv = None
        view = self.view if self.mode == "document" and self.loading is None and not self.error else None
        if view is not None and two and name is None and VIEWPORT.contains(p):    # a V over the pages: scroll
            if self._v is None:
                self._v = {"x": p[0], "y": p[1], "moving": False}
            else:
                dx, dy = p[0] - self._v["x"], p[1] - self._v["y"]
                if self._v["moving"] or math.hypot(dx, dy) >= DEAD_PX:
                    view.scroll_by(-dy * SCROLL_GAIN, -dx * SCROLL_GAIN)          # the page follows the hand
                    self._v.update(x=p[0], y=p[1], moving=True)
        else:
            self._v = None
        if self.result is not None and two and name is None and RESULTS_VIEW.contains(p):   # a V over the results
            if self._rv is None:
                self._rv = {"y": p[1], "moving": False}
            else:
                dy = p[1] - self._rv["y"]
                if self._rv["moving"] or abs(dy) >= DEAD_PX:
                    self.result_scroll -= dy * SCROLL_GAIN
                    self._clamp_results()
                    self._rv.update(y=p[1], moving=True)
        else:
            self._rv = None
        on_pages = (view is not None and self.tool == "select" and not two and name is None and p is not None
                    and VIEWPORT.contains(p) and not self.docs_open)
        on_board = (self.mode == "board" and self.tool == "select" and not two and name is None
                    and self.board.writes_at(p, self.board.column_shown()))
        self._hold_on_pages(t, p if on_pages or on_board else None)
        if name != self.held:
            self.held, self.held_since = name, (t if name is not None else None)
            if name != self.done:
                self.done = None
        self.progress = 0.0 if self.held_since is None or self.done == self.held else (
            (t - self.held_since) / toolbar.DWELL_S)
        if self.held is not None and self.progress >= 1.0:
            self.done, self.progress = self.held, 0.0
            self._hold["fired"] = p                     # what was pressed may go: nothing selected under it next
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
        if self.mode == "document" and self.document is not None:
            label += "  ·  " + typeset.fit(self.document.name, f(T.SEMI, 14), 380)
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
        sel = self.current_selection
        board = self.mode == "board"
        if self.whole and (board or self.document is not None):
            ops.append(("text", (box.x + 16, box.y + 22), "The whole board" if board else "The whole document",
                        f(T.SEMI, 15), T.TEXT, "lm"))
            for i, line in enumerate(wrap("Everything dictated and written on it." if board else self.document.name,
                                          f(T.UI, 14), box.w - 30)[:2]):
                ops.append(("text", (box.x + 16, box.y + 46 + 20 * i), line, f(T.UI, 14), T.MUTED, "lm"))
        elif sel is None:
            ops.append(("text", (box.x + 16, box.y + 22), "Nothing selected yet", f(T.SEMI, 15), T.TEXT, "lm"))
            tip = ("Choose Select, then hold one finger still on a dictated word. Without one, the AI reads the whole "
                   "board." if board else "Choose Select, then hold one finger still on a word of the page.")
            for i, line in enumerate(wrap(tip, f(T.UI, 14), box.w - 30)[:4]):
                ops.append(("text", (box.x + 16, box.y + 48 + 20 * i), line, f(T.UI, 14), T.MUTED, "lm"))
        else:
            ops.append(("text", (box.x + 16, box.y + 18), typeset.fit(sel.source, f(T.SEMI, 13), box.w - 30),
                        f(T.SEMI, 13), T.ACCENT, "lm"))
            quote = sel.text.replace("\n", " ") or ("A picture (an area of the page)" if sel.png else "")
            lines = wrap(f"“{quote}”", f(T.ITALIC, 14), box.w - 30)
            for i, line in enumerate(lines[:5]):
                ops.append(("text", (box.x + 16, box.y + 40 + 19 * i),
                            line if i < 4 or len(lines) <= 5 else typeset.fit(line + " ...", f(T.ITALIC, 14),
                                                                               box.w - 30),
                            f(T.ITALIC, 14), T.TEXT, "lm"))
        for r, label, on in ((USE_SELECTION, "Use selection", not self.whole and sel is not None),
                             (WHOLE_DOC, "Whole board" if board else "Whole document", self.whole)):
            ops += [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 10, T.ACCENT if on else T.SURFACE,
                     None if on else T.EDGE),
                    ("text", (r.x + r.w // 2, r.y + r.h // 2), label, f(T.SEMI, 14),
                     T.ON_ACCENT if on else T.TEXT, "mm")]

    def _desk(self, img: np.ndarray) -> None:
        """The desk and what lies on it: the empty sheet, or the exercise book."""
        f = typeset.font
        img[CENTRE.y:CENTRE.bottom, CENTRE.x:CENTRE.right] = T.DESK
        if self.mode == "document":
            if self.document is not None or self.loader is not None or self.error:
                return                                  # the pages or a card, drawn every frame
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
            r = self.open_button()
            up = r.y - OPEN_BUTTON.y                     # phase 5: raised to make room for the recent documents
            ops = [("text", (cx, s.y + 172 + up), T.GLYPH["document"], f(T.ICON, 54), T.MUTED, "mm"),
                   ("text", (cx, s.y + 246 + up), "Open a document", f(T.SERIF, 25), T.TEXT, "mm"),
                   ("text", (cx, s.y + 280 + up), "PDF, Word, PowerPoint, text or a picture", f(T.UI, 15), T.MUTED,
                    "mm"),
                   ("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 10, T.ACCENT, None),
                   ("text", (r.x + 30, r.y + r.h // 2), T.GLYPH["upload"], f(T.ICON, 17), T.ON_ACCENT, "mm"),
                   ("text", (r.x + 52, r.y + r.h // 2), "Open file", f(T.SEMI, 17), T.ON_ACCENT, "lm")]
            if self.recent:
                ops.append(("text", (s.x + 38, RECENT_CLEAR.y + RECENT_CLEAR.h // 2), "Recent documents", f(T.SEMI, 15),
                            T.MUTED, "lm"))
                for t in self.recent_targets():
                    q = t.rect
                    if t.name == "session:clear":
                        ops += [("rrect", (q.x, q.y + 4, q.right - 1, q.bottom - 5), 10, T.SURFACE, T.EDGE),
                                ("text", (q.x + q.w // 2, q.y + q.h // 2), "Clear session", f(T.SEMI, 14), rgb_red(),
                                 "mm")]
                        continue
                    rec = self.recent[int(t.name.split(":")[1])]
                    ops += [("rrect", (q.x, q.y, q.right - 1, q.bottom - 1), 10, T.SURFACE_2, None),
                            ("text", (q.x + 14, q.y + 14), typeset.fit(rec.get("name", ""), f(T.SEMI, 15), q.w - 28),
                             f(T.SEMI, 15), T.TEXT, "lm"),
                            ("text", (q.x + 14, q.y + 31), typeset.fit(_recent_line(rec), f(T.UI, 12), q.w - 28),
                             f(T.UI, 12), T.MUTED, "lm")]
            typeset.draw(img, ops)
            return
        n = NOTEBOOK                                    # the exercise-book page (phase 4: its lines are the text's)
        soft_shadow(img, (n.x, n.y, n.right, n.bottom), radius=4)
        typeset.draw(img, [("rrect", (n.x, n.y, n.right - 1, n.bottom - 1), 4, T.PAPER, None)])
        lay = self.board.layout
        top = TEXT_AREA.y + B.PAD
        for row in range(lay.rows):                     # under each line of text
            y = top + (row + 1) * lay.line_height - 8
            cv2.line(img, (n.x + 10, y), (n.right - 10, y), T.RULE, 1, cv2.LINE_AA)
        cv2.line(img, (MARGIN_X, n.y), (MARGIN_X, n.bottom - 1), T.MARGIN, 2, cv2.LINE_AA)
        today = datetime.now()
        date = f"{today.strftime('%A')} {today.day} {today.strftime('%B')}"
        typeset.draw(img, [("text", (TEXT_AREA.x + B.PAD, n.y + 30), "Dictation board", f(T.SERIF, 22), T.TEXT, "lm"),
                           ("text", (n.right - 22, n.y + 31), date, f(T.UI, 15), T.MUTED, "rm")])

    def _right(self, ops: list) -> None:
        from ..learning.sheet import wrap
        f = typeset.font
        r = RIGHT
        ops += [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 0, T.SURFACE, None),
                ("rrect", (r.x, r.y, r.x, r.bottom - 1), 0, T.EDGE, None),
                ("text", (r.x + 22, TOP + 28), "Results", f(T.SEMI, 15), T.MUTED, "lm")]
        c = CLOUD                                       # the Cloud AI switch (off: the content stays on the laptop)
        knob_x = c.right - 22 if self.cloud else c.right - 46
        ops += [("text", (c.right - 66, c.y + c.h // 2), "Cloud AI", f(T.SEMI, 14), T.ACCENT if self.cloud else
                 T.MUTED, "rm"),
                ("rrect", (c.right - 58, c.y + 6, c.right - 10, c.bottom - 7), 12, T.ACCENT if self.cloud else
                 T.SURFACE_2, None if self.cloud else T.EDGE),
                ("rrect", (knob_x - 9, c.y + 9, knob_x + 9, c.bottom - 10), 9, T.SURFACE, T.EDGE)]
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
            active = name == self.tool or (name == "voice" and self.dictating)
            ink = T.ACCENT if active else T.TEXT
            if active:
                ops.append(("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 12, T.ACCENT_TINT, None))
            ops += [("text", (r.x + r.w // 2, r.y + 24), T.GLYPH[name], f(T.ICON, 22), ink, "mm"),
                    ("text", (r.x + r.w // 2, r.y + 50), labels[name], f(T.SEMI, 15), ink, "mm")]
        typeset.draw(img, ops)

    def static(self) -> np.ndarray:
        key = (self.mode, self.tool, self.dictating, id(self.current_selection), bool(self.results), self.whole,
               self.cloud,
               datetime.now().date() if self.mode == "board" else None, id(self.document) if self.document else None,
               self.loader is not None, self.error,
               tuple(r["path"] for r in self.recent[:RECENT_SHOWN]) if self.document is None else None)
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

    # -- phase 2: the document on the desk (drawn every frame) ------------------------------------------------------

    def _pages(self, img: np.ndarray) -> None:
        vp = img[VIEWPORT.y:VIEWPORT.bottom, VIEWPORT.x:VIEWPORT.right]
        vp[:] = T.DESK
        self.view.draw(vp)
        view, d = self.view, self.document
        for page, notes in self.notes.get(id(d), {}).items():      # phase 4: the notes, over their pages
            if not notes.strokes:
                continue
            m = _PageMap(view, page)
            if m.top > vp.shape[0] or m.top + view.heights()[page] < 0:
                continue
            B.draw_ink(vp, list(notes.strokes.values()), view=m)
        ink = self.inking
        if ink is not None and ink["where"] == "doc" and "stroke" in ink and ink["document"] is d:
            B.draw_ink(vp, [ink["stroke"]], view=_PageMap(view, ink["page"]))

    # -- phase 4: the dictation board (drawn every frame over the static notebook) ------------------------------------

    def _board(self, img: np.ndarray) -> None:
        """The text, the selection and the handwriting: drawn once for each change, then copied each frame."""
        b, a = self.board, TEXT_AREA
        sel = self.current_selection
        key = (b.version, b.scroll, None if sel is None else sel.tokens[:2], self.dictating)
        cached = self._board_cache
        if cached is not None and cached[0] == key:
            img[a.y:a.bottom, a.x:a.right] = cached[1]
        else:
            b.draw(img, writing=self.dictating, selection=sel,
                   hint="Press Voice and speak, or choose Pen and write here.")
            self._board_cache = (key, img[a.y:a.bottom, a.x:a.right].copy())
        ink = self.inking
        if ink is not None and ink["where"] == "board" and "stroke" in ink:
            clip = img[a.y:a.bottom, a.x:a.right]
            B.draw_ink(clip, [ink["stroke"]], view=B._Shift(), shift=(0, b.first_line() * b.layout.line_height))

    def _board_bar(self, img: np.ndarray) -> None:
        parts = board_bar()
        b = bar_box(parts)
        kind, label, detail = (("off", "Voice not available", "Voice is switched off in the settings.")
                               if self.voice is None else self.voice.display(self.now))
        on, paused = self.dictating, self.dictating and self.voice.paused
        enabled = {"dict:toggle": self.voice is not None, "dict:pause": on, "board:undo": self.board.can_undo,
                   "board:redo": self.board.can_redo, "board:clear": self.board.has_content}
        key = (kind, label, detail, on, paused, tuple(enabled.values()))
        self._cached(img, "board_bar", key, (b.x, b.y, b.right, b.bottom), 14,
                     lambda im: self._draw_board_bar(im, parts, b, kind, label, detail, on, paused, enabled))
        r = parts[0][1]
        if on and kind in ("listening", "hearing", "done"):     # how loud the microphone hears: a thin moving bar
            x0, y, x1 = r.x + 12, r.bottom - 3, r.right - 10
            amount = min(max((self.voice.level + 60.0) / 45.0, 0.0), 1.0)
            cv2.line(img, (x0, y), (x1, y), T.SURFACE_2, 3)
            if amount > 0.02:
                cv2.line(img, (x0, y), (x0 + int((x1 - x0) * amount), y), T.GOOD_DOT, 3)

    def _draw_board_bar(self, img, parts, b, kind, label, detail, on, paused, enabled) -> None:
        f = typeset.font
        ops = [("rrect", (b.x, b.y, b.right - 1, b.bottom - 1), 14, T.SURFACE, T.EDGE)]
        for name, r, text in parts:
            if name == "gap":
                ops.append(("rrect", (r.x + r.w // 2, r.y + 10, r.x + r.w // 2, r.bottom - 11), 0, T.EDGE, None))
                continue
            if name == "state":
                dot = {"listening": T.GOOD_DOT, "hearing": T.GOOD_DOT, "done": T.GOOD_DOT, "busy": T.WAIT_DOT,
                       "paused": T.WAIT_DOT, "bad": T.BAD_DOT}.get(kind, T.OFF)
                if kind == "done":
                    ops.append(("text", (r.x + 18, r.y + 12), T.GLYPH["check"], f(T.ICON, 15), T.GOOD_DOT, "mm"))
                elif kind == "bad":
                    ops.append(("text", (r.x + 18, r.y + 12), T.GLYPH["error"], f(T.ICON, 15), T.BAD_DOT, "mm"))
                else:
                    ops.append(("rrect", (r.x + 12, r.y + 6, r.x + 24, r.y + 18), 6, dot, None))
                ops += [("text", (r.x + 34, r.y + 12), typeset.fit(label, f(T.SEMI, 15), r.w - 40), f(T.SEMI, 15),
                         T.BAD_DOT if kind == "bad" else T.TEXT, "lm"),
                        ("text", (r.x + 12, r.y + 30), typeset.fit(detail, f(T.UI, 13), r.w - 20), f(T.UI, 13),
                         T.MUTED, "lm")]
                continue
            ink = T.TEXT if enabled.get(name, True) else T.OFF
            if name == "dict:toggle":
                glyph, text = (T.GLYPH["stop"], "Stop") if on else (T.GLYPH["voice"], "Start")
                if on:
                    ops.append(("rrect", (r.x + 3, r.y + 4, r.right - 4, r.bottom - 5), 10, T.ACCENT_TINT, None))
                    ink = T.ACCENT
            elif name == "dict:pause":
                glyph, text = (T.GLYPH["play"], "Resume") if paused else (T.GLYPH["pause"], "Pause")
            elif name == "board:clear":
                glyph = T.GLYPH["delete"]
            else:
                glyph = T.GLYPH["undo" if name == "board:undo" else "redo"]
            if text:
                ops += [("text", (r.x + 22, r.y + r.h // 2), glyph, f(T.ICON, 16), ink, "mm"),
                        ("text", (r.x + 40, r.y + r.h // 2), text, f(T.SEMI, 15), ink, "lm")]
            else:
                ops.append(("text", (r.x + r.w // 2, r.y + r.h // 2), glyph, f(T.ICON, 18), ink, "mm"))
        typeset.draw(img, ops)

    def _page_bar(self, img: np.ndarray) -> None:
        view = self.view
        b = page_bar_rect()
        current, count = view.current, view.document.count
        enabled = {"page:prev": current > 0, "page:next": current < count - 1, "zoom:out": view.zoom > ZOOMS[0],
                   "zoom:in": view.zoom < ZOOMS[-1], "zoom:fit": view.zoom != 1.0 or view.pan > 0, "docs": True,
                   "notes:undo": bool(self.notes_undo.get(id(self.document))), "find": True}
        key = (current, count, view.zoom, tuple(enabled.values()), self.docs_open, self.find is not None)
        self._cached(img, "page_bar", key, (b.x, b.y, b.right, b.bottom), 14,
                     lambda im: self._draw_page_bar(im, b, current, count, enabled))

    def _draw_page_bar(self, img, b, current, count, enabled) -> None:
        f = typeset.font
        view = self.view
        ops = [("rrect", (b.x, b.y, b.right - 1, b.bottom - 1), 14, T.SURFACE, T.EDGE)]
        for name, r, label in page_bar():
            if name == "gap":
                ops.append(("rrect", (r.x + r.w // 2, r.y + 10, r.x + r.w // 2, r.bottom - 11), 0, T.EDGE, None))
                continue
            if name == "label":
                ops += [("text", (r.x + r.w // 2, r.y + 16), f"Page {current + 1} of {count}", f(T.SEMI, 15), T.TEXT,
                         "mm"),
                        ("text", (r.x + r.w // 2, r.y + 34), f"{int(round(view.zoom * 100))} %", f(T.UI, 13), T.MUTED,
                         "mm")]
                continue
            ink = T.TEXT if enabled[name] else T.OFF
            if (name == "docs" and self.docs_open) or (name == "find" and self.find is not None):
                ops.append(("rrect", (r.x + 2, r.y + 3, r.right - 3, r.bottom - 4), 10, T.ACCENT_TINT, None))
                ink = T.ACCENT
            glyph = BAR_GLYPH[name]
            if label:
                ops += [("text", (r.x + 22, r.y + r.h // 2), glyph, f(T.ICON, 16), ink, "mm"),
                        ("text", (r.x + 40, r.y + r.h // 2), label, f(T.SEMI, 15), ink, "lm")]
            else:
                ops.append(("text", (r.x + r.w // 2, r.y + r.h // 2), glyph, f(T.ICON, 18), ink, "mm"))
        typeset.draw(img, ops)

    def _card(self, img: np.ndarray, title: str, lines: list[str], glyph: str, glyph_ink) -> list:
        from ..learning.sheet import wrap
        f = typeset.font
        c = CARD
        ops = [("rrect", (c.x, c.y, c.right - 1, c.bottom - 1), 14, T.SURFACE, T.EDGE),
               ("text", (c.x + 40, c.y + 44), glyph, f(T.ICON, 24), glyph_ink, "mm"),
               ("text", (c.x + 64, c.y + 44), typeset.fit(title, f(T.SERIF, 21), c.w - 90), f(T.SERIF, 21), T.TEXT,
                "lm")]
        y = c.y + 84
        for line in lines:
            for part in wrap(line, f(T.UI, 15), c.w - 64)[:3]:
                ops.append(("text", (c.x + 32, y), part, f(T.UI, 15), T.MUTED, "lm"))
                y += 22
        return ops

    def _card_loading(self, img: np.ndarray) -> None:
        loader = self.loading
        elapsed = max(0.0, self.now - getattr(loader, "shown_at", self.now))
        loader.shown_at = getattr(loader, "shown_at", self.now)
        ops = self._card(img, f"Opening {loader.path.name}", [loader.status, f"{int(elapsed)} s"],
                         EXTRA_GLYPH["docs"], T.ACCENT)
        c = CARD
        x0, x1, y = c.x + 32, c.right - 32, c.bottom - 48
        width = int((x1 - x0) * 0.3)
        at = x0 + int(((elapsed * 0.45) % 1.0) * (x1 - x0 - width))
        ops += [("rrect", (x0, y, x1, y + 8), 4, T.SURFACE_2, None), ("rrect", (at, y, at + width, y + 8), 4, T.ACCENT,
                                                                           None)]
        typeset.draw(img, ops)

    def _card_error(self, img: np.ndarray) -> None:
        f = typeset.font
        ops = self._card(img, "This file could not be opened", [self.error], EXTRA_GLYPH["error"], rgb_red())
        r, back = self.error_buttons()
        ops += [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 10, T.ACCENT, None),
                ("text", (r.x + 30, r.y + r.h // 2), T.GLYPH["upload"], f(T.ICON, 17), T.ON_ACCENT, "mm"),
                ("text", (r.x + 52, r.y + r.h // 2), "Open another file", f(T.SEMI, 16), T.ON_ACCENT, "lm")]
        if back is not None:
            name = typeset.fit(f"Back to {self.document.name}", f(T.SEMI, 16), back.w - 24)
            ops += [("rrect", (back.x, back.y, back.right - 1, back.bottom - 1), 10, T.SURFACE, T.EDGE),
                    ("text", (back.x + back.w // 2, back.y + back.h // 2), name, f(T.SEMI, 16), T.TEXT, "mm")]
        typeset.draw(img, ops)

    def _doc_list(self, img: np.ndarray) -> None:
        f = typeset.font
        rows = self.doc_rows()
        top, bottom = rows[0].rect.y, rows[-1].rect.bottom
        x0, x1 = rows[0].rect.x, rows[0].rect.right
        ops = [("rrect", (x0 - 6, top - 6, x1 + 5, bottom + 5), 14, T.SURFACE, T.EDGE)]
        for row in rows:
            r = row.rect
            if row.name == "session:clear":
                ops += [("rrect", (r.x + 8, r.y, r.right - 9, r.y), 0, T.SURFACE_2, None),
                        ("text", (r.x + 26, r.y + r.h // 2), T.GLYPH["delete"], f(T.ICON, 16), rgb_red(), "mm"),
                        ("text", (r.x + 46, r.y + r.h // 2), "Clear session", f(T.SEMI, 15), rgb_red(), "lm")]
                continue
            if row.name.startswith("recent:"):
                rec = self.recent[int(row.name[7:])]
                ops += [("text", (r.x + 16, r.y + 17), typeset.fit(rec.get("name", ""), f(T.SEMI, 15), r.w - 32),
                         f(T.SEMI, 15), T.MUTED, "lm"),
                        ("text", (r.x + 16, r.y + 36), typeset.fit("Recent · " + _recent_line(rec), f(T.UI, 13),
                                                                    r.w - 32), f(T.UI, 13), T.MUTED, "lm")]
                continue
            if row.name == "doc:open":
                ops += [("rrect", (r.x + 8, r.y, r.right - 9, r.y), 0, T.SURFACE_2, None),
                        ("text", (r.x + 26, r.y + r.h // 2), T.GLYPH["upload"], f(T.ICON, 16), T.ACCENT, "mm"),
                        ("text", (r.x + 46, r.y + r.h // 2), "Open another file", f(T.SEMI, 15), T.ACCENT, "lm")]
                continue
            d = self.opened[int(row.name[4:])]
            if d is self.document:
                ops.append(("rrect", (r.x + 2, r.y + 2, r.right - 3, r.bottom - 3), 10, T.ACCENT_TINT, None))
            ops += [("text", (r.x + 16, r.y + 17), typeset.fit(d.name, f(T.SEMI, 15), r.w - 32), f(T.SEMI, 15), T.TEXT,
                     "lm"),
                    ("text", (r.x + 16, r.y + 36), f"{d.kind_name} · {d.count} page{'s' if d.count != 1 else ''}",
                     f(T.UI, 13), T.MUTED, "lm")]
        typeset.draw(img, ops)

    def _text_status(self, img: np.ndarray) -> None:
        heading, line = self.text_status()
        if not heading:
            return
        self._foot(img, heading, line)

    def _foot(self, img: np.ndarray, heading: str, line: str) -> None:
        f = typeset.font
        y = USE_SELECTION.bottom + 26
        self._cached(img, "foot", (heading, line), (LEFT.x + 12, y - 14, LEFT.right - 12, y + 36), 0,
                     lambda im: typeset.draw(im, [
                         ("text", (LEFT.x + 22, y), heading, f(T.SEMI, 14), T.MUTED, "lm"),
                         ("text", (LEFT.x + 22, y + 22), typeset.fit(line, f(T.UI, 14), LEFT.w - 40), f(T.UI, 14),
                          T.TEXT, "lm")]))

    def _find_bar(self, img: np.ndarray) -> None:
        f = self.find
        parts = find_bar()
        a, b = parts[0][1], parts[-1][1]
        n, at = len(f["matches"]), f["at"]
        key = (f["query"], f["typing"], n, at, f.get("searched"))

        def draw(im):
            ft = typeset.font
            ops = [("rrect", (a.x - 6, a.y - 5, b.right + 5, b.bottom + 4), 14, T.SURFACE, T.EDGE)]
            for name, r in parts:
                if name == "find:type":
                    ops.append(("rrect", (r.x, r.y + 2, r.right - 1, r.bottom - 3), 10, T.SURFACE,
                                T.ACCENT if f["typing"] else T.EDGE))
                    text = f["query"] + ("|" if f["typing"] else "")
                    if text:
                        ops.append(("text", (r.x + 12, r.y + r.h // 2), typeset.fit(text, ft(T.UI, 15), r.w - 24),
                                    ft(T.UI, 15), T.TEXT, "lm"))
                    else:
                        ops.append(("text", (r.x + 12, r.y + r.h // 2), "Type a word on the laptop", ft(T.ITALIC, 14),
                                    T.MUTED, "lm"))
                elif name == "find:count":
                    label = (f"{at + 1} of {n}" if n else ("No match" if f.get("searched") else ""))
                    ops.append(("text", (r.x + r.w // 2, r.y + r.h // 2), label, ft(T.SEMI, 14),
                                T.TEXT if n else T.MUTED, "mm"))
                else:
                    glyph = {"find:prev": EXTRA_GLYPH["prev"], "find:next": EXTRA_GLYPH["next"],
                             "find:close": "\ue711"}[name]
                    ink = T.TEXT if (n or name == "find:close") else T.OFF
                    ops.append(("text", (r.x + r.w // 2, r.y + r.h // 2), glyph, ft(T.ICON, 16), ink, "mm"))
            typeset.draw(im, ops)
        self._cached(img, "find", key, (a.x - 6, a.y - 5, b.right + 6, b.bottom + 5), 14, draw)

    def _palette(self, img: np.ndarray) -> None:
        targets = self.palette_targets()
        a, b = targets[0].rect, targets[-1].rect
        current = self.ink[self.mode]

        def draw(im):
            f = typeset.font
            ops = [("rrect", (a.x - 8, a.y - 8, b.right + 7, b.bottom + 7), 14, T.SURFACE, T.EDGE)]
            for t, (key, label, colour) in zip(targets, INKS):
                r = t.rect
                if key == current:
                    ops.append(("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 10, T.ACCENT_TINT, T.ACCENT))
                cx, cy = r.x + r.w // 2, r.y + 18
                if key == "highlight":
                    ops.append(("rrect", (cx - 16, cy - 7, cx + 16, cy + 7), 3, colour, None))
                else:
                    ops.append(("rrect", (cx - 9, cy - 9, cx + 9, cy + 9), 9, colour, None))
                ops.append(("text", (cx, r.y + 38), "Marker" if key == "highlight" else label, f(T.SEMI, 12), T.TEXT,
                            "mm"))
            typeset.draw(im, ops)
        self._cached(img, "palette", (current,), (a.x - 8, a.y - 8, b.right + 8, b.bottom + 8), 14, draw)

    def _board_status(self, img: np.ndarray) -> None:
        """The sidebar's foot on the board: what is on it."""
        words, strokes = self.board.word_count(), len(self.board.ink.strokes)
        line = f"{words} word{'s' if words != 1 else ''} dictated · {strokes} handwritten"
        self._foot(img, "On the board", line)

    def _notice(self, img: np.ndarray) -> None:
        from ..learning.sheet import wrap
        if not self.notice or self.now > self.notice_until:
            return
        f = typeset.font(T.SEMI, 16)
        laid = self.__dict__.get("_notice_laid")
        if laid is None or laid[0] != self.notice:
            lines = wrap(self.notice, f, CENTRE.w - 120)[:2]
            laid = self._notice_laid = (self.notice, lines, max(int(typeset.width(line, f)) for line in lines) + 40)
        lines, width = laid[1], laid[2]
        x0 = CENTRE.x + (CENTRE.w - width) // 2
        y1 = bar_rect().y - 14 if not self.palette_open else self.palette_targets()[0].rect.y - 22   # above the inks
        y0 = y1 - 22 - 24 * len(lines)
        ops = ([("rrect", (x0, y0, x0 + width, y1), 16, T.TOAST, None)]
               + [("text", (x0 + 20, y0 + 23 + 24 * i), line, f, T.ON_ACCENT, "lm") for i, line in enumerate(lines)])
        self._cached(img, "notice", self.notice, (x0, y0, x0 + width + 1, y1 + 1), 16, lambda im: typeset.draw(im, ops))

    def frame(self, cursor=None, light=None) -> np.ndarray:
        self._poll_loader()
        img = self.static().copy()
        if self.mode == "document":
            if self.loading is not None:
                self._card_loading(img)
            elif self.error:
                self._card_error(img)
            elif self.view is not None:
                self._pages(img)
                self._highlights(img)
                self._page_bar(img)
                self._ctx_bar(img)
                if self.find is not None:
                    self._find_bar(img)
                if self.docs_open:
                    self._doc_list(img)
            self._text_status(img)
        else:
            self._board(img)
            self._board_bar(img)
            self._ctx_bar(img)
            self._board_status(img)
        if self.result is not None:
            self._results_panel(img)
        self._ask_box(img)
        held = next((t for t in self.targets() if self.held is not None and t.name == self.held[0]
                     and (t.rect.x, t.rect.y) == self.held[1:]), None)
        if held is not None and self.progress > 0.02:
            r = held.rect
            cv2.line(img, (r.x + 10, r.bottom - 4), (r.x + 10 + int((r.w - 20) * min(self.progress, 1.0)), r.bottom - 4),
                     T.ACCENT, 4, cv2.LINE_AA)
        if self.palette_open:
            self._palette(img)
        self._notice(img)
        if light is not None:
            from ..display.handlight import paint
            paint(img, light)
        if cursor is not None:
            c = (int(round(cursor[0])), int(round(cursor[1])))
            writes = self.tool in ("pen", "eraser") and self._ink_place(cursor) is not None
            if writes and self.tool == "eraser":         # the eraser's reach
                cv2.circle(img, c, int(ERASER_PX), T.MUTED, 2, cv2.LINE_AA)
            elif writes:                                 # where the pen writes: the fingertip
                cv2.circle(img, c, 5, self._pen()[0], -1, cv2.LINE_AA)
            cv2.circle(img, c, CURSOR_RADIUS, T.TEXT, 5, cv2.LINE_AA)
            cv2.circle(img, c, CURSOR_RADIUS, (255, 255, 255), 3, cv2.LINE_AA)
            if self.select_progress > 0.05:              # holding still to select: the ring fills
                cv2.ellipse(img, c, (CURSOR_RADIUS, CURSOR_RADIUS), -90, 0, 360 * min(self.select_progress, 1.0),
                            T.ACCENT, 6, cv2.LINE_AA)
        return img

    # -- phase 3: drawing the selection and the results ---------------------------------------------------------

    def _highlights(self, img: np.ndarray) -> None:
        from .selection import boxes
        view, sel = self.view, self.selection
        vp = img[VIEWPORT.y:VIEWPORT.bottom, VIEWPORT.x:VIEWPORT.right]
        if sel is not None and sel.document == self.document.name:
            for b in boxes(sel, self.page_layout(sel.page)):
                x0, y0, x1, y1 = (int(round(v)) for v in view.to_viewport(sel.page, b))
                x0, y0 = max(0, x0 - 2), max(0, y0 - 2)
                x1, y1 = min(vp.shape[1], x1 + 2), min(vp.shape[0], y1 + 2)
                if x1 <= x0 or y1 <= y0:
                    continue
                if sel.unit != "area":                    # a highlighter: white paper yellow, the black text black
                    region = vp[y0:y1, x0:x1].astype(np.float32)
                    marked = region * (np.array(HIGHLIGHT, np.float32) / 255.0)
                    vp[y0:y1, x0:x1] = (region * (1 - HIGHLIGHT_ALPHA) + marked * HIGHLIGHT_ALPHA).astype(np.uint8)
                else:
                    cv2.rectangle(vp, (x0, y0), (x1 - 1, y1 - 1), T.ACCENT, 3, cv2.LINE_AA)
        f = self.find
        if f is not None and f["matches"]:                # phase 5: Find's matches
            top, bottom = view.scroll, view.scroll + view.vh
            tops, heights = view.tops(), view.heights()
            for k, (page, a, b) in enumerate(f["matches"]):
                if tops[page] > bottom or tops[page] + heights[page] < top:
                    continue
                lay = self.page_layout(page)
                for i in range(a, b + 1):
                    x0, y0, x1, y1 = (int(round(v)) for v in view.to_viewport(page, lay.words[i].box))
                    x0, y0 = max(0, x0 - 2), max(0, y0 - 2)
                    x1, y1 = min(vp.shape[1], x1 + 2), min(vp.shape[0], y1 + 2)
                    if x1 <= x0 or y1 <= y0:
                        continue
                    if k == f["at"]:                     # the current one: filled, as a highlighter in orange
                        region = vp[y0:y1, x0:x1].astype(np.float32)
                        vp[y0:y1, x0:x1] = (region * (np.array(FIND_COLOUR, np.float32) / 255.0)).astype(np.uint8)
                    else:
                        cv2.rectangle(vp, (x0, y0), (x1 - 1, y1 - 1), FIND_COLOUR, 2)
        if self.area_start is not None:
            page, ax, ay = self.area_start
            x, y, _, _ = view.to_viewport(page, (ax, ay, ax, ay))
            c = (int(x), int(y))
            cv2.drawMarker(vp, c, T.ACCENT, cv2.MARKER_CROSS, 26, 3, cv2.LINE_AA)
            cv2.circle(vp, c, 7, T.ACCENT, 2, cv2.LINE_AA)

    def _ctx_bar(self, img: np.ndarray) -> None:
        f = typeset.font
        targets = self.ctx_targets()
        if not targets:
            return
        a, b = targets[0].rect, targets[-1].rect
        ops = [("rrect", (a.x - 5, a.y - 5, b.right + 4, b.bottom + 4), 14, T.TEXT, None)]
        for t in targets:
            r = t.rect
            ops.append(("text", (r.x + r.w // 2, r.y + r.h // 2), t.label, f(T.SEMI, 15), T.ON_ACCENT, "mm"))
        key = tuple((t.name, t.rect.x, t.rect.y) for t in targets)
        self._cached(img, "ctx", key, (a.x - 5, a.y - 5, b.right + 5, b.bottom + 5), 14,
                     lambda im: typeset.draw(im, ops))

    def _results_panel(self, img: np.ndarray) -> None:
        f = typeset.font
        ops = []
        for name, r, glyph in self.nav_rects():
            enabled = {"res:prev": self.shown_result > 0, "res:next": self.shown_result < len(self.results) - 1,
                       "res:copy": self.result.status == "done"}.get(name, True)
            ink = T.TEXT if enabled else T.OFF
            ops.append(("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 10, T.SURFACE, T.EDGE))
            if name == "res:copy":
                ops += [("text", (r.x + 16, r.y + r.h // 2), glyph, f(T.ICON, 14), ink, "mm"),
                        ("text", (r.x + 29, r.y + r.h // 2), "Copy", f(T.SEMI, 14), ink, "lm")]
            else:
                ops.append(("text", (r.x + r.w // 2, r.y + r.h // 2), glyph, f(T.ICON, 16), ink, "mm"))
        label_x = int(RIGHT.x + 22 + typeset.width("Results", f(T.SEMI, 15)) + 8)
        ops.append(("text", (label_x, TOP + 28), f"{self.shown_result + 1} of {len(self.results)}", f(T.UI, 13),
                    T.MUTED, "lm"))
        typeset.draw(img, ops)
        items, height = self._result_items()
        r = self.result
        if r.follow:                                    # phase 5: the latest question in view, under the panel's top
            r.follow = False
            tops = [it[2] for it in items if it[0] == "box" and it[5] == T.ACCENT_TINT]
            if tops:
                self.result_scroll = max(tops) - 8
        self._clamp_results()
        v = RESULTS_VIEW
        key = (self._result_cache[0], int(round(self.result_scroll)))
        cached = getattr(self, "_panel_cache", None)
        if cached is not None and cached[0] == key:     # typeset once per answer and scroll (live: ~5 ms a frame)
            img[v.y:v.bottom, v.x:v.right] = cached[1]
            self._panel_extras(img, height)
            return
        canvas = np.full((v.h, v.w, 3), T.SURFACE, np.uint8)
        ops = []
        dy = -int(round(self.result_scroll))
        for it in items:
            if it[0] == "box":
                _, x0, y0, x1, y1, fill, edge = it
                if y1 + dy < 0 or y0 + dy > v.h:
                    continue
                ops.append(("rrect", (x0, y0 + dy, x1 - 1, y1 + dy - 1), 6, fill, edge))
            elif it[0] == "text":
                _, x, y, text, font, colour = it
                if -30 < y + dy < v.h + 30:
                    ops.append(("text", (x, y + dy), text, font, colour, "lm"))
            elif it[0] == "target":
                _, name, x0, y0, x1, y1, label, state = it
                if y1 + dy < 0 or y0 + dy > v.h:
                    continue
                fill, ink, edge = T.SURFACE, T.TEXT, T.EDGE
                if state == "on":
                    fill, ink, edge = T.ACCENT_TINT, T.ACCENT, T.ACCENT
                elif state == "primary":
                    fill, ink, edge = T.ACCENT, T.ON_ACCENT, None
                elif state == "good":
                    from .results import GOOD, TINT_GOOD
                    fill, ink, edge = TINT_GOOD, GOOD, GOOD
                elif state == "bad":
                    from .results import BAD, TINT_BAD
                    fill, ink, edge = TINT_BAD, BAD, BAD
                ops += [("rrect", (x0, y0 + dy, x1 - 1, y1 + dy - 1), 10, fill, edge),
                        ("text", (x0 + 12, (y0 + y1) // 2 + dy), typeset.fit(label, f(T.SEMI, 14), x1 - x0 - 20),
                         f(T.SEMI, 14), ink, "lm")]
        typeset.draw(canvas, ops)
        self._panel_cache = (key, canvas)
        img[v.y:v.bottom, v.x:v.right] = canvas
        self._panel_extras(img, height)

    def _cached(self, img: np.ndarray, name: str, key, box, radius: int, draw) -> None:
        """Phase 4 (a frame cost 26 ms on the board, mostly text set again every frame): `draw(img)` paints only
        inside `box` (x0, y0, x1, y1), a rounded box of `radius`; it runs once for each `key`, and later frames paste
        what it painted (inside the rounded shape: what lies under its corners shows through)."""
        x0, y0, x1, y1 = (int(v) for v in box)
        x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, img.shape[1]), min(y1, img.shape[0])
        if x1 <= x0 or y1 <= y0:
            return
        cache = self.__dict__.setdefault("_patches", {})
        hit = cache.get(name)
        if hit is not None and hit[0] == (key, (x0, y0, x1, y1)):
            np.copyto(img[y0:y1, x0:x1], hit[1], where=hit[2])
            return
        draw(img)
        mask = _rounded_mask((y1 - y0, x1 - x0), (0, 0, x1 - x0 - 1, y1 - y0 - 1), radius)[..., None] > 0
        cache[name] = ((key, (x0, y0, x1, y1)), img[y0:y1, x0:x1].copy(), mask)

    def _ask_box(self, img: np.ndarray) -> None:
        """Phase 5: what a question is about, the box (typed on the laptop) and the mic (said)."""
        _, about = self.ask_target()
        listening = self.voice_question is not None
        state = self.voice.display(self.now)[1] if listening and self.voice is not None else ""
        key = (about, self.typing_question, self.question, listening, state, self.cloud)
        box, mic = ASK_BOX, ASK_MIC

        def draw(im):
            f = typeset.font
            ops = [("rrect", (RIGHT.x + 12, ASK_ABOUT_Y - 16, RIGHT.right - 12, ASK_ABOUT_Y - 16), 0, T.EDGE, None),
                   ("text", (box.x + 2, ASK_ABOUT_Y), typeset.fit(about, f(T.UI, 13), RIGHT.w - 30), f(T.UI, 13),
                    T.MUTED, "lm")]
            on = self.typing_question
            ops.append(("rrect", (box.x, box.y, box.right - 1, box.bottom - 1), 12, T.SURFACE,
                        T.ACCENT if on else T.EDGE))
            if on:
                text, ink, font = self.question + "|", T.TEXT, f(T.UI, 15)
                while typeset.width(text, font) > box.w - 24 and len(text) > 1:
                    text = text[1:]                     # the end of a long question in view
            elif listening:
                text = f"{state}: say your question..." if state else "Listening..."
                ink, font = T.ACCENT, f(T.SEMI, 14)
            else:
                text, ink, font = "Ask a question...", T.MUTED, f(T.ITALIC, 15)
            ops.append(("text", (box.x + 12, box.y + box.h // 2), typeset.fit(text, font, box.w - 24), font, ink, "lm"))
            ops += [("rrect", (mic.x, mic.y, mic.right - 1, mic.bottom - 1), 12, T.ACCENT if listening else T.SURFACE,
                     None if listening else T.EDGE),
                    ("text", (mic.x + mic.w // 2, mic.y + mic.h // 2), T.GLYPH["voice"], f(T.ICON, 19),
                     T.ON_ACCENT if listening else T.TEXT, "mm")]
            typeset.draw(im, ops)
        self._cached(img, "ask", key, (RIGHT.x + 1, ASK_ABOUT_Y - 18, RIGHT.right, H - 6), 0, draw)

    def _panel_extras(self, img: np.ndarray, height: int) -> None:
        """The scroll bar and, while the AI writes, the moving bar (drawn every frame)."""
        v = RESULTS_VIEW
        if height > v.h:                                  # where in the answer: a thin bar at the panel's edge
            top = int(v.y + v.h * self.result_scroll / height)
            size = max(24, int(v.h * v.h / height))
            cv2.line(img, (RIGHT.right - 6, top), (RIGHT.right - 6, min(v.bottom, top + size)), T.EDGE, 4, cv2.LINE_AA)
        if self.result.status == "working" or any(t.status == "working" for t in self.result.turns):
            x0, x1, y = v.x, v.right, v.y + 92 if self.result.status == "working" else v.bottom - 4
            width = int((x1 - x0) * 0.3)
            at = x0 + int((((time.perf_counter() - self.result.started) * 0.45) % 1.0) * (x1 - x0 - width))
            typeset.draw(img, [("rrect", (x0, y, x1, y + 6), 3, T.SURFACE_2, None),
                               ("rrect", (at, y, at + width, y + 6), 3, T.ACCENT, None)])
