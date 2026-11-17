"""AI Learning's blackboard controller (brain.md §9.20, phase 1). Pure: no camera, no drawing, no disk.

It takes the interaction engine's events (D46: pointing = use the tool, any other hand = cursor only) and the cursor,
and keeps the board: PEN draws, ERASER rubs out only the ink it touches, SELECT draws a loop round strokes (the D53
loop closing; nothing inside it = deselect), UNDO / REDO, CLEAR (held 2 s). A stroke never starts on, and ends
when it reaches, a bar, the sidebar or an open panel (as Invisible Canvas, D56); nothing is drawn until the pen
lifts. Buttons are pressed by holding the cursor on them. What the app must do outside the board (go home, list,
create or open projects) is put in `requests` for the app's loop to take."""

from __future__ import annotations

from collections import Counter

from ..canvas.history import AddStroke, History, ReplaceStrokes
from ..canvas.model import Canvas, Stroke
from ..canvas.selection import select_in_loop
from . import theme
from .layout import Button, LearningLayout

NOTICE_S = 4.0


class Dwell:
    """Hold the cursor on a button to press it once; moving off it arms it again (D46)."""

    def __init__(self):
        self.name: str | None = None
        self.dwell_s = 1.0
        self.since = 0.0
        self.elapsed = 0.0
        self.fired = False

    def update(self, t: float, button: Button | None) -> Button | None:
        if button is None:
            self.name = None
            return None
        if button.name != self.name:
            self.name, self.dwell_s, self.since, self.elapsed, self.fired = button.name, button.dwell_s, t, 0.0, False
            return None
        self.elapsed = t - self.since
        if not self.fired and self.elapsed >= self.dwell_s:
            self.fired = True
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
        self.tool, self.ink, self.size = "pen", "white", "medium"
        self.sidebar_open = True
        self.palette_open = False
        self.panel: str | None = None                  # "recent"
        self.projects: list[tuple[str, str]] = []      # (id, title) for RECENT, newest first; set by the app
        self.title = ""                                # the open project's title (shown in the top bar)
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

    # -- what is where ------------------------------------------------------------------------------------------

    @property
    def board_rect(self):
        return self.layout.board(self.sidebar_open)

    def palette(self):
        return self.layout.palette(list(theme.INKS))

    def recent(self):
        return self.layout.recent_panel(self.projects)

    def buttons(self) -> list[Button]:
        """The buttons on the wall now, the top-most first (an open palette or panel lies over the board)."""
        shown: list[Button] = []
        if self.palette_open:
            shown += self.palette()[1]
        if self.panel == "recent":
            shown += self.recent()[1]
        shown += [self.layout.menu, self.layout.check, self.layout.home]
        if self.sidebar_open:
            shown += self.layout.nav
        return shown + self.layout.tools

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
        return not self.board_rect.contains(point)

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
