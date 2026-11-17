"""The cloud AIs' failures sorted into kinds the provider acts on (brain.md D93, D94): Google Gemini (`google-genai`)
and Groq (`groq`) alike.

    offline      no connection (DNS, connection refused, no network)
    timeout      no answer within the timeout (408, 504, a client timeout)
    auth         the key is missing, invalid, expired, reported as leaked, or not allowed (401, 403; Gemini's 400
                 "API key not valid")
    quota        a rate limit or a daily quota (429); `retry_after`: the seconds the AI said to wait, when it said
    not_found    the model does not exist (404)
    unavailable  the service is overloaded or failing (5xx; Groq's 498 "capacity exceeded")
    bad_request  the request was refused (400, 413), e.g. a schema the model does not take
    bad_response no usable answer came back (Groq's 422, an empty text)
    no_vision    the AI reads no images (Groq without a vision model)
    no_sdk / no_key

The key is never put in a message: errors are reduced to their kind, code and a short text with the key removed."""

from __future__ import annotations

import socket

KINDS = ("offline", "timeout", "auth", "quota", "not_found", "unavailable", "bad_request", "bad_response", "no_vision",
         "no_sdk", "no_key")


class ProviderError(Exception):
    def __init__(self, kind: str, detail: str = "", code: int | None = None, retry_after: float | None = None):
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind, self.detail, self.code, self.retry_after = kind, detail, code, retry_after


def _clean(text: str, key: str) -> str:
    text = " ".join(str(text).split())[:200]
    return text.replace(key, "[key]") if key else text


def http_code(exc: Exception) -> int | None:
    """The HTTP status: Gemini's SDK has it in `code`, Groq's in `status_code` (its `code` is a text such as
    "json_validate_failed")."""
    for name in ("code", "status_code"):
        value = getattr(exc, name, None)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 100:
            return value
    return None


def retry_after(exc: Exception) -> float | None:
    """The seconds a 429 said to wait (Groq: the `retry-after` header, "In seconds"), or None."""
    try:
        value = exc.response.headers.get("retry-after")              # type: ignore[attr-defined]
        return float(value) if value not in (None, "") else None
    except (AttributeError, TypeError, ValueError):
        return None


def classify(exc: Exception, key: str = "") -> ProviderError:
    """Any exception from an SDK or the network -> ProviderError (no key in the text)."""
    if isinstance(exc, ProviderError):
        return exc
    code = http_code(exc)
    if code is not None:
        status = str(getattr(exc, "status", "") or "")
        detail = _clean(f"{code} {status} {getattr(exc, 'message', '') or ''}", key)
        if code in (401, 403) or (code == 400 and "api key" in detail.lower()):
            # 2026-11-18, the real Gemini API: an invalid key came back as 400 INVALID_ARGUMENT "API key not valid"
            return ProviderError("auth", detail, code)
        if code == 429:
            return ProviderError("quota", detail, code, retry_after(exc))
        if code == 404:
            return ProviderError("not_found", detail, code)
        if code in (408, 504):
            return ProviderError("timeout", detail, code)
        if code == 498 or code >= 500:                 # 498: Groq's "Flex Tier Capacity Exceeded... try again later"
            return ProviderError("unavailable", detail, code)
        if code == 422:                                # Groq: "could not be followed due to ... model hallucinations"
            return ProviderError("bad_response", detail, code)
        if code == 400 and ("json_validate_failed" in detail or "failed to generate json" in detail.lower()):
            # Groq, live 2026-11-18: gpt-oss-120b's own JSON broken ("heading": C3 vs. C4 Pathways", the opening quote
            # left out) in about half the Photosynthesis lesson plans, strict mode or not: an unusable answer
            return ProviderError("bad_response", detail, code)
        return ProviderError("bad_request", detail, code)
    name = type(exc).__name__.lower()
    if "timeout" in name or isinstance(exc, (TimeoutError, socket.timeout)):
        return ProviderError("timeout", _clean(type(exc).__name__, key))
    if "connect" in name or "network" in name or isinstance(exc, (ConnectionError, socket.gaierror, OSError)):
        return ProviderError("offline", _clean(type(exc).__name__, key))
    return ProviderError("unavailable", _clean(f"{type(exc).__name__}", key))
