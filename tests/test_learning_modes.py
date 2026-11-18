"""D89: AI Learning's three modes (AI CORE CONCEPTS, DEEP LEARNING, PRACTICE): the local AI's requests and their
cleaning, the lesson, the worker, the runner, the controller and the sheet, and `learn` end to end with a fake AI
(no test reaches a real Ollama)."""

import io
import json
import time
import urllib.error

import numpy as np
import pytest
from test_draw_tool import run_tool

from invisible_canvas.config import load_config
from invisible_canvas.interaction.engine import Event
from invisible_canvas.learning import ai as learning_ai
from invisible_canvas.learning.ai import (LearningAI, clean_heading, clean_practice, clean_section,
                                          plain, salvage)
from invisible_canvas.learning.controller import LearningController
from invisible_canvas.learning.layout import LearningLayout
from invisible_canvas.learning.lesson import Lesson
from invisible_canvas.learning.project import ProjectStore
from invisible_canvas.learning.render import LearningRenderer
from invisible_canvas.learning.runner import EMPTY, UNCLEAR, LessonRunner
from invisible_canvas.learning.sheet import build
from invisible_canvas.learning.worker import LearningWorker
from invisible_canvas.tools import learn as learn_tool
from invisible_canvas.vision.gestures import OTHER, POINT

SIZE = (1280, 720)
CORE = {"title": "SQL", "full_form": "Structured Query Language", "definition": "A language for databases.",
        "purpose": "To manage data.", "uses": ["Query data"], "key_points": ["Tables", "SELECT", "Standard"],
        "example": "Find customers in a city.", "example_code": "SELECT * FROM customers;", "diagram": []}
OUTLINE = {"subject": "computer science", "sections": [{"heading": "What it is", "covers": "the idea of SQL"},
                                                        {"heading": "Syntax", "covers": "the commands of SQL"}]}
QUESTIONS = [{"kind": "mcq", "question": "Which clause filters rows?", "options": ["GROUP BY", "WHERE", "ORDER BY",
              "HAVING"], "answer": 1, "model_answer": "", "explanation": "WHERE filters rows.", "revise": "WHERE"},
             {"kind": "short", "question": "What does SELECT do?", "options": [], "answer": -1,
              "model_answer": "It reads rows.", "explanation": "", "revise": "SELECT"}]


class FakeAI:
    """The AI's answers, at once (the shapes LearningAI returns)."""

    def __init__(self, topic="SQL", fail=()):
        self.topic, self.fail, self.calls = topic, set(fail), []

    def _r(self, request, **content):
        self.calls.append(request)
        if request in self.fail:
            return {"ok": False, "error": f"{request} failed", "latency_s": 0.01}
        return {"ok": True, "latency_s": 0.01, **content}

    def warm_up(self):
        return True

    def read_topic(self, png):
        if not self.topic:
            return self._r("read", written="~~", kind="unclear", topic="")
        return self._r("read", written=f"What is {self.topic}?", kind="question", topic=self.topic,
                       alternatives=["SOL"])

    def core(self, topic, question=""):
        return self._r("core", core=dict(CORE, title=topic))

    def outline(self, topic, strict=False):
        self.calls.append("outline:strict" if strict else "outline:first")
        return self._r("outline", outline=OUTLINE)

    def section(self, topic, outline, i, short=False):
        self.calls.append(f"section:{i}{':short' if short else ''}")
        if f"section:{i}" in self.fail:
            return {"ok": False, "error": "cut off", "latency_s": 0.01}
        return self._r("section", section={"heading": outline["sections"][i]["heading"],
                                           "blocks": [{"type": "text", "text": f"Part {i + 1}.", "items": []}]})

    def practice(self, topic, level, avoid=()):
        return self._r("practice", questions=[dict(q) for q in QUESTIONS])

    def evaluate(self, topic, question, answer):
        return self._r("evaluate", mark={"verdict": "correct", "feedback": "Good.", "correct_answer": "It reads rows.",
                                         "mistakes": "", "revise": ""})


class SyncWorker:
    """The worker's interface, running each job when polled (in the order of priority, then of submission)."""

    def __init__(self):
        self.jobs, self.busy, self.running = [], False, None
        self.n = 0

    def submit(self, tag, fn, *args, priority=0):
        self.n += 1
        self.jobs.append((priority, self.n, tag, fn, args))

    def clear(self):
        self.jobs.clear()

    def poll(self):
        out = []
        while self.jobs:
            self.jobs.sort()
            _, _, tag, fn, args = self.jobs.pop(0)
            out.append((tag, fn(*args)))
        return out


def drain(runner, rounds=10):
    events = []
    for _ in range(rounds):
        events += runner.poll()
    return events


# -- the requests and their cleaning ---------------------------------------------------------------------------------

def test_requests_carry_the_teachers_facts_the_no_guess_rule_and_an_image_only_to_read_the_board():
    # D93: what the provider sends to the local model for AI Learning (Gemini gets the same system, task and schema)
    sent = []

    def opener(request, timeout):
        sent.append(json.loads(request.data.decode("utf-8")))
        return io.BytesIO(json.dumps({"message": {"content": "{}"}, "done_reason": "stop"}).encode("utf-8"))

    ai = LearningAI(load_config().ai, opener=opener)
    assert ai.provider.mode == "ollama"                                  # a test's stand-in: the local model only
    ai.read_topic(b"PNG")
    ai.core("SQL")
    ai.practice("SQL", "easy")
    read, core, practice = sent
    assert read["messages"][1]["images"] and "images" not in core["messages"][1]
    assert "Raipur" in core["messages"][0]["content"] and "Never present a guess as a fact" in core["messages"][0]["content"]
    assert core["format"] == learning_ai.CORE_SCHEMA and core["options"]["temperature"] == 0
    assert core["options"]["num_ctx"] == 8192 and practice["options"]["temperature"] > 0     # a new set differs


def test_the_models_text_is_cleaned_for_the_wall():
    assert plain("users say *what* they want, not **how**") == "users say what they want, not how"
    assert plain("`SELECT * FROM t` and 2 * 3") == "SELECT * FROM t and 2 * 3"
    assert clean_heading("4. Core SQL Syntax") == "Core SQL Syntax" and clean_heading("Section 2) Joins") == "Joins"
    section = clean_section({"heading": "1. Syntax", "blocks": [
        {"type": "code", "text": "SELECT 1;", "items": ["sql"]}, {"type": "code", "text": "SELECT 2;", "items": ["sql"]},
        {"type": "diagram", "text": "", "items": ["only one"]}, {"type": "picture", "text": "x", "items": []},
        {"type": "text", "text": "A *real* paragraph.", "items": []}]}, "Syntax")
    assert section["heading"] == "Syntax" and [b["type"] for b in section["blocks"]] == ["code", "text"]
    assert section["blocks"][0]["text"] == "SELECT 1;\nSELECT 2;" and section["blocks"][1]["text"] == "A real paragraph."
    qs = clean_practice({"questions": [dict(QUESTIONS[0]), dict(QUESTIONS[0], options=["a", "b"]),
                                       dict(QUESTIONS[0], answer=7), dict(QUESTIONS[1])]})
    assert [q["kind"] for q in qs] == ["mcq", "short"]                  # MCQs that cannot be marked are left out


def test_an_answer_cut_off_at_the_cap_keeps_its_complete_parts():
    cut = ('{"heading": "X", "blocks": [{"type": "text", "text": "a", "items": []}, '
           '{"type": "bullets", "text": "", "items": ["p"]}, {"type": "text", "text": "runs on and on')
    assert [b["type"] for b in salvage(cut, "blocks")["blocks"]] == ["text", "bullets"]
    assert salvage('{"heading": "X", "blocks": [{"type": "text", "text": "never', "blocks") is None


def _opener(reply=None, error=None):
    def opener(request, timeout):
        if error is not None:
            raise error
        return io.BytesIO(json.dumps(reply).encode("utf-8"))
    return opener


def test_the_ai_reads_each_answer_and_says_every_failure_in_a_sentence():
    cfg = load_config().ai

    def ai(content, **extra):
        return LearningAI(cfg, opener=_opener({"message": {"content": json.dumps(content)}, "done_reason": "stop",
                                               "eval_count": 9, **extra}))

    r = ai({"written": "What is SQL?", "kind": "question", "topic": "SQL"}).read_topic(b"png")
    assert r["ok"] and r["topic"] == "SQL" and r["kind"] == "question"
    assert ai({"written": "xx", "kind": "unclear", "topic": ""}).read_topic(b"png")["kind"] == "unclear"
    assert ai({"written": "Wh[?]t is", "kind": "question", "topic": ""}).read_topic(b"png")["kind"] == "unclear"
    hole = ai({"written": "What is a black hole?", "kind": "question", "topic": ""}).read_topic(b"png")
    assert hole["kind"] == "question" and hole["topic"] == "Black hole"       # read clearly, its topic left empty
    assert ai(CORE).core("SQL")["core"]["full_form"] == "Structured Query Language"
    assert not ai(dict(CORE, definition="")).core("SQL")["ok"]
    assert ai(OUTLINE).outline("SQL")["outline"]["sections"][1]["heading"] == "Syntax"
    assert ai({"heading": "S", "blocks": [{"type": "text", "text": "t", "items": []}]}).section("SQL", OUTLINE, 0)["ok"]
    assert len(ai({"questions": QUESTIONS}).practice("SQL", "easy")["questions"]) == 2
    mark = ai({"verdict": "partly correct", "feedback": "f", "correct_answer": "c", "mistakes": "m", "revise": "r"})
    assert mark.evaluate("SQL", QUESTIONS[1], "it reads")["mark"]["verdict"] == "partly correct"
    down = LearningAI(cfg, opener=_opener(error=urllib.error.URLError("refused"))).core("SQL")
    assert not down["ok"] and "not running" in down["error"]
    cut = LearningAI(cfg, opener=_opener({"message": {"content": '{"defin'}, "done_reason": "length"})).core("SQL")
    assert not cut["ok"] and "cut off" in cut["error"]
    with pytest.raises(ValueError):
        ai({}).practice("SQL", "impossible")


# -- the lesson, the worker -----------------------------------------------------------------------------------------

def test_the_lesson_marks_answers_counts_them_and_comes_back_from_disk(tmp_path):
    lesson = Lesson(topic="SQL", questions=[dict(q) for q in QUESTIONS])
    assert lesson.choose(0) is False and lesson.choose(1) is None          # answered once
    lesson.next()
    lesson.typed("it reads rows", {"verdict": "correct", "feedback": "", "correct_answer": "", "mistakes": "",
                                   "revise": ""})
    assert (lesson.answered, lesson.right) == (2, 1)
    lesson.next()
    assert lesson.question is None                                           # the set is done
    store = ProjectStore(tmp_path)
    p = store.create()
    store.save_lesson(p, lesson)
    back = store.load_lesson(p)
    assert back.topic == "SQL" and back.answers[0]["choice"] == 0 and (back.answered, back.right) == (2, 1)
    (p.directory / "lesson.json").write_text("{broken", encoding="utf-8")
    assert store.load_lesson(p).topic == ""                                 # a lesson that cannot be read: a new one


def test_the_worker_runs_jobs_by_priority_in_its_own_thread_and_survives_a_failing_job():
    w = LearningWorker()
    order = []
    w.submit("block", time.sleep, 0.2)                                     # the first job keeps it busy meanwhile
    w.submit("later", order.append, "later", priority=1)
    w.submit("first", order.append, "first", priority=0)
    w.submit("bad", lambda: 1 / 0)
    deadline = time.perf_counter() + 3
    results = []
    while len(results) < 4 and time.perf_counter() < deadline:
        results += w.poll()
        time.sleep(0.02)
    w.close()
    assert order == ["first", "later"]
    assert dict(results)["bad"]["ok"] is False and "ZeroDivisionError" in dict(results)["bad"]["error"]


# -- the runner -----------------------------------------------------------------------------------------------------

def test_understand_reads_the_topic_then_each_mode_comes_and_a_new_topic_starts_a_new_lesson():
    ai = FakeAI()
    r = LessonRunner(ai, SyncWorker())
    r.understand(None)
    assert r.notices == [EMPTY]
    r.understand(b"png")
    assert drain(r) == ["topic"] and r.lesson.topic == "SQL" and r.lesson.written == "What is SQL?"
    r.ensure("core")
    r.ensure("deep")
    r.ensure("practice")
    drain(r)
    assert r.lesson.core["title"] == "SQL" and r.lesson.deep_done and len(r.lesson.sections) == 2
    assert len(r.lesson.questions) == 2
    lesson = r.lesson
    r.understand(b"png")                                                     # the same topic: everything kept
    assert drain(r) == ["topic"] and r.lesson is lesson and r.lesson.core is not None
    ai.topic = "Photosynthesis"
    r.understand(b"png")
    drain(r)
    assert r.lesson.topic == "Photosynthesis" and r.lesson.core is None and not r.lesson.questions
    ai.topic = ""
    r.understand(b"png")
    drain(r)
    assert r.notices[-1] == UNCLEAR and r.lesson.topic == "Photosynthesis"    # nothing guessed


def test_answers_for_an_earlier_topic_or_board_are_dropped_and_failures_wait_for_a_retry():
    ai = FakeAI(fail={"core"})
    w = SyncWorker()
    r = LessonRunner(ai, w, Lesson(topic="SQL"))
    r.ensure("core")
    r.ensure("deep")
    r.load(Lesson(topic="Other board"))                                     # another board before the answers
    drain(r)
    assert r.lesson.core is None and r.lesson.outline is None and r.log["dropped"] == 0   # cleared, never applied
    r.ensure("core")
    drain(r)
    assert r.lesson.errors["core"] == "core failed"
    r.ensure("core")
    assert not w.jobs                                                        # not again by itself
    ai.fail.clear()
    r.retry("core")
    drain(r)
    assert "core" not in r.lesson.errors and r.lesson.core is not None


def test_a_section_that_fails_is_tried_once_more_shorter_then_the_lesson_goes_on_without_it():
    ai = FakeAI(fail={"section:0"})
    r = LessonRunner(ai, SyncWorker(), Lesson(topic="SQL"))
    r.ensure("deep")
    drain(r)
    assert "section:0" in ai.calls and "section:0:short" in ai.calls        # the second, shorter try
    assert r.lesson.deep_done and r.lesson.sections[0].get("failed") and r.lesson.sections[1]["heading"] == "Syntax"
    assert "deep" not in r.lesson.errors and r.log["skipped:section"] == 1


def test_an_mcq_without_options_but_with_an_answer_is_kept_as_a_short_question():
    (q,) = clean_practice({"questions": [dict(QUESTIONS[1], kind="mcq")]})
    assert q["kind"] == "short" and q["options"] == [] and q["answer"] == -1


def test_a_lesson_plan_about_the_wider_field_is_refused_and_asked_again_strictly():
    # D92: "iPhone 17 Pro Max" was planned as a lesson on Economics (twice in two)
    cfg = load_config().ai
    economics = {"topic": "iPhone 17 Pro Max", "subject": "economics", "sections": [
        {"heading": h, "covers": "the basics of markets"} for h in ("What is Economics?", "Supply and Demand",
                                                                    "Market Structures", "Key Takeaways")]}
    calls = []

    def opener(request, timeout):
        body = json.loads(request.data.decode("utf-8"))
        calls.append(body["messages"][1]["content"])
        return io.BytesIO(json.dumps({"message": {"content": json.dumps(economics)}, "done_reason": "stop"}).encode())

    r = LearningAI(cfg, opener=opener).outline("iPhone 17 Pro Max")
    assert not r["ok"] and r.get("off_topic") and "iPhone 17 Pro Max" in r["error"]
    assert "about exactly this topic: iPhone 17 Pro Max" in calls[0]
    LearningAI(cfg, opener=opener).outline("iPhone 17 Pro Max", strict=True)
    assert "must name iPhone 17 Pro Max" in calls[1]
    ai = FakeAI(fail={"outline"})
    run = LessonRunner(ai, SyncWorker(), Lesson(topic="SQL"))
    run.ensure("deep")
    drain(run)
    assert ai.calls.count("outline:first") == 1 and ai.calls.count("outline:strict") == 1   # the second try: strict


def test_texts_cut_by_the_length_limit_end_at_a_sentence_and_the_model_says_when_it_may_be_out_of_date():
    from invisible_canvas.learning.ai import clean_core, keywords, on_topic, trim_cut
    assert trim_cut("A full sentence. Then one the limit cut in the mid", 50) == "A full sentence."
    assert trim_cut("Short and whole.", 50) == "Short and whole."
    core = clean_core(dict(CORE, caution="New in 2025: my facts may be out of date."))
    assert core["caution"].startswith("New in 2025")
    lesson = Lesson(topic="iPhone 17 Pro Max", core=core)
    content = build(lesson, "core", 380, busy=False)
    assert "This may be out of date" in " ".join(r.text for r in content.rows)
    assert keywords("What is photosynthesis?") == {"photosynthesis"} and "17" in keywords("iPhone 17 Pro Max")
    assert on_topic({"sections": [{"heading": "Photosynthetic cells", "covers": "x"}]}, "Photosynthesis")


def test_another_reading_or_a_typed_topic_starts_a_new_lesson_keeping_what_the_board_said():
    # D92 (the user: the board is sometimes read wrongly)
    r = LessonRunner(FakeAI(), SyncWorker())
    r.understand(b"png")
    drain(r)
    assert r.lesson.topic == "SQL" and r.lesson.alternatives == ["SOL"]
    c = controller(r.lesson)
    c.mode, c.sheet_open = "core", True
    names = [b.name for b in c.buttons()]
    assert "alt:0" in names and "topic:type" in names                        # the other reading, and TYPE IT
    c.press("alt:0")
    assert c.requests == ["topic:SOL"]
    assert r.set_topic("SOL") and r.lesson.topic == "SOL" and r.lesson.written == "What is SQL?"
    assert r.lesson.alternatives == ["SQL"]                                  # the way back
    assert not r.set_topic("sol") and not r.set_topic("  ")                   # the same topic, nothing: no change
    c = controller(r.lesson)
    c.mode, c.sheet_open = "core", True
    c.press("topic:type")
    for ch in "Joins":
        c.type_key(ord(ch))
    c.type_key(13)
    assert c.requests == ["topic:Joins"] and not c.typing


def test_a_typed_answer_is_marked_once():
    r = LessonRunner(FakeAI(), SyncWorker(), Lesson(topic="SQL", questions=[dict(q) for q in QUESTIONS], current=1))
    r.evaluate("  ")
    assert not r.pending
    r.evaluate("it reads rows")
    r.evaluate("again")                                                      # still being marked: not twice
    drain(r)
    assert r.lesson.answer["mark"]["verdict"] == "correct" and r.lesson.answer["text"] == "it reads rows"
    assert r.log["asked:evaluate"] == 1


# -- the controller and the sheet -----------------------------------------------------------------------------------

def controller(lesson=None):
    c = LearningController(LearningLayout(SIZE))
    if lesson is not None:
        c.lesson = lesson
    return c


def test_a_mode_without_a_topic_reads_the_board_and_with_one_shows_it_or_folds_away():
    c = controller()
    c.press("mode:deep")
    assert c.mode == "deep" and c.sheet_open and c.requests == ["understand"]
    c = controller(Lesson(topic="SQL", core=dict(CORE)))
    c.press("mode:core")
    assert c.sheet_open and c.requests == ["ensure:core"]
    c.press("mode:core")                                                    # the mode on show again: folded away
    assert not c.sheet_open
    c.lesson.errors["practice"] = "failed"
    c.press("mode:practice")
    assert c.mode == "practice" and c.requests[-1] == "retry:practice"


def test_nothing_is_drawn_on_the_sheet_and_its_arrows_scroll_while_held():
    c = controller(Lesson(topic="SQL", outline=OUTLINE, sections=[{"heading": f"S{k}", "blocks": [
        {"type": "text", "text": "A long paragraph. " * 40, "items": []}]} for k in range(2)]))
    c.mode, c.sheet_open = "deep", True
    geo = c.sheet_geo()
    c.handle([Event("stroke_start", 0.0, geo.rect.centre), Event("stroke_end", 0.0)])
    assert not c.canvas.strokes and c.log["strokes_refused_on_ui"] == 1
    down = next(b for b in c.buttons() if b.name == "sheet:down")
    t = 0.0
    while t < 2.3:                                                          # 1 s, then again every 0.6 s
        c.update_pointer(t, down.centre)
        t += 0.05
    assert c.log["press:sheet:down"] >= 3 and c.scroll["deep"] > 0
    c.press("sheet:up")
    c.press("sheet:up")
    c.press("sheet:up")
    assert c.scroll["deep"] == 0


def test_practice_options_are_pressed_where_they_are_drawn_and_marked_at_once():
    c = controller(Lesson(topic="SQL", questions=[dict(q) for q in QUESTIONS]))
    c.mode, c.sheet_open = "practice", True
    right = next(b for b in c.buttons() if b.name == "option:1")
    t = 0.0
    while t < 1.2:
        c.update_pointer(t, right.centre)
        t += 0.05
    assert c.lesson.answer["correct"] and (c.lesson.answered, c.lesson.right) == (1, 1)
    names = [b.name for b in c.buttons()]
    assert "practice:next" in names and "option:0" not in names              # scrolled to the marking; options done
    assert c.scroll["practice"] > 0
    c.press("practice:next")
    assert c.lesson.current == 1 and "practice:type" in [b.name for b in c.buttons()]


def test_two_fingers_apart_are_told_from_pointing_a_merged_finger_and_an_open_hand():
    # D90b: the real HandShape (a stand-in with other field names hid a bug the wall test found: 0 V frames)
    from invisible_canvas.learning.controller import two_fingers
    from invisible_canvas.vision.gestures import OTHER as OTHER_SHAPE
    from invisible_canvas.vision.gestures import HandShape

    def shape(index=15, middle=20, ring=100, pinky=90, gap=0.6, phantom=False):
        return HandShape(OTHER_SHAPE, {"index": index, "middle": middle, "ring": ring, "pinky": pinky}, 1.0, 0.3,
                         "world", index_reach=2.0, tip_gap=gap, phantom_middle=phantom)

    assert two_fingers(shape())                                             # a V
    assert not two_fingers(shape(middle=95))                                # pointing: the middle curled
    assert not two_fingers(shape(gap=0.2)) and not two_fingers(shape(phantom=True))   # one finger, seen twice
    assert not two_fingers(shape(ring=20)) and not two_fingers(None)        # an open hand; no hand
    assert not two_fingers(shape(gap=None))                                 # no 2-D measure: not guessed


def test_a_v_over_the_sheet_drags_the_content_as_on_a_touch_screen():
    c = controller(Lesson(topic="SQL", outline=OUTLINE, sections=[{"heading": f"S{k}", "blocks": [
        {"type": "text", "text": "A long paragraph. " * 40, "items": []}]} for k in range(2)]))
    c.mode, c.sheet_open = "deep", True
    x, y = c.sheet_geo().rect.centre
    assert not c.two_finger_scroll((300.0, 300.0), True)                    # on the board: nothing
    assert c.two_finger_scroll((x, y), True) and c.scroll["deep"] == 0      # the V arrives: nothing moves yet
    c.two_finger_scroll((x, y - 6), True)
    assert c.scroll["deep"] == 0                                            # within the dead zone
    c.two_finger_scroll((x, y - 100), True)
    assert c.scroll["deep"] == 160 and c.scrolling                          # the hand up: further on, 1.6x
    c.two_finger_scroll((x, y - 60), True)
    assert c.scroll["deep"] == 96                                           # and back down
    assert not c.two_finger_scroll((x, y - 60), False) and not c.scrolling  # the V ends: the drag ends
    c.two_finger_scroll((x, y), True)
    c.two_finger_scroll((x, y + 250), True)                                 # down a lot, still on the sheet
    assert c.scroll["deep"] == 0                                            # never above the top
    c.two_finger_scroll((x, y + 2000), False)
    c.sheet_open = False
    assert not c.two_finger_scroll((x, y), True)                            # no sheet: no scrolling


def test_a_v_held_on_a_sheet_button_never_presses_it(tmp_path, monkeypatch):
    lay = LearningLayout(SIZE)
    core = lay.modes[0].centre
    fake = FakeAI()
    monkeypatch.setattr(learn_tool, "LearningAI", lambda cfg, **k: fake)
    from invisible_canvas.learning.sheet import SheetGeometry
    down = SheetGeometry(lay.board(True)).down.centre
    v = {"on": False}
    monkeypatch.setattr(learn_tool, "two_fingers", lambda shape: v["on"])

    def schedule(s, mapper):
        if s < 0.2:
            return OTHER, (300.0, 300.0)
        if s < 0.6:
            return POINT, (300.0 + 500 * (s - 0.2), 300.0)
        if s < 0.8:
            return OTHER, (400.0, 400.0)
        if s < 2.0:
            return OTHER, core                                            # the sheet opens with the core concepts
        v["on"] = s >= 2.2
        return OTHER, down                                                # a V held on the sheet's down arrow

    code, config, _ = run_tool(learn_tool, tmp_path, monkeypatch, ["learn", "--seconds", "4.5"], schedule,
                               ai_enabled=True)
    report = json.loads(sorted(config.reports_dir.glob("learn-*.json"))[-1].read_text())
    assert code == 0 and report["two_finger_frames"] > 0 and report["ai"]["ready"]["core"]
    assert "press:sheet:down" not in report["actions"] and report["actions"].get("two_finger:started", 0) >= 1


def test_typing_an_answer_takes_the_keys_until_enter_or_esc():
    c = controller(Lesson(topic="SQL", questions=[dict(q) for q in QUESTIONS], current=1))
    c.mode, c.sheet_open = "practice", True
    assert not c.type_key(ord("z"))                                         # not typing: keys are shortcuts
    c.press("practice:type")
    for ch in "it readz":
        assert c.type_key(ord(ch))
    c.type_key(8)
    c.type_key(ord("s"))
    assert c.typed == "it reads"
    c.type_key(13)
    assert c.requests == ["evaluate"] and not c.typing and c.typed == "it reads"
    c.press("practice:type")
    c.type_key(ord("x"))
    c.type_key(27)
    assert not c.typing and c.typed == ""


def test_without_the_ai_there_is_no_understand_no_modes_and_no_sheet():
    c = controller()
    c.ai = False
    names = [b.name for b in c.buttons()]
    assert "understand" not in names and not any(n.startswith("mode:") for n in names)
    c.sheet_open = True
    assert not c.sheet_shown


def test_each_mode_lays_out_its_content():
    lesson = Lesson(topic="SQL", core=dict(CORE), outline=OUTLINE, sections=[{"heading": "What it is", "blocks": [
        {"type": "text", "text": "SQL reads data.", "items": []}, {"type": "diagram", "text": "Steps",
                                                                     "items": ["Write", "Run", "Read"]}]}],
                    questions=[dict(q) for q in QUESTIONS])
    texts = lambda content: " ".join(r.text for r in content.rows)                       # noqa: E731
    core = build(lesson, "core", 470, busy=False)
    assert "Structured Query Language" in texts(core) and any(r.kind == "code" for r in core.rows)
    deep = build(lesson, "deep", 470, busy=True)
    assert "1. What it is" in texts(deep) and "Writing section 2 of 2: Syntax..." in texts(deep)
    assert any(r.kind == "diagram" and r.items == ["Write", "Run", "Read"] for r in deep.rows)
    practice = build(lesson, "practice", 470, busy=False)
    assert [b.name for b in practice.buttons if b.name.startswith("level:")] == ["level:easy", "level:medium",
                                                                                "level:hard"]
    assert "Which clause filters rows?" in texts(practice)
    empty = build(Lesson(), "core", 470, busy=False)
    assert "Understand" in texts(empty)


def test_the_sheet_and_the_selected_mode_are_drawn():
    c = controller(Lesson(topic="SQL", core=dict(CORE)))
    r = LearningRenderer(SIZE)
    closed = r.render(c)
    c.sheet_open = True
    shown = r.render(c)
    geo = c.sheet_geo()
    assert (shown[geo.rect.y:geo.rect.bottom, geo.rect.x:geo.rect.right] != closed[geo.rect.y:geo.rect.bottom,
                                                                                 geo.rect.x:geo.rect.right]).any()
    m = c.layout.modes[0].rect
    c.mode = "deep"
    deep = r.render(c)
    assert (deep[m.y:m.bottom, m.x:m.right] != shown[m.y:m.bottom, m.x:m.right]).any()   # the highlight moved


# -- learn end to end ------------------------------------------------------------------------------------------------

def test_learn_reads_the_topic_and_shows_the_three_modes_keeping_the_topic(tmp_path, monkeypatch):
    lay = LearningLayout(SIZE)
    core, deep, practice = (b.centre for b in lay.modes[:3])         # D97: Web Research is the fourth
    fake = FakeAI()
    monkeypatch.setattr(learn_tool, "LearningAI", lambda cfg, **k: fake)

    def schedule(s, mapper):
        if s < 0.2:
            return OTHER, (300.0, 300.0)
        if s < 0.6:
            return POINT, (300.0 + 500 * (s - 0.2), 300.0)                # the "topic" written
        if s < 0.8:
            return OTHER, (400.0, 400.0)
        if s < 2.0:
            return OTHER, core                                            # AI CORE CONCEPTS: reads, then core
        if s < 2.2:
            return OTHER, (400.0, 400.0)
        if s < 3.4:
            return OTHER, deep
        if s < 3.6:
            return OTHER, (400.0, 400.0)
        if s < 4.8:
            return OTHER, practice
        return OTHER, (400.0, 400.0)

    code, config, shown = run_tool(learn_tool, tmp_path, monkeypatch, ["learn", "--seconds", "6"], schedule,
                                   ai_enabled=True)
    report = json.loads(sorted(config.reports_dir.glob("learn-*.json"))[-1].read_text())
    ai = report["ai"]
    assert code == 0 and ai["topic"] == "SQL" and ai["ready"] == {"core": True, "deep": True, "practice": True,
                                                                  "research": False}           # D97: not asked
    assert ai["mode_at_end"] == "practice" and ai["deep_sections"] == 2 and fake.calls.count("read") == 1
    store = ProjectStore(learn_tool.projects_dir(config))
    lesson = store.load_lesson(store.projects()[0])
    assert lesson.topic == "SQL" and lesson.core and len(lesson.questions) == 2      # saved with the board
