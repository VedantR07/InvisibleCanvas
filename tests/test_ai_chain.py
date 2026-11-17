"""D94: Gemini, then Groq, then the local model (Ollama). The order, each cloud AI's own pause, a 429's retry-after,
refused keys, images never sent to a model that reads none, private documents, each mode alone, what the wall is
told, and AI Learning's modes and Invisible Canvas's AI panel through the chain. Controlled stand-ins only: no test
reaches a cloud AI or a real Ollama (and `conftest.py` fails any test that would)."""

import io
import json
import tempfile
import urllib.error
from pathlib import Path

import pytest

from invisible_canvas.ai.assistant import ProviderAssistant
from invisible_canvas.ai.env import EnvSettings
from invisible_canvas.ai.errors import ProviderError, classify
from invisible_canvas.ai.gemini import GeminiClient
from invisible_canvas.ai.groq_client import GroqClient
from invisible_canvas.ai.provider import AIProvider, why_text
from invisible_canvas.canvas.model import Canvas
from invisible_canvas.canvas.toolbar import Toolbar
from invisible_canvas.config import load_config
from invisible_canvas.interaction.drawing import DrawingController
from invisible_canvas.learning.ai import LearningAI
from invisible_canvas.learning.sheet import by_text

CFG = load_config().ai
NO_ENV = Path(tempfile.mkdtemp(prefix="ic-noenv-"))      # never the project's .env (it holds the real keys)
GEMINI_KEY, GROQ_KEY = "AIzaTESTKEY-0123456789", "gsk_TESTKEY_9876543210"
PNG = b"\x89PNG fake"


class Cloud:
    """A cloud AI's stand-in: each call takes the next outcome (an exception is raised, a text is the answer)."""

    def __init__(self, name, *outcomes, reads_images=True):
        self.name, self.outcomes, self.reads_images = name, list(outcomes), reads_images
        self.calls, self.seen = 0, []

    def generate(self, system, user, schema, png=None, max_tokens=1024, timeout_s=None):
        self.calls += 1
        self.seen.append({"system": system, "user": user, "schema": schema, "png": png, "max_tokens": max_tokens,
                          "timeout_s": timeout_s})
        outcome = self.outcomes.pop(0) if self.outcomes else json.dumps({"answer": f"from {self.name}"})
        if isinstance(outcome, Exception):
            raise outcome
        return outcome, False, {"eval_count": 3}

    def check(self):
        return "ok"


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def ollama(reply=None, error=None, calls=None, replies=None):
    def opener(request, timeout):
        if calls is not None:
            calls.append(json.loads(request.data.decode("utf-8")) if getattr(request, "data", None) else request)
        if error is not None:
            raise error
        content = replies.pop(0) if replies else (reply or '{"answer": "from ollama"}')
        return io.BytesIO(json.dumps({"message": {"content": content}, "done_reason": "stop"}).encode("utf-8"))
    return opener


def chain(gemini=None, groq=None, opener=None, mode="auto", clock=None, environ=None):
    env = EnvSettings(NO_ENV, environ={"AI_PROVIDER": mode, **(environ or {})})
    return AIProvider(CFG, env=env, gemini=gemini or Cloud("gemini"), groq=groq or Cloud("groq", reads_images=False),
                      opener=opener or ollama(), clock=clock or Clock())


def ask(p, png=None, **k):
    return p.chat("test", "system", "user", {"type": "object"}, png, **k)


def by(r):
    return by_text({"provider": r.provider, "fallback": r.fallback, "skipped": [list(s) for s in r.skipped]})


# 1-4: the order -------------------------------------------------------------------------------------------------

def test_1_gemini_answers_and_neither_groq_nor_the_local_model_is_asked():
    g, q, calls = Cloud("gemini"), Cloud("groq"), []
    p = chain(g, q, ollama(calls=calls))
    r = ask(p)
    assert r.ok and r.provider == "gemini" and json.loads(r.text) == {"answer": "from gemini"}
    assert q.calls == 0 and not calls and not r.skipped and by(r) == "By Gemini"
    assert p.status == "gemini" and p.status_text == "Gemini – Connected"


def test_2_gemini_fails_and_groq_answers_the_same_request():
    g, q, calls = Cloud("gemini", ProviderError("unavailable", "503")), Cloud("groq"), []
    p = chain(g, q, ollama(calls=calls))
    r = p.chat("core", "the system", "Topic: SQL", {"type": "object"}, max_tokens=800, cloud_timeout_s=20.0)
    assert r.ok and r.provider == "groq" and json.loads(r.text) == {"answer": "from groq"} and not calls
    assert r.fallback == "unavailable" and r.skipped == (("gemini", "unavailable"),)
    assert g.seen[0] == q.seen[0] == {"system": "the system", "user": "Topic: SQL", "schema": {"type": "object"},
                                      "png": None, "max_tokens": 800, "timeout_s": 20.0}    # nothing lost on a switch
    assert by(r) == "By Groq: Gemini is busy or down"
    assert p.status == "groq" and p.status_text == "Groq – Active"          # while Gemini pauses


def test_3_gemini_and_groq_fail_and_the_local_model_answers():
    calls = []
    p = chain(Cloud("gemini", ProviderError("timeout")), Cloud("groq", ProviderError("unavailable")), ollama(calls=calls))
    r = ask(p)
    assert r.ok and r.provider == "ollama" and json.loads(r.text) == {"answer": "from ollama"} and len(calls) == 1
    assert r.skipped == (("gemini", "timeout"), ("groq", "unavailable"))
    assert by(r) == "By the local AI (Ollama): Gemini did not answer in time; Groq is busy or down"
    assert p.status == "ollama" and p.status_text == "Ollama – Offline Mode"


def test_4_without_internet_the_local_model_answers_and_both_are_tried_again_30_s_later():
    clock = Clock()
    g, q = Cloud("gemini", ProviderError("offline")), Cloud("groq", ProviderError("offline"))
    p = chain(g, q, clock=clock)
    r = ask(p)
    assert r.provider == "ollama" and by(r) == "By the local AI (Ollama): no internet"     # said once
    ask(p)
    assert (g.calls, q.calls) == (1, 1)                                   # not asked again within 30 s
    clock.t += 31
    assert ask(p).provider == "gemini" and g.calls == 2


# 5-7: quotas and keys -------------------------------------------------------------------------------------------

def test_5_a_gemini_429_pauses_gemini_15_min_and_groq_answers_meanwhile():
    clock = Clock()
    g, q = Cloud("gemini", ProviderError("quota", "429", 429)), Cloud("groq")
    p = chain(g, q, clock=clock)
    for _ in range(5):
        assert ask(p).provider == "groq"
    clock.t += 600
    assert ask(p).provider == "groq" and g.calls == 1                     # one attempt, then 15 min
    clock.t += 301
    assert ask(p).provider == "gemini" and g.calls == 2


def test_6_a_groq_429_waits_as_long_as_groq_said_then_groq_answers_again():
    clock = Clock()
    g = Cloud("gemini", *[ProviderError("unavailable")] * 3)
    q = Cloud("groq", ProviderError("quota", "429 tokens per minute", 429, retry_after=7.0))
    p = chain(g, q, clock=clock)
    r = ask(p)
    assert r.provider == "ollama" and r.skipped == (("gemini", "unavailable"), ("groq", "quota"))
    assert by(r) == "By the local AI (Ollama): Gemini is busy or down; Groq's free quota is used up for now"
    clock.t += 5
    ask(p)
    assert q.calls == 1                                                   # within its 7 s: not asked
    clock.t += 21                                                         # Gemini's 20 s pause over too
    assert ask(p).provider == "groq" and q.calls == 2
    # no retry-after: 15 min; an absurd one is held to a day
    q2 = Cloud("groq", ProviderError("quota", "429"))
    p2 = chain(Cloud("gemini", ProviderError("auth")), q2, clock=clock)
    ask(p2)
    clock.t += 899
    ask(p2)
    assert q2.calls == 1
    clock.t += 2
    assert ask(p2).provider == "groq"
    q3 = Cloud("groq", ProviderError("quota", "429", 429, retry_after=10**9))
    p3 = chain(Cloud("gemini", ProviderError("auth")), q3, clock=clock)
    ask(p3)
    clock.t += 86_401
    assert ask(p3).provider == "groq"


def test_7_refused_keys_switch_each_cloud_ai_off_for_the_session_and_no_key_is_ever_shown():
    class GeminiAPIError(Exception):                     # google-genai: the HTTP status in `code`
        def __init__(self, code, status, message):
            self.code, self.status, self.message = code, status, message

    class GroqStatusError(Exception):                    # groq: the HTTP status in `status_code`, `code` a text
        def __init__(self, status_code, message):
            self.status_code, self.message, self.code = status_code, message, "invalid_api_key"

    clock = Clock()
    g = Cloud("gemini", classify(GeminiAPIError(400, "INVALID_ARGUMENT", f"API key not valid: {GEMINI_KEY}"), GEMINI_KEY))
    q = Cloud("groq", classify(GroqStatusError(401, f"Invalid API Key {GROQ_KEY}"), GROQ_KEY))
    p = chain(g, q, ollama(error=OSError("down")), clock=clock,
              environ={"GEMINI_API_KEY": GEMINI_KEY, "GROQ_API_KEY": GROQ_KEY})
    r = ask(p)
    assert not r.ok and r.skipped == (("gemini", "auth"), ("groq", "auth"))
    assert "GEMINI_API_KEY" in r.error and "GROQ_API_KEY" in r.error
    clock.t += 10_000
    ask(p)
    assert (g.calls, q.calls) == (1, 1) and p.reason("gemini") == p.reason("groq") == "auth"
    everything = r.error + repr(r) + str(dict(p.log)) + repr(vars(p)) + repr(vars(p.gemini)) + repr(vars(p.groq))
    assert GEMINI_KEY not in everything and GROQ_KEY not in everything


def test_7b_without_keys_only_the_local_model_answers_and_the_wall_names_gemini_s_missing_key_only():
    p = AIProvider(CFG, env=EnvSettings(NO_ENV, environ={"AI_PROVIDER": "auto"}), opener=ollama(), clock=Clock())
    assert not p.has_key and not p.has_groq_key and p.reason("groq") == "no_key"
    r = ask(p)
    assert r.ok and r.provider == "ollama" and r.skipped == (("gemini", "no_key"), ("groq", "no_key"))
    assert by(r) == "By the local AI (Ollama): no Gemini API key (GEMINI_API_KEY in .env)"


def test_7c_the_keys_and_models_come_from_the_environment_or_env_and_build_the_real_clients(tmp_path):
    (tmp_path / ".env").write_text(f"GROQ_API_KEY={GROQ_KEY}\nGROQ_MODEL=openai/gpt-oss-20b\n", encoding="utf-8")
    p = AIProvider(CFG, env=EnvSettings(tmp_path, environ={"AI_PROVIDER": "auto"}), clock=Clock())
    assert isinstance(p.gemini, GeminiClient) and isinstance(p.groq, GroqClient)
    assert p.has_groq_key and not p.has_key and p.groq.model == p.groq_model == "openai/gpt-oss-20b"
    assert p.groq.vision_model == "" and not p.groq.reads_images and p.groq.timeout_s == CFG.groq_timeout_s
    assert p.status == "groq"                                             # Gemini has no key: Groq is first
    assert CFG.groq_model == "openai/gpt-oss-120b" and CFG.groq_vision_model == ""


def test_7d_no_test_can_reach_a_cloud_ai_with_a_real_key():
    with pytest.raises(pytest.fail.Exception):
        GroqClient(GROQ_KEY, "openai/gpt-oss-120b")._sdk()
    with pytest.raises(pytest.fail.Exception):
        GeminiClient(GEMINI_KEY, "gemini-3.5-flash-lite")._sdk()


# 8: images ------------------------------------------------------------------------------------------------------

def test_8_an_image_never_goes_to_a_groq_model_that_reads_none_and_does_with_a_vision_model():
    calls = []
    g, q = Cloud("gemini", ProviderError("unavailable")), Cloud("groq", reads_images=False)
    p = chain(g, q, ollama(calls=calls))
    r = ask(p, png=PNG)
    assert r.provider == "ollama" and q.calls == 0 and calls[0]["messages"][1]["images"]
    assert r.skipped == (("gemini", "unavailable"), ("groq", "no_vision"))
    assert by(r) == "By the local AI (Ollama): Gemini is busy or down; Groq reads no images"
    assert ask(p).provider == "groq" and q.calls == 1                      # a text request: Groq
    seeing = Cloud("groq", reads_images=True)
    p = chain(Cloud("gemini", ProviderError("unavailable")), seeing)
    assert ask(p, png=PNG).provider == "groq" and seeing.seen[0]["png"] == PNG
    assert ask(p, png=PNG).provider == "groq"                             # Gemini pausing: Groq at once


def test_9_private_documents_go_to_no_cloud_ai():
    g, q = Cloud("gemini"), Cloud("groq", reads_images=True)
    p = chain(g, q)
    r = ask(p, png=PNG, private=True)
    assert r.provider == "ollama" and g.calls == q.calls == 0 and r.fallback == "private"
    assert by(r).startswith("By the local AI (Ollama): documents stay on this laptop")
    assert p.status == "gemini" and ask(p).provider == "gemini"            # not a failure of either


def test_10_each_mode_alone():
    calls = []
    g, q = Cloud("gemini"), Cloud("groq", ProviderError("timeout"))
    p = chain(g, q, ollama(calls=calls), mode="groq")
    r = ask(p)
    assert not r.ok and r.error == "Groq could not answer: Groq did not answer in time." and g.calls == 0 and not calls
    g, q = Cloud("gemini", ProviderError("offline")), Cloud("groq")
    p = chain(g, q, ollama(calls=calls), mode="gemini")
    r = ask(p)
    assert not r.ok and r.error == "Gemini could not answer: no internet." and q.calls == 0 and not calls
    g, q = Cloud("gemini"), Cloud("groq")
    p = chain(g, q, mode="ollama")
    assert ask(p).provider == "ollama" and g.calls == q.calls == 0 and p.status == "ollama"


def test_11_all_three_fail_and_the_wall_is_told_why():
    p = chain(Cloud("gemini", ProviderError("offline")), Cloud("groq", ProviderError("offline")),
              ollama(error=urllib.error.URLError("refused")))
    r = ask(p)
    assert not r.ok and not r.text and r.error.startswith("The AI is unavailable: no internet, and")
    assert "not running" in r.error and p.status == "unavailable" and p.status_text == "AI – Unavailable"


def test_why_text_says_each_reason_once_and_leaves_out_an_ai_never_set_up():
    assert why_text([("gemini", "offline"), ("groq", "offline")]) == "no internet"
    assert why_text([("gemini", "quota"), ("groq", "no_key")]) == "Gemini's free quota is used up for now"
    assert why_text([("gemini", "no_key"), ("groq", "auth")]).startswith("no Gemini API key")
    assert why_text([]) == ""
    assert by_text({"provider": "ollama", "fallback": "offline"}) == "By the local AI (Ollama): no internet"  # pre-D94


# 12-13: the learning modes and the AI panel through the chain -----------------------------------------------------

CORE = {"title": "SQL", "full_form": "Structured Query Language", "definition": "A language for relational databases.",
        "purpose": "To store and query data.", "uses": ["Queries"], "key_points": ["Tables have rows."],
        "example": "SELECT * FROM t;", "example_code": "", "diagram": [], "caution": ""}
OUTLINE = {"topic": "SQL", "sections": [{"heading": "What SQL is", "covers": "The idea of SQL."},
                                        {"heading": "SQL queries", "covers": "SELECT and WHERE in SQL."},
                                        {"heading": "SQL summary", "covers": "Key SQL takeaways."}],
           "subject": "computer science"}
SECTION = {"heading": "What SQL is", "blocks": [{"type": "text", "text": "SQL talks to databases.", "items": []}]}
PRACTICE = {"questions": [
    {"kind": "mcq", "question": f"SQL question {i}?", "options": ["A", "B", "C", "D"], "answer": 1,
     "model_answer": "", "explanation": "B is right.", "revise": "SQL basics"} for i in range(3)] + [
    {"kind": "short", "question": "What does WHERE do?", "options": [], "answer": -1,
     "model_answer": "It filters rows.", "explanation": "WHERE filters.", "revise": "WHERE"}]}
MARK = {"verdict": "partly correct", "feedback": "Good start.", "correct_answer": "It filters rows by a condition.",
        "mistakes": "The condition was missing.", "revise": "WHERE"}
READ = {"written": "What is SQL?", "kind": "question", "topic": "SQL", "alternatives": []}


def test_12_core_concepts_deep_learning_and_practice_through_the_chain():
    """Gemini busy: Groq writes the core card, the lesson plan and a section, the questions and the marking; reading
    the board (an image) goes from Gemini to the local model (Groq reads no images)."""
    clock = Clock()
    g = Cloud("gemini", *[ProviderError("unavailable", "503")] * 10)
    q = Cloud("groq", *[json.dumps(x) for x in (CORE, OUTLINE, SECTION, PRACTICE, MARK)], reads_images=False)
    p = chain(g, q, ollama(replies=[json.dumps(READ)]), clock=clock)
    ai = LearningAI(CFG, provider=p)
    read = ai.read_topic(PNG)
    assert read["ok"] and read["topic"] == "SQL" and read["provider"] == "ollama"
    assert read["skipped"] == [["gemini", "unavailable"], ["groq", "no_vision"]]
    core = ai.core("SQL")
    assert core["ok"] and core["provider"] == "groq" and core["core"]["full_form"] == "Structured Query Language"
    outline = ai.outline("SQL")
    assert outline["ok"] and outline["provider"] == "groq" and len(outline["outline"]["sections"]) == 3
    section = ai.section("SQL", outline["outline"], 0)
    assert section["ok"] and section["provider"] == "groq" and section["section"]["blocks"]
    practice = ai.practice("SQL", "medium")
    assert practice["ok"] and practice["provider"] == "groq" and len(practice["questions"]) == 4
    short = practice["questions"][3]
    mark = ai.evaluate("SQL", short, "It returns rows.")
    assert mark["ok"] and mark["provider"] == "groq" and mark["mark"]["verdict"] == "partly correct"
    assert "Topic: SQL." in q.seen[0]["user"] and "The student's answer: It returns rows." in q.seen[4]["user"]
    assert [s["timeout_s"] for s in q.seen] == [20.0, 20.0, 25.0, 30.0, 15.0]   # each request's own limit
    assert g.calls == 1                                                   # Gemini paused after its 503


def test_13_the_ai_panel_through_the_chain_and_its_title():
    panel_json = json.dumps({"transcription": "WHAT IS SQL", "result": "SQL is a language for databases."})
    p = chain(Cloud("gemini", ProviderError("unavailable")), Cloud("groq", reads_images=False),
              ollama(reply=panel_json))
    answer = ProviderAssistant(CFG, p).ask("explain", PNG, {"source": "selection"})
    assert answer.ok and answer.provider == "ollama" and answer.result == "SQL is a language for databases."
    c = DrawingController(Canvas((1280, 720)), Toolbar((1280, 720), ai=True))
    c.press("ai")
    c.panel["title"], c.panel["state"] = "AI on the selection", "thinking"
    c.ai_answer(answer)
    assert c.ai_title() == "AI on the selection (local AI)"
    seeing = Cloud("groq", panel_json, reads_images=True)
    p = chain(Cloud("gemini", ProviderError("unavailable")), seeing)
    answer = ProviderAssistant(CFG, p).ask("explain", PNG, {"source": "selection"})
    assert answer.provider == "groq" and answer.model == p.groq_model and seeing.seen[0]["png"] == PNG
    c.panel["state"] = "thinking"
    c.ai_answer(answer)
    assert c.ai_title() == "AI on the selection (Groq)"



def test_groq_s_non_breaking_hyphens_and_narrow_spaces_become_plain_ones():
    """Live 2026-11-18: gpt-oss wrote "Light‑Dependent Reactions"; the board's title font cannot draw U+2011."""
    from invisible_canvas.learning.ai import tidy
    assert tidy({"a": ["Light‑Dependent", 3], "b": "10 000 km"}) == {"a": ["Light-Dependent", 3],
                                                                                    "b": "10 000 km"}
    plan = dict(OUTLINE, sections=[{"heading": "SQL‑Queries", "covers": "SQL‑style WHERE."},
                                   *OUTLINE["sections"][1:]])
    p = chain(Cloud("gemini", ProviderError("unavailable")), Cloud("groq", json.dumps(plan)))
    outline = LearningAI(CFG, provider=p).outline("SQL")
    assert outline["provider"] == "groq" and outline["outline"]["sections"][0] == {"heading": "SQL-Queries",
                                                                                   "covers": "SQL-style WHERE."}
