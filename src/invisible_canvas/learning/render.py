"""AI Learning's frame (brain.md §9.20): the bars, the board and its ink, the open palette or panel, the hold-to-press
progress, a notice, the light on the hand (D50 / D69) and the ring cursor.

Everything that changes only when the board or a setting changes (the bars, the board, the ink, the selection, the
palette, the panel) is drawn once into a cached base image; each frame copies it and adds the moving parts (the stroke
being drawn, the loop, the press progress, the cursor, the light). D89: UNDERSTAND, the three modes and the lesson
sheet (`sheet.py`) are part of the base; a small turning arc marks what the AI is still writing."""

from __future__ import annotations

import math
import time

import cv2
import numpy as np

from ..canvas import text as typeset
from ..canvas.render import RING_RADIUS, draw_stroke
from ..display.handlight import paint
from . import sheet as sheet_mod
from . import theme
from .controller import LearningController
from .layout import Button, Rect

ICON_PX, LABEL_PX, NAV_LABEL_PX = 26, 13, 12
HALO = 10                                   # px around a selected stroke


def _font(name: str, size: int):
    return typeset.font(name, size)


def _rrect(r: Rect, radius: int, fill, outline=None, width: int = 1, pad: int = 0):
    return ("rrect", (r.x - pad, r.y - pad, r.right - 1 + pad, r.bottom - 1 + pad), radius, fill, outline, width)


class LearningRenderer:
    def __init__(self, size: tuple[int, int]):
        self.size = size
        self._base_key = None
        self._base: np.ndarray | None = None

    # -- the cached part -----------------------------------------------------------------------------------------

    def _key(self, c: LearningController) -> tuple:
        return (id(c.canvas), c.canvas.version, tuple(c.selection), c.tool, c.ink, c.size, c.sidebar_open,
                c.palette_open, c.panel, tuple(c.projects), c.title, c.history.can_undo, c.history.can_redo,
                c.ai, c.mode, c.sheet_open, id(c.lesson), c.lesson.version, c.busy[c.mode], c.reading, c.typing,
                c.typed, c.scroll[c.mode])

    def base(self, c: LearningController) -> np.ndarray:
        key = self._key(c)
        if key != self._base_key:
            self._base, self._base_key = self._draw_base(c), key
        return self._base

    def _draw_base(self, c: LearningController) -> np.ndarray:
        w, h = self.size
        lay = c.layout
        img = np.empty((h, w, 3), np.uint8)
        img[:] = theme.CHROME
        b = c.board_rect
        img[b.y:b.bottom, b.x:b.right] = theme.BOARD
        selected = set(c.live_selection())
        for s in c.canvas.strokes.values():              # the selection's glow first, under all the ink
            if s.id in selected:
                draw_stroke(img, s, colour=theme.ACCENT, extra=HALO)
        for s in c.canvas.strokes.values():
            draw_stroke(img, s)
        img[:b.y] = theme.CHROME                         # the bars and the sidebar cover the board's edges
        img[b.bottom:] = theme.CHROME
        ops = []
        if c.sidebar_open:
            img[lay.sidebar.y:lay.sidebar.bottom, :lay.sidebar.right] = theme.CHROME
            cv2.line(img, (lay.sidebar.right - 1, lay.sidebar.y), (lay.sidebar.right - 1, lay.sidebar.bottom - 1),
                     theme.EDGE, 1)
            for nav in lay.nav:
                on = (nav.name == "nav:recent") == (c.panel == "recent")
                ops += self._nav(nav, on)
        cv2.line(img, (0, lay.top_bar.bottom - 1), (w - 1, lay.top_bar.bottom - 1), theme.EDGE, 1)
        cv2.line(img, (0, lay.bottom_bar.y), (w - 1, lay.bottom_bar.y), theme.EDGE, 1)
        ops += self._top_bar(c)
        ops.append(_rrect(lay.tool_group, 14, theme.PANEL, theme.EDGE))
        for t in lay.tools:
            ops += self._tool(c, t)
        if c.ai:                                         # D89: the three modes, in their own group
            ops.append(_rrect(lay.mode_group, 14, theme.PANEL, theme.EDGE))
            for m in lay.modes:
                ops += self._mode(c, m)
        if c.panel == "recent":
            ops += self._recent(c)
        typeset.draw(img, ops)
        if c.sheet_shown:
            geo, content = c.sheet_geo(), c.content()
            scroll = c.scroll[c.mode]
            sheet_mod.draw(img, geo, content, scroll, c.mode, c.lesson.topic, scroll > 0,
                           scroll < sheet_mod.max_scroll(content, geo))
        if c.palette_open:
            self._palette(img, c)
        for t in lay.tools:                               # the size and colour buttons show their value
            if t.name == "size":
                cx, cy = int(t.centre[0]), t.rect.y + 22
                cv2.circle(img, (cx, cy), max(int(theme.SIZES[c.size] / 2), 2) + 1, theme.TEXT, -1, cv2.LINE_AA)
            elif t.name == "colour":
                cx, cy = int(t.centre[0]) + 16, t.rect.y + 10
                cv2.circle(img, (cx, cy), 7, theme.INKS[c.ink], -1, cv2.LINE_AA)
                cv2.circle(img, (cx, cy), 7, theme.EDGE, 1, cv2.LINE_AA)
        return img

    def _top_bar(self, c: LearningController) -> list:
        lay = c.layout
        m, home, check = lay.menu, lay.home, lay.check
        ops = [("text", (int(m.centre[0]), int(m.centre[1])), m.icon, _font(theme.ICON_FONT, 24), theme.TEXT, "mm")]
        x = m.rect.right + 8
        ops.append(("text", (x, lay.top_bar.h // 2), "Invisible Canvas", _font(theme.UI_FONT, 18), theme.MUTED, "lm"))
        x += int(typeset.width("Invisible Canvas", _font(theme.UI_FONT, 18))) + 10
        ops.append(("text", (x, lay.top_bar.h // 2), "·", _font(theme.UI_FONT, 18), theme.MUTED, "lm"))
        x += 16
        ops.append(("text", (x, lay.top_bar.h // 2), "AI Learning", _font(theme.UI_BOLD, 20), theme.TEXT, "lm"))
        if c.title:
            x += int(typeset.width("AI Learning", _font(theme.UI_BOLD, 20))) + 18
            room = (lay.understand.rect.x if c.ai else check.rect.x) - 24 - x
            ops.append(("text", (x, lay.top_bar.h // 2), typeset.fit(c.title, _font(theme.UI_FONT, 16), room),
                        _font(theme.UI_FONT, 16), theme.MUTED, "lm"))
        shown = (check, home)
        if c.ai:                                         # D89: UNDERSTAND reads the board's topic
            u = lay.understand
            ops.append(_rrect(u.rect, 12, theme.SELECTED_FILL, theme.ACCENT_2, 2, pad=-8))
            ops.append(("text", (u.rect.x + 36, int(u.centre[1])), u.icon, _font(theme.ICON_FONT, 20), theme.TEXT,
                        "mm"))
            ops.append(("text", (u.rect.x + 58, int(u.centre[1])), "READING..." if c.reading else u.label,
                        _font(theme.UI_SEMIBOLD, 15), theme.TEXT, "lm"))
        for b in shown:
            ops.append(_rrect(b.rect, 12, theme.PANEL, theme.EDGE, pad=-8))
            ops.append(("text", (b.rect.x + 36, int(b.centre[1])), b.icon, _font(theme.ICON_FONT, 20), theme.TEXT,
                        "mm"))
            ops.append(("text", (b.rect.x + 58, int(b.centre[1])), b.label, _font(theme.UI_SEMIBOLD, 15), theme.TEXT,
                        "lm"))
        return ops

    def _nav(self, b: Button, on: bool) -> list:
        ops = []
        if on:
            ops.append(_rrect(b.rect, 12, theme.SELECTED_FILL, theme.ACCENT, pad=-8))
        colour = theme.TEXT if on else theme.MUTED
        ops.append(("text", (int(b.centre[0]), b.rect.y + 30), b.icon, _font(theme.ICON_FONT, ICON_PX), colour, "mm"))
        ops.append(("text", (int(b.centre[0]), b.rect.y + 58), b.label, _font(theme.UI_SEMIBOLD, NAV_LABEL_PX),
                    colour, "mm"))
        return ops

    def _tool(self, c: LearningController, b: Button) -> list:
        selected = b.name == c.tool or (b.name == "colour" and c.palette_open)
        greyed = (b.name == "undo" and not c.history.can_undo and not c.selection) or \
                 (b.name == "redo" and not c.history.can_redo) or (b.name == "clear" and not c.canvas.strokes)
        ops = [_rrect(b.rect, 10, theme.SELECTED_FILL if selected else theme.PANEL,
                      theme.ACCENT if selected else None, 2)]
        colour = theme.DISABLED if greyed else theme.TEXT
        if b.icon:
            ops.append(("text", (int(b.centre[0]), b.rect.y + 22), b.icon, _font(theme.ICON_FONT, ICON_PX), colour,
                        "mm"))
        ops.append(("text", (int(b.centre[0]), b.rect.y + 47), b.label, _font(theme.UI_SEMIBOLD, LABEL_PX), colour,
                    "mm"))
        return ops

    def _mode(self, c: LearningController, b: Button) -> list:
        """D89: one of the three modes; the one in use highlighted (brighter while its sheet is shown)."""
        on = b.name == "mode:" + c.mode
        fill = theme.SELECTED_FILL if on else theme.PANEL
        edge = (theme.ACCENT if c.sheet_open else theme.ACCENT_2) if on else None
        colour = theme.TEXT if on else theme.MUTED
        return [_rrect(b.rect, 10, fill, edge, 3 if on else 1),
                ("text", (int(b.centre[0]), b.rect.y + 22), b.icon, _font(theme.ICON_FONT, ICON_PX), colour, "mm"),
                ("text", (int(b.centre[0]), b.rect.y + 47), b.label, _font(theme.UI_SEMIBOLD, LABEL_PX), colour, "mm")]

    def _palette(self, img: np.ndarray, c: LearningController) -> None:
        frame, swatches = c.palette()
        typeset.draw(img, [_rrect(frame, 16, theme.PANEL, theme.EDGE)])
        for s in swatches:
            cx, cy = (int(v) for v in s.centre)
            name = s.name[4:]
            cv2.circle(img, (cx, cy), s.rect.w // 2, theme.INKS[name], -1, cv2.LINE_AA)
            if name == c.ink:
                cv2.circle(img, (cx, cy), s.rect.w // 2 + 5, theme.ACCENT, 3, cv2.LINE_AA)

    def _recent(self, c: LearningController) -> list:
        panel, rows = c.recent()
        ops = [_rrect(panel, 14, theme.PANEL, theme.EDGE, pad=-6),
               ("text", (panel.x + 20, panel.y + 26), "Recent boards", _font(theme.UI_BOLD, 18), theme.TEXT, "lm")]
        for r in rows:
            current = r.label == c.title and r.name != "project:new"
            ops.append(_rrect(r.rect, 10, theme.SELECTED_FILL if current else theme.CHROME, theme.EDGE))
            if r.icon:
                ops.append(("text", (r.rect.x + 28, int(r.centre[1])), r.icon, _font(theme.ICON_FONT, 20),
                            theme.ACCENT_2, "mm"))
            ops.append(("text", (r.rect.x + (52 if r.icon else 18), int(r.centre[1])),
                        typeset.fit(r.label, _font(theme.UI_SEMIBOLD, 17), r.rect.w - 70), _font(theme.UI_SEMIBOLD, 17),
                        theme.TEXT, "lm"))
        if len(rows) == 1:
            ops.append(("text", (panel.x + 20, rows[0].rect.bottom + 30), "No saved boards yet.",
                        _font(theme.UI_FONT, 15), theme.MUTED, "lm"))
        return ops

    # -- every frame ---------------------------------------------------------------------------------------------

    def render(self, c: LearningController, cursor=None, light=None) -> np.ndarray:
        img = self.base(c).copy()
        board = c.board_rect
        if c.active is not None and c.active.points:
            draw_stroke(img, c.active)
        if c.loop is not None and len(c.loop) > 1:
            pts = np.round(np.asarray(c.loop)).astype(np.int32)
            cv2.polylines(img, [pts], False, theme.ACCENT, 3, cv2.LINE_AA)
        if c.blocked is not None or c.active is not None or c.loop is not None:
            img[:board.y] = self.base(c)[:board.y]         # nothing in progress shows over the bars
            img[board.bottom:] = self.base(c)[board.bottom:]
        if c.sheet_shown and c.busy[c.mode]:            # D89: what the AI is still writing
            self._spinner(img, c)
        progress = c.dwell.progress
        if progress is not None:
            button = next((b for b in c.buttons() if b.name == progress[0]), None)
            if button is not None and progress[1] > 0.02:
                self._press_bar(img, button, progress[1])
        text = c.notice_text
        if text:
            f = _font(theme.UI_SEMIBOLD, 18)
            tw = int(typeset.width(text, f))
            x0 = board.x + (board.w - tw) // 2 - 18
            typeset.draw(img, [("rrect", (x0, board.y + 12, x0 + tw + 36, board.y + 52), 14, theme.PANEL, theme.EDGE),
                               ("text", (x0 + 18, board.y + 32), text, f, theme.TEXT, "lm")])
        if light is not None:
            paint(img, light)
        if cursor is not None:
            p = (int(round(cursor[0])), int(round(cursor[1])))
            colour = theme.MUTED if c.blocked is not None else theme.INKS["cyan"]
            cv2.circle(img, p, RING_RADIUS, colour, 4, cv2.LINE_AA)
            if c.blocked is not None:                   # D56: not drawing until the hand opens
                d = int(RING_RADIUS * math.cos(math.pi / 4))
                cv2.line(img, (p[0] - d, p[1] + d), (p[0] + d, p[1] - d), colour, 4, cv2.LINE_AA)
            if progress is not None and progress[1] > 0.02:
                cv2.ellipse(img, p, (RING_RADIUS, RING_RADIUS), -90, 0, 360 * progress[1], theme.ACCENT_2, 6,
                            cv2.LINE_AA)
            if c.scrolling:                             # D90: the V is scrolling: arrows up and down by the ring
                x = p[0] + RING_RADIUS + 14
                for sign in (-1, 1):
                    tip = p[1] + sign * 22
                    pts = np.array([(x - 9, tip - sign * 10), (x + 9, tip - sign * 10), (x, tip)], np.int32)
                    cv2.fillConvexPoly(img, pts, theme.INKS["cyan"], cv2.LINE_AA)
        return img

    @staticmethod
    def _spinner(img: np.ndarray, c: LearningController) -> None:
        geo, content = c.sheet_geo(), c.content()
        scroll = c.scroll[c.mode]
        for row in content.rows:
            top = row.y - scroll
            if row.kind == "status" and 0 <= top < geo.content.h - 20:
                centre = (geo.content.x + 12, geo.content.y + top + 12)
                start = int(time.perf_counter() * 360) % 360
                cv2.ellipse(img, centre, (9, 9), 0, start, start + 260, theme.ACCENT_2, 3, cv2.LINE_AA)

    def _press_bar(self, img: np.ndarray, b: Button, fraction: float) -> None:
        r = b.rect
        if b.round:
            cv2.ellipse(img, (int(b.centre[0]), int(b.centre[1])), (r.w // 2 + 8, r.h // 2 + 8), -90, 0,
                        360 * fraction, theme.ACCENT_2, 4, cv2.LINE_AA)
            return
        y = r.bottom - 5
        cv2.line(img, (r.x + 8, y), (r.x + 8 + int((r.w - 16) * fraction), y), theme.ACCENT_2, 4, cv2.LINE_AA)
