"""The lesson sheet (brain.md §9.20, D89): the panel at the right of the board that shows the selected mode.

`build(...)` lays the content out as rows (text set in Windows' fonts, wrapped to the sheet) and buttons, in content
coordinates (x from the content's left, y from its top); `draw(...)` paints the rows that fall in the visible window
(the content scrolls). Both the renderer and the controller use the same layout, so a practice button is pressed
exactly where it is drawn. The content of each mode:

- AI CORE CONCEPTS: the title in chalk, the full form, definition, purpose, uses, 3-4 key points, an example (and its
  code), a small step diagram only when the AI gave one.
- DEEP LEARNING: the lesson's contents, then each section as it arrives (headings, paragraphs, points, code, formulas,
  worked examples, step diagrams), and what is still being written.
- PRACTICE: EASY / MEDIUM / HARD, the question, its four options (MCQ: held to answer, marked at once) or TYPE MY
  ANSWER (typed on the laptop, marked by the AI), the marking with the reasons and what to revise, NEXT QUESTION,
  and at the end of a set NEW SET; the board's counts (answered, right), never a "mastered".
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from ..canvas import text as typeset
from . import theme
from .lesson import MODE_LABELS, Lesson
from .layout import Rect

SHEET_W, HEADER, SCROLL_W, PAD = 572, 54, 64, 18
RIGHT, WRONG, PARTLY = theme.bgr(74, 222, 128), theme.bgr(248, 113, 113), theme.bgr(250, 204, 21)
SHEET_BG, CODE_BG = theme.bgr(22, 27, 46), theme.bgr(8, 10, 18)
OPTION_LETTERS = "ABCD"


def fonts() -> dict:
    return {"body": typeset.font(theme.UI_FONT, 18), "bold": typeset.font(theme.UI_SEMIBOLD, 18),
            "heading": typeset.font(theme.UI_BOLD, 21), "title": typeset.font(theme.CHALK_FONT, 34),
            "label": typeset.font(theme.UI_BOLD, 13), "code": typeset.font(theme.MONO_FONT, 15),
            "small": typeset.font(theme.UI_FONT, 15), "button": typeset.font(theme.UI_SEMIBOLD, 16),
            "box": typeset.font(theme.UI_SEMIBOLD, 15)}


def wrap(text: str, font, width: float) -> list[str]:
    """Whole words per line (a word longer than a line is cut); a newline starts a new line."""
    lines = []
    for paragraph in str(text).split("\n"):
        words, line = paragraph.split(), ""
        if not words:
            lines.append("")
            continue
        for word in words:
            while typeset.width(word, font) > width and len(word) > 1:
                cut = len(word)
                while cut > 1 and typeset.width(word[:cut], font) > width:
                    cut -= 1
                if line:
                    lines.append(line)
                    line = ""
                lines.append(word[:cut])
                word = word[cut:]
            candidate = f"{line} {word}" if line else word
            if typeset.width(candidate, font) <= width:
                line = candidate
            else:
                lines.append(line)
                line = word
        lines.append(line)
    return lines


@dataclass
class Row:
    kind: str                     # text, code, diagram, status, rule
    y: int
    h: int
    text: str = ""
    font: object = None
    colour: tuple = theme.TEXT
    x: int = 0
    items: list = field(default_factory=list)


@dataclass
class SheetButton:
    name: str
    lines: list
    x: int
    y: int
    w: int
    h: int
    style: str = "normal"         # normal, selected, right, wrong, primary, off

    def wall(self, origin) -> Rect:
        return Rect(origin[0] + self.x, origin[1] + self.y, self.w, self.h)


@dataclass
class Content:
    rows: list
    buttons: list
    height: int


class Builder:
    def __init__(self, width: int):
        self.width, self.f = width, fonts()
        self.rows: list[Row] = []
        self.buttons: list[SheetButton] = []
        self.y = 0

    def gap(self, px: int) -> None:
        self.y += px

    def text(self, text: str, font="body", colour=theme.TEXT, indent: int = 0, marker: str = "") -> None:
        f = self.f[font]
        step = int(f.size * 1.38)
        for k, line in enumerate(wrap(text, f, self.width - indent)):
            if k == 0 and marker:
                self.rows.append(Row("text", self.y, step, marker, f, theme.ACCENT_2, indent - 18))
            self.rows.append(Row("text", self.y, step, line, f, colour, indent))
            self.y += step

    def label(self, text: str, colour=theme.MUTED) -> None:
        self.gap(10)
        self.rows.append(Row("text", self.y, 20, text.upper(), self.f["label"], colour))
        self.y += 22

    def bullets(self, items, numbered: bool = False) -> None:
        for k, item in enumerate(items):
            self.text(item, indent=26, marker=f"{k + 1}." if numbered else "•")
            self.gap(2)

    def code(self, text: str, language: str = "") -> None:
        f = self.f["code"]
        lines = []
        for line in text.split("\n"):
            lines += wrap(line, f, self.width - 28) if line.strip() else [""]
        h = len(lines) * 20 + 20 + (18 if language else 0)
        self.rows.append(Row("code", self.y, h, language, f, theme.TEXT, 0, lines))
        self.y += h + 6

    def diagram(self, steps, title: str = "") -> None:
        if title:
            self.text(title, "bold", theme.MUTED)
        n = len(steps)
        h = n * 40 + (n - 1) * 22
        self.rows.append(Row("diagram", self.y, h, "", self.f["box"], theme.TEXT, 0, list(steps)))
        self.y += h + 8

    def status(self, text: str, colour=theme.MUTED) -> None:
        f = self.f["body"]
        lines = wrap(text, f, self.width - 40)
        h = len(lines) * 25
        self.rows.append(Row("status", self.y, h, "\n".join(lines), f, colour, 34))
        self.y += h + 6

    def button(self, name: str, label: str, style: str = "normal", x: int = 0, w: int | None = None,
               min_h: int = 52) -> SheetButton:
        w = self.width if w is None else w
        lines = wrap(label, self.f["button"], w - 32)[:3]
        h = max(min_h, len(lines) * 22 + 22)
        b = SheetButton(name, lines, x, self.y, w, h, style)
        self.buttons.append(b)
        return b


def no_topic(b: Builder, mode: str) -> None:
    b.status("Write a topic or a question on the board, then press UNDERSTAND (or this mode). To read only part of "
             "the board, loop SELECT round it first.")


def core_content(b: Builder, lesson: Lesson, busy: bool) -> None:
    c = lesson.core
    if c is None:
        if "core" in lesson.errors:
            b.status(lesson.errors["core"] + " Press AI CORE CONCEPTS again to try again.", WRONG)
        else:
            b.status(f"Finding the core concepts of {lesson.topic}..." if busy else "Press AI CORE CONCEPTS.")
        return
    b.text(c["title"] or lesson.topic, "title", theme.TEXT)
    if c["full_form"]:
        b.text(c["full_form"], "bold", theme.MUTED)
    b.label("Definition")
    b.text(c["definition"])
    if c["purpose"]:
        b.label("Purpose")
        b.text(c["purpose"])
    if c["uses"]:
        b.label("Used for")
        b.bullets(c["uses"])
    if c["key_points"]:
        b.label("Key points")
        b.bullets(c["key_points"], numbered=True)
    if c["example"] or c["example_code"]:
        b.label("Example")
        if c["example"]:
            b.text(c["example"])
        if c["example_code"]:
            b.gap(4)
            b.code(c["example_code"])
    if c["diagram"]:
        b.label("At a glance")
        b.diagram(c["diagram"])


def deep_content(b: Builder, lesson: Lesson, busy: bool) -> None:
    o = lesson.outline
    if o is None:
        if "deep" in lesson.errors:
            b.status(lesson.errors["deep"] + " Press DEEP LEARNING again to try again.", WRONG)
        else:
            b.status(f"Planning a full lesson on {lesson.topic}..." if busy else "Press DEEP LEARNING.")
        return
    b.text(lesson.topic, "title", theme.TEXT)
    b.label(f"In this lesson ({o['subject']})")
    for k, s in enumerate(o["sections"]):
        done = k < len(lesson.sections)
        b.text(s["heading"], "small", theme.TEXT if done else theme.MUTED, indent=26, marker=f"{k + 1}.")
    for k, s in enumerate(lesson.sections):
        b.gap(18)
        b.text(f"{k + 1}. {s['heading']}", "heading", theme.INKS["cyan"])
        b.gap(4)
        for block in s["blocks"]:
            kind, text, items = block["type"], block["text"], block["items"]
            if kind == "text":
                b.text(text)
                b.gap(6)
            elif kind == "bullets":
                if text:
                    b.text(text, "bold")
                b.bullets(items)
                b.gap(4)
            elif kind == "code":
                b.code(text, items[0] if items else "")
            elif kind == "formula":
                b.code(text, "formula")
                if items:
                    b.bullets(items)
            elif kind == "example":
                b.label("Example", theme.INKS["yellow"])
                b.text(text)
                b.gap(6)
            elif kind == "diagram":
                b.diagram(items, text)
    if not lesson.deep_done:
        b.gap(12)
        if "deep" in lesson.errors:
            b.status(lesson.errors["deep"] + " Press DEEP LEARNING again to go on.", WRONG)
        elif busy:
            nxt = o["sections"][len(lesson.sections)]["heading"]
            b.status(f"Writing section {len(lesson.sections) + 1} of {len(o['sections'])}: {nxt}...")
    else:
        b.gap(12)
        b.text("End of the lesson. Try PRACTICE to test yourself.", "small", theme.MUTED)


def practice_content(b: Builder, lesson: Lesson, busy: bool, typing: bool, typed: str) -> None:
    third = (b.width - 16) // 3
    for k, level in enumerate(("easy", "medium", "hard")):
        b.button(f"level:{level}", level.upper(), "selected" if level == lesson.level else "normal",
                 x=k * (third + 8), w=third, min_h=46)
    b.gap(56)
    b.text(f"This board: {lesson.answered} answered, {lesson.right} right.", "small", theme.MUTED)
    if not lesson.questions:
        b.gap(8)
        if "practice" in lesson.errors:
            b.status(lesson.errors["practice"] + " Press PRACTICE again to try again.", WRONG)
        else:
            b.status(f"Writing {lesson.level} questions on {lesson.topic}..." if busy else "Press PRACTICE.")
        return
    q = lesson.question
    if q is None:                                     # the set is done
        b.gap(14)
        right = sum(1 for a in lesson.answers.values() if a["correct"])
        b.text(f"Set done: {right} of {len(lesson.questions)} right.", "heading")
        b.gap(10)
        b.button("practice:new", f"NEW SET ({lesson.level.upper()})", "primary")
        b.gap(b.buttons[-1].h + 8)
        if busy:
            b.status("Writing new questions...")
        return
    kinds = {"mcq": "multiple choice", "short": "short answer", "practical": "practical"}
    b.label(f"Question {lesson.current + 1} of {len(lesson.questions)}: {kinds[q['kind']]}", theme.ACCENT_2)
    b.text(q["question"], "bold")
    b.gap(10)
    answer = lesson.answer
    if q["kind"] == "mcq":
        for k, option in enumerate(q["options"]):
            style = "normal"
            if answer is not None:
                style = "right" if k == q["answer"] else "wrong" if k == answer["choice"] else "off"
            btn = b.button(f"option:{k}", f"{OPTION_LETTERS[k]}   {option}", style)
            b.gap(btn.h + 8)
        if answer is not None:
            b.gap(4)
            if answer["correct"]:
                b.text("Right!", "heading", RIGHT)
            else:
                b.text(f"Not quite: the answer is {OPTION_LETTERS[q['answer']]}.", "heading", WRONG)
            b.text(q["explanation"])
            if not answer["correct"] and q["revise"]:
                b.gap(4)
                b.text(f"Revise: {q['revise']}", "bold", PARTLY)
    else:
        if answer is None:
            if typing:
                b.label("Your answer (type on the laptop: Enter sends, Esc cancels)")
                b.gap(10)
                b.rows.append(Row("box", b.y, 0, typed + "_", b.f["body"], theme.TEXT))
                start = b.y
                b.text(typed + "_")
                b.rows[-len(wrap(typed + '_', b.f['body'], b.width)) - 1].h = b.y - start + 16
                b.gap(16)
            elif busy:
                b.status("Marking your answer...")
            else:
                btn = b.button("practice:type", "TYPE MY ANSWER (on the laptop keyboard)", "primary")
                b.gap(btn.h + 8)
        else:
            mark = answer["mark"]
            colour = {"correct": RIGHT, "partly correct": PARTLY}.get(mark["verdict"], WRONG)
            b.label("Your answer")
            b.text(answer["text"], "body", theme.MUTED)
            b.gap(8)
            b.text(mark["verdict"].capitalize() + ".", "heading", colour)
            if mark["feedback"]:
                b.text(mark["feedback"])
            b.label("Correct answer")
            b.text(mark["correct_answer"] or q["model_answer"])
            if mark["mistakes"]:
                b.label("Mistakes")
                b.text(mark["mistakes"])
            if mark["revise"]:
                b.gap(4)
                b.text(f"Revise: {mark['revise']}", "bold", PARTLY)
    if answer is not None:
        b.gap(14)
        last = lesson.current == len(lesson.questions) - 1
        btn = b.button("practice:next", "SEE MY SCORE" if last else "NEXT QUESTION", "primary")
        b.gap(btn.h + 8)


def build(lesson: Lesson, mode: str, width: int, busy: bool, typing: bool = False, typed: str = "") -> Content:
    b = Builder(width)
    if not lesson.topic:
        no_topic(b, mode)
    elif mode == "core":
        core_content(b, lesson, busy)
    elif mode == "deep":
        deep_content(b, lesson, busy)
    else:
        practice_content(b, lesson, busy, typing, typed)
    return Content(b.rows, b.buttons, b.y + 24)


# -- geometry and drawing -------------------------------------------------------------------------------------------

class SheetGeometry:
    """Where the sheet and its parts are on the wall, for a board rectangle."""

    def __init__(self, board: Rect):
        self.rect = Rect(board.right - 8 - SHEET_W, board.y + 8, SHEET_W, board.h - 16)
        r = self.rect
        self.header = Rect(r.x, r.y, r.w, HEADER)
        self.content = Rect(r.x + PAD, r.y + HEADER + 8, r.w - PAD - SCROLL_W - 8, r.h - HEADER - 16)
        col = r.right - SCROLL_W
        self.up = Rect(col + 4, r.y + HEADER + 8, SCROLL_W - 12, 64)
        self.down = Rect(col + 4, r.bottom - 8 - 64, SCROLL_W - 12, 64)


def max_scroll(content: Content, geo: SheetGeometry) -> int:
    return max(content.height - geo.content.h, 0)


def visible_buttons(content: Content, geo: SheetGeometry, scroll: int) -> list:
    """(SheetButton, its wall Rect) for the buttons wholly in the visible window."""
    out = []
    for b in content.buttons:
        top = b.y - scroll
        if top >= 0 and top + b.h <= geo.content.h:
            out.append((b, b.wall((geo.content.x, geo.content.y - scroll))))
    return out


BUTTON_STYLE = {"normal": (theme.PANEL, theme.EDGE, theme.TEXT), "selected": (theme.SELECTED_FILL, theme.ACCENT,
                theme.TEXT), "primary": (theme.SELECTED_FILL, theme.ACCENT_2, theme.TEXT),
                "right": (theme.bgr(20, 83, 45), RIGHT, theme.TEXT), "wrong": (theme.bgr(127, 29, 29), WRONG, theme.TEXT),
                "off": (theme.PANEL, theme.EDGE, theme.MUTED)}


def draw(img: np.ndarray, geo: SheetGeometry, content: Content, scroll: int, mode: str, topic: str,
         can_up: bool, can_down: bool) -> None:
    r, f = geo.rect, fonts()
    typeset.draw(img, [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 16, SHEET_BG, theme.EDGE, 2)])
    icon = {"core": "", "deep": "", "practice": ""}[mode]
    hx, hy = r.x + PAD, r.y + HEADER // 2 + 2
    ops = [("text", (hx + 12, hy), icon, typeset.font(theme.ICON_FONT, 22), theme.ACCENT_2, "mm"),
           ("text", (hx + 34, hy), MODE_LABELS[mode], f["label"], theme.ACCENT_2, "lm")]
    if topic:
        x = hx + 34 + int(typeset.width(MODE_LABELS[mode], f["label"])) + 14
        ops.append(("text", (x, hy), typeset.fit(topic, f["bold"], r.right - SCROLL_W - x - 8), f["bold"], theme.TEXT,
                    "lm"))
    typeset.draw(img, ops)
    cv2.line(img, (r.x + 10, r.y + HEADER), (r.right - 11, r.y + HEADER), theme.EDGE, 1)
    for btn, on, glyph in ((geo.up, can_up, ""), (geo.down, can_down, "")):
        typeset.draw(img, [("rrect", (btn.x, btn.y, btn.right - 1, btn.bottom - 1), 12, theme.PANEL, theme.EDGE),
                           ("text", (int(btn.centre[0]), int(btn.centre[1])), glyph, typeset.font(theme.ICON_FONT, 24),
                            theme.TEXT if on else theme.DISABLED, "mm")])
    if can_up or can_down:                             # where the window is in the whole content
        track = Rect(geo.up.x + geo.up.w // 2 - 3, geo.up.bottom + 10, 6, geo.down.y - geo.up.bottom - 20)
        total = max(content.height, 1)
        top = track.y + int(track.h * scroll / total)
        length = max(int(track.h * geo.content.h / total), 24)
        cv2.rectangle(img, (track.x, track.y), (track.right, track.bottom), theme.PANEL, -1)
        cv2.rectangle(img, (track.x, top), (track.right, min(top + length, track.bottom)), theme.MUTED, -1)
    _draw_content(img, geo, content, scroll)


def _draw_content(img: np.ndarray, geo: SheetGeometry, content: Content, scroll: int) -> None:
    c = geo.content
    window = np.ascontiguousarray(img[c.y:c.bottom, c.x:c.right])
    ops = []
    for row in content.rows:
        top = row.y - scroll
        if top + row.h < 0 or top > c.h:
            continue
        if row.kind == "text":
            ops.append(("text", (row.x, top + row.h // 2), row.text, row.font, row.colour, "lm"))
        elif row.kind == "status":
            for k, line in enumerate(row.text.split("\n")):
                ops.append(("text", (row.x, top + 12 + 25 * k), line, row.font, row.colour, "lm"))
        elif row.kind == "box":
            ops.append(("rrect", (-2, top - 6, c.w - 1, top + row.h), 10, theme.CHROME, theme.ACCENT_2))
        elif row.kind == "code":
            ops.append(("rrect", (0, top, c.w - 1, top + row.h - 1), 10, CODE_BG, theme.EDGE))
            y = top + 10
            if row.text:
                ops.append(("text", (12, y + 8), row.text.upper(), fonts()["label"], theme.MUTED, "lm"))
                y += 18
            for line in row.items:
                ops.append(("text", (14, y + 10), line, row.font, theme.INKS["green"], "lm"))
                y += 20
        elif row.kind == "diagram":
            n, bw = len(row.items), min(c.w - 40, 380)
            x0 = (c.w - bw) // 2
            for k, step in enumerate(row.items):
                y = top + k * 62
                ops.append(("rrect", (x0, y, x0 + bw, y + 40), 12, theme.SELECTED_FILL, theme.ACCENT))
                ops.append(("text", (x0 + bw // 2, y + 20), typeset.fit(step, row.font, bw - 20), row.font,
                            theme.TEXT, "mm"))
                if k < n - 1:
                    cx = x0 + bw // 2
                    ops.append(("poly", [(cx - 7, y + 50), (cx + 7, y + 50), (cx, y + 60)], theme.ACCENT_2))
    for b in content.buttons:
        top = b.y - scroll
        if top + b.h < 0 or top > c.h:
            continue
        fill, edge, colour = BUTTON_STYLE[b.style]
        ops.append(("rrect", (b.x, top, b.x + b.w - 1, top + b.h - 1), 12, fill, edge, 2))
        lh = 22
        y0 = top + (b.h - lh * len(b.lines)) // 2 + lh // 2
        centred = b.name.startswith("level:") or b.name.startswith("practice:")
        for k, line in enumerate(b.lines):
            if centred:
                ops.append(("text", (b.x + b.w // 2, y0 + k * lh), line, fonts()["button"], colour, "mm"))
            else:
                ops.append(("text", (b.x + 16, y0 + k * lh), line, fonts()["button"], colour, "lm"))
    typeset.draw(window, ops)
    for row in content.rows:                           # the diagram's arrow stems
        if row.kind == "diagram":
            top = row.y - scroll
            cx = (c.w - min(c.w - 40, 380)) // 2 + min(c.w - 40, 380) // 2
            for k in range(len(row.items) - 1):
                y = top + k * 62 + 40
                if 0 <= y < c.h:
                    cv2.line(window, (cx, y), (cx, min(y + 10, c.h - 1)), theme.ACCENT_2, 2, cv2.LINE_AA)
    img[c.y:c.bottom, c.x:c.right] = window
