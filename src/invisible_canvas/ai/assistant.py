"""Invisible Canvas's AI panel through the provider (brain.md D93, D94): Gemini first, then Groq (which reads no
images unless a vision model is set, so the panel's selections go from Gemini to the local model), then the local
model. The request is exactly the local one (`local.build_local_request`: the system prompt with the teacher's
facts, the action's task, the image of the selection or of the document page, the JSON schema and the token cap),
so the local model's answers are unchanged, and Gemini gets the same; the answer is read as the local one's
(`local.parse_local_response`). `AIAnswer.provider` says who wrote it (shown in the panel's title).

An opened document's page is not sent to Google unless the settings allow it (`gemini_documents`,
GEMINI_DOCUMENTS in .env): the master prompt's "Do not silently send user documents to cloud services"."""

from __future__ import annotations

import time

from ..config import AIConfig
from .client import AIAnswer, is_document
from .local import build_local_request, parse_local_response
from .provider import AIProvider


class ProviderAssistant:
    """`ask(action, png, context)` -> AIAnswer. Blocking: the AI worker's thread runs it (as LocalAssistant's)."""

    def __init__(self, cfg: AIConfig, provider: AIProvider):
        self.cfg, self.provider = cfg, provider

    def warm_up(self) -> bool:
        ok = self.provider.warm_up()
        self.provider.probe()
        return ok

    def ask(self, action: str, png: bytes, context: dict | None = None) -> AIAnswer:
        t0 = time.perf_counter()
        body = build_local_request(self.cfg, action, png, context)
        system, user = body["messages"][0]["content"], body["messages"][1]["content"]
        private = is_document(context) and not self.provider.send_documents
        r = self.provider.chat(action, system, user, body["format"], png, body["options"]["num_predict"],
                               cloud_timeout_s=20.0, private=private)
        if not r.ok:
            answer = AIAnswer(action=action, ok=False, error=r.error)
        else:
            model = {"gemini": self.provider.gemini_model, "groq": self.provider.groq_model}.get(
                r.provider, self.provider.ollama_model)
            answer = parse_local_response(action, {"message": {"content": r.text}, "model": model,
                                                   "done_reason": "length" if r.truncated else "stop", **r.usage})
        answer.provider = r.provider
        answer.latency_s = time.perf_counter() - t0
        return answer
