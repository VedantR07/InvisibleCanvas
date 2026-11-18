"""AI Learning's lesson runner (brain.md §9.20, D89): asks the AI for what the board's lesson needs and applies the
answers, through the background worker. Pure apart from the worker it is given.

- `understand(png)`: read the board's topic; a new topic starts a new lesson, the same topic keeps everything.
- `ensure(mode)`: the mode's content if it is missing (AI CORE CONCEPTS in one request; DEEP LEARNING as an outline
  and then one section after another in the background, so the first section is on the wall long before the last;
  PRACTICE as a set of questions at the lesson's level).
- `new_set(level)`, `evaluate(text)`: practice.
- `load(lesson)`: another board's lesson; answers still coming for the one before are dropped (`generation`).
`poll()` (every frame) applies the answers and returns events for the app ("topic" when a new topic was read).
Failures are kept per mode (`lesson.errors`) and said on the wall; pressing the mode again retries."""

from __future__ import annotations

from collections import Counter, defaultdict

from .lesson import Lesson, same_topic

UNCLEAR = ("I could not read a clear topic: write it larger, or loop SELECT round just the topic, then press "
           "UNDERSTAND.")
EMPTY = "Write a topic or a question on the board first."


class LessonRunner:
    def __init__(self, ai, worker, lesson: Lesson | None = None):
        self.ai, self.worker = ai, worker
        self.lesson = lesson or Lesson()
        self.generation = 0
        self.pending: set[str] = set()
        self.notices: list[str] = []
        self.log: Counter = Counter()
        self.latency: dict = defaultdict(list)
        self._typed = ""
        self.section_tries: dict[int, int] = {}

    # -- state ---------------------------------------------------------------------------------------------------

    @property
    def reading(self) -> bool:
        return "read" in self.pending

    def busy(self, mode: str) -> bool:
        if mode == "core":
            return "core" in self.pending
        if mode == "deep":
            return any(p == "outline" or p.startswith("section:") for p in self.pending)
        if mode == "research":
            return "research" in self.pending
        return "practice" in self.pending or "evaluate" in self.pending

    def _submit(self, name: str, fn, *args, priority: int = 0) -> None:
        self.pending.add(name)
        self.worker.submit(f"{self.generation}|{name}", fn, *args, priority=priority)
        self.log[f"asked:{name.split(':')[0]}"] += 1

    # -- requests ------------------------------------------------------------------------------------------------

    def understand(self, png: bytes | None) -> None:
        if png is None:
            self.notices.append(EMPTY)
            return
        if not self.reading:
            self._submit("read", self.ai.read_topic, png)

    def ensure(self, mode: str) -> None:
        lesson = self.lesson
        if not lesson.topic or mode in lesson.errors:
            return
        if mode == "core" and lesson.core is None and "core" not in self.pending:
            self._submit("core", self.ai.core, lesson.topic, lesson.written)
        elif mode == "deep" and not self.busy("deep"):
            if lesson.outline is None:
                self._submit("outline", self.ai.outline, lesson.topic)
            elif not lesson.deep_done:
                i = len(lesson.sections)
                self._submit(f"section:{i}", self.ai.section, lesson.topic, lesson.outline, i,
                             priority=0 if i == 0 else 1)
        elif mode == "practice" and not lesson.questions and "practice" not in self.pending:
            self._submit("practice", self.ai.practice, lesson.topic, lesson.level, list(lesson.asked))

    def retry(self, mode: str) -> None:
        if self.lesson.errors.pop(mode, None) is not None:
            self.lesson.changed()
        self.ensure(mode)

    def new_set(self, level: str) -> None:
        lesson = self.lesson
        if lesson.topic and "practice" not in self.pending:
            lesson.errors.pop("practice", None)
            lesson.level = level
            lesson.changed()
            self._submit("practice", self.ai.practice, lesson.topic, level,
                         list(lesson.asked) + [q["question"] for q in lesson.questions])

    def research(self, query: str) -> bool:
        """D97: Web Research on `query` (typed on the laptop), in the worker: the sources, then the explanation."""
        query = " ".join(str(query).split())[:120]
        if not query or "research" in self.pending:
            return False
        self.lesson.research = {"query": query, "status": "searching", "sources": [], "answer": None, "error": ""}
        self.lesson.errors.pop("research", None)
        self.lesson.changed()
        self._submit("research", self.ai.research, query)
        return True

    def evaluate(self, text: str) -> None:
        q = self.lesson.question
        if q is None or not text.strip() or "evaluate" in self.pending or self.lesson.answer is not None:
            return
        self._typed = text.strip()
        self._submit("evaluate", self.ai.evaluate, self.lesson.topic, q, self._typed)

    def set_topic(self, topic: str) -> bool:
        """D92: the student's own topic (one of the other readings, or typed on the laptop): a new lesson on it;
        what the board said and the other readings stay, so a wrong choice can be undone the same way."""
        topic = " ".join(str(topic).split())[:80]
        if not topic or same_topic(topic, self.lesson.topic):
            return False
        old = self.lesson
        others = [a for a in [old.topic] + old.alternatives if a and not same_topic(a, topic)][:3]
        self.generation += 1
        self.worker.clear()
        self.pending.clear()
        self.section_tries.clear()
        self.lesson = Lesson(topic=topic, written=old.written or topic, kind="topic", level=old.level,
                             alternatives=others)
        self.lesson.changed()
        self.log["topic:chosen"] += 1
        return True

    def load(self, lesson: Lesson) -> None:
        self.generation += 1
        self.worker.clear()
        self.pending.clear()
        self.section_tries.clear()
        self.lesson = lesson

    # -- answers -------------------------------------------------------------------------------------------------

    def poll(self) -> list[str]:
        events = []
        for tag, result in self.worker.poll():
            gen, sep, name = str(tag).partition("|")
            if not sep:                                  # not the lesson's (the model's warm-up)
                continue
            if gen != str(self.generation):
                self.log["dropped"] += 1             # for a topic or a board no longer shown
                continue
            self.pending.discard(name)
            kind = name.split(":")[0]
            if "latency_s" in result:
                self.latency[kind].append(round(float(result["latency_s"]), 2))
            self.log[f"{'ok' if result.get('ok') else 'failed'}:{kind}"] += 1
            event = self._apply(name, kind, result)
            if event:
                events.append(event)
        return events

    def _apply(self, name: str, kind: str, r: dict) -> str | None:
        event = self._apply_answer(name, kind, r)
        if r.get("ok") and r.get("provider"):           # D93: who wrote it (and why not Gemini)
            mode = {"read": "read", "core": "core", "outline": "deep", "section": "deep", "practice": "practice",
                    "evaluate": "practice", "research": "research"}[kind]
            self.lesson.by[mode] = {"provider": r["provider"], "fallback": r.get("fallback", ""),
                                    "skipped": r.get("skipped", [])}
        return event

    def _apply_answer(self, name: str, kind: str, r: dict) -> str | None:
        lesson = self.lesson
        if kind == "research":                       # D97: the sources are kept even when the AI failed
            found = r.get("research") or {}
            lesson.research = {"query": found.get("query", ""), "status": found.get("status", "unavailable"),
                               "sources": list(found.get("sources") or []), "answer": r.get("answer") if r.get("ok")
                               else None, "error": "" if r.get("ok") else r.get("error", "The AI request failed."),
                               "search_error": found.get("error", "")}
            lesson.changed()
            return None
        if kind == "read":
            if not r.get("ok"):
                self.notices.append(r.get("error", "The board could not be read."))
            elif r.get("kind") == "unclear":
                self.notices.append(UNCLEAR)
            elif same_topic(r["topic"], lesson.topic):
                self.notices.append(f"Still the same topic: {lesson.topic}.")
                return "topic"
            else:
                self.generation += 1                 # the old topic's answers still coming are dropped
                self.worker.clear()
                self.pending.clear()
                self.section_tries.clear()
                self.lesson = Lesson(topic=r["topic"], written=r.get("written", ""), kind=r.get("kind", ""),
                                     level=lesson.level, alternatives=list(r.get("alternatives") or []))
                self.lesson.changed()
                return "topic"
            return None
        if kind == "outline" and not r.get("ok") and self.section_tries.get(-1, 0) < 1:
            self.section_tries[-1] = 1                   # D89: the outline too gets one more try by itself;
            self._submit("outline", self.ai.outline, lesson.topic, True)   # D92: told to keep to the topic
            return None
        if kind == "section" and not r.get("ok"):
            # D89 (photosynthesis, section 6 ran on past the cap): one shorter try, then the lesson goes on without it
            i = int(name.split(":")[1])
            if i == len(lesson.sections):
                self.section_tries[i] = self.section_tries.get(i, 0) + 1
                if self.section_tries[i] < 2:
                    self._submit(f"section:{i}", self.ai.section, lesson.topic, lesson.outline, i, True,
                                 priority=0 if i == 0 else 1)
                    return None
                lesson.sections.append({"heading": lesson.outline["sections"][i]["heading"], "failed": True,
                                        "blocks": [{"type": "text", "items": [],
                                                    "text": f"The AI could not write this part ({r.get('error', '')})"}]})
                lesson.changed()
                self.log["skipped:section"] += 1
                self.ensure("deep")
            return None
        if not r.get("ok"):
            mode = "core" if kind == "core" else "deep" if kind in ("outline", "section") else "practice"
            lesson.errors[mode] = r.get("error", "The AI request failed.")
            lesson.changed()
            return None
        if kind == "core":
            lesson.core = r["core"]
        elif kind == "outline":
            lesson.outline = r["outline"]
        elif kind == "section":
            if int(name.split(":")[1]) == len(lesson.sections):
                lesson.sections.append(r["section"])
        elif kind == "practice":
            lesson.new_set(lesson.level, r["questions"])
        elif kind == "evaluate":
            lesson.typed(self._typed, r["mark"])
        lesson.changed()
        if kind in ("outline", "section"):
            self.ensure("deep")                      # the next section, in the background
        return None
