"""Document Studio's results (brain.md D107, phase 3): one AI answer laid out for the right-hand panel (headings,
paragraphs, points, terms, tables, code; what is from the document kept apart from what goes beyond it), its
buttons (summary length, practice level, the answers to the questions), and as plain text (Copy). Phase 5: the
questions asked about it (`turns`), each answer's part from the document kept apart from general knowledge.

`layout(result, width)` -> (items, height): items are ("text", x, y, text, font, colour), ("box", x0, y0, x1, y1,
fill, edge) and ("target", name, x0, y0, x1, y1, label, state) in the content's own coordinates (y down from 0); the
panel draws the part scrolled into view and presses the targets."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from ..canvas import text as typeset
from ..style import rgb
from . import theme as T

TITLES = {"analyse": "Analysis", "summarise": "Summary", "deep": "Deep learning", "practice": "Practice",
          "ask": "Questions"}
WHO = {"ollama": "Local AI, on this laptop", "gemini": "Gemini: the content was sent to Google",
       "groq": "Groq: the content was sent to Groq"}
KIND_NAMES = {"mcq": "Multiple choice", "short": "Short answer", "conceptual": "Conceptual",
              "application": "Application"}
GOOD, BAD, PART = rgb(28, 128, 70), rgb(196, 52, 52), rgb(196, 120, 20)
TINT_GOOD, TINT_BAD = rgb(222, 243, 229), rgb(250, 226, 226)
LETTERS = "ABCD"


@dataclass
class Result:
    tool: str
    source: str                                   # e.g. "notes.pdf, page 3 (selection)"
    content: str = ""                             # what was sent (the text)
    png: bytes | None = None                      # a selected area's picture
    cloud: bool = False                           # the Cloud AI switch when it was asked
    detailed: bool = False                        # summarise: short or detailed
    level: str = "medium"                         # practice
    status: str = "working"                       # working | done | failed
    started: float = field(default_factory=time.perf_counter)
    data: dict | None = None
    provider: str = ""
    error: str = ""
    cut: bool = False
    seconds: float = 0.0
    answers: dict = field(default_factory=dict)   # practice: question -> the marking
    shown: set = field(default_factory=set)       # practice: model answers shown
    typing: int | None = None                     # practice: the question being answered on the keyboard
    draft: str = ""
    marking: set = field(default_factory=set)     # practice: typed answers being marked by the AI
    version: int = 0                              # changes when the result changes (the panel redraws it)
    turns: list = field(default_factory=list)     # phase 5: questions asked about it: Turn, in order
    follow: bool = False                          # phase 5: a question asked or answered: the panel shows it

    def touch(self) -> None:
        self.version += 1

    def history(self) -> list[tuple[str, str]]:
        """(question, answer) of the questions answered so far, for a follow-up."""
        return [(t.question, (t.data or {}).get("answer", "")) for t in self.turns if t.status == "done"]


@dataclass
class Turn:
    """Phase 5: one question asked about a result (or about the content: a "Questions" result) and its answer."""
    question: str
    cloud: bool = False
    status: str = "working"
    started: float = field(default_factory=time.perf_counter)
    data: dict | None = None
    provider: str = ""
    error: str = ""
    seconds: float = 0.0


class _Lay:
    def __init__(self, width: int):
        from ..learning.sheet import wrap
        self.wrap = wrap
        self.w, self.y, self.items = width, 0, []
        self.f = typeset.font

    def text(self, s: str, font=None, colour=T.TEXT, indent: int = 0, gap: int = 4, size: int = 15, lead: int = 21):
        font = font or self.f(T.UI, size)
        for line in self.wrap(str(s), font, self.w - indent) or [""]:
            self.items.append(("text", indent, self.y + lead // 2, line, font, colour))
            self.y += lead
        self.y += gap

    def heading(self, s: str, note: str = ""):
        self.y += 8
        self.text(s, self.f(T.SEMI, 16), T.TEXT, gap=2 if note else 6, lead=22)
        if note:
            self.text(note, self.f(T.ITALIC, 13), T.MUTED, gap=6, lead=18)

    def bullets(self, items, colour=T.TEXT):
        for it in items:
            if not str(it).strip():
                continue
            start = self.y
            self.text(str(it), indent=16, colour=colour, gap=4)
            self.items.append(("text", 2, start + 10, "•", self.f(T.UI, 15), T.ACCENT))

    def terms(self, items):
        for it in items:
            term, meaning = str(it.get("term", "")).strip(), str(it.get("meaning", "")).strip()
            if term:
                self.text(term, self.f(T.SEMI, 15), T.TEXT, gap=0)
                self.text(meaning, indent=12, colour=T.MUTED, gap=6)

    def code(self, s: str):
        font = self.f("consola.ttf", 13)
        lines = str(s).split("\n")[:14]
        top = self.y
        self.y += 8
        for ln in lines:
            self.items.append(("text", 10, self.y + 9, typeset.fit(ln, font, self.w - 20), font, T.TEXT))
            self.y += 18
        self.y += 6
        self.items.insert(0, ("box", 0, top, self.w, self.y, T.SURFACE_2, None))
        self.y += 6

    def table(self, rows):
        rows = [[c.strip() for c in str(r).split("|")] for r in rows if str(r).strip()][:6]
        if not rows:
            return
        cols = max(len(r) for r in rows)
        cw = self.w // max(cols, 1)
        font = self.f(T.UI, 13)
        for k, row in enumerate(rows):
            top = self.y
            heights = []
            for c in range(cols):
                cell = row[c] if c < len(row) else ""
                lines = self.wrap(cell, self.f(T.SEMI if k == 0 else T.UI, 13), cw - 10)[:3] or [""]
                heights.append(len(lines))
                for j, line in enumerate(lines):
                    self.items.append(("text", c * cw + 5, top + 10 + 17 * j, line,
                                       self.f(T.SEMI if k == 0 else T.UI, 13), T.TEXT))
            self.y = top + 17 * max(heights) + 6
            self.items.insert(0, ("box", 0, top - 2, self.w, self.y, T.SURFACE_2 if k == 0 else None, T.EDGE))
        self.y += 8

    def target(self, name: str, label: str, h: int = 40, state: str = "", indent: int = 0, width: int | None = None):
        w = width or (self.w - indent)
        self.items.append(("target", name, indent, self.y, indent + w, self.y + h, label, state))
        return self.y + h


def _list(v):
    return [x for x in (v or []) if (x if isinstance(x, dict) else str(x).strip())]


def layout(r: Result, width: int, turns: bool = True):
    """The result's items and its height (content coordinates); `turns`: with the questions asked about it."""
    L = _Lay(width)
    f = typeset.font
    L.text(TITLES[r.tool], f(T.SERIF, 21), T.TEXT, gap=2, lead=28)
    L.text(r.source, f(T.UI, 13), T.MUTED, gap=0, lead=18)
    if r.tool == "ask":                                   # phase 5: only questions: their answers are the result
        L.y += 6
        _turns(L, r)
        return L.items, L.y + 12
    if r.status == "working":
        L.text(f"Working... {int(time.perf_counter() - r.started)} s", f(T.SEMI, 15), T.ACCENT, gap=4)
        L.text("The local AI can take a minute; the cloud AI a few seconds." if not r.cloud else
               "Asking the cloud AI first.", f(T.UI, 13), T.MUTED)
        return L.items, L.y
    who = WHO.get(r.provider, r.provider or "")
    if who:
        L.text(f"{who} · {r.seconds:.0f} s" if r.seconds else who, f(T.UI, 13),
               T.MUTED if r.provider == "ollama" else T.ACCENT, gap=0, lead=18)
    if r.cut:
        L.text("Only the first 9,000 characters were sent.", f(T.ITALIC, 13), T.MUTED, gap=0, lead=18)
    L.y += 6
    if r.tool == "summarise":
        bar_y = L.y
        for k, (name, label) in enumerate((("length:short", "Concise"), ("length:detailed", "Detailed"))):
            on = (name == "length:detailed") == r.detailed
            L.items.append(("target", name, k * (width // 2 + 2), bar_y, k * (width // 2 + 2) + width // 2 - 2,
                            bar_y + 38, label, "on" if on else ""))
        L.y = bar_y + 46
    if r.tool == "practice":
        bar_y = L.y
        third = (width - 8) // 3
        for k, level in enumerate(("easy", "medium", "hard")):
            L.items.append(("target", f"level:{level}", k * (third + 4), bar_y, k * (third + 4) + third, bar_y + 38,
                            level.capitalize(), "on" if level == r.level else ""))
        L.y = bar_y + 46
    if r.status == "failed":
        L.text(r.error, f(T.UI, 15), BAD, gap=10)
        L.target("retry", "Try again", 42, "primary", width=150)
        L.y += 50
        return L.items, L.y
    d = r.data or {}
    if r.tool == "analyse":
        L.heading("Main idea")
        L.text(d.get("main_idea", ""))
        for key, title in (("concepts", "Important concepts"), ("facts", "Key facts"),
                           ("relationships", "How they connect"), ("observations", "Worth noticing"),
                           ("examples", "Examples")):
            if _list(d.get(key)):
                L.heading(title)
                L.bullets(_list(d.get(key)))
            if key == "facts" and _list(d.get("terms")):
                L.heading("Difficult terms")
                L.terms(_list(d.get("terms")))
        if _list(d.get("beyond")):
            L.heading("Beyond the document", "General knowledge from the AI, not from the document")
            L.bullets(_list(d.get("beyond")), T.MUTED)
    elif r.tool == "summarise":
        L.heading("Overview")
        L.text(d.get("overview", ""))
        for key, title in (("points", "Main points"), ("takeaways", "Key takeaways"), ("facts", "Essential facts")):
            if _list(d.get(key)):
                L.heading(title)
                L.bullets(_list(d.get(key)))
            if key == "points" and _list(d.get("definitions")):
                L.heading("Definitions")
                L.terms(_list(d.get("definitions")))
    elif r.tool == "deep":
        if d.get("title"):
            L.text(d["title"], f(T.SEMI, 17), T.ACCENT, gap=4, lead=24)
        for sec in _list(d.get("sections")):
            L.heading(str(sec.get("heading", "")),
                      "" if sec.get("from_content", True) else "Beyond the document: general knowledge")
            for b in _list(sec.get("blocks")):
                kind, text, items = b.get("type", "text"), str(b.get("text", "")), _list(b.get("items"))
                if kind == "code":
                    L.code(text)
                elif kind == "table":
                    L.table(items)
                elif kind == "formula":
                    L.text(text, f("consola.ttf", 15), T.TEXT, indent=8)
                    L.bullets(items, T.MUTED)
                elif kind == "example":
                    L.text("Example", f(T.SEMI, 14), T.ACCENT, gap=0, lead=19)
                    L.text(text)
                else:
                    if text.strip():
                        L.text(text)
                    L.bullets(items)
    elif r.tool == "practice":
        _practice(L, r, d)
    if r.turns and turns:
        L.y += 6
        L.items.append(("box", 0, L.y, L.w, L.y + 1, T.EDGE, None))
        L.y += 8
        _turns(L, r)
    return L.items, L.y + 12


def _turns(L: _Lay, r: Result) -> None:
    """Phase 5: the questions and their answers: what the document says, then (labelled) general knowledge."""
    f = typeset.font
    where = "the board" if r.source.startswith("Dictation board") else "the document"
    for n, t in enumerate(r.turns):
        top = L.y
        L.y += 6
        L.text("You asked", f(T.SEMI, 12), T.ACCENT, indent=10, gap=0, lead=16)
        L.text(t.question, f(T.SEMI, 15), T.TEXT, indent=10, gap=6)
        L.items.insert(0, ("box", 0, top, L.w, L.y, T.ACCENT_TINT, None))
        L.y += 8
        if t.status == "working":
            L.text(f"Thinking... {int(time.perf_counter() - t.started)} s", f(T.SEMI, 14), T.ACCENT)
            continue
        if t.status == "failed":
            L.text(t.error, f(T.UI, 14), BAD, gap=6)
            L.target(f"turn:{n}:retry", "Ask again", 40, "primary", width=140)
            L.y += 50
            continue
        d = t.data or {}
        grounded = bool(d.get("from_content", True))
        L.text(f"From {where}" if grounded else f"Not in {where}: general knowledge", f(T.SEMI, 12),
               GOOD if grounded else PART, gap=0, lead=16)
        L.text(d.get("answer", ""))
        if _list(d.get("points")):
            L.bullets(_list(d.get("points")))
        if _list(d.get("beyond")):
            L.text(f"Beyond {where}: general knowledge from the AI", f(T.ITALIC, 13), T.MUTED, gap=2, lead=18)
            L.bullets(_list(d.get("beyond")), T.MUTED)
        who = WHO.get(t.provider, t.provider or "")
        if who:
            L.text(f"{who} · {t.seconds:.0f} s" if t.seconds else who, f(T.UI, 12),
                   T.MUTED if t.provider == "ollama" else T.ACCENT, gap=8, lead=16)


def _practice(L: _Lay, r: Result, d: dict) -> None:
    f = typeset.font
    qs = d.get("questions", [])
    answered = [k for k in range(len(qs)) if k in r.answers]
    right = sum(1 for k in answered if r.answers[k].get("verdict") == "correct")
    L.text(f"Answered {len(answered)} of {len(qs)} · {right} right so far", f(T.SEMI, 14), T.MUTED, gap=6)
    for n, q in enumerate(qs):
        L.heading(f"{n + 1}. {KIND_NAMES.get(q.get('kind'), 'Question')}")
        L.text(q.get("question", ""))
        mark = r.answers.get(n)
        if q.get("kind") == "mcq":
            for k, opt in enumerate(q.get("options", [])[:4]):
                state = ""
                if mark is not None:
                    if k == int(q.get("answer", -1)):
                        state = "good"
                    elif k == mark.get("chosen"):
                        state = "bad"
                L.target(f"q:{n}:opt:{k}", f"{LETTERS[k]}. {opt}", 40, state)
                L.y += 46
        if mark is not None:
            verdict = mark.get("verdict", "")
            colour = GOOD if verdict == "correct" else PART if verdict == "partly correct" else BAD
            if mark.get("typed"):
                L.text(f"Your answer: {mark['typed']}", f(T.ITALIC, 14), T.MUTED)
            L.text(verdict.capitalize() + (": " + mark["feedback"] if mark.get("feedback") and
                                           mark["feedback"] not in ("Right.", "Not quite.") else ""),
                   f(T.SEMI, 15), colour)
            if q.get("kind") != "mcq" or verdict != "correct":
                if mark.get("correct_answer"):
                    L.text(f"Answer: {mark['correct_answer']}")
            for key, label in (("explanation", ""), ("mistakes", "What was missing: "), ("revise", "Revise: ")):
                if str(mark.get(key, "")).strip():
                    L.text(label + str(mark[key]), colour=T.MUTED, size=14, lead=20)
            continue
        if q.get("kind") == "mcq":
            continue
        if n in r.marking:
            L.text("Marking your answer...", f(T.SEMI, 14), T.ACCENT)
        elif r.typing == n:
            L.text("Type on the laptop. Enter: mark it · Esc: cancel", f(T.UI, 13), T.MUTED, gap=2, lead=18)
            top = L.y
            L.text((r.draft or "") + "|", f(T.UI, 15), T.TEXT, indent=8, gap=8)
            L.items.insert(0, ("box", 0, top - 4, L.w, L.y, T.SURFACE, T.ACCENT))
        else:
            half = (L.w - 8) // 2
            L.items.append(("target", f"q:{n}:type", 0, L.y, half, L.y + 40, "Type answer", "primary"))
            L.items.append(("target", f"q:{n}:show", half + 8, L.y, L.w, L.y + 40, "Show answer",
                            "on" if n in r.shown else ""))
            L.y += 48
            if n in r.shown:
                L.text(f"Answer: {q.get('model_answer', '')}")
                if q.get("explanation"):
                    L.text(q["explanation"], colour=T.MUTED, size=14, lead=20)


def plain(r: Result, turns: bool = True) -> str:
    """The result as plain text (Copy; without the questions: what a question about it sends as the answer on
    show)."""
    lines = [f"{TITLES[r.tool]} ({r.source})", WHO.get(r.provider, ""), ""]
    for item in sorted((i for i in layout(r, 600, turns)[0] if i[0] == "text"), key=lambda i: i[2]):
        if item[0] == "text" and item[3] not in ("•",):
            lines.append(item[3])
    return "\n".join(x for x in lines if x is not None).strip() + "\n"
