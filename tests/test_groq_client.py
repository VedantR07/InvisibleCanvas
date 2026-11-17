"""D94: the Groq client (`ai/groq_client.py`) with a stand-in for the SDK's client: the request it builds (strict
JSON schemas, images only to a vision model, the reasoning effort, the timeout), the answer it returns, and Groq's
real SDK exceptions sorted into the provider's kinds without the key. No network."""

import json
from types import SimpleNamespace

import pytest

from invisible_canvas.ai.errors import ProviderError, classify
from invisible_canvas.ai.groq_client import GroqClient, strict_schema

groq = pytest.importorskip("groq")
httpx = pytest.importorskip("httpx")

KEY = "gsk_TESTKEY_9876543210"
ORIGINAL_SDK = GroqClient._sdk                           # before conftest.py guards it
SCHEMA = {"type": "object", "properties": {
    "title": {"type": "string", "maxLength": 80},
    "items": {"type": "array", "maxItems": 3, "items": {"type": "object", "properties": {"a": {"type": "string"}},
                                                         "required": ["a"]}}},
    "required": ["title", "items"]}
REQUEST = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")


def status_error(cls, code, message="error", headers=None):
    return cls(message, response=httpx.Response(code, headers=headers or {}, request=REQUEST), body=None)


class SDK:
    """The SDK client's stand-in: records `chat.completions.create` and `models.retrieve`."""

    def __init__(self, content='{"title": "x", "items": []}', finish="stop", error=None):
        self.requests, self.content, self.finish, self.error = [], content, finish, error
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
        self.models = SimpleNamespace(list=self._list)

    def _create(self, **request):
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        message = SimpleNamespace(content=self.content)
        return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason=self.finish)],
                               usage=SimpleNamespace(prompt_tokens=700, completion_tokens=300))

    def _list(self):
        if self.error is not None:
            raise self.error
        return SimpleNamespace(data=[SimpleNamespace(id=i) for i in ("openai/gpt-oss-120b", "qwen/qwen3.8-27b")])


def test_strict_schema_closes_every_object_and_keeps_the_limits():
    strict = strict_schema(SCHEMA)
    assert strict["additionalProperties"] is False and strict["required"] == ["title", "items"]
    inner = strict["properties"]["items"]["items"]
    assert inner["additionalProperties"] is False and inner["required"] == ["a"]
    assert strict["properties"]["title"]["maxLength"] == 80 and strict["properties"]["items"]["maxItems"] == 3
    assert "additionalProperties" not in SCHEMA                          # the app's schema is not changed


def test_a_text_request_strict_json_reasoning_and_a_timeout_per_request():
    sdk = SDK()
    client = GroqClient(KEY, "openai/gpt-oss-120b", timeout_s=20.0, reasoning="low", client=sdk)
    text, cut, usage = client.generate("the system", "the task", SCHEMA, None, 800, timeout_s=15.0)
    r = sdk.requests[0]
    assert json.loads(text) == {"title": "x", "items": []} and not cut
    assert usage == {"prompt_eval_count": 700, "eval_count": 300}
    assert r["model"] == "openai/gpt-oss-120b" and r["max_completion_tokens"] == 800 and r["timeout"] == 15.0
    assert r["reasoning_effort"] == "low"
    assert r["messages"] == [{"role": "system", "content": "the system"}, {"role": "user", "content": "the task"}]
    fmt = r["response_format"]
    assert fmt["type"] == "json_schema" and fmt["json_schema"]["strict"] is True
    assert fmt["json_schema"]["schema"] == strict_schema(SCHEMA)
    client.generate("s", "u", SCHEMA)
    assert sdk.requests[1]["timeout"] == 20.0                             # otherwise the client's own


def test_an_image_goes_only_to_a_vision_model_as_a_data_url_without_strict_mode():
    plain = GroqClient(KEY, "openai/gpt-oss-120b")                        # no SDK client: it must not be touched
    assert not plain.reads_images
    with pytest.raises(ProviderError) as e:
        plain.generate("s", "u", SCHEMA, b"\x89PNG")
    assert e.value.kind == "no_vision"
    sdk = SDK()
    seeing = GroqClient(KEY, "openai/gpt-oss-120b", vision_model="qwen/qwen3.8-27b", client=sdk)
    assert seeing.reads_images
    seeing.generate("s", "read the board", SCHEMA, b"\x89PNG")
    r = sdk.requests[0]
    assert r["model"] == "qwen/qwen3.8-27b" and r["response_format"]["json_schema"]["strict"] is False
    text, image = r["messages"][1]["content"]
    assert text == {"type": "text", "text": "read the board"}
    assert image["type"] == "image_url" and image["image_url"]["url"].startswith("data:image/png;base64,")


def test_a_cut_off_answer_and_an_empty_one():
    assert GroqClient(KEY, "m", client=SDK(finish="length")).generate("s", "u", None)[1] is True
    with pytest.raises(ProviderError) as e:
        GroqClient(KEY, "m", client=SDK(content="  ")).generate("s", "u", None)
    assert e.value.kind == "bad_response"


def test_groq_s_real_exceptions_are_sorted_into_kinds_without_the_key():
    cases = [(status_error(groq.RateLimitError, 429, "Rate limit reached", {"retry-after": "7"}), "quota"),
             (status_error(groq.AuthenticationError, 401, f"Invalid API Key {KEY}"), "auth"),
             (status_error(groq.PermissionDeniedError, 403), "auth"),
             (status_error(groq.NotFoundError, 404, "The model does not exist"), "not_found"),
             (status_error(groq.BadRequestError, 400, "Error code: 400 - {'error': {'message': 'Failed to generate "
                                                      "JSON. Please adjust your prompt.', 'code': 'json_validate_failed'}}"),
              "bad_response"),                           # live: the model's own JSON broken
             (status_error(groq.BadRequestError, 400, "invalid JSON schema for response_format"), "bad_request"),
             (status_error(groq.APIStatusError, 413, "Request Entity Too Large"), "bad_request"),
             (status_error(groq.UnprocessableEntityError, 422), "bad_response"),
             (status_error(groq.APIStatusError, 498, "Flex Tier Capacity Exceeded"), "unavailable"),
             (status_error(groq.InternalServerError, 503), "unavailable"),
             (groq.APITimeoutError(request=REQUEST), "timeout"),
             (groq.APIConnectionError(request=REQUEST), "offline")]
    for exc, kind in cases:
        e = classify(exc, KEY)
        assert e.kind == kind, (type(exc).__name__, e.kind)
        assert KEY not in str(e) and KEY not in e.detail
    assert classify(cases[0][0], KEY).retry_after == 7.0 and classify(cases[1][0], KEY).retry_after is None


def test_a_failure_in_the_sdk_comes_out_as_a_provider_error_and_check_says_its_kind():
    sdk = SDK(error=status_error(groq.RateLimitError, 429, "tokens per minute", {"retry-after": "12.5"}))
    with pytest.raises(ProviderError) as e:
        GroqClient(KEY, "m", client=sdk).generate("s", "u", None)
    assert e.value.kind == "quota" and e.value.retry_after == 12.5
    assert GroqClient(KEY, "m", client=SDK(error=status_error(groq.AuthenticationError, 401))).check() == "auth"
    assert GroqClient("", "m").check() == "no_key"


def test_check_finds_a_model_with_a_slash_in_the_model_list():
    """Live 2026-11-18: models.retrieve("openai/gpt-oss-120b") came back 404 (the slash sent as %2F)."""
    assert GroqClient(KEY, "openai/gpt-oss-120b", client=SDK()).check() == "ok"
    assert GroqClient(KEY, "openai/gpt-oss-120b", "qwen/qwen3.8-27b", client=SDK()).check() == "ok"
    assert GroqClient(KEY, "openai/gpt-oss-120b", "gone/model", client=SDK()).check() == "not_found"
    assert GroqClient(KEY, "no-such-model", client=SDK()).check() == "not_found"


def test_the_real_sdk_client_is_built_with_no_retries_and_the_timeout(monkeypatch):
    built = {}

    class FakeGroq:
        def __init__(self, **kwargs):
            built.update(kwargs)

    monkeypatch.setattr(groq, "Groq", FakeGroq)
    ORIGINAL_SDK(GroqClient(KEY, "m", timeout_s=20.0))
    assert built == {"api_key": KEY, "timeout": 20.0, "max_retries": 0}
