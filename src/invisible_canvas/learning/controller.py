"""AI Learning's blackboard controller (brain.md §9.20, phase 1). Pure: no camera, no drawing, no disk.

It takes the interaction engine's events (D46: pointing = use the tool, any other hand = cursor only) and the cursor,
and keeps the board: PEN draws, ERASER rubs out only the ink it touches, SELECT draws a loop round strokes (the D53
loop closing; nothing inside it = deselect), UNDO / REDO, CLEAR (held 2 s). A stroke never starts on, and ends
when it reaches, a bar, the sidebar or an open panel (as Invisible Canvas, D56); nothing is drawn until the pen
lifts. Buttons are pressed by holding the cursor on them. What the app must do outside the board (go home, list,
create or open projects) is put in `requests` for the app's loop to take.

D89 (the user's three modes): AI CORE CONCEPTS, DEEP LEARNING, PRACTICE (`mode`), shown on the lesson sheet at the
right of the board (`sheet_open`; nothing is drawn on it). A mode without a topic yet asks the app to read the board
("understand"), then shows that mode; pressing the mode on show again folds the sheet away (or retries after a
failure); the topic and every mode's content stay when switching (the lesson belongs to the board). PRACTICE: MCQ
options are marked at once; TYPE MY ANSWER takes the laptop keyboard (`type_key`: Enter sends, Esc cancels)."""

from __future__ import annotations

from collections import Counter

from ..canvas.history import AddStroke, History, ReplaceStrokes
from ..canvas.model import Canvas, Stroke
from ..canvas.selection import select_in_loop
from . import theme
from .layout import Button, LearningLayout
from .lesson import MODES, Lesson
from .sheet import SheetGeometry, build, max_scroll, visible_buttons

NOTICE_S = 4.0
SCROLL_STEP = 0.7          # of the sheet's height per press of an arrow
TYPED_MAX = 400            # characters of a typed answer
# D90 (user: "scroll with 2 fingers, index and middle"): two fingers held apart (a V) over the sheet drag its content
# as on a touch screen. Read from the fold angles the tracker already gives (vision/gestures.py, unchanged): index and
# middle extended, ring curled, the two tips apart (a merged "phantom" middle finger, D48, is one pointing finger).
# Two fingers held together are read as pointing (R31) and cannot be told from it.
TWO_EXTENDED_MAX, TWO_CURLED_MIN, TWO_GAP_MIN = 45.0, 60.0, 0.35
DRAG_DEAD_PX = 10.0        # the hand moves this far before the content follows (a still V does nothing)
DRAG_GAIN = 1.6            # content px per hand px: a long lesson in a few strokes


def two_fingers(shape) -> bool:
    """D90: index and middle extended and apart, ring curled (a V), from a `vision.gestures.HandShape`."""
    if shape is None:
        return False
    fold = shape.fold_deg
    gap = shape.tip_gap                  # D90b: the real field names (the wall test found `gap` never set: 0 V frames)
    return (fold["index"] <= TWO_EXTENDED_MAX and fold["middle"] <= TWO_EXTENDED_MAX
            and fold["ring"] >= TWO_CURLED_MIN and not shape.phantom_middle
            and gap is not None and gap >= TWO_GAP_MIN)


class Dwell:
    """Hold the cursor on a button to press it once; moving off it arms it again (D46). D89: a button with `repeat_s`
    is pressed again every `repeat_s` while it is still held (the sheet's scroll arrows)."""

    def __init__(self):
        self.name: str | None = None
        self.dwell_s = 1.0
        self.since = 0.0
        self.elapsed = 0.0
        self.fired = False
        self._last_fire = 0.0

    def update(self, t: float, button: Button | None) -> Button | None:
        if button is None:
            self.name = None
            return None
        if button.name != self.name:
            self.name, self.dwell_s, self.since, self.elapsed, self.fired = button.name, button.dwell_s, t, 0.0, False
            return None
        self.elapsed = t - self.since
        if not self.fired and self.elapsed >= self.dwell_s:
            self.fired, self._last_fire = True, t
            return button
        if self.fired and button.repeat_s > 0 and t - self._last_fire >= button.repeat_s:
            self._last_fire = t
            return button
        return None

    @property
    def progress(self) -> tuple[str, float] | None:
        """(the button's name, 0..1) while a press is coming."""
        if self.name is None or self.fired:
            return None
        return self.name, min(self.elapsed / self.dwell_s, 1.0)


class LearningController:
    def __init__(self, layout: LearningLayout, canvas: Canvas | None = None):
        self.layout = layout
        self.canvas = canvas if canvas is not None else Canvas(layout.size)
        self.history = History()
        self.tool, self.ink, self.size = "pen", theme.DEFAULT_INK, "medium"
        self.sidebar_open = True
        self.palette_open = False
        self.panel: str | None = None                  # "recent"
        self.projects: list[tuple[str, str]] = []      # (id, title) for RECENT, newest first; set by the app
        self.title = ""                                # the open project's title (shown in the top bar)
        self.project_id = ""                           # D91: the open project (highlighted in RECENT)
        self.selection: list[int] = []
        self._selected_at: tuple | None = None         # the ink when the selection was made (UNDO deselects)
        self.active: Stroke | None = None
        self.loop: list | None = None
        self._erase: dict | None = None
        self.blocked: str | None = None                # why the pointing draws nothing until the pen lifts
        self.dwell = Dwell()
        self.requests: list[str] = []
        self.log: Counter = Counter()
        self.notice, self.notice_until = "", 0.0
        self.now = 0.0
        # D89: the three modes and the lesson sheet
        self.ai = True                                 # the app sets False without the AI: no UNDERSTAND, no modes
        self.mode = "core"
        self.sheet_open = False
        self.lesson = Lesson()                         # the app keeps it the runner's
        self.busy = {m: False for m in MODES}          # set by the app every frame
        self.reading = False
        self.ai_status = ""                            # D93: "gemini" | "ollama" | "unavailable" (set by the app)
        self.scroll = {m: 0 for m in MODES}
        self.typing, self.typed = False, ""
        self.typing_for = "answer"                     # D92: "answer" (PRACTICE) or "topic"; D97: "research"
        self._content: tuple | None = None
        self._answered: tuple | None = None            # (lesson, question, answered) when the content was laid out
        self._two: dict | None = None                  # D90: the two-finger drag going on

    # -- what is where ------------------------------------------------------------------------------------------

    @property
    def board_rect(self):
        return self.layout.board(self.sidebar_open)

    def palette(self):
        return self.layout.palette(list(theme.INKS))

    def recent(self):
        return self.layout.recent_panel(self.projects)

    @property
    def board_card(self):
        """D91: the white board card (up to the AI panel when it is shown)."""
        return self.layout.card(self.board_rect, self.sheet_geo().rect.x if self.sheet_shown else None)

    @property
    def sheet_shown(self) -> bool:
        return self.ai and self.sheet_open

    def sheet_geo(self) -> SheetGeometry:
        return SheetGeometry(self.board_rect)

    def content(self):
        """The sheet's laid-out content for the mode on show (laid out again only when something in it changed)."""
        geo = self.sheet_geo()
        key = (id(self.lesson), self.lesson.version, self.mode, self.busy[self.mode], self.typing, self.typed,
               self.typing_for, geo.content.w)
        if self._content is None or self._content[0] != key:
            self._content = (key, build(self.lesson, self.mode, geo.content.w, self.busy[self.mode], self.typing,
                                        self.typed, self.typing_for))
            answered = (id(self.lesson), self.lesson.current, self.lesson.answer is not None)
            if self.mode == "practice" and answered != self._answered and answered[2]:
                # an answer was just marked: its marking and NEXT QUESTION in view (below the options)
                self.scroll["practice"] = max_scroll(self._content[1], geo)
            self._answered = answered
        return self._content[1]

    def sheet_buttons(self) -> list[Button]:
        geo, content = self.sheet_geo(), self.content()
        scroll = self.scroll[self.mode] = min(self.scroll[self.mode], max_scroll(content, geo))
        shown = [Button("sheet:up", "", "", geo.up, repeat_s=0.6), Button("sheet:down", "", "", geo.down, repeat_s=0.6)]
        return shown + [Button(b.name, "", "", rect) for b, rect in visible_buttons(content, geo, scroll)
                        if b.style != "off"]

    def buttons(self) -> list[Button]:
        """The buttons on the wall now, the top-most first (an open palette or panel lies over the board)."""
        shown: list[Button] = []
        if self.palette_open:
            shown += self.palette()[1]
        if self.panel == "recent":
            shown += self.recent()[1]
        if self.sheet_shown:
            shown += self.sheet_buttons()
        shown += [self.layout.menu] + ([self.layout.understand] if self.ai else []) + [self.layout.check,
                                                                                    self.layout.home]
        if self.sidebar_open:
            shown += self.layout.nav
        return shown + self.layout.tools + (self.layout.modes if self.ai else [])

    def hit(self, point) -> Button | None:
        return next((b for b in self.buttons() if b.contains(point)), None)

    def ui_at(self, point) -> bool:
        """Is `point` on something that is not the board (a bar, the sidebar, the palette, a panel)?"""
        lay = self.layout
        if lay.top_bar.contains(point) or lay.bottom_bar.contains(point):
            return True
        if self.sidebar_open and lay.sidebar.contains(point):
            return True
        if self.palette_open and self.palette()[0].contains(point):
            return True
        if self.panel == "recent" and self.recent()[0].contains(point):
            return True
        if self.sheet_shown and self.sheet_geo().rect.contains(point):
            return True
        return not self.board_card.contains(point)        # D91: only the white board card is drawn on

    def show_notice(self, text: str, seconds: float = NOTICE_S) -> None:
        self.notice, self.notice_until = text, self.now + seconds

    @property
    def notice_text(self) -> str:
        return self.notice if self.now < self.notice_until else ""

    # -- the engine's events --------------------------------------------------------------------------------------

    def handle(self, events) -> None:
        for e in events:
            handler = getattr(self, "_" + e.kind, None)
            if handler is None:
                self.log[f"ignored:{e.kind}"] += 1
                continue
            handler(e)

    def _stroke_start(self, e) -> None:
        self.blocked = None
        if e.point is None or self.ui_at(e.point):
            self.blocked = "ui"
            self.log["strokes_refused_on_ui"] += 1
            self.active = self.loop = self._erase = None
            return
        self._begin(e.point)

    def _begin(self, point) -> None:
        if self.tool == "pen":
            self.active = Stroke(self.canvas.new_id(), theme.INKS[self.ink], theme.SIZES[self.size])
            self.active.append(point)
        elif self.tool == "eraser":
            self._erase = {"removed": {}, "created": set()}
            self._erase_at(point)
        elif self.tool == "select":
            self.loop = [point]

    def _stroke_point(self, e) -> None:
        if self.blocked is not None or e.point is None:
            return
        if self.ui_at(e.point):                        # D56: ends here, as a pen lift would
            self._finish()
            self.blocked = "ui"
            self.log["strokes_ended_on_ui"] += 1
            return
        if self.active is not None:
            self.active.append(e.point)
        elif self._erase is not None:
            self._erase_at(e.point)
        elif self.loop is not None:
            self.loop.append(e.point)

    def _stroke_end(self, e) -> None:
        self._finish()
        self.blocked = None

    def _erase_at(self, point) -> None:
        removed, created = self.canvas.erase(point, theme.ERASER_RADIUS[self.size])
        group = self._erase
        for s in removed:
            if s.id in group["created"]:
                group["created"].discard(s.id)          # a piece from earlier in this gesture: not an original
            else:
                group["removed"][s.id] = s
        group["created"].update(s.id for s in created)

    def _finish(self) -> None:
        if self.active is not None and self.active.points:
            self.history.do(AddStroke(self.active), self.canvas)
            self.log["strokes"] += 1
        self.active = None
        group, self._erase = self._erase, None
        if group and (group["removed"] or group["created"]):
            added = [self.canvas.strokes[i] for i in sorted(group["created"]) if i in self.canvas.strokes]
            self.history.record(ReplaceStrokes(list(group["removed"].values()), added))
            self.log["erases"] += 1
        loop, self.loop = self.loop, None
        if loop is not None:
            self.selection = select_in_loop(self.canvas, loop)
            self._selected_at = self._ink_state() if self.selection else None
            self.log["selections" if self.selection else "selections_empty"] += 1

    def _ink_state(self) -> tuple:
        return (id(self.canvas), self.canvas.version)

    def live_selection(self) -> list[int]:
        """The selected strokes still on the board (an erase or UNDO can take some away)."""
        self.selection = [i for i in self.selection if i in self.canvas.strokes]
        return self.selection

    # -- buttons --------------------------------------------------------------------------------------------------

    def update_pointer(self, t: float, cursor) -> None:
        """Every frame, with the engine's cursor (None: no hand)."""
        self.now = t
        pressed = self.dwell.update(t, None if cursor is None else self.hit(cursor))
        if pressed is not None:
            self.press(pressed.name)

    def press(self, name: str) -> None:
        self.log[f"press:{name}"] += 1
        if name.startswith("ink:"):
            self.ink, self.tool, self.palette_open = name[4:], "pen", False
        elif name.startswith("delete:"):              # D91: the x of a board in RECENT (held 2 s)
            self.requests.append(name)
        elif name.startswith("project:"):
            self.panel = None
            self.requests.append("new_project" if name == "project:new" else "open:" + name[8:])
        elif name == "menu":
            self.sidebar_open = not self.sidebar_open
            if not self.sidebar_open:
                self.panel = None
        elif name == "home":
            self.requests.append("home")
        elif name == "check":                          # D87
            self.requests.append("check_setup")
        elif name == "understand":                     # D89
            self.sheet_open = True
            self.requests.append("understand")
        elif name.startswith("mode:"):
            self.choose_mode(name[5:])
        elif name in ("sheet:up", "sheet:down"):
            geo = self.sheet_geo()
            step = int(geo.content.h * SCROLL_STEP) * (-1 if name == "sheet:up" else 1)
            self.scroll[self.mode] = min(max(self.scroll[self.mode] + step, 0), max_scroll(self.content(), geo))
        elif name.startswith("level:"):
            self.requests.append("newset:" + name[6:])
        elif name.startswith("option:"):
            if self.lesson.choose(int(name[7:])) is not None:
                self.log["practice:answered"] += 1
        elif name == "practice:type":
            self.typing, self.typed, self.typing_for = True, "", "answer"
        elif name.startswith("alt:"):                  # D92: another reading of the board
            k = int(name[4:])
            if k < len(self.lesson.alternatives):
                self.requests.append("topic:" + self.lesson.alternatives[k])
        elif name == "topic:type":                     # D92: the topic typed on the laptop
            self.typing, self.typed, self.typing_for = True, "", "topic"
            self.scroll[self.mode] = 0
        elif name in ("web:new", "web:type"):          # D97: a (new) Web Research query, typed on the laptop
            r = self.lesson.research
            self.typing, self.typing_for = True, "research"
            self.typed = (r or {}).get("query") or self.lesson.topic if name == "web:type" else ""
            self.scroll["research"] = 0
        elif name.startswith("web:source:"):           # D97: a source opened in the laptop's browser
            self.requests.append(name)
        elif name == "web:search":                     # D97: the query searched in the laptop's browser
            self.requests.append(name)
        elif name == "practice:next":
            self.lesson.next()
            self.scroll["practice"] = 0
        elif name == "practice:new":
            self.requests.append("newset:" + self.lesson.level)
        elif name == "nav:learn":
            self.panel = None
        elif name == "nav:recent":
            self.panel = None if self.panel == "recent" else "recent"
            if self.panel == "recent":
                self.requests.append("list_projects")
        elif name in ("pen", "eraser", "select"):
            if name == "select" and self.tool == "select" and self.live_selection():
                self.deselect()
            self.tool, self.palette_open = name, False
        elif name == "size":
            order = theme.SIZE_ORDER
            self.size = order[(order.index(self.size) + 1) % len(order)]
        elif name == "colour":
            self.palette_open = not self.palette_open
        elif name == "undo":
            self.undo()
        elif name == "redo":
            self.redo()
        elif name == "clear":
            self.clear()

    def two_finger_scroll(self, cursor, two: bool) -> bool:
        """D90: every frame. While a V (`two`) is held over the sheet, the content follows the hand up and down (after
        `DRAG_DEAD_PX`); True while the V is over the sheet (then nothing is pressed: the V scrolls, it never
        presses). The drag starts again from the current place each time the V comes back."""
        if not two or cursor is None or not self.sheet_shown or not self.sheet_geo().rect.contains(cursor):
            self._two = None
            return False
        if self._two is None:
            self._two = {"y0": float(cursor[1]), "scroll0": self.scroll[self.mode], "moving": False}
            self.log["two_finger:started"] += 1
            return True
        dy = float(cursor[1]) - self._two["y0"]
        if not self._two["moving"] and abs(dy) < DRAG_DEAD_PX:
            return True
        self._two["moving"] = True
        geo = self.sheet_geo()
        new = int(round(self._two["scroll0"] - dy * DRAG_GAIN))   # the hand up: the content up (further on)
        new = min(max(new, 0), max_scroll(self.content(), geo))
        if new != self.scroll[self.mode]:
            self.log["two_finger:scrolled_px"] += abs(new - self.scroll[self.mode])
            self.scroll[self.mode] = new
        return True

    @property
    def scrolling(self) -> bool:
        return self._two is not None

    def choose_mode(self, mode: str) -> None:
        """D89: show `mode`; with no topic yet, read the board first; the mode on show pressed again folds the sheet
        away, or retries after a failure."""
        if mode != self.mode:
            self.typing = False
        lesson = self.lesson
        if mode == "research":                         # D97: on demand, needs no topic from the board
            if mode == self.mode and self.sheet_open and not self.typing:
                self.sheet_open = False
                return
            self.mode, self.sheet_open = mode, True
            if lesson.research is None:                # the board's topic to start from: Enter searches it
                self.typing, self.typed, self.typing_for = True, lesson.topic, "research"
            return
        if not lesson.topic and not (self.typing and self.typing_for == "topic"):
            self.mode, self.sheet_open = mode, True
            self.requests.append("understand")
            return
        if mode == self.mode and self.sheet_open and mode not in lesson.errors:
            self.sheet_open = False
            return
        self.mode, self.sheet_open = mode, True
        self.requests.append(("retry:" if mode in lesson.errors else "ensure:") + mode)

    def on_topic(self) -> None:
        """A topic was read: the sheet shows it from the top."""
        self.sheet_open = True
        self.scroll = {m: 0 for m in MODES}
        self.typing = False

    def type_key(self, key: int) -> bool:
        """D89: while TYPE MY ANSWER is on, the laptop's keys type the answer (Enter sends it, Esc cancels, Backspace
        deletes); True when the key was taken."""
        if not self.typing:
            return False
        if key == 27:
            self.typing, self.typed = False, ""
        elif key in (13, 10):
            if self.typed.strip():
                self.typing = False
                self.requests.append({"topic": "topic:" + self.typed.strip(), "research": "research:"
                                      + self.typed.strip()}.get(self.typing_for, "evaluate"))
        elif key == 8:
            self.typed = self.typed[:-1]
        elif 32 <= key < 127 and len(self.typed) < TYPED_MAX:
            self.typed += chr(key)
        return True

    def deselect(self) -> None:
        if self.selection:
            self.selection, self._selected_at = [], None
            self.log["deselect"] += 1

    def undo(self) -> None:
        if self.live_selection() and self._selected_at == self._ink_state():
            self.deselect()                            # UNDO right after SELECT takes the selection back (D79)
            return
        if self.history.undo(self.canvas) is None:
            self.show_notice("Nothing to undo.")
            return
        self.log["undo"] += 1
        self.live_selection()

    def redo(self) -> None:
        if self.history.redo(self.canvas) is None:
            self.show_notice("Nothing to redo.")
            return
        self.log["redo"] += 1

    def clear(self) -> None:
        if not self.canvas.strokes:
            self.show_notice("The board is already empty.")
            return
        self.history.do(ReplaceStrokes(list(self.canvas.strokes.values()), [], name="clear"), self.canvas)
        self.deselect()
        self.log["clear"] += 1

    def load(self, canvas: Canvas, title: str) -> None:
        """Another project's board: nothing carries over (the stroke in progress, the selection, UNDO)."""
        self.canvas, self.history, self.title = canvas, History(), title
        self.active = self.loop = self._erase = None
        self.selection, self._selected_at, self.blocked, self.panel = [], None, None, None
        self.typing, self.typed, self.scroll = False, "", {m: 0 for m in MODES}
