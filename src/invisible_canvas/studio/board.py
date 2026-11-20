"""Document Studio's dictation board (brain.md D107, phase 4): a notebook page with the dictated text and the hand's
writing on it. Pure: no camera, no microphone, no window.

- The text is voice writing's own (D75: `canvas.voice_text.VoiceText`, tokens: words with their punctuation and the
  breaks "new line" / "new paragraph"), laid out by its `VoiceLayout` (words wrapped whole at the area's edge, one line
  height, the view following the end, `scroll` lines back from it).
- The handwriting is Invisible Canvas's own strokes (`canvas.model.Canvas`) in the board's content coordinates: x
  from the text area's left, y from its top plus the lines scrolled past, so what is written beside a sentence stays
  beside it when the text scrolls.
- One history for both (the board's Undo / Redo, and the voice commands "undo" / "redo"): each change keeps what the
  board was before it (the text's tokens and the strokes; strokes are never changed in place, so a copy of the dict
  is enough).
- Selecting on the board is selecting in a document (`studio.selection`): the words laid out with boxes in content
  coordinates, so a hold selects a sentence, again the paragraph, elsewhere a range.
"""

from __future__ import annotations

import math

import cv2
import numpy as np

from ..canvas import text as typeset
from ..canvas.model import Canvas, Stroke
from ..canvas.render import draw_stroke
from ..canvas.voice_text import BREAKS, NEW_LINE, NEW_PARAGRAPH, VoiceLayout, VoiceText
from . import selection as S
from . import theme as T

NAME = "Dictation board"
LINE_H = 40                         # px a line (the notebook's ruled lines are this far apart)
TEXT_SIZE = 26
PAD = 14
COLUMN = 50                         # the scroll column at the area's right (shown when the text is longer)
UNDO_LIMIT = 200
PEN = T.BALLPOINT                   # the hand's writing on the board: a blue ballpoint
PEN_PX = 4.0
ERASER_PX = 26.0
HIGHLIGHT = (90, 225, 255)          # BGR: the documents' highlighter yellow
HIGHLIGHT_ALPHA = 0.8
PICTURE_W, PICTURE_MAX = 1100, 1600


class BoardWord:
    """A dictated word as the selection expects one: its text and box (content coordinates), and its token."""
    __slots__ = ("text", "box", "token")

    def __init__(self, text: str, box: tuple, token: int):
        self.text, self.box, self.token = text, box, token


def plain(tokens) -> str:
    """The text as one string: a space between words, a line break, an empty line between paragraphs."""
    out: list[str] = []
    for t in tokens:
        if t == NEW_LINE:
            out.append("\n")
        elif t == NEW_PARAGRAPH:
            out.append("\n\n")
        else:
            if out and not out[-1].endswith("\n"):
                out.append(" ")
            out.append(t)
    return "".join(out).strip()


class Board:
    def __init__(self, area, font: str = T.UI, size: int = TEXT_SIZE, line_h: int = LINE_H):
        self.area = tuple(int(v) for v in area)          # x0, y0, x1, y1 on the wall: where the text and ink go
        self.text = VoiceText()
        self.ink = Canvas((self.area[2] - self.area[0], self.area[3] - self.area[1]))
        self.layout = VoiceLayout(self.area, font, size, pad=PAD, column=COLUMN)
        self.layout.line_height = line_h
        self.scroll = 0                                   # lines back from the end of the text
        self._undo: list[tuple] = []
        self._redo: list[tuple] = []
        self._lines: tuple | None = None
        self._erase_before: tuple | None = None

    # -- what is on it ---------------------------------------------------------------------------------------------

    @property
    def has_text(self) -> bool:
        return self.text.has_content

    @property
    def has_content(self) -> bool:
        return self.text.has_content or bool(self.ink.strokes)

    @property
    def version(self) -> tuple:
        return (self.text.version, self.ink.version)

    def word_count(self) -> int:
        return len(self.text.words)

    def lines(self):
        key = tuple(self.text.tokens)
        if self._lines is None or self._lines[0] != key:
            self._lines = (key, self.layout.lines(self.text.tokens))
        return self._lines[1]

    @property
    def max_scroll(self) -> int:
        return self.layout.max_scroll(self.lines())

    def first_line(self) -> int:
        return self.layout.visible(self.lines(), self.scroll)[0]

    def scroll_by(self, lines: int) -> None:
        self.scroll = min(max(self.scroll + int(lines), 0), self.max_scroll)

    def to_content(self, p) -> tuple[float, float]:
        x0, y0 = self.area[0], self.area[1]
        return float(p[0]) - x0, float(p[1]) - y0 + self.first_line() * self.layout.line_height

    def to_screen(self, p) -> tuple[float, float]:
        x0, y0 = self.area[0], self.area[1]
        return float(p[0]) + x0, float(p[1]) + y0 - self.first_line() * self.layout.line_height

    def writes_at(self, p, column: bool) -> bool:
        """Is `p` (wall px) where the hand may write: the area, less the scroll column while it is shown?"""
        x0, y0, x1, y1 = self.area
        right = x1 - (COLUMN if column else 0)
        return p is not None and x0 <= p[0] < right and y0 <= p[1] < y1

    # -- changes, each one step of the board's history -------------------------------------------------------------

    def _snap(self) -> tuple:
        return tuple(self.text.tokens), dict(self.ink.strokes)

    def _restore(self, snap: tuple) -> None:
        tokens, strokes = snap
        self.text.tokens = list(tokens)
        self.text.version += 1
        self.ink.strokes = dict(strokes)
        self.ink._next_id = max([self.ink._next_id] + [i + 1 for i in strokes])
        self.ink.version += 1

    def _commit(self, before: tuple) -> None:
        self._undo.append(before)
        del self._undo[:-UNDO_LIMIT]
        self._redo.clear()

    def change(self, fn) -> bool:
        """Run a change of the text (`fn()` -> did it change anything) as one step."""
        before = self._snap()
        if not fn():
            return False
        self._commit(before)
        return True

    def write(self, text: str) -> bool:
        done = self.change(lambda: self.text.write(text))
        if done:
            self.scroll = 0                              # the view follows the end
        return done

    def add_stroke(self, stroke: Stroke) -> bool:
        if not stroke.points:
            return False
        before = self._snap()
        self.ink.add(stroke)
        self._commit(before)
        return True

    def begin_erase(self) -> None:
        self._erase_before = self._snap()

    def erase_at(self, content_point, radius: float = ERASER_PX) -> bool:
        removed, _ = self.ink.erase(content_point, radius)
        return bool(removed)

    def end_erase(self) -> bool:
        before, self._erase_before = self._erase_before, None
        if before is None or before[1].keys() == self.ink.strokes.keys():
            return False
        self._commit(before)
        return True

    def clear(self) -> bool:
        if not self.has_content:
            return False
        before = self._snap()
        self._restore(((), {}))
        self._commit(before)
        self.scroll = 0
        return True

    def delete_tokens(self, first: int, last: int) -> bool:
        return self.change(lambda: self.text.delete_words(range(first, last + 1)))

    def delete_selection(self, sel: S.Selection) -> bool:
        """The selected words gone (drawn round: only those; a range: all from the first to the last)."""
        if sel.picked:
            lay = self.word_layout()
            tokens = [lay.words[k].token for k in sel.picked if k < len(lay.words)]
            return self.change(lambda: self.text.delete_words(tokens))
        return self.delete_tokens(sel.tokens[0], sel.tokens[1])

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._redo.append(self._snap())
        self._restore(self._undo.pop())
        self.scroll = min(self.scroll, self.max_scroll)
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append(self._snap())
        self._restore(self._redo.pop())
        self.scroll = min(self.scroll, self.max_scroll)
        return True

    # -- selecting -------------------------------------------------------------------------------------------------

    def word_layout(self) -> S.Layout:
        """The dictated words with boxes in content coordinates, in lines, paragraphs (a new paragraph said) and
        sentences, for `studio.selection` (made again only when the text changed)."""
        cached = self.__dict__.get("_word_layout")
        if cached is not None and cached[0] == self.text.version:
            return cached[1]
        out = self._make_word_layout()
        self._word_layout = (self.text.version, out)
        return out

    def _make_word_layout(self) -> S.Layout:
        lay = self.layout
        words, line_of, para_of, sentence = [], [], [], []
        para, s = 0, 0
        para_at: dict[int, int] = {}
        p = 0
        for i, t in enumerate(self.text.tokens):         # the paragraph each token is in
            if t == NEW_PARAGRAPH:
                p += 1
            para_at[i] = p
        for row, line in enumerate(self.lines()):
            top = PAD + row * lay.line_height
            for dx, piece, index in line.words:
                box = (PAD + dx, top, PAD + dx + lay._w(piece), top + lay.line_height)
                para = para_at.get(index, para)
                if words and (para != para_of[-1] or words[-1].text.endswith(S.SENTENCE_END)):
                    s += 1
                words.append(BoardWord(piece, box, index))
                line_of.append(row)
                para_of.append(para)
                sentence.append(s)
        return S.Layout(words, line_of, para_of, sentence)

    def keep(self, sel: S.Selection, lay: S.Layout) -> S.Selection:
        """The selection's tokens, so it is known to be still the same words after the text changed."""
        a, b = lay.words[sel.first].token, lay.words[sel.last].token
        sel.where = NAME
        sel.tokens = (a, b, tuple(self.text.tokens[a:b + 1]))
        return sel

    def valid(self, sel: S.Selection | None) -> bool:
        if sel is None or getattr(sel, "tokens", None) is None:
            return False
        a, b, saved = sel.tokens
        return tuple(self.text.tokens[a:b + 1]) == saved

    def selection_boxes(self, sel: S.Selection) -> list[tuple]:
        """Wall boxes of the selected words, a box a line."""
        key = (sel.tokens[:2], self.text.version, self.scroll)
        cached = self.__dict__.get("_sel_boxes")
        if cached is not None and cached[0] == key:
            return cached[1]
        out = self._selection_boxes(sel)
        self._sel_boxes = (key, out)
        return out

    def _selection_boxes(self, sel: S.Selection) -> list[tuple]:
        lay = self.word_layout()
        a, b = sel.tokens[0], sel.tokens[1]
        idx = [k for k, w in enumerate(lay.words) if a <= w.token <= b]
        if sel.picked:                                   # drawn round: exactly those words
            idx = [k for k in sel.picked if k < len(lay.words)]
        if not idx:
            return []
        part = S.Selection(NAME, 0, idx[0], idx[-1], "range", picked=tuple(idx) if sel.picked else None)
        out = []
        for x0, y0, x1, y1 in S.boxes(part, lay):
            sx0, sy0 = self.to_screen((x0, y0))
            sx1, sy1 = self.to_screen((x1, y1))
            out.append((sx0, sy0, sx1, sy1))
        return out

    # -- for the AI ------------------------------------------------------------------------------------------------

    def plain_text(self) -> str:
        return plain(self.text.tokens)

    def picture(self) -> bytes | None:
        """The whole board (all its text and handwriting, not only what is in view) on white, for an AI that reads
        pictures: the handwriting is only in it."""
        if not self.has_content:
            return None
        lay = self.layout
        lines = self.lines()
        while lines and not lines[-1].words:
            lines = lines[:-1]
        bottom = PAD + len(lines) * lay.line_height
        for st in self.ink.strokes.values():
            bottom = max(bottom, st.bounds()[3])
        width = self.area[2] - self.area[0]
        h = int(min(bottom + PAD, 8000))
        img = np.full((max(h, 2 * PAD + lay.line_height), width, 3), 255, np.uint8)
        ops = []
        for row, line in enumerate(lines):
            if line.words:
                y = PAD + row * lay.line_height + lay.line_height // 2
                ops.append(("text", (PAD, y), " ".join(p for _, p, _ in line.words), lay.font, (0, 0, 0), "lm"))
        typeset.draw(img, ops)
        for st in self.ink.strokes.values():
            draw_stroke(img, st, colour=(0, 0, 0))
        if img.shape[0] > PICTURE_MAX:
            scale = PICTURE_MAX / img.shape[0]
            img = cv2.resize(img, (max(int(width * scale), 1), PICTURE_MAX), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".png", img)
        return buf.tobytes() if ok else None

    # -- drawing ---------------------------------------------------------------------------------------------------

    def column_shown(self) -> bool:
        return self.max_scroll > 0

    def draw(self, img: np.ndarray, *, writing: bool, selection: S.Selection | None, hint: str = "") -> None:
        """The text, the selection's highlight and the handwriting in the area (on the paper already drawn there);
        `writing`: dictation is on (the writing mark after the last word)."""
        x0, y0, x1, y1 = self.area
        lay = self.layout
        lines = self.lines()
        first, shown = lay.visible(lines, self.scroll)
        left, top = x0 + PAD, y0 + PAD
        if selection is not None and self.valid(selection):          # a highlighter, as on a document
            for bx0, by0, bx1, by1 in self.selection_boxes(selection):
                bx0, by0 = int(max(x0, bx0 - 3)), int(max(y0, by0 + 4))
                bx1, by1 = int(min(x1, bx1 + 3)), int(min(y1, by1 - 4))
                if bx1 <= bx0 or by1 <= by0:
                    continue
                region = img[by0:by1, bx0:bx1].astype(np.float32)
                marked = region * (np.array(HIGHLIGHT, np.float32) / 255.0)
                img[by0:by1, bx0:bx1] = (region * (1 - HIGHLIGHT_ALPHA) + marked * HIGHLIGHT_ALPHA).astype(np.uint8)
        ops = []
        for row, line in enumerate(shown):
            if line.words:
                y = top + row * lay.line_height + lay.line_height // 2
                ops.append(("text", (left, y), " ".join(p for _, p, _ in line.words), lay.font, T.TEXT, "lm"))
        if not self.has_text and hint:                               # after the writing mark, when it is shown
            ops.append(("text", (left + (14 if writing else 0), top + lay.line_height // 2), hint,
                        typeset.font(T.ITALIC, 18), T.MUTED, "lm"))
        if writing and first + len(shown) == len(lines):             # where the next words go
            last = shown[-1] if shown else None
            row = len(shown) - 1 if shown else 0
            cx = left + (last.words[-1][0] + int(round(lay._w(last.words[-1][1]))) + 6 if last and last.words else 0)
            cy = top + row * lay.line_height
            ops.append(("rrect", (cx, cy + 7, cx + 3, cy + lay.line_height - 7), 1, T.ACCENT, None))
        typeset.draw(img, ops)
        if self.ink.strokes:
            clip = img[y0:y1, x0:x1]
            shift = first * lay.line_height
            shown = [st for st in self.ink.strokes.values()
                     if not (st.bounds()[3] - shift < 0 or st.bounds()[1] - shift > y1 - y0)]
            draw_ink(clip, shown, view=_Shift(), shift=(0, shift))
        if self.column_shown():
            self.draw_column(img)

    def draw_column(self, img: np.ndarray) -> None:
        lay = self.layout
        lines = self.lines()
        first, shown = lay.visible(lines, self.scroll)
        can_up, can_down = self.scroll < self.max_scroll, self.scroll > 0
        f = typeset.font(T.ICON, 18)
        ops = []
        for rect, on, glyph in ((lay.up, can_up, T.GLYPH["up"]), (lay.down, can_down, T.GLYPH["down"])):
            ops += [("rrect", rect, 10, T.SURFACE, T.EDGE),
                    ("text", ((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2), glyph, f, T.TEXT if on else T.OFF,
                     "mm")]
        tx0, ty0, tx1, ty1 = lay.track
        n = max(len(lines), 1)
        a = ty0 + (ty1 - ty0) * first / n
        b = ty0 + (ty1 - ty0) * min(first + len(shown), n) / n
        ops += [("rrect", (tx0, ty0, tx1, ty1), 3, T.SURFACE_2, None),
                ("rrect", (tx0, int(a), tx1, max(int(b), int(a) + 8)), 3, T.ACCENT, None)]
        typeset.draw(img, ops)


def draw_ink(img: np.ndarray, strokes, view=None, shift=(0, 0)) -> None:
    """Strokes drawn in order; a highlighter's (phase 5) see-through, as a highlighter on paper (the text under it
    stays dark), the others as ink."""
    marks = [st for st in strokes if tuple(st.color) == T.HIGHLIGHTER]
    if marks:
        mask = np.zeros(img.shape[:2], np.uint8)
        for st in marks:
            draw_stroke(mask, st, colour=255, view=view, shift=shift)
        on = mask > 0
        if on.any():
            region = img[on].astype(np.float32)
            marked = region * (np.array(T.HIGHLIGHTER, np.float32) / 255.0)
            img[on] = (region * (1 - T.HIGHLIGHTER_ALPHA) + marked * T.HIGHLIGHTER_ALPHA).astype(np.uint8)
    for st in strokes:
        if tuple(st.color) != T.HIGHLIGHTER:
            draw_stroke(img, st, view=view, shift=shift)


class _Shift:
    """`draw_stroke`'s view for the board: content coordinates moved up by the lines scrolled past (its `shift`)."""
    scale = 1.0

    @staticmethod
    def to_wall(a):
        return a


def new_stroke(board: Board, wall_point, colour=PEN, width: float = PEN_PX) -> Stroke:
    st = Stroke(board.ink.new_id(), tuple(colour), width)
    st.append(board.to_content(wall_point))
    return st


def lines_for(dy: float, line_h: int = LINE_H) -> int:
    """Whole lines for a hand's vertical movement (a V over the board scrolls it)."""
    return int(math.copysign(math.floor(abs(dy) / line_h), dy)) if abs(dy) >= line_h else 0


__all__ = ["Board", "BoardWord", "NAME", "plain", "new_stroke", "lines_for", "BREAKS"]
