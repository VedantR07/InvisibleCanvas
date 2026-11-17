"""D93: Invisible Canvas's AI panel through the provider: the same request as the local backend's, the answer read
the same way, who answered recorded and shown in the panel's title. No network."""

from invisible_canvas.ai.assistant import ProviderAssistant
from invisible_canvas.ai.local import build_local_request
from invisible_canvas.ai.provider import Reply
from invisible_canvas.canvas.model import Canvas
from invisible_canvas.canvas.toolbar import Toolbar
from invisible_canvas.config import load_config
from invisible_canvas.interaction.drawing import DrawingController

CFG = load_config().ai
PNG = b"\x89PNG fake"
ANSWER = '{"transcription": "WHAT IS SQL", "result": "SQL is a language for databases."}'


class FakeProvider:
    gemini_model, groq_model, ollama_model = "gemini-3.8-flash", "openai/gpt-oss-120b", "qwen3-vl:8b-instruct"

    def __init__(self, reply, send_documents=False):
        self.reply, self.asked, self.options, self.send_documents = reply, [], [], send_documents

    def chat(self, kind, system, user, schema, png=None, max_tokens=1024, **k):
        self.asked.append((kind, system, user, schema, png, max_tokens))
        self.options.append(k)
        return self.reply

    def warm_up(self):
        return True

    def probe(self):
        return {}


def test_the_panel_asks_exactly_what_the_local_backend_asked_and_reads_the_answer_the_same_way():
    p = FakeProvider(Reply(True, ANSWER, provider="gemini", usage={"eval_count": 12}))
    answer = ProviderAssistant(CFG, p).ask("explain", PNG, {"source": "selection"})
    body = build_local_request(CFG, "explain", PNG, {"source": "selection"})
    kind, system, user, schema, png, cap = p.asked[0]
    assert (system, user, schema, png, cap) == (body["messages"][0]["content"], body["messages"][1]["content"],
                                                body["format"], PNG, body["options"]["num_predict"])
    assert answer.ok and answer.result == "SQL is a language for databases." and answer.transcription == "WHAT IS SQL"
    assert answer.provider == "gemini" and answer.model == "gemini-3.8-flash"


def test_the_local_model_answering_and_a_failure_are_both_said():
    local = ProviderAssistant(CFG, FakeProvider(Reply(True, ANSWER, provider="ollama", fallback="offline")))
    a = local.ask("summarize", PNG)
    assert a.ok and a.provider == "ollama" and a.model == "qwen3-vl:8b-instruct"
    down = ProviderAssistant(CFG, FakeProvider(Reply(False, error="The AI is unavailable: no internet, and ...")))
    b = down.ask("summarize", PNG)
    assert not b.ok and b.error.startswith("The AI is unavailable")


def test_the_panel_title_says_who_answered():
    c = DrawingController(Canvas((1280, 720)), Toolbar((1280, 720), ai=True))
    c.press("ai")
    c.panel["title"] = "AI on the selection"
    c.panel["state"] = "thinking"
    assert c.ai_title() == "AI on the selection"
    answer = ProviderAssistant(CFG, FakeProvider(Reply(True, ANSWER, provider="gemini"))).ask("explain", PNG)
    c.ai_answer(answer)
    assert c.ai_title() == "AI on the selection (Gemini)"
    answer = ProviderAssistant(CFG, FakeProvider(Reply(True, ANSWER, provider="ollama"))).ask("explain", PNG)
    c.panel["state"] = "thinking"
    c.ai_answer(answer)
    assert c.ai_title() == "AI on the selection (local AI)"


def test_an_opened_document_stays_on_this_laptop_unless_the_settings_allow_gemini():
    """The master prompt: "Do not silently send user documents to cloud services"."""
    p = FakeProvider(Reply(True, ANSWER, provider="ollama", fallback="private"))
    ProviderAssistant(CFG, p).ask("summarize", PNG, {"source": "document", "page": "2/9"})
    ProviderAssistant(CFG, p).ask("summarize", PNG, {"source": "selection"})
    assert [o["private"] for o in p.options] == [True, False]
    allowed = FakeProvider(Reply(True, ANSWER, provider="gemini"), send_documents=True)
    ProviderAssistant(CFG, allowed).ask("summarize", PNG, {"source": "document"})
    assert allowed.options[0]["private"] is False
    assert CFG.gemini_documents is False                                  # the default: documents stay here
