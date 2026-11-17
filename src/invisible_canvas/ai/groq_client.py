"""Groq through its official Python SDK (`groq`; brain.md D94): the second cloud AI, asked when Gemini cannot answer.
Blocking: run it in a worker thread.

`GroqClient.generate(system, user, schema, png, max_tokens, timeout_s)` -> (the answer's text, cut off at the token
cap, usage): the same contract as `GeminiClient`. Every failure is raised as `ProviderError` (`ai/errors.py`: Groq's
status codes, a 429's retry-after in seconds).

Live 2026-11-18 with the user's key (the free plan: "x-ratelimit-limit-tokens: 8000" a minute, 1,000 requests a day):
- `openai/gpt-oss-120b` (production, a reasoning model, text only): AI Learning's core card 1.0 s, practice 2.0 s,
  valid JSON in strict mode once every object has `additionalProperties: false` and all its fields required
  (`strict_schema`; the schemas as they are were refused: "`additionalProperties:false` must be set on every object").
- `qwen/qwen3.8-27b` (a preview model, the only one reading images): the board read in 0.6 s, but strict JSON failed
  ("json_validate_failed") and an explain doubled the text. The user's choice (2026-11-18): images do not go to Groq
  unless a vision model is set (`GROQ_VISION_MODEL`), and then without strict mode.
One attempt (no SDK retries: the provider decides what comes next) and a timeout per request. The key is never put
in a message."""

from __future__ import annotations

import base64

from .errors import ProviderError, classify


def strict_schema(schema):
    """A copy of `schema` that Groq's strict mode takes: every object closed (`additionalProperties: false`) with all
    its fields required (the app's schemas already require them; the limits such as maxLength stay)."""
    if isinstance(schema, dict):
        out = {k: strict_schema(v) for k, v in schema.items()}
        if out.get("type") == "object" and isinstance(out.get("properties"), dict):
            out["additionalProperties"] = False
            out["required"] = list(out["properties"])
        return out
    if isinstance(schema, list):
        return [strict_schema(v) for v in schema]
    return schema


class GroqClient:
    def __init__(self, api_key: str, model: str, vision_model: str = "", timeout_s: float = 20.0,
                 reasoning: str = "low", base_url: str = "", client=None):
        self.api_key, self.model, self.vision_model = api_key, model, vision_model
        self.timeout_s, self.reasoning, self.base_url = timeout_s, reasoning, base_url
        self._client = client

    @property
    def reads_images(self) -> bool:
        return bool(self.vision_model)

    def _sdk(self):
        if self._client is not None:
            return self._client
        if not self.api_key:
            raise ProviderError("no_key", "GROQ_API_KEY is not set")
        try:
            import groq
        except ImportError as e:
            raise ProviderError("no_sdk", "the groq package is not installed") from e
        self._client = groq.Groq(api_key=self.api_key, timeout=self.timeout_s, max_retries=0,
                                 **({"base_url": self.base_url} if self.base_url else {}))
        return self._client

    def generate(self, system: str, user: str, schema: dict | None, png: bytes | None = None,
                 max_tokens: int = 1024, timeout_s: float | None = None) -> tuple[str, bool, dict]:
        """(the answer's text, cut off at the token cap, usage); raises ProviderError."""
        image = png is not None
        model = self.vision_model if image else self.model
        if image and not model:
            raise ProviderError("no_vision", "no Groq vision model is set (GROQ_VISION_MODEL)")
        client = self._sdk()
        content: str | list = user
        if image:
            url = "data:image/png;base64," + base64.standard_b64encode(png).decode("ascii")
            content = [{"type": "text", "text": user}, {"type": "image_url", "image_url": {"url": url}}]
        request = {"model": model, "max_completion_tokens": max_tokens, "timeout": timeout_s or self.timeout_s,
                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}]}
        if self.reasoning:
            request["reasoning_effort"] = self.reasoning
        if schema:
            strict = not image                         # strict JSON failed on the vision model (see above)
            request["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "answer", "schema": strict_schema(schema) if strict else schema, "strict": strict}}
        try:
            response = client.chat.completions.create(**request)
        except Exception as e:                           # SDK, HTTP and network errors alike
            raise classify(e, self.api_key) from None
        try:
            choice = response.choices[0]
            text, finish = choice.message.content or "", str(choice.finish_reason or "")
        except (AttributeError, IndexError, TypeError):
            text, finish = "", ""
        if not text.strip():
            raise ProviderError("bad_response", "no text in the answer")
        usage = {}
        meta = getattr(response, "usage", None)
        if meta is not None:
            usage = {"prompt_eval_count": getattr(meta, "prompt_tokens", None),
                     "eval_count": getattr(meta, "completion_tokens", None)}
        return text, finish == "length", usage

    def check(self) -> str:
        """'ok', or the ProviderError kind: the key and the models checked without generating anything. From the
        model list: live 2026-11-18 `models.retrieve("openai/gpt-oss-120b")` came back 404 ("The model
        `openai%2Fgpt-oss-120b` does not exist": the SDK encodes the slash, Groq does not decode it)."""
        try:
            ids = {m.id for m in self._sdk().models.list().data}
        except Exception as e:
            return classify(e, self.api_key).kind
        return "ok" if all(m in ids for m in (self.model, self.vision_model) if m) else "not_found"
