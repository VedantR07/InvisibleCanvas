"""The projected AI panel (brain.md D51, §9.11), the board panel (D59) and the document zoom bar (D72). Pure
layout and text fitting.

The panel sits at the right of the canvas above the toolbar: eight buttons in three columns (seven actions, CLOSE
at the bottom right; D54 added EXPLORE and D61 ASK without shrinking the answer area: CLOSE takes the last row's
free cell), pressed by holding the cursor on them like the toolbar, then the answer: what the AI read and the
result, wrapped to the panel. Answers are reduced to ASCII first (typographic quotes and dashes mapped; from when
OpenCV drew them).

D95 (the user: "visually good and not ai generated"): the panels' text is typeset in Segoe UI (`text.py`), not
OpenCV's Hershey font; a row's `scale` is kept as its size (`panel_font`: scale x 34 px, thickness 2 = semibold), so
rows, wrapping and pages keep their measures; the answer's labels in sentence case ("Read", "Explain: ...").
"""

from __future__ import annotations

import re
import unicodedata

from . import text as typeset
from .toolbar import Button

PANEL_ACTIONS = ("summarize", "explain", "simplify", "examples", "questions", "explore", "ask")
QUESTION_MAX = 160     # characters of an ASK question typed on the laptop (D61)
COLUMNS = 3
UI_FONT, UI_SEMIBOLD = "segoeui.ttf", "seguisb.ttf"
_ASCII = {"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", "…": "...",
          " ": " ", "•": "-", "×": "x", "→": "->", "°": " deg"}


def ascii_text(text: str) -> str:
    out = []
    for ch in text:
        ch = _ASCII.get(ch, ch)
        if not ch.isascii():
            ch = unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode() or "?"
        out.append(ch)
    return "".join(out)


def panel_font(scale: float, thickness: int = 1):
    """D95: the panels' font for a row of this `scale` (Segoe UI, semibold for thickness 2)."""
    return typeset.font(UI_SEMIBOLD if thickness >= 2 else UI_FONT, max(int(round(scale * 34)), 10))


def text_width(text: str, scale: float, thickness: int = 1) -> float:
    return typeset.width(text, panel_font(scale, thickness))


def wrap(text: str, width_px: int, scale: float, thickness: int = 1) -> list[str]:
    """Lines of `text` (ASCII) no wider than width_px in the panel font at `scale`; long words are split."""
    lines = []
    for paragraph in ascii_text(text).splitlines() or [""]:
        line = ""
        for word in paragraph.split():
            while text_width(word, scale, thickness) > width_px and len(word) > 1:
                cut = len(word)
                while cut > 1 and text_width(word[:cut], scale, thickness) > width_px:
                    cut -= 1
                if line:
                    lines.append(line)
                    line = ""
                lines.append(word[:cut])
                word = word[cut:]
            candidate = f"{line} {word}".strip()
            if text_width(candidate, scale, thickness) <= width_px:
                line = candidate
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


def clip_lines(lines: list[str], n: int, width_px: int, scale: float, thickness: int = 1) -> list[str]:
    """At most `n` of the wrapped `lines`; when some are left out, the last one kept ends with ' ...' (and still fits)."""
    if len(lines) <= n:
        return lines
    last = lines[n - 1]
    while last and text_width(last + " ...", scale, thickness) > width_px:
        last = last[:last.rfind(" ")] if " " in last else last[:-1]
    return lines[:n - 1] + [last + " ..."]


ANSWER_SCALE = 0.56   # D76: the answer's text (0.62 before: fuller answers)
PAGE_LINES = 2        # D61: lines of "what the AI read" shown for a document page


def row_step(scale: float) -> int:
    """The height of a panel text row at this scale (D51)."""
    return int(34 * scale) + 6


def bullets(text: str) -> str:
    """D76: the answer's points each on its own line (the model sometimes runs "- " points into one paragraph)."""
    return re.sub(r"(?<=[.!?:;])\s+-\s+(?=\S)", "\n- ", text.strip())


def answer_rows(answer, action: str, question: str, width: int, document: bool) -> list[tuple[str, float, str, int]]:
    """The rows of an answer in the AI panel: (text, scale, kind, thickness), kind "head" for a label (drawn in the
    accent, D95) or "text": what the AI read (a document page: at most PAGE_LINES lines of it), the action (and
    EXPLORE's topic, ASK's question), then the answer."""
    rows = [("Page" if document else "Read", 0.55, "head", 2)]
    read = wrap(answer.transcription or "-", width, 0.62)
    if document:                       # D61: the local model copied the page out in 5 of 9 answers
        read = clip_lines(read, PAGE_LINES, width, 0.62)   # (2026-10-27): the answer stays in view
    rows += [(line, 0.62, "text", 1) for line in read]
    header = action.capitalize()
    if getattr(answer, "readable", None) and answer.topic:              # D54: EXPLORE names its topic
        header += ": " + answer.topic
    if question:                                                        # D61: ASK shows its question
        header += ": " + question
    rows += [("", 0.3, "text", 1)] + [(line, 0.55, "head", 2) for line in wrap(header, width, 0.55, 2)]
    rows += [(line, ANSWER_SCALE, "text", 1) for line in wrap(bullets(answer.result), width, ANSWER_SCALE)]
    return rows


BOARD_LABELS = {"board:prev": "< Page", "board:next": "Page >", "board:add": "+ Page", "board:close": "Close",
                "board:open": "Open file", "board:view": "Show doc", "board:closedoc": "Close doc"}   # D60; D95: case
BOARD_ROWS = (("board:prev", "board:next"), ("board:add", "board:open"), ("board:view", "board:closedoc"),
              (None, "board:close"))


class BoardPanel:
    """The board panel (D59): page buttons in two columns at the top right, compact so most of the canvas stays
    free while it is open (it stays open while pages are flipped); the page label above the buttons."""

    def __init__(self, size: tuple[int, int], rows=BOARD_ROWS, width: int = 300, margin: int = 16):
        w, _ = size
        x1 = w - margin
        x0, y0 = x1 - width, margin
        bw, bh, gap = (width - 3 * 12) // 2, 52, 10
        top = y0 + 50                                    # below the label line
        self.buttons = [Button(name, "panel", (x0 + 12 + c * (bw + 12), top + r * (bh + gap),
                                               x0 + 12 + c * (bw + 12) + bw, top + r * (bh + gap) + bh))
                        for r, row in enumerate(rows) for c, name in enumerate(row) if name]
        self.rect = (x0, y0, x1, top + len(rows) * (bh + gap) + 2)
        self.text_left, self.text_baseline = x0 + 14, y0 + 34

    def contains(self, point) -> bool:
        if point is None:
            return False
        x0, y0, x1, y1 = self.rect
        return x0 <= point[0] < x1 and y0 <= point[1] < y1

    def hit(self, point) -> Button | None:
        if point is None:
            return None
        return next((b for b in self.buttons if b.contains(point)), None)


# (scrolling: the scroll column at the writing area's right edge, `VoiceLayout.up` / `down`)
VOICE_ROWS = (("voice:pause", "voice:done"), ("voice:cancel", "voice:commands"), ("voice:mic", "voice:delete"))


class VoicePanel:
    """D75: the voice panel at the top right (the writing area lies left of it): a status area (the state, the
    loudness, the microphone) above two columns of buttons pressed by holding the cursor on them."""

    def __init__(self, size: tuple[int, int], rows=VOICE_ROWS, width: int = 300, margin: int = 16, header: int = 112):
        w, _ = size
        x1 = w - margin
        x0, y0 = x1 - width, margin
        bw, bh, gap = (width - 3 * 12) // 2, 52, 10
        top = y0 + header
        self.buttons = [Button(name, "panel", (x0 + 12 + c * (bw + 12), top + r * (bh + gap),
                                               x0 + 12 + c * (bw + 12) + bw, top + r * (bh + gap) + bh))
                        for r, row in enumerate(rows) for c, name in enumerate(row) if name]
        self.rect = (x0, y0, x1, top + len(rows) * (bh + gap) + 2)
        self.status = (x0 + 14, y0 + 12, x1 - 14, y0 + header - 10)     # title, state, loudness, microphone

    def contains(self, point) -> bool:
        if point is None:
            return False
        x0, y0, x1, y1 = self.rect
        return x0 <= point[0] < x1 and y0 <= point[1] < y1

    def hit(self, point) -> Button | None:
        if point is None:
            return None
        return next((b for b in self.buttons if b.contains(point)), None)

    def button(self, name: str) -> Button:
        return next(b for b in self.buttons if b.name == name)


class ZoomBar:
    """D72: the zoom control shown with a document, a rounded bar at the bottom right just above the toolbar (left
    of `right` when a panel lies there): a magnifier, ZOOM OUT, the zoom level, ZOOM IN, then FIT. Pressed by
    holding the cursor on a button like the toolbar."""

    HEIGHT, BUTTON, BUTTON_H, ICON, LEVEL, FIT, PAD, GAP = 62, 52, 46, 34, 82, 66, 8, 6

    def __init__(self, size: tuple[int, int], toolbar_top: int, right: int | None = None, margin: int = 16):
        x1 = size[0] - margin if right is None else right
        y1 = toolbar_top - 14                            # inside the white margin's edge (D58)
        width = (2 * self.PAD + self.ICON + 3 * self.GAP + 2 * self.BUTTON + self.LEVEL + 21 + self.FIT)
        x0, y0 = x1 - width, y1 - self.HEIGHT
        by0 = y0 + (self.HEIGHT - self.BUTTON_H) // 2
        by1 = by0 + self.BUTTON_H
        self.rect = (x0, y0, x1, y1)
        x = x0 + self.PAD
        self.icon = (x + self.ICON // 2, (y0 + y1) // 2 - 3)
        x += self.ICON + self.GAP
        out = (x, by0, x + self.BUTTON, by1)
        x += self.BUTTON + self.GAP
        self.level = (x, by0, x + self.LEVEL, by1)
        x += self.LEVEL + self.GAP
        zoom_in = (x, by0, x + self.BUTTON, by1)
        x += self.BUTTON + 10
        self.divider = x
        x += 11
        self.buttons = [Button("zoom:out", "zoom", out), Button("zoom:in", "zoom", zoom_in),
                        Button("zoom:fit", "zoom", (x, by0, x + self.FIT, by1))]

    def contains(self, point) -> bool:
        if point is None:
            return False
        x0, y0, x1, y1 = self.rect
        return x0 <= point[0] < x1 and y0 <= point[1] < y1

    def hit(self, point) -> Button | None:
        if point is None:
            return None
        return next((b for b in self.buttons if b.contains(point)), None)

    def button(self, name: str) -> Button:
        return next(b for b in self.buttons if b.name == name)


class AIPanel:
    """Layout of the panel on a canvas of `size` whose toolbar starts at `toolbar_top`."""

    def __init__(self, size: tuple[int, int], toolbar_top: int, width: int = 440, margin: int = 16):
        w, _ = size
        self.rect = (w - width - margin, margin, w - margin, toolbar_top - margin)
        x0, y0, x1, _ = self.rect
        bw, bh, gap = (width - (COLUMNS + 1) * 12) // COLUMNS, 52, 10

        def cell(row: int, col: int) -> tuple[int, int, int, int]:
            bx, by = x0 + 12 + col * (bw + 12), y0 + 48 + row * (bh + gap)
            return bx, by, bx + bw, by + bh

        self.buttons = [Button(f"ai:{a}", "panel", cell(k // COLUMNS, k % COLUMNS))
                        for k, a in enumerate(PANEL_ACTIONS)]
        rows = len(PANEL_ACTIONS) // COLUMNS            # CLOSE: in the last row if it has room, else below it
        self.buttons.append(Button("ai:close", "panel", cell(rows, COLUMNS - 1)))
        self.text_top = self.buttons[-1].rect[3] + 18
        self.text_left, self.text_right = x0 + 14, x1 - 14
        # D76: MORE, in the free cell between ASK and CLOSE, only while an answer is longer than the panel shows
        self.more = Button("ai:more", "panel", cell(rows, 1))

    def answer_pages(self, rows) -> list[int]:
        """D76: where each page of an answer's rows begins (the rows that fit below the buttons, page by page)."""
        height = self.rect[3] - 8 - self.text_top
        starts, used = [0], 0
        for k, (_, scale, _, _) in enumerate(rows):
            step = row_step(scale)
            if used + step > height and k > starts[-1]:
                starts.append(k)
                used = 0
            used += step
        return starts

    def contains(self, point) -> bool:
        if point is None:
            return False
        x0, y0, x1, y1 = self.rect
        return x0 <= point[0] < x1 and y0 <= point[1] < y1

    def hit(self, point) -> Button | None:
        if point is None:
            return None
        return next((b for b in self.buttons if b.contains(point)), None)
