"""The AI panel (the lesson sheet; brain.md §9.20, D89, D91): the card at the right of the board that shows the mode.

`build(...)` lays the content out as rows (text set in Windows' fonts, wrapped to the panel) and buttons, in content
coordinates (x from the content's left, y from its top); `draw(...)` paints the rows that fall in the visible window
(the content scrolls). Both the renderer and the controller use the same layout, so a practice button is pressed
exactly where it is drawn.

D91 (the user's picture): coloured callouts (red with a warning sign for a wrong answer, green for a right one, amber
to revise), formulas and code in light-blue boxes, the main actions as filled blue buttons with ">".
D95 (the user: "visually good and not ai generated ... stay with white"): the mode's name in ink blue over a hairline
(no tab); the content as sections, each a hairline and its name in ink blue, flush, not boxed cards with grey
strips; the title in Segoe UI (not handwriting); a selected choice tinted, not filled; smaller corners.

- AI CORE CONCEPTS: the title, the full form, then sections: Definition, Purpose, Used for, Key points, Example
  (with its code), At a glance (a small step diagram only when the AI gave one).
- DEEP LEARNING: the lesson's contents, then each section as it arrives (headings, paragraphs, points, code,
  formulas, worked examples, step diagrams), and what is still being written.
- PRACTICE: EASY / MEDIUM / HARD, the question, its options (MCQ: held to answer, marked at once) or TYPE MY ANSWER
  (typed on the laptop, marked by the AI), the marking in callouts, NEXT QUESTION, NEW SET; the board's counts.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from ..canvas import text as typeset
from . import theme
from .layout import GAP, Rect
from .lesson import Lesson

SHEET_W, HEADER, SCROLL_W, PAD = 460, 52, 56, 16
MODE_TITLES = {"core": "AI Core Concepts", "deep": "Deep Learning", "practice": "Practice",
               "research": "Web Research"}
MODE_ICONS = {"core": "", "deep": "", "practice": "", "research": ""}
UNAVAILABLE = "Web Research unavailable – using local AI."        # D97: the user's words (offline)
WARNING, CHECK, CHEVRON = "", "", ""
OPTION_LETTERS = "ABCD"


def fonts() -> dict:
    return {"body": typeset.font(theme.UI_FONT, 17), "bold": typeset.font(theme.UI_SEMIBOLD, 17),
            "heading": typeset.font(theme.UI_BOLD, 20), "title": typeset.font(theme.UI_BOLD, 28),
            "label": typeset.font(theme.UI_SEMIBOLD, 15), "code": typeset.font(theme.MONO_FONT, 15),
            "small": typeset.font(theme.UI_FONT, 15), "button": typeset.font(theme.UI_SEMIBOLD, 16),
            "box": typeset.font(theme.UI_SEMIBOLD, 15), "icon": typeset.font(theme.ICON_FONT, 20),
            "callout": typeset.font(theme.UI_SEMIBOLD, 18)}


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
    kind: str                     # text, code, diagram, status, box, head
    y: int
    h: int
    text: str = ""
    font: object = None
    colour: tuple = theme.SHEET_TEXT
    x: int = 0
    items: list = field(default_factory=list)
    fill: tuple | None = None     # box: its background; head: its strip
    edge: tuple | None = None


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
        self.indent = 0                               # inside a card or a callout

    def gap(self, px: int) -> None:
        self.y += px

    def text(self, text: str, font="body", colour=theme.SHEET_TEXT, indent: int = 0, marker: str = "") -> None:
        f = self.f[font]
        step = int(f.size * 1.38)
        x = self.indent + indent
        for k, line in enumerate(wrap(text, f, self.width - x - self.indent)):
            if k == 0 and marker:
                self.rows.append(Row("text", self.y, step, marker, f, theme.BLUE, x - 18))
            self.rows.append(Row("text", self.y, step, line, f, colour, x))
            self.y += step

    def bullets(self, items, numbered: bool = False) -> None:
        for k, item in enumerate(items):
            self.text(item, indent=24, marker=f"{k + 1}." if numbered else "•")
            self.gap(2)

    def begin(self, fill, edge, inset: int = 14) -> int:
        """Start a box (a callout, a typing field) or, with no fill and no edge, a section: its row, sized by `end`
        (the row keeps its inset in `x`)."""
        self.rows.append(Row("box", self.y, 0, fill=fill, edge=edge, x=inset))
        self.indent += inset
        self.y += 10 if (fill is not None or edge is not None) else 0
        return len(self.rows) - 1

    def end(self, index: int) -> None:
        row = self.rows[index]
        self.y += 10 if (row.fill is not None or row.edge is not None) else 4
        row.h = self.y - row.y
        self.indent -= row.x
        self.y += 10

    def card(self, title: str) -> int:
        """D95: a section: a hairline, its name in ink blue, the content flush below it (no box, no grey strip)."""
        self.rows.append(Row("rule", self.y, 1))
        self.y += 12
        self.text(title, "label", theme.BLUE)
        self.y += 4
        return self.begin(None, None, inset=0)

    def callout(self, title: str, kind: str) -> int:
        """D91: a coloured callout with an icon and a title in the callout's colour (the picture's warning)."""
        fill, colour = {"bad": (theme.BAD_BG, theme.BAD), "good": (theme.GOOD_BG, theme.GOOD),
                        "partly": (theme.PARTLY_BG, theme.PARTLY)}[kind]
        i = self.begin(fill, None)
        icon = WARNING if kind == "bad" else CHECK if kind == "good" else WARNING
        self.rows.append(Row("text", self.y, 26, icon, self.f["icon"], colour, self.indent))
        self.indent += 30
        self.text(title, "callout", colour)
        self.indent -= 30
        self.gap(4)
        return i

    def code(self, text: str, language: str = "") -> None:
        f = self.f["code"]
        width = self.width - 2 * self.indent - 28
        lines = []
        for line in text.split("\n"):
            lines += wrap(line, f, width) if line.strip() else [""]
        h = len(lines) * 20 + 20 + (18 if language else 0)
        self.rows.append(Row("code", self.y, h, language, f, theme.BOX_TEXT, self.indent, lines))
        self.y += h + 8

    def diagram(self, steps, title: str = "") -> None:
        if title:
            self.text(title, "bold", theme.SHEET_MUTED)
        n = len(steps)
        h = n * 40 + (n - 1) * 22
        self.rows.append(Row("diagram", self.y, h, "", self.f["box"], theme.BOX_TEXT, self.indent, list(steps)))
        self.y += h + 8

    def status(self, text: str, colour=theme.SHEET_MUTED) -> None:
        f = self.f["body"]
        lines = wrap(text, f, self.width - 40)
        h = len(lines) * 24
        self.rows.append(Row("status", self.y, h, "\n".join(lines), f, colour, 34))
        self.y += h + 6

    def button(self, name: str, label: str, style: str = "normal", x: int = 0, w: int | None = None,
               min_h: int = 50) -> SheetButton:
        w = self.width if w is None else w
        lines = wrap(label, self.f["button"], w - 40)[:3]
        h = max(min_h, len(lines) * 22 + 22)
        b = SheetButton(name, lines, x, self.y, w, h, style)
        self.buttons.append(b)
        return b


def no_topic(b: Builder) -> None:
    b.status("Write a topic or a question on the board, then press Understand (or this mode). To read only part of "
             "the board, loop Select round it first.")


def core_content(b: Builder, lesson: Lesson, busy: bool) -> None:
    c = lesson.core
    if c is None:
        if "core" in lesson.errors:
            i = b.callout("The AI could not answer", "bad")
            b.text(lesson.errors["core"] + " Press AI Core Concepts again to try again.")
            b.end(i)
        else:
            b.status(f"Finding the core concepts of {lesson.topic}..." if busy else "Press AI Core Concepts.")
        return
    b.text(c["title"] or lesson.topic, "title", theme.SHEET_TEXT)
    if c["full_form"]:
        b.text(c["full_form"], "bold", theme.SHEET_MUTED)
    b.gap(8)
    if c.get("caution"):                              # D92: the AI says it may be out of date
        i = b.callout("This may be out of date", "partly")
        b.text(c["caution"])
        b.end(i)
    for title, body in (("Definition", c["definition"]), ("Purpose", c["purpose"])):
        if body:
            i = b.card(title)
            b.text(body)
            b.end(i)
    if c["uses"]:
        i = b.card("Used for")
        b.bullets(c["uses"])
        b.end(i)
    if c["key_points"]:
        i = b.card("Key points")
        b.bullets(c["key_points"], numbered=True)
        b.end(i)
    if c["example"] or c["example_code"]:
        i = b.card("Example")
        if c["example"]:
            b.text(c["example"])
        if c["example_code"]:
            b.gap(6)
            b.code(c["example_code"])
        b.end(i)
    if c["diagram"]:
        i = b.card("At a glance")
        b.diagram(c["diagram"])
        b.end(i)


def deep_content(b: Builder, lesson: Lesson, busy: bool) -> None:
    o = lesson.outline
    if o is None:
        if "deep" in lesson.errors:
            i = b.callout("The AI could not plan the lesson", "bad")
            b.text(lesson.errors["deep"] + " Press Deep Learning again to try again.")
            b.end(i)
        else:
            b.status(f"Planning a full lesson on {lesson.topic}..." if busy else "Press Deep Learning.")
        return
    b.text(lesson.topic, "title", theme.SHEET_TEXT)
    i = b.card(f"In this lesson ({o['subject']})")
    for k, s in enumerate(o["sections"]):
        done = k < len(lesson.sections)
        b.text(s["heading"], "small", theme.SHEET_TEXT if done else theme.SHEET_MUTED, indent=24, marker=f"{k + 1}.")
    b.end(i)
    for k, s in enumerate(lesson.sections):
        b.gap(10)
        b.text(f"{k + 1}. {s['heading']}", "heading", theme.SHEET_TEXT)
        b.gap(4)
        for block in s["blocks"]:
            kind, text, items = block["type"], block["text"], block["items"]
            if s.get("failed"):
                b.text(text, "body", theme.SHEET_MUTED)
            elif kind == "text":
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
                j = b.card("Example")
                b.text(text)
                b.end(j)
            elif kind == "diagram":
                b.diagram(items, text)
    if not lesson.deep_done:
        b.gap(12)
        if "deep" in lesson.errors:
            j = b.callout("The lesson stopped", "bad")
            b.text(lesson.errors["deep"] + " Press Deep Learning again to go on.")
            b.end(j)
        elif busy:
            nxt = o["sections"][len(lesson.sections)]["heading"]
            b.status(f"Writing section {len(lesson.sections) + 1} of {len(o['sections'])}: {nxt}...")
    else:
        b.gap(12)
        b.text("End of the lesson. Try Practice to test yourself.", "small", theme.SHEET_MUTED)


def practice_content(b: Builder, lesson: Lesson, busy: bool, typing: bool, typed: str) -> None:
    third = (b.width - 16) // 3
    for k, level in enumerate(("easy", "medium", "hard")):
        b.button(f"level:{level}", level.capitalize(), "selected" if level == lesson.level else "normal",
                 x=k * (third + 8), w=third, min_h=44)
    b.gap(54)
    b.text(f"This board: {lesson.answered} answered, {lesson.right} right.", "small", theme.SHEET_MUTED)
    if not lesson.questions:
        b.gap(8)
        if "practice" in lesson.errors:
            i = b.callout("No questions this time", "bad")
            b.text(lesson.errors["practice"] + " Press Practice again to try again.")
            b.end(i)
        else:
            b.status(f"Writing {lesson.level} questions on {lesson.topic}..." if busy else "Press Practice.")
        return
    q = lesson.question
    if q is None:                                     # the set is done
        b.gap(12)
        right = sum(1 for a in lesson.answers.values() if a["correct"])
        i = b.callout(f"Set done: {right} of {len(lesson.questions)} right", "good" if right * 2 >= len(
            lesson.questions) else "partly")
        b.end(i)
        b.button("practice:new", f"New {lesson.level} set", "primary")
        b.gap(b.buttons[-1].h + 8)
        if busy:
            b.status("Writing new questions...")
        return
    kinds = {"mcq": "multiple choice", "short": "short answer", "practical": "practical"}
    b.gap(8)
    i = b.card(f"Question {lesson.current + 1} of {len(lesson.questions)}: {kinds[q['kind']]}")
    b.text(q["question"], "bold")
    b.end(i)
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
                j = b.callout("Right!", "good")
            else:
                j = b.callout(f"Not quite: the answer is {OPTION_LETTERS[q['answer']]}", "bad")
            b.text(q["explanation"])
            b.end(j)
            if not answer["correct"] and q["revise"]:
                j = b.card("Revise")
                b.text(q["revise"])
                b.end(j)
    else:
        if answer is None:
            if typing:
                b.text("Your answer (type on the laptop: Enter sends, Esc cancels)", "small", theme.SHEET_MUTED)
                b.gap(6)
                j = b.begin(theme.SHEET, theme.BLUE)
                b.text(typed + "_")
                b.end(j)
            elif busy:
                b.status("Marking your answer...")
            else:
                btn = b.button("practice:type", "Type my answer (on the laptop keyboard)", "primary")
                b.gap(btn.h + 8)
        else:
            mark = answer["mark"]
            kind = {"correct": "good", "partly correct": "partly"}.get(mark["verdict"], "bad")
            b.text("Your answer: " + answer["text"], "small", theme.SHEET_MUTED)
            b.gap(6)
            j = b.callout(mark["verdict"].capitalize(), kind)
            if mark["feedback"]:
                b.text(mark["feedback"])
            b.end(j)
            j = b.card("Correct answer")
            b.text(mark["correct_answer"] or q["model_answer"])
            b.end(j)
            if mark["mistakes"]:
                j = b.card("Mistakes")
                b.text(mark["mistakes"])
                b.end(j)
            if mark["revise"]:
                j = b.card("Revise")
                b.text(mark["revise"])
                b.end(j)
    if answer is not None:
        b.gap(6)
        last = lesson.current == len(lesson.questions) - 1
        btn = b.button("practice:next", "See my score" if last else "Next question", "primary")
        b.gap(btn.h + 8)


def research_content(b: Builder, lesson: Lesson, busy: bool, typing: bool, typed: str) -> None:
    """D97: Web Research: the query typed on the laptop; then what was found (the AI's explanation with numbered
    citations, what the numbers mean, the sources to open on the laptop) or why nothing was."""
    r = lesson.research
    if typing:
        b.text("Type what to research on the laptop: Enter searches Wikipedia, Esc cancels.", "small",
               theme.SHEET_MUTED)
        b.gap(6)
        j = b.begin(theme.SHEET, theme.BLUE)
        b.text(typed + "_")
        b.end(j)
        return
    if r is None:
        b.status("Search Wikipedia for a topic and get an explanation with its sources.")
        b.gap(6)
        btn = b.button("web:type", "Type a topic (on the laptop)", "primary")
        b.gap(btn.h + 8)
        return
    if busy or r.get("status") == "searching":
        b.status(f"Searching Wikipedia for \u201c{r.get('query', '')}\u201d and writing the explanation...")
        return
    by = lesson.by.get("research")
    sources, answer, status = r.get("sources") or [], r.get("answer"), r.get("status")
    if status == "unavailable":
        local = (by or {}).get("provider") == "ollama" or not answer
        b.text(UNAVAILABLE if local else "Web Research unavailable: answered without web sources.", "small",
               theme.PARTLY)
    elif by:
        b.text(by_text(by) + (f" \u00b7 with {len(sources)} web source{'s' if len(sources) != 1 else ''}"
                              if sources else ""), "small", theme.BLUE if by["provider"] in ("gemini", "groq")
               else theme.PARTLY)
    if status == "none":
        b.text("No Wikipedia article matched: this is the AI's general knowledge.", "small", theme.SHEET_MUTED)
    b.gap(4)
    if answer is None:
        i = b.callout("The AI could not explain it", "bad")
        b.text((r.get("error") or "The AI request failed.") + " Press New search to try again.")
        b.end(i)
    else:
        b.text(answer["title"], "title", theme.SHEET_TEXT)
        b.gap(4)
        b.text(answer["summary"])
        if answer["points"]:
            i = b.card("Key points")
            b.bullets(answer["points"])
            b.end(i)
        if answer.get("disagreement"):
            i = b.callout("The sources differ", "partly")
            b.text(answer["disagreement"])
            b.end(i)
        if sources:
            b.gap(4)
            b.text("Numbers like [1] mark facts from the sources below; the rest is the AI's general knowledge.",
                   "small", theme.SHEET_MUTED)
    if sources:
        i = b.card("Sources (hold one to open it on the laptop)")
        b.end(i)
        for s in sources:
            btn = b.button(f"web:source:{s['n']}", f"[{s['n']}]  {s['title']}  \u2013  {s['site']}", "normal",
                           min_h=44)
            b.gap(btn.h + 8)
    b.gap(6)
    half = (b.width - 10) // 2
    left = b.button("web:search", "Search the web (laptop)", "normal", w=half, min_h=48)
    b.button("web:new", "New search", "primary", x=half + 10, w=half, min_h=48)
    b.gap(left.h + 8)


def by_text(by: dict) -> str:
    """D93, D94: "By Gemini"; "By Groq: Gemini is busy or down"; "By the local AI (Ollama): no internet" (why the
    cloud AIs before it did not answer). A lesson saved before D94 has only Gemini's reason ("fallback")."""
    from ..ai.provider import NAMES, why_text
    provider = by.get("provider", "")
    skipped = [tuple(s) for s in by.get("skipped") or []] or ([("gemini", by["fallback"])] if by.get("fallback") else [])
    why = why_text(skipped) if provider != "gemini" else ""
    return f"By {NAMES.get(provider, provider)}" + (f": {why}" if why else "")


def read_as(b: Builder, lesson: Lesson, typing_topic: bool, typed: str, mode: str = "core") -> None:
    """D92 (the user: the board is sometimes read wrongly): what was read from the board, the other readings the AI
    saw as buttons, and TYPE IT (the topic typed on the laptop): one press puts a wrong reading right."""
    if typing_topic:
        b.text("Type the topic on the laptop: Enter sets it, Esc cancels", "small", theme.SHEET_MUTED)
        b.gap(4)
        j = b.begin(theme.SHEET, theme.BLUE)
        b.text(typed + "_")
        b.end(j)
        return
    if not lesson.topic:
        return
    by = lesson.by.get(mode)                           # D93: who wrote what is shown
    if by:
        b.text(by_text(by), "small", theme.BLUE if by["provider"] in ("gemini", "groq") else theme.PARTLY)
    if lesson.written:
        b.text(f"Read from the board: \u201c{lesson.written}\u201d", "small", theme.SHEET_MUTED)
    chips = [(f"alt:{k}", f"{a}?") for k, a in enumerate(lesson.alternatives[:2])] + [("topic:type", "Type it")]
    gap = 8
    w = (b.width - gap * (len(chips) - 1)) // len(chips)
    tallest = max(b.button(name, label, "normal", x=k * (w + gap), w=w, min_h=40).h
                  for k, (name, label) in enumerate(chips))
    b.gap(tallest + 10)                               # a chip of two lines is taller: the content starts below it


def build(lesson: Lesson, mode: str, width: int, busy: bool, typing: bool = False, typed: str = "",
          typing_for: str = "answer") -> Content:
    b = Builder(width)
    if mode == "research":                            # D97: its own query, not the board's reading
        research_content(b, lesson, busy, typing and typing_for == "research", typed)
        return Content(b.rows, b.buttons, b.y + 24)
    read_as(b, lesson, typing and typing_for == "topic", typed, mode)
    answer_typing = typing and typing_for == "answer"
    if not lesson.topic:
        if not (typing and typing_for == "topic"):
            no_topic(b)
    elif mode == "core":
        core_content(b, lesson, busy)
    elif mode == "deep":
        deep_content(b, lesson, busy)
    else:
        practice_content(b, lesson, busy, answer_typing, typed)
    return Content(b.rows, b.buttons, b.y + 24)


# -- geometry and drawing -------------------------------------------------------------------------------------------

class SheetGeometry:
    """Where the AI panel and its parts are on the wall, for a workspace rectangle."""

    def __init__(self, board: Rect):
        self.rect = Rect(board.right - GAP - SHEET_W, board.y + GAP, SHEET_W, board.h - 2 * GAP)
        r = self.rect
        self.header = Rect(r.x, r.y, r.w, HEADER)
        self.content = Rect(r.x + PAD, r.y + HEADER + 8, r.w - PAD - SCROLL_W - 8, r.h - HEADER - 16)
        col = r.right - SCROLL_W
        self.up = Rect(col + 2, r.y + HEADER + 8, SCROLL_W - 10, 60)
        self.down = Rect(col + 2, r.bottom - 8 - 60, SCROLL_W - 10, 60)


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


def button_style(style: str) -> tuple:
    """(fill, edge, text) of a panel button; read when drawn (D96: the theme's blue)."""
    return {"normal": (theme.SHEET, theme.CARD_EDGE if theme.CURRENT == "dark" else theme.EDGE, theme.SHEET_TEXT),
            "selected": (theme.BLUE_LIGHT, theme.BLUE, theme.BLUE),          # D95: tinted, not filled
            "primary": (theme.BLUE, theme.BLUE, theme.bgr(255, 255, 255)),
            "right": (theme.GOOD_BG, theme.GOOD, theme.SHEET_TEXT),
            "wrong": (theme.BAD_BG, theme.BAD, theme.SHEET_TEXT),
            "off": (theme.SHEET, theme.CARD_EDGE, theme.SHEET_MUTED)}[style]


def draw(img: np.ndarray, geo: SheetGeometry, content: Content, scroll: int, mode: str, topic: str,
         can_up: bool, can_down: bool) -> None:
    r, f = geo.rect, fonts()
    typeset.draw(img, [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 3, theme.SHEET, None)])   # D91b
    title = MODE_TITLES[mode]                         # D95: the mode's name in ink blue over a hairline, no tab
    mid = r.y + HEADER // 2 + 2
    ops = [("text", (r.x + 28, mid), MODE_ICONS[mode], f["icon"], theme.BLUE, "mm"),
           ("text", (r.x + 46, mid), title, f["bold"], theme.BLUE, "lm"),
           ("rrect", (r.x + 16, r.y + HEADER - 1, r.right - 17, r.y + HEADER - 1), 0, theme.CARD_EDGE, None)]
    if topic:
        x = r.x + 46 + int(typeset.width(title, f["bold"])) + 16
        ops.append(("rrect", (x - 8, mid - 9, x - 8, mid + 9), 0, theme.CARD_EDGE, None))
        ops.append(("text", (x + 6, mid), typeset.fit(topic, f["body"], r.right - 20 - x), f["body"],
                    theme.SHEET_MUTED, "lm"))
    for btn, on, glyph in ((geo.up, can_up, ""), (geo.down, can_down, "")):
        ops += [("rrect", (btn.x, btn.y, btn.right - 1, btn.bottom - 1), 8, theme.SHEET, theme.CARD_EDGE),
                ("text", (int(btn.centre[0]), int(btn.centre[1])), glyph, typeset.font(theme.ICON_FONT, 22),
                 theme.SHEET_TEXT if on else theme.CARD_EDGE, "mm")]
    typeset.draw(img, ops)
    if can_up or can_down:                             # where the window is in the whole content
        track = Rect(geo.up.x + geo.up.w // 2 - 3, geo.up.bottom + 10, 6, geo.down.y - geo.up.bottom - 20)
        total = max(content.height, 1)
        top = track.y + int(track.h * scroll / total)
        length = max(int(track.h * geo.content.h / total), 24)
        cv2.rectangle(img, (track.x, track.y), (track.right, track.bottom), theme.CARD_HEAD, -1)
        cv2.rectangle(img, (track.x, top), (track.right, min(top + length, track.bottom)), theme.ACCENT_2, -1)
    _draw_content(img, geo, content, scroll)


def _draw_content(img: np.ndarray, geo: SheetGeometry, content: Content, scroll: int) -> None:
    c, f = geo.content, fonts()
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
                ops.append(("text", (row.x, top + 12 + 24 * k), line, row.font, row.colour, "lm"))
        elif row.kind == "box":
            if row.fill is not None or row.edge is not None:       # a section (D95) has neither: nothing to draw
                ops.append(("rrect", (0, top, c.w - 1, top + row.h - 1), 8, row.fill, row.edge))
        elif row.kind == "rule":                                   # D95: the hairline above a section
            ops.append(("rrect", (0, top, c.w - 1, top), 0, theme.CARD_EDGE, None))
        elif row.kind == "head":
            ops.append(("rrect", (1, top + 1, c.w - 2, top + row.h), 11, row.fill, None))
            ops.append(("poly", [(1, top + row.h - 10), (c.w - 2, top + row.h - 10), (c.w - 2, top + row.h),
                                 (1, top + row.h)], row.fill))
            ops.append(("text", (14, top + row.h // 2 + 1), row.text, row.font, row.colour, "lm"))
        elif row.kind == "code":
            x0 = row.x
            ops.append(("rrect", (x0, top, c.w - 1 - x0, top + row.h - 1), 6, theme.BOX, None))
            y = top + 10
            if row.text:
                ops.append(("text", (x0 + 12, y + 8), row.text.upper(), f["label"], theme.SHEET_MUTED, "lm"))
                y += 18
            for line in row.items:
                ops.append(("text", (x0 + 14, y + 10), line, row.font, theme.BOX_TEXT, "lm"))
                y += 20
        elif row.kind == "diagram":
            n, bw = len(row.items), min(c.w - 2 * row.x - 40, 330)
            x0 = (c.w - bw) // 2
            for k, step in enumerate(row.items):
                y = top + k * 62
                ops.append(("rrect", (x0, y, x0 + bw, y + 40), 6, theme.BOX, theme.BLUE))
                ops.append(("text", (x0 + bw // 2, y + 20), typeset.fit(step, row.font, bw - 20), row.font,
                            theme.BOX_TEXT, "mm"))
                if k < n - 1:
                    cx = x0 + bw // 2
                    ops.append(("poly", [(cx - 7, y + 50), (cx + 7, y + 50), (cx, y + 60)], theme.BLUE))
    for b in content.buttons:
        top = b.y - scroll
        if top + b.h < 0 or top > c.h:
            continue
        fill, edge, colour = button_style(b.style)
        ops.append(("rrect", (b.x, top, b.x + b.w - 1, top + b.h - 1), 8, fill, edge, 2))
        lh = 22
        y0 = top + (b.h - lh * len(b.lines)) // 2 + lh // 2
        centred = b.name.startswith(("level:", "practice:", "alt:", "topic:"))
        for k, line in enumerate(b.lines):
            if centred:
                ops.append(("text", (b.x + b.w // 2 - (8 if b.style == "primary" else 0), y0 + k * lh), line,
                            f["button"], colour, "mm"))
            else:
                ops.append(("text", (b.x + 16, y0 + k * lh), line, f["button"], colour, "lm"))
        if b.style == "primary":                       # "Show next step >"
            ops.append(("text", (b.x + b.w - 22, top + b.h // 2), CHEVRON, typeset.font(theme.ICON_FONT, 14),
                        colour, "mm"))
    typeset.draw(window, ops)
    for row in content.rows:                           # the diagram's arrow stems
        if row.kind == "diagram":
            top = row.y - scroll
            bw = min(c.w - 2 * row.x - 40, 330)
            cx = (c.w - bw) // 2 + bw // 2
            for k in range(len(row.items) - 1):
                y = top + k * 62 + 40
                if 0 <= y < c.h:
                    cv2.line(window, (cx, y), (cx, min(y + 10, c.h - 1)), theme.BLUE, 2, cv2.LINE_AA)
    img[c.y:c.bottom, c.x:c.right] = window
