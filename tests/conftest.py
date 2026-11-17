"""D93: no test may reach Google Gemini (the network, the user's quota), even when the project's .env holds a key:
every test runs with AI_PROVIDER=ollama unless it builds its own provider settings."""

import pytest


@pytest.fixture(autouse=True)
def _local_ai_only(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "ollama")
