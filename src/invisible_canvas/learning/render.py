"""AI Learning's frame (brain.md §9.20): the bars, the board card and its ink, the AI panel, the open palette or
RECENT panel, the hold-to-press progress, a notice, the light on the hand (D50 / D69) and the ring cursor.

Everything that changes only when the board or a setting changes is drawn once into a cached base image; each frame
copies it and adds the moving parts (the stroke being drawn, the loop, the press progress, the cursor, the light, a
turning arc by what the AI is still writing).

D91 (the user's picture): the board is a WHITE card (the ink is drawn on a white layer and shown through the card's
shape); separators between groups of buttons; Title Case labels; the title "Board n - topic".
D95 (the user: "visually good and not ai generated ... stay with white"): off-white bars and a light grey workspace,
thin grey lines; what is in use (a tool, the mode, LEARN / RECENT) is a light ink-blue tint with its icon and label
in ink blue; only UNDERSTAND, the main action, is filled; the AI status is a dot and a
word, not a pill; a notice is a dark toast."""

from __future__ import annotations

import math
import time

import cv2
import numpy as np

from ..ai.provider import STATUS_TEXT
from ..canvas import text as typeset
from ..canvas.render import RING_RADIUS, draw_stroke
from ..display.handlight import paint
from . import sheet as sheet_mod
from . import theme
from .controller import LearningController
from .layout import Button, Rect

ICON_PX, LABEL_PX, NAV_LABEL_PX = 24, 14, 13
HALO = 12                                   # px round a selected stroke
WHITE = theme.bgr(255, 255, 255)
CARD_RADIUS = 3            # D91b: near-square, so the watch finds the corners where they are


def _font(name: str, size: int):
    return typeset.font(name, size)


def _rrect(r: Rect, radius: int, fill, outline=None, width: int = 1, pad: int = 0):
    return ("rrect", (r.x - pad, r.y - pad, r.right - 1 + pad, r.bottom - 1 + pad), radius, fill, outline, width)


def title_text(c: LearningController) -> str:
    """D91: "Board 7 - Algebra" (the board's name and, once read, its topic)."""
    topic = c.lesson.topic if c.ai else ""
    return f"{c.title} – {topic}" if c.title and topic else c.title


class LearningRenderer:
    def __init__(self, size: tuple[int, int]):
        self.size = size
        self._base_key = None
        self._base: np.ndarray | None = None
        self._masks: dict = {}

    # -- the cached part -----------------------------------------------------------------------------------------

    def _key(self, c: LearningController) -> tuple:
        return (id(c.canvas), c.canvas.version, tuple(c.selection), c.tool, c.ink, c.size, c.sidebar_open,
                c.palette_open, c.panel, tuple(c.projects), c.title, c.history.can_undo, c.history.can_redo,
                c.ai, c.mode, c.sheet_open, id(c.lesson), c.lesson.version, c.busy[c.mode], c.reading, c.typing,
                c.typed, c.scroll[c.mode], c.ai_status, c.typing_for)

    def base(self, c: LearningController) -> np.ndarray:
        key = self._key(c)
        if key != self._base_key:
            self._base, self._base_key = self._draw_base(c), key
        return self._base

    def card_mask(self, card: Rect) -> np.ndarray:
        """The board card's rounded shape (True inside), made once per place."""
        key = (card.x, card.y, card.w, card.h)
        if key not in self._masks:
            shape = np.zeros((self.size[1], self.size[0], 3), np.uint8)
            typeset.draw(shape, [("rrect", (card.x, card.y, card.right - 1, card.bottom - 1), CARD_RADIUS, WHITE,
                                  None)])
            self._masks[key] = shape[:, :, 0] > 127
        return self._masks[key]

    def _draw_base(self, c: LearningController) -> np.ndarray:
        w, h = self.size
        lay = c.layout
        img = np.empty((h, w, 3), np.uint8)
        img[:] = theme.CHROME
        b = c.board_rect
        img[b.y:b.bottom, b.x:b.right] = theme.WORK
        card = c.board_card
        layer = np.empty_like(img)                       # the ink on white, shown through the card's shape
        layer[:] = theme.BOARD
        selected = set(c.live_selection())
        for s in c.canvas.strokes.values():              # the selection's glow first, under all the ink
            if s.id in selected:
                draw_stroke(layer, s, colour=theme.SELECTION_GLOW, extra=HALO)
        for s in c.canvas.strokes.values():
            draw_stroke(layer, s)
        mask = self.card_mask(card)
        img[mask] = layer[mask]
        if theme.CURRENT == "dark" and c.sheet_shown:    # D96 (as D91b): on dark bars a light strip joins the board
            full = c.layout.card(c.board_rect)           # and the panel, so the watch sees one bright region
            img[full.y:full.bottom, card.right:c.sheet_geo().rect.x] = theme.CARD_EDGE
        ops = []
        if c.sidebar_open:
            cv2.line(img, (lay.sidebar.right - 1, lay.sidebar.y), (lay.sidebar.right - 1, lay.sidebar.bottom - 1),
                     theme.EDGE, 1)
            for nav in lay.nav:
                on = (nav.name == "nav:recent") == (c.panel == "recent")
                ops += self._nav(nav, on)
        cv2.line(img, (0, lay.top_bar.bottom - 1), (w - 1, lay.top_bar.bottom - 1), theme.EDGE, 1)
        cv2.line(img, (0, lay.bottom_bar.y), (w - 1, lay.bottom_bar.y), theme.EDGE, 1)
        ops += self._top_bar(c)
        ops.append(_rrect(lay.tool_group, 10, theme.PANEL, theme.EDGE))
        for t in lay.tools:
            ops += self._tool(c, t)
        if c.ai:                                         # D89: the three modes, in their own group
            ops.append(_rrect(lay.mode_group, 10, theme.PANEL, theme.EDGE))
            for m in lay.modes:
                ops += self._mode(c, m)
        if c.panel == "recent":
            ops += self._recent(c)
        typeset.draw(img, ops)
        for x in lay.tool_separators + (lay.mode_separators if c.ai else []):    # D91: between groups
            cv2.line(img, (x, lay.tool_group.y + 14), (x, lay.tool_group.bottom - 15), theme.EDGE, 1)
        if c.sheet_shown:
            geo, content = c.sheet_geo(), c.content()
            scroll = c.scroll[c.mode]
            sheet_mod.draw(img, geo, content, scroll, c.mode, c.lesson.topic, scroll > 0,
                           scroll < sheet_mod.max_scroll(content, geo))
        if c.palette_open:
            self._palette(img, c)
        for t in lay.tools:                               # the size and colour buttons show their value
            on = t.name == c.tool
            if t.name == "size":
                cx, cy = int(t.centre[0]), t.rect.y + 21
                cv2.circle(img, (cx, cy), max(int(theme.SIZES[c.size] / 2), 2) + 1, theme.TEXT, -1, cv2.LINE_AA)
            elif t.name == "colour":
                cx, cy = int(t.centre[0]) + 15, t.rect.y + 10
                cv2.circle(img, (cx, cy), 7, theme.INKS[c.ink], -1, cv2.LINE_AA)
                cv2.circle(img, (cx, cy), 7, WHITE if not on else theme.BLUE, 1, cv2.LINE_AA)
        return img

    def _top_bar(self, c: LearningController) -> list:
        lay = c.layout
        m, home, check, u = lay.menu, lay.home, lay.check, lay.understand
        mid = lay.top_bar.h // 2
        ops = [("text", (int(m.centre[0]), int(m.centre[1])), m.icon, _font(theme.ICON_FONT, 24), theme.TEXT, "mm")]
        x = m.rect.right + 6
        f = _font(theme.UI_FONT, 18)
        ops.append(("text", (x, mid), "Invisible Canvas", f, theme.MUTED, "lm"))
        x += int(typeset.width("Invisible Canvas", f)) + 14
        ops.append(("rrect", (x, mid - 13, x + 1, mid + 13), 0, theme.EDGE, None))     # the divider
        x += 14
        big = _font(theme.UI_BOLD, 22)
        ops.append(("text", (x, mid), "AI Learning", big, theme.TEXT, "lm"))
        title = title_text(c)
        right = (u.rect.x if c.ai else check.rect.x) - 16
        if c.ai and c.ai_status:                         # D93: which AI answers now, small, before Understand
            label = STATUS_TEXT[c.ai_status]           # D94: "Gemini – Connected", "Groq – Active", ...
            dot = {"gemini": theme.GOOD, "groq": theme.BLUE, "ollama": theme.WARN, "unavailable": theme.BAD}[c.ai_status]
            f = _font(theme.UI_FONT, 15)
            tw = int(typeset.width(label, f))
            ops.append(("rrect", (right - tw - 22, mid - 5, right - tw - 12, mid + 5), 5, dot, None))   # D95: no pill
            ops.append(("text", (right - tw, mid), label, f, theme.MUTED, "lm"))
            right -= tw + 36
        if title:
            x += int(typeset.width("AI Learning", big)) + 24
            room = right - 4 - x
            ops.append(("text", (x, mid), typeset.fit(title, _font(theme.UI_FONT, 17), room), _font(theme.UI_FONT, 17),
                        theme.TEXT, "lm"))
        buttons = ([(u, True)] if c.ai else []) + [(check, False), (home, False)]
        for b, primary in buttons:
            label = "Reading..." if (primary and c.reading) else b.label
            ops.append(_rrect(b.rect, 8, theme.BLUE if primary else theme.PANEL, None if primary else theme.EDGE,
                              pad=-8))
            colour = WHITE if primary else theme.TEXT      # D95: the plain buttons dark on white
            ops.append(("text", (b.rect.x + 34, int(b.centre[1])), b.icon, _font(theme.ICON_FONT, 20), colour, "mm"))
            ops.append(("text", (b.rect.x + 54, int(b.centre[1])), label, _font(theme.UI_SEMIBOLD, 17), colour, "lm"))
        return ops

    def _nav(self, b: Button, on: bool) -> list:
        ops = []
        if on:                                           # D95: a tint, the icon and label in the accent
            ops.append(_rrect(b.rect, 8, theme.TINT, None, pad=-8))
        colour = theme.SELECTED_TEXT if on else theme.MUTED
        ops.append(("text", (int(b.centre[0]), b.rect.y + 30), b.icon, _font(theme.ICON_FONT, ICON_PX + 2), colour,
                    "mm"))
        ops.append(("text", (int(b.centre[0]), b.rect.y + 57), b.label, _font(theme.UI_SEMIBOLD, NAV_LABEL_PX),
                    colour, "mm"))
        return ops

    def _tool(self, c: LearningController, b: Button) -> list:
        selected = b.name == c.tool or (b.name == "colour" and c.palette_open)
        greyed = (b.name == "undo" and not c.history.can_undo and not c.selection) or \
                 (b.name == "redo" and not c.history.can_redo) or (b.name == "clear" and not c.canvas.strokes)
        ops = [_rrect(b.rect, 8, theme.TINT, None)] if selected else []              # D95: a tint, not a block
        colour = theme.SELECTED_TEXT if selected else theme.DISABLED if greyed else theme.TEXT
        if b.icon:
            ops.append(("text", (int(b.centre[0]), b.rect.y + 21), b.icon, _font(theme.ICON_FONT, ICON_PX), colour,
                        "mm"))
        ops.append(("text", (int(b.centre[0]), b.rect.y + 46), b.label, _font(theme.UI_SEMIBOLD, LABEL_PX), colour,
                    "mm"))
        return ops

    def _mode(self, c: LearningController, b: Button) -> list:
        """D89: one of the three modes; D95: the one in use tinted, its icon and label in the accent."""
        on = b.name == "mode:" + c.mode
        colour = theme.SELECTED_TEXT if on else theme.TEXT
        ops = [_rrect(b.rect, 8, theme.TINT, None)] if on else []
        return ops + [
            ("text", (int(b.centre[0]), b.rect.y + 21), b.icon, _font(theme.ICON_FONT, ICON_PX), colour, "mm"),
            ("text", (int(b.centre[0]), b.rect.y + 46), b.label, _font(theme.UI_SEMIBOLD, LABEL_PX + 1), colour, "mm")]

    def _palette(self, img: np.ndarray, c: LearningController) -> None:
        frame, swatches = c.palette()
        typeset.draw(img, [_rrect(frame, 10, theme.SHEET, theme.EDGE)])
        for s in swatches:
            cx, cy = (int(v) for v in s.centre)
            name = s.name[4:]
            cv2.circle(img, (cx, cy), s.rect.w // 2, theme.INKS[name], -1, cv2.LINE_AA)
            if name == c.ink:
                cv2.circle(img, (cx, cy), s.rect.w // 2 + 5, theme.BLUE, 3, cv2.LINE_AA)

    def _recent(self, c: LearningController) -> list:
        panel, buttons = c.recent()
        ops = [_rrect(panel, 10, theme.SHEET, theme.EDGE),
               ("text", (panel.x + 20, panel.y + 26), "Recent boards", _font(theme.UI_BOLD, 18), theme.SHEET_TEXT,
                "lm")]
        rows = [b for b in buttons if not b.name.startswith("delete:")]
        current = c.project_id or None
        for r in rows:
            on = current is not None and r.name == f"project:{current}"
            ops.append(_rrect(r.rect, 8, theme.BLUE_LIGHT if on else theme.CARD_HEAD, None))
            if r.icon:
                ops.append(("text", (r.rect.x + 28, int(r.centre[1])), r.icon, _font(theme.ICON_FONT, 20), theme.BLUE,
                            "mm"))
            ops.append(("text", (r.rect.x + (52 if r.icon else 18), int(r.centre[1])),
                        typeset.fit(r.label, _font(theme.UI_SEMIBOLD, 17), r.rect.w - 30), _font(theme.UI_SEMIBOLD, 17),
                        theme.SHEET_TEXT, "lm"))
        for d in buttons:
            if d.name.startswith("delete:"):           # D91 (the user): x deletes the board (held 2 s)
                ops.append(_rrect(d.rect, 8, theme.BAD_BG, None))
                ops.append(("text", (int(d.centre[0]), int(d.centre[1])), d.icon, _font(theme.ICON_FONT, 18), theme.BAD,
                            "mm"))
        if len(rows) == 1:
            ops.append(("text", (panel.x + 20, rows[0].rect.bottom + 30), "No saved boards yet.",
                        _font(theme.UI_FONT, 15), theme.SHEET_MUTED, "lm"))
        else:
            ops.append(("text", (panel.x + 20, panel.bottom - 22), "Hold the x for 2 s to delete a board.",
                        _font(theme.UI_FONT, 14), theme.SHEET_MUTED, "lm"))
        return ops

    # -- every frame ---------------------------------------------------------------------------------------------

    def render(self, c: LearningController, cursor=None, light=None) -> np.ndarray:
        img = self.base(c).copy()
        card = c.board_card
        if c.active is not None and c.active.points:
            draw_stroke(img, c.active)
        if c.loop is not None and len(c.loop) > 1:
            pts = np.round(np.asarray(c.loop)).astype(np.int32)
            cv2.polylines(img, [pts], False, theme.BLUE, 3, cv2.LINE_AA)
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
            tw = min(int(typeset.width(text, f)), card.w - 60)
            x0 = card.x + (card.w - tw) // 2 - 18
            typeset.draw(img, [("rrect", (x0, card.y + 12, x0 + tw + 36, card.y + 52), 8, theme.TOAST, None),   # D95
                               ("text", (x0 + 18, card.y + 32), typeset.fit(text, f, tw), f, WHITE, "lm")])
        if light is not None:
            paint(img, light)
        if cursor is not None:
            p = (int(round(cursor[0])), int(round(cursor[1])))
            colour = theme.DISABLED if c.blocked is not None else theme.BLUE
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
                    cv2.fillConvexPoly(img, pts, theme.BLUE, cv2.LINE_AA)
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
                cv2.ellipse(img, centre, (9, 9), 0, start, start + 260, theme.BLUE, 3, cv2.LINE_AA)

    def _press_bar(self, img: np.ndarray, b: Button, fraction: float) -> None:
        r = b.rect
        if b.round:
            cv2.ellipse(img, (int(b.centre[0]), int(b.centre[1])), (r.w // 2 + 8, r.h // 2 + 8), -90, 0,
                        360 * fraction, theme.ACCENT_2, 4, cv2.LINE_AA)
            return
        y = r.bottom - 5
        cv2.line(img, (r.x + 8, y), (r.x + 8 + int((r.w - 16) * fraction), y), theme.ACCENT_2, 4, cv2.LINE_AA)
