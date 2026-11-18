"""D97: Web Research in AI Learning: Wikipedia's answers read and filtered, failures sorted (never raised), the
citations kept to the sources given, the explanation through Gemini -> Groq -> the local AI, the lesson keeping it,
the mode on the screen (typed on the laptop, the sources, Search the web) and the browser on the laptop. No test
reaches the internet (stand-ins for Wikipedia and the AIs)."""

import io
import json
import socket
import urllib.error

import pytest
from test_ai_chain import Cloud, chain, ollama

from invisible_canvas.ai.errors import ProviderError
from invisible_canvas.config import load_config
from invisible_canvas.learning import research as web
from invisible_canvas.learning.ai import LearningAI
from invisible_canvas.learning.controller import LearningController
from invisible_canvas.learning.layout import LearningLayout
from invisible_canvas.learning.lesson import Lesson
from invisible_canvas.learning.render import LearningRenderer
from invisible_canvas.learning.runner import LessonRunner
from invisible_canvas.learning.sheet import UNAVAILABLE, build

CFG = load_config().ai
SIZE = (1280, 720)
LEAD = ("Photosynthesis is a system of biological processes by which photosynthetic organisms convert light energy "
        "into chemical energy. Most plants, algae and cyanobacteria perform it. It releases oxygen. ") * 4


def wiki_reply(*pages):
    return {"batchcomplete": True, "query": {"pages": [
        {"index": k + 1, "title": t, "extract": x, "fullurl": f"https://en.wikipedia.org/wiki/{t.replace(' ', '_')}"}
        for k, (t, x) in enumerate(pages)]}}


def opener_for(reply=None, error=None, seen=None):
    def opener(request, timeout):
        if seen is not None:
            seen.append((request.full_url, dict(request.header_items()), timeout))
        if error is not None:
            raise error
        return io.BytesIO(json.dumps(reply).encode("utf-8"))
    return opener


PAGES = wiki_reply(("Photosynthesis", LEAD), ("Photosynthesis (disambiguation)", "Photosynthesis may refer to: ..."),
                   ("Calvin cycle", "The Calvin cycle is the light-independent reactions of photosynthesis."),
                   ("Artificial photosynthesis", "A chemical process that mimics photosynthesis."),
                   ("Chlorophyll", "Chlorophyll is a green pigment."))


# -- the sources --------------------------------------------------------------------------------------------------------

def test_wikipedia_is_asked_with_only_the_query_and_its_answer_read_and_filtered():
    seen = []
    found = web.WikipediaSource(opener_for(PAGES, seen=seen)).search("Photosynthesis")
    url, headers, timeout = seen[0]
    assert url.startswith("https://en.wikipedia.org/w/api.php?") and "gsrsearch=Photosynthesis" in url
    assert headers["User-agent"] == web.USER_AGENT and timeout == web.TIMEOUT_S
    titles = [f.title for f in found]
    assert "Photosynthesis (disambiguation)" not in titles and titles[0] == "Photosynthesis"
    assert found[0].url == "https://en.wikipedia.org/wiki/Photosynthesis" and found[0].site == "en.wikipedia.org"
    assert len(found[0].excerpt) <= web.EXCERPT_CHARS and found[0].excerpt.endswith(".")      # cut at a sentence
    kept = web.relevant(found, "Photosynthesis")
    assert [f.title for f in kept] == ["Photosynthesis", "Calvin cycle", "Artificial photosynthesis"]
    assert "Chlorophyll" not in [f.title for f in web.relevant(found, "Photosynthesis", limit=5)]   # unrelated


def test_a_contact_for_wikipedia_is_added_only_when_set():
    assert web.contact_agent("") == web.USER_AGENT
    assert web.contact_agent("https://example.org/me").endswith("; https://example.org/me)")


@pytest.mark.parametrize("error, kind", [
    (urllib.error.URLError(socket.gaierror("no name")), "offline"),
    (urllib.error.URLError(socket.timeout("slow")), "timeout"),
    (TimeoutError(), "timeout"),
    (urllib.error.HTTPError("u", 429, "Too Many Requests", {}, None), "rate"),
    (urllib.error.HTTPError("u", 503, "Unavailable", {}, None), "unavailable")])
def test_every_failure_is_sorted_and_research_never_raises(error, kind):
    with pytest.raises(web.ResearchError) as e:
        web.WikipediaSource(opener_for(error=error)).search("x")
    assert e.value.kind == kind
    found = web.research("Photosynthesis", [web.WikipediaSource(opener_for(error=error))])
    assert found["status"] == "unavailable" and found["sources"] == [] and found["error"] == kind


def test_nothing_found_is_none_and_found_sources_are_numbered():
    empty = web.research("qwzx", [web.WikipediaSource(opener_for({"batchcomplete": True}))])
    assert empty["status"] == "none" and empty["error"] == ""
    found = web.research("  Photosynthesis \n", [web.WikipediaSource(opener_for(PAGES))])
    assert found["status"] == "ok" and found["query"] == "Photosynthesis"
    assert [s["n"] for s in found["sources"]] == list(range(1, len(found["sources"]) + 1))
    assert "[1] Photosynthesis (en.wikipedia.org)" in web.sources_text(found["sources"])


def test_a_citation_is_kept_only_when_it_names_a_given_source():
    assert web.clean_citations("Plants make sugar [1][4]. Oxygen too [2] .", 2) == "Plants make sugar [1]. Oxygen too [2]."
    assert web.cited(["a [2]", "b [1] [7]"], 3) == [1, 2]
    assert web.clean_citations("Lava escapes from beneath, [1].", 1) == "Lava escapes from beneath [1]."   # live
    assert web.search_url(" what is  SQL ") == "https://www.google.com/search?q=what+is+SQL"


# -- the explanation --------------------------------------------------------------------------------------------------

ANSWER = {"title": "Photosynthesis", "summary": "Plants turn light into chemical energy [1]. Made up [9].",
          "points": ["It releases oxygen [1].", "The Calvin cycle fixes carbon [2].", "It began long ago [5]."],
          "disagreement": ""}


def test_the_explanation_cites_only_the_sources_found_and_the_prompt_carries_them():
    g = Cloud("gemini", json.dumps(ANSWER))
    p = chain(g, Cloud("groq"))
    ai = LearningAI(CFG, provider=p, sources=[web.WikipediaSource(opener_for(PAGES))])
    r = ai.research("Photosynthesis")
    assert r["ok"] and r["provider"] == "gemini" and r["research"]["status"] == "ok"
    user = g.seen[0]["user"]
    assert "The student's question: Photosynthesis" in user and "[1] Photosynthesis (en.wikipedia.org)" in user
    assert "use only the numbers 1 to" in user
    a = r["answer"]
    assert "[9]" not in a["summary"] and "[5]" not in " ".join(a["points"]) and a["cited"] == [1, 2]


def test_without_sources_the_ai_s_general_knowledge_is_asked_for_and_offline_falls_back_to_the_local_ai():
    local = json.dumps({"title": "SQL", "summary": "SQL queries databases [1].", "points": ["Tables."],
                        "disagreement": "x"})
    p = chain(Cloud("gemini", ProviderError("offline")), Cloud("groq", ProviderError("offline")),
              ollama(reply=local))
    offline = web.WikipediaSource(opener_for(error=urllib.error.URLError(socket.gaierror("no internet"))))
    r = LearningAI(CFG, provider=p, sources=[offline]).research("SQL")
    assert r["ok"] and r["provider"] == "ollama" and r["research"]["status"] == "unavailable"
    assert r["answer"]["summary"] == "SQL queries databases." and r["answer"]["cited"] == []      # no source, no [1]
    assert r["answer"]["disagreement"] == ""


def test_gemini_then_groq_then_the_local_ai_write_the_research():
    q = Cloud("groq", json.dumps(ANSWER))
    p = chain(Cloud("gemini", ProviderError("unavailable")), q)
    r = LearningAI(CFG, provider=p, sources=[web.WikipediaSource(opener_for(PAGES))]).research("Photosynthesis")
    assert r["provider"] == "groq" and r["skipped"] == [["gemini", "unavailable"]] and q.seen[0]["timeout_s"] == 25.0


# -- the lesson, the runner, the screen -----------------------------------------------------------------------------

class Worker:
    def __init__(self):
        self.jobs, self.done = [], []

    def submit(self, tag, fn, *args, priority=0):
        self.jobs.append((tag, fn, args))

    def run(self):
        self.done += [(tag, fn(*args)) for tag, fn, args in self.jobs]
        self.jobs.clear()

    def poll(self):
        out, self.done = self.done, []
        return out

    def clear(self):
        self.jobs.clear()


def test_the_runner_researches_in_the_worker_and_the_board_keeps_it():
    p = chain(Cloud("gemini", json.dumps(ANSWER)), Cloud("groq"))
    ai = LearningAI(CFG, provider=p, sources=[web.WikipediaSource(opener_for(PAGES))])
    worker = Worker()
    runner = LessonRunner(ai, worker, Lesson(topic="Photosynthesis"))
    assert runner.research("Photosynthesis") and runner.busy("research")
    assert runner.lesson.research["status"] == "searching" and not runner.research("again")   # one at a time
    worker.run()
    runner.poll()
    r = runner.lesson.research
    assert r["status"] == "ok" and r["answer"]["cited"] == [1, 2] and len(r["sources"]) >= 2
    assert runner.lesson.by["research"]["provider"] == "gemini" and runner.lesson.ready("research")
    again = Lesson.from_dict(json.loads(json.dumps(runner.lesson.to_dict())))
    assert again.research == runner.lesson.research                               # saved with the board


def test_web_research_is_typed_on_the_laptop_starting_from_the_topic():
    c = LearningController(LearningLayout(SIZE))
    c.ai = True
    c.lesson = Lesson(topic="Photosynthesis")
    assert [b.name for b in c.layout.modes][-1] == "mode:research"
    c.press("mode:research")
    assert c.mode == "research" and c.sheet_open and c.typing and c.typing_for == "research"
    assert c.typed == "Photosynthesis" and "understand" not in c.requests            # no board reading needed
    for ch in " light":
        c.type_key(ord(ch))
    c.type_key(13)
    assert c.requests[-1] == "research:Photosynthesis light" and not c.typing
    c.press("web:new")
    assert c.typing and c.typed == ""
    c.type_key(27)
    assert not c.typing
    c.press("web:source:2")
    c.press("web:search")
    assert c.requests[-2:] == ["web:source:2", "web:search"]


def test_the_sheet_shows_the_answer_its_sources_and_the_offline_note():
    srcs = [{"n": 1, "title": "Photosynthesis", "url": "u1", "site": "en.wikipedia.org", "excerpt": "e"},
            {"n": 2, "title": "Calvin cycle", "url": "u2", "site": "en.wikipedia.org", "excerpt": "e"}]
    answer = dict(ANSWER, summary="Plants [1].", points=["Carbon [2]."], cited=[1, 2])
    lesson = Lesson(topic="Photosynthesis", research={"query": "Photosynthesis", "status": "ok", "sources": srcs,
                                                       "answer": answer, "error": ""})
    lesson.by["research"] = {"provider": "gemini", "fallback": "", "skipped": []}
    content = build(lesson, "research", 380, False)
    texts = " ".join(r.text for r in content.rows)
    names = [b.name for b in content.buttons]
    assert "with 2 web sources" in texts and "Numbers like [1]" in texts
    assert names == ["web:source:1", "web:source:2", "web:search", "web:new"]
    offline = Lesson(topic="SQL", research={"query": "SQL", "status": "unavailable", "sources": [],
                                            "answer": dict(answer, cited=[]), "error": ""})
    offline.by["research"] = {"provider": "ollama", "fallback": "offline", "skipped": [["gemini", "offline"]]}
    texts = " ".join(r.text for r in build(offline, "research", 380, False).rows)
    assert UNAVAILABLE in texts and "Numbers like" not in texts
    searching = Lesson(topic="SQL", research={"query": "SQL", "status": "searching", "sources": [], "answer": None})
    assert "Searching Wikipedia" in " ".join(r.text for r in build(searching, "research", 380, True).rows)


def test_the_screen_draws_web_research_and_the_four_modes():
    c = LearningController(LearningLayout(SIZE))
    c.ai, c.lesson = True, Lesson(topic="SQL")
    c.press("mode:research")
    img = LearningRenderer(SIZE).render(c)
    assert img.shape == (720, 1280, 3)
    widths = {b.rect.w for b in c.layout.modes}
    assert len(c.layout.modes) == 4 and len(widths) == 1 and widths.pop() >= 120     # equal, big enough to hold


def test_a_page_is_opened_in_the_laptop_s_browser_without_holding_up_the_frame(monkeypatch):
    import threading
    import webbrowser

    from invisible_canvas.tools import learn as learn_tool
    opened = threading.Event()
    seen = []
    monkeypatch.setattr(webbrowser, "open", lambda url, new=0: (seen.append((url, new)), opened.set()))
    learn_tool.open_on_laptop("https://en.wikipedia.org/wiki/SQL")
    assert opened.wait(2.0) and seen == [("https://en.wikipedia.org/wiki/SQL", 2)]
