"""D93, D94: no test may reach a cloud AI (Google Gemini, Groq: the network, the user's quota), even when the
project's .env holds the keys: every test runs with AI_PROVIDER=ollama unless it builds its own provider settings,
and a cloud client that would open a real connection fails the test at once (a test hands in its own stand-in).
D96: no test reads or writes the user's own settings (`data/settings.json`): each test has its own file, and
the apps' theme is light and the hold time 1 s again after every test (a test that changes them does not change
the next)."""

import pytest

from invisible_canvas.ai.gemini import GeminiClient
from invisible_canvas.ai.groq_client import GroqClient
from invisible_canvas.canvas import render as canvas_render
from invisible_canvas.canvas import toolbar as canvas_toolbar
from invisible_canvas.learning import theme as learning_theme
from invisible_canvas.settings import store


def _guarded(original):
    def _sdk(self):
        if self._client is None and self.api_key:
            pytest.fail("a test reached a cloud AI with a real key (the network, the user's quota)")
        return original(self)
    return _sdk


@pytest.fixture(autouse=True)
def _local_ai_only(monkeypatch, tmp_path):
    monkeypatch.setenv("AI_PROVIDER", "ollama")
    monkeypatch.setenv(store.ENV, str(tmp_path / "settings.json"))
    monkeypatch.setattr(GeminiClient, "_sdk", _guarded(GeminiClient._sdk))
    monkeypatch.setattr(GroqClient, "_sdk", _guarded(GroqClient._sdk))
    yield
    learning_theme.use("light")
    canvas_render.use_theme("light")
    canvas_toolbar.set_dwell(1.0)                      # D96: Settings' hold time back to its default
