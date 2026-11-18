"""A board's lesson (brain.md §9.20, D89): the topic read from the board and what the three modes made of it. Pure.

One topic per board at a time. AI CORE CONCEPTS (`core`), DEEP LEARNING (`outline` + `sections`, filled one by one)
and PRACTICE (`questions` at a `level`, the answers given, the counts) all belong to that topic, so switching modes
never asks for the topic again; a new topic (UNDERSTAND on new writing) starts a new lesson. `version` changes with
every change (the screen and the save follow it). Saved as `lesson.json` in the board's project folder."""

from __future__ import annotations

from dataclasses import dataclass, field

MODES = ("core", "deep", "practice", "research")     # D97: Web Research, on demand
MODE_LABELS = {"core": "AI CORE CONCEPTS", "deep": "DEEP LEARNING", "practice": "PRACTICE"}
FORMAT, VERSION = "invisible-canvas/learning-lesson", 1


def same_topic(a: str, b: str) -> bool:
    return " ".join(a.lower().split()) == " ".join(b.lower().split())


@dataclass
class Lesson:
    topic: str = ""
    written: str = ""                     # what the board said (the question as written)
    kind: str = ""                        # "topic" or "question"
    alternatives: list = field(default_factory=list)   # D92: other readings of the writing, to choose from
    by: dict = field(default_factory=dict)             # D93: mode -> {"provider", "fallback", "skipped"} (who, why)
    core: dict | None = None
    outline: dict | None = None
    sections: list = field(default_factory=list)
    level: str = "medium"
    questions: list = field(default_factory=list)
    current: int = 0
    answers: dict = field(default_factory=dict)       # question index -> {"choice", "text", "mark", "correct"}
    asked: list = field(default_factory=list)          # earlier questions of this topic (no repeats in a new set)
    answered: int = 0
    right: int = 0
    errors: dict = field(default_factory=dict)         # mode -> the last failure's sentence
    research: dict | None = None                       # D97: {"query", "status", "sources", "answer", "error"}
    version: int = 0

    def changed(self) -> None:
        self.version += 1

    # -- what is there -----------------------------------------------------------------------------------------------

    def ready(self, mode: str) -> bool:
        if mode == "core":
            return self.core is not None
        if mode == "deep":
            return bool(self.sections)
        if mode == "research":
            return bool(self.research and self.research.get("answer"))
        return bool(self.questions)

    @property
    def deep_done(self) -> bool:
        return self.outline is not None and len(self.sections) >= len(self.outline["sections"])

    @property
    def question(self) -> dict | None:
        return self.questions[self.current] if 0 <= self.current < len(self.questions) else None

    @property
    def answer(self) -> dict | None:
        return self.answers.get(self.current)

    # -- practice -------------------------------------------------------------------------------------------------

    def new_set(self, level: str, questions: list) -> None:
        self.asked += [q["question"] for q in self.questions]
        self.level, self.questions, self.current, self.answers = level, list(questions), 0, {}
        self.changed()

    def choose(self, option: int) -> bool | None:
        """An MCQ answered with `option`: marked at once (the right option came with the question)."""
        q = self.question
        if q is None or q["kind"] != "mcq" or self.answer is not None:
            return None
        correct = option == q["answer"]
        self.answers[self.current] = {"choice": option, "text": "", "mark": None, "correct": correct}
        self.answered += 1
        self.right += correct
        self.changed()
        return correct

    def typed(self, text: str, mark: dict) -> None:
        """A typed answer and its marking (D89: by the model)."""
        correct = mark["verdict"] == "correct"
        self.answers[self.current] = {"choice": None, "text": text, "mark": mark, "correct": correct}
        self.answered += 1
        self.right += correct
        self.changed()

    def next(self) -> None:
        if self.current < len(self.questions):
            self.current += 1
            self.changed()

    # -- disk ---------------------------------------------------------------------------------------------------

    def to_dict(self) -> dict:
        return {"format": FORMAT, "version": VERSION, "topic": self.topic, "written": self.written, "kind": self.kind,
                "alternatives": self.alternatives, "by": self.by,
                "core": self.core, "outline": self.outline, "sections": self.sections, "level": self.level,
                "questions": self.questions, "current": self.current,
                "answers": {str(k): v for k, v in self.answers.items()}, "asked": self.asked,
                "answered": self.answered, "right": self.right, "research": self.research}

    @classmethod
    def from_dict(cls, d: dict) -> Lesson:
        if d.get("format") != FORMAT:
            raise ValueError("not a learning lesson")
        return cls(topic=str(d.get("topic", "")), written=str(d.get("written", "")), kind=str(d.get("kind", "")),
                   alternatives=[str(a) for a in d.get("alternatives") or []], by=dict(d.get("by") or {}),
                   core=d.get("core"), outline=d.get("outline"), sections=list(d.get("sections") or []),
                   level=str(d.get("level", "medium")), questions=list(d.get("questions") or []),
                   current=int(d.get("current", 0)), answers={int(k): v for k, v in (d.get("answers") or {}).items()},
                   asked=list(d.get("asked") or []), answered=int(d.get("answered", 0)), right=int(d.get("right", 0)),
                   research=d.get("research") if isinstance(d.get("research"), dict) else None)
