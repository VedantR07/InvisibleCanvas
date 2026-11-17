"""Google Gemini through its official Python SDK (`google-genai`; brain.md D93). Blocking: run it in a worker thread.

`GeminiClient.generate(system, user, schema, png, max_tokens)` asks for a JSON answer that follows `schema` (the
same schemas as the local model's) and returns its text; an image (PNG) can go with it (Gemini Flash reads images).
Every failure is raised as `ProviderError` with a kind the provider acts on:

    offline      no connection (DNS, connection refused, no network)
    timeout      no answer within the timeout
    auth         the key is missing, invalid, expired, reported as leaked, or the project is not allowed (401, 403)
    quota        a rate limit or the daily quota (429)
    not_found    the model does not exist (404)
    unavailable  the service is overloaded or failing (5xx)
    bad_request  the request was refused (400), e.g. a schema the model does not take
    bad_response no usable text came back
    no_sdk / no_key

Retries are left to the provider (one attempt here: the SDK's own retries would hold a worker for up to a minute on
an exhausted quota). The key is never put in a message: errors are reduced to their kind, code and a short text with
the key removed."""

from __future__ import annotations

import socket
import time

# 2026-11-18, the real API: "400 INVALID_ARGUMENT Manually set deadline 9s is too short. Minimum allowed deadline is
# 10s." (the SDK's timeout is sent to Google as the request's deadline)
MIN_TIMEOUT_S = 10.0

KINDS = ("offline", "timeout", "auth", "quota", "not_found", "unavailable", "bad_request", "bad_response", "no_sdk",
         "no_key")


class ProviderError(Exception):
    def __init__(self, kind: str, detail: str = "", code: int | None = None):
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind, self.detail, self.code = kind, detail, code


def _clean(text: str, key: str) -> str:
    text = " ".join(str(text).split())[:200]
    return text.replace(key, "[key]") if key else text


def classify(exc: Exception, key: str = "") -> ProviderError:
    """Any exception from the SDK or the network -> ProviderError (no key in the text)."""
    if isinstance(exc, ProviderError):
        return exc
    code = getattr(exc, "code", None)
    if isinstance(code, int) and code >= 100:
        status = str(getattr(exc, "status", "") or "")
        detail = _clean(f"{code} {status} {getattr(exc, 'message', '') or ''}", key)
        if code in (401, 403) or (code == 400 and "api key" in detail.lower()):
            # 2026-11-18, the real API: an invalid key came back as 400 INVALID_ARGUMENT "API key not valid", not 401
            return ProviderError("auth", detail, code)
        if code == 429:
            return ProviderError("quota", detail, code)
        if code == 404:
            return ProviderError("not_found", detail, code)
        if code in (408, 504):
            return ProviderError("timeout", detail, code)
        if code >= 500:
            return ProviderError("unavailable", detail, code)
        return ProviderError("bad_request", detail, code)
    name = type(exc).__name__.lower()
    if "timeout" in name or isinstance(exc, (TimeoutError, socket.timeout)):
        return ProviderError("timeout", _clean(type(exc).__name__, key))
    if "connect" in name or "network" in name or isinstance(exc, (ConnectionError, socket.gaierror, OSError)):
        return ProviderError("offline", _clean(type(exc).__name__, key))
    return ProviderError("unavailable", _clean(f"{type(exc).__name__}", key))


class GeminiClient:
    def __init__(self, api_key: str, model: str, timeout_s: float = 30.0, thinking: str = "low", base_url: str = "",
                 client=None):
        self.api_key, self.model, self.timeout_s, self.thinking, self.base_url = api_key, model, timeout_s, thinking, \
            base_url
        self._client = client

    def _sdk(self):
        if self._client is not None:
            return self._client
        if not self.api_key:
            raise ProviderError("no_key", "GEMINI_API_KEY is not set")
        try:
            from google import genai
            from google.genai import types
        except ImportError as e:
            raise ProviderError("no_sdk", "the google-genai package is not installed") from e
        options = types.HttpOptions(timeout=int(max(self.timeout_s, MIN_TIMEOUT_S) * 1000),
                                    retry_options=types.HttpRetryOptions(attempts=1),
                                    **({"base_url": self.base_url} if self.base_url else {}))
        self._client = genai.Client(api_key=self.api_key, http_options=options)
        return self._client

    def generate(self, system: str, user: str, schema: dict | None, png: bytes | None = None,
                 max_tokens: int = 1024, timeout_s: float | None = None) -> tuple[str, bool, dict]:
        """(the answer's text, cut off at the token cap, usage); raises ProviderError. `timeout_s`: this request's
        own limit (a hanging model hands over to the local one sooner)."""
        client = self._sdk()
        try:
            from google.genai import types
            parts = ([types.Part.from_bytes(data=png, mime_type="image/png")] if png is not None else []) + [user]
            config = types.GenerateContentConfig(
                http_options=types.HttpOptions(timeout=int(max(timeout_s or self.timeout_s, MIN_TIMEOUT_S) * 1000),
                                               retry_options=types.HttpRetryOptions(attempts=1)),
                system_instruction=system, max_output_tokens=max_tokens,
                thinking_config=types.ThinkingConfig(thinking_level=self.thinking.upper()),
                **({"response_mime_type": "application/json", "response_json_schema": schema} if schema else {}))
            response = client.models.generate_content(model=self.model, contents=parts, config=config)
        except Exception as e:                           # SDK, HTTP and network errors alike
            raise classify(e, self.api_key) from None
        text = getattr(response, "text", None)
        if not text:
            raise ProviderError("bad_response", "no text in the answer")
        finish = ""
        try:
            finish = str(response.candidates[0].finish_reason or "")
        except (AttributeError, IndexError, TypeError):
            pass
        usage = {}
        meta = getattr(response, "usage_metadata", None)
        if meta is not None:
            usage = {"prompt_eval_count": getattr(meta, "prompt_token_count", None),
                     "eval_count": getattr(meta, "candidates_token_count", None)}
        return text, "MAX_TOKENS" in finish.upper(), usage

    def check(self) -> str:
        """'ok', or the ProviderError kind: the key and the model checked without generating anything."""
        try:
            self._sdk().models.get(model=self.model)
            return "ok"
        except Exception as e:
            return classify(e, self.api_key).kind


def now() -> float:
    return time.monotonic()
