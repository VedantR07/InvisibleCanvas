"""D93: Gemini first, the local model (Ollama) when Gemini cannot answer: the .env settings, the error kinds, the
fallback and when Gemini is tried again, the modes, and that the key never appears in a message. No test reaches
the internet or a real Ollama. (D94's Groq between the two: `test_ai_chain.py`; here Groq has no key.)"""

import io
import json
import socket
import tempfile
import urllib.error
from pathlib import Path

import pytest

from invisible_canvas.ai.env import EnvSettings, read_env_file
from invisible_canvas.ai.gemini import ProviderError, classify
from invisible_canvas.ai.provider import AIProvider
from invisible_canvas.config import load_config

KEY = "AIzaTESTKEY-0123456789"
NO_ENV = Path(tempfile.mkdtemp(prefix="ic-noenv-"))      # D94: never the project's .env (it holds the real keys)


class FakeGemini:
    def __init__(self, *outcomes):
        self.outcomes, self.calls = list(outcomes), 0

    def generate(self, system, user, schema, png=None, max_tokens=1024, timeout_s=None):
        self.calls += 1
        self.timeout_s = timeout_s
        outcome = self.outcomes.pop(0) if self.outcomes else '{"answer": "from gemini"}'
        if isinstance(outcome, Exception):
            raise outcome
        return outcome, False, {"eval_count": 5}

    def check(self):
        return "ok"


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def ollama(reply=None, error=None, calls=None):
    def opener(request, timeout):
        if calls is not None:
            calls.append(getattr(request, "full_url", request))
        if error is not None:
            raise error
        return io.BytesIO(json.dumps(reply or {"message": {"content": '{"answer": "from ollama"}'},
                                               "done_reason": "stop"}).encode("utf-8"))
    return opener


def provider(gemini, opener=None, mode="auto", clock=None, tmp_path=None):
    env = EnvSettings(tmp_path or NO_ENV, environ={"AI_PROVIDER": mode})
    return AIProvider(load_config().ai, env=env, gemini=gemini, opener=opener or ollama(), clock=clock or Clock())


def ask(p):
    return p.chat("test", "system", "user", {"type": "object"})


def test_env_file_and_environment_settings(tmp_path):
    (tmp_path / ".env").write_text('# comment\nAI_PROVIDER=auto\nGEMINI_API_KEY="abc 123"\nexport GEMINI_MODEL=m1 # x\n'
                                   "BROKEN LINE\n", encoding="utf-8")
    assert read_env_file(tmp_path / ".env") == {"AI_PROVIDER": "auto", "GEMINI_API_KEY": "abc 123", "GEMINI_MODEL": "m1"}
    env = EnvSettings(tmp_path, environ={"GEMINI_MODEL": "from-environment"})
    assert env.get("GEMINI_MODEL") == "from-environment" and env.get("GEMINI_API_KEY") == "abc 123"
    assert env.get("MISSING", "default") == "default" and read_env_file(tmp_path / "none.env") == {}


def test_errors_are_sorted_into_kinds_without_the_key():
    class APIError(Exception):
        def __init__(self, code, status, message):
            self.code, self.status, self.message = code, status, message

    assert classify(APIError(401, "UNAUTHENTICATED", f"API key {KEY} is invalid"), KEY).kind == "auth"
    assert KEY not in str(classify(APIError(401, "UNAUTHENTICATED", f"API key {KEY} is invalid"), KEY))
    # what the real API answered to an invalid key (2026-11-18): 400, not 401
    assert classify(APIError(400, "INVALID_ARGUMENT", "API key not valid. Please pass a valid API key.")).kind == "auth"
    assert classify(APIError(429, "RESOURCE_EXHAUSTED", "quota")).kind == "quota"
    assert classify(APIError(404, "NOT_FOUND", "model")).kind == "not_found"
    assert classify(APIError(503, "UNAVAILABLE", "busy")).kind == "unavailable"
    assert classify(APIError(400, "INVALID_ARGUMENT", "schema")).kind == "bad_request"

    class ConnectError(Exception):
        pass

    class ReadTimeout(Exception):
        pass

    assert classify(ConnectError("x")).kind == "offline" and classify(socket.gaierror()).kind == "offline"
    assert classify(ReadTimeout("x")).kind == "timeout" and classify(TimeoutError()).kind == "timeout"


def test_gemini_answers_first_and_the_local_model_is_not_asked():
    calls = []
    p = provider(FakeGemini(), ollama(calls=calls))
    r = ask(p)
    assert r.ok and r.provider == "gemini" and json.loads(r.text) == {"answer": "from gemini"} and not calls
    assert p.status == "gemini" and p.status_text == "Gemini – Connected"


def test_no_internet_falls_back_at_once_and_gemini_is_tried_again_30_s_later():
    clock = Clock()
    g = FakeGemini(ProviderError("offline"))
    p = provider(g, clock=clock)
    r = ask(p)
    assert r.ok and r.provider == "ollama" and r.fallback == "offline" and g.calls == 1
    assert p.status == "ollama" and p.status_text == "Ollama – Offline Mode"
    ask(p)
    assert g.calls == 1                                                    # not again within 30 s
    clock.t += 31
    r = ask(p)
    assert g.calls == 2 and r.provider == "gemini"


def test_a_used_up_quota_is_not_retried_for_15_minutes_and_a_refused_key_not_this_session():
    clock = Clock()
    g = FakeGemini(ProviderError("quota", "429"))
    p = provider(g, clock=clock)
    for _ in range(5):
        assert ask(p).provider == "ollama"
    clock.t += 600
    ask(p)
    assert g.calls == 1                                                   # one attempt only, then 15 min
    clock.t += 301
    ask(p)
    assert g.calls == 2
    g = FakeGemini(ProviderError("auth", "401"))
    p = provider(g, clock=clock)
    ask(p)
    clock.t += 10_000
    ask(p)
    assert g.calls == 1 and "refused" in p.chat("t", "s", "u", None).fallback.replace("auth", "refused")


def test_a_refused_request_falls_back_for_that_request_only():
    g = FakeGemini(ProviderError("bad_request"), '{"ok": 1}')
    p = provider(g)
    assert ask(p).provider == "ollama" and ask(p).provider == "gemini" and g.calls == 2


def test_when_both_fail_the_wall_is_told_why_and_nothing_is_empty():
    p = provider(FakeGemini(ProviderError("offline")), ollama(error=urllib.error.URLError("refused")))
    r = ask(p)
    assert not r.ok and not r.text and r.error.startswith("The AI is unavailable: no internet, and")
    assert "not running" in r.error and p.status == "unavailable" and p.status_text == "AI – Unavailable"


def test_the_modes_gemini_only_and_ollama_only():
    calls = []
    p = provider(FakeGemini(ProviderError("timeout")), ollama(calls=calls), mode="gemini")
    r = ask(p)
    assert not r.ok and "did not answer in time" in r.error and not calls       # Gemini only: no fallback
    g = FakeGemini()
    p = provider(g, mode="ollama")
    assert ask(p).provider == "ollama" and g.calls == 0                   # the local model only, as before


def test_without_a_key_the_local_model_answers_and_gemini_is_not_tried(tmp_path):
    p = AIProvider(load_config().ai, env=EnvSettings(tmp_path, environ={}), opener=ollama(), clock=Clock())
    assert not p.has_key and p.gemini_reason == "no_key"
    r = ask(p)
    assert r.ok and r.provider == "ollama" and r.fallback == "no_key"


def test_the_ollama_request_keeps_the_schema_the_image_and_the_options():
    seen = {}

    def opener(request, timeout):
        seen.update(json.loads(request.data.decode("utf-8")))
        return io.BytesIO(json.dumps({"message": {"content": "{}"}, "done_reason": "length"}).encode("utf-8"))

    p = provider(FakeGemini(), opener, mode="ollama")
    r = p.chat("read", "sys", "user", {"type": "object"}, png=b"png", max_tokens=99, ollama_options={"num_ctx": 8192})
    assert r.truncated and seen["format"] == {"type": "object"} and seen["messages"][1]["images"]
    assert seen["options"]["num_predict"] == 99 and seen["options"]["num_ctx"] == 8192


def test_the_key_never_appears_in_what_the_provider_reports(tmp_path):
    class Leaky(FakeGemini):
        def generate(self, *a, **k):
            raise classify(type("E", (Exception,), {"code": 401, "status": "X", "message": f"bad key {KEY}"})(), KEY)

    env = EnvSettings(tmp_path, environ={"GEMINI_API_KEY": KEY})
    p = AIProvider(load_config().ai, env=env, gemini=Leaky(), opener=ollama(error=OSError("down")), clock=Clock())
    r = ask(p)
    assert KEY not in r.error and KEY not in repr(r) and KEY not in str(dict(p.log)) and KEY not in repr(vars(p))


@pytest.mark.parametrize("value, mode", [("auto", "auto"), ("GEMINI", "gemini"), ("ollama", "ollama"), ("x", "auto")])
def test_ai_provider_values(value, mode):
    assert provider(FakeGemini(), mode=value).mode == mode


def test_private_content_goes_to_the_local_model_only_and_is_not_a_gemini_failure():
    g, calls = FakeGemini(), []
    p = provider(g, ollama(calls=calls))
    r = p.chat("summarize", "s", "u", None, private=True)
    assert r.ok and r.provider == "ollama" and r.fallback == "private" and g.calls == 0 and calls
    assert p.gemini_ready() and p.status == "gemini"                      # Gemini is still on for the rest
    assert ask(p).provider == "gemini"
    only = provider(FakeGemini(), mode="gemini")
    r = only.chat("summarize", "s", "u", None, private=True)
    assert not r.ok and "documents stay on this laptop" in r.error


@pytest.mark.parametrize("value, allowed", [("", False), ("true", True), ("1", True), ("no", False)])
def test_gemini_documents_setting(value, allowed, tmp_path):
    env = EnvSettings(tmp_path, environ={"AI_PROVIDER": "auto", "GEMINI_DOCUMENTS": value})
    assert AIProvider(load_config().ai, env=env, gemini=FakeGemini(), opener=ollama()).send_documents is allowed


def test_a_request_s_own_gemini_timeout_reaches_gemini():
    g = FakeGemini()
    p = provider(g)
    p.chat("read", "s", "u", None, cloud_timeout_s=15.0)
    assert g.timeout_s == 15.0
    ask(p)
    assert g.timeout_s is None                                            # otherwise the client's own (30 s)


def test_a_timeout_under_google_s_10_s_minimum_is_raised_to_10_s():
    """The real API refused "deadline 9s is too short. Minimum allowed deadline is 10s" (2026-11-18)."""
    pytest.importorskip("google.genai")
    from invisible_canvas.ai.gemini import GeminiClient

    seen = []

    class Models:
        def generate_content(self, model, contents, config):
            seen.append(config.http_options.timeout)
            return type("R", (), {"text": "{}", "candidates": [], "usage_metadata": None})()

    client = GeminiClient(KEY, "gemini-x", timeout_s=30.0, client=type("C", (), {"models": Models()})())
    client.generate("s", "u", None, timeout_s=5.0)
    client.generate("s", "u", None, timeout_s=15.0)
    client.generate("s", "u", None)
    assert seen == [10000, 15000, 30000]
