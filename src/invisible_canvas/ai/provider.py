"""The one place every AI request goes through (brain.md D93, the user's request 2026-11-18): Google Gemini first,
the local model (Ollama, `qwen3-vl:8b-instruct`, D52) when Gemini cannot answer.

    mode "auto"   (default) Gemini, then Ollama when Gemini fails
    mode "gemini" Gemini only (a failure is said, nothing else is tried)
    mode "ollama" the local model only (as before D93)

Failures decide when Gemini is tried again: an overloaded service 20 s, no internet 30 s, a timeout 60 s, a used-up
quota 15 min (never retried at once), a refused key or an unknown model not this session; a refused request or an
empty answer only falls back for that request. There are no retries inside a request: one Gemini attempt, then the
local model once. If both fail, `Reply.error` says why, in a sentence for the wall. `Reply.provider` says which AI
wrote the answer; `status` is what the next answer will most likely come from ("gemini", "ollama", "unavailable").
A wrong or poor answer is never a reason to switch: only a failure is.

Thread-safe (the workers of Invisible Canvas and AI Learning call it from their own threads). Nothing here writes
the key anywhere."""

from __future__ import annotations

import base64
import json
import threading
import time
import urllib.request
from collections import Counter
from dataclasses import dataclass, field

from ..config import AIConfig
from .env import EnvSettings
from .gemini import GeminiClient, ProviderError
from .local import KEEP_ALIVE, local_error_message

# 2026-11-18 live: "503 UNAVAILABLE high demand" came and went within a minute ("spikes are usually temporary"),
# while a hanging request ended in "504 DEADLINE_EXCEEDED" at its timeout: a busy model is tried again sooner
COOLDOWN_S = {"offline": 30.0, "timeout": 60.0, "unavailable": 20.0, "quota": 900.0}
OFF_FOR_SESSION = ("auth", "not_found", "no_key", "no_sdk")
STATUS_TEXT = {"gemini": "Gemini Online", "ollama": "Ollama Offline", "unavailable": "AI Unavailable"}
NAMES = {"gemini": "Gemini", "ollama": "the local AI (Ollama)"}


def gemini_reason(kind: str, model: str = "") -> str:
    return {"offline": "no internet", "timeout": "Gemini did not answer in time",
            "auth": "the Gemini API key was refused (check GEMINI_API_KEY in .env)",
            "quota": "Gemini's free quota is used up for now",
            "not_found": f"the Gemini model {model or ''} was not found (check GEMINI_MODEL)",
            "unavailable": "Gemini is busy or down", "bad_request": "Gemini refused the request",
            "bad_response": "Gemini's answer was empty", "no_key": "no Gemini API key (GEMINI_API_KEY in .env)",
            "no_sdk": "the google-genai package is not installed", "off": "Gemini is switched off",
            "private": "documents stay on this laptop (GEMINI_DOCUMENTS in .env lets Gemini read them)"}.get(kind, kind)


@dataclass
class Reply:
    ok: bool
    text: str = ""
    truncated: bool = False
    provider: str = ""                 # "gemini" | "ollama" (who wrote it)
    error: str = ""
    latency_s: float = 0.0
    usage: dict = field(default_factory=dict)
    fallback: str = ""                 # why Gemini did not answer (its kind), when the local model did


class AIProvider:
    def __init__(self, cfg: AIConfig, env: EnvSettings | None = None, gemini=None, opener=urllib.request.urlopen,
                 clock=time.monotonic, root=None):
        if env is None:
            env = EnvSettings(root if root is not None else ".")
        self.cfg = cfg
        mode = (env.get("AI_PROVIDER", cfg.provider) or "auto").strip().lower()
        self.mode = mode if mode in ("auto", "gemini", "ollama") else "auto"
        self.ollama_model = env.get("OLLAMA_MODEL", cfg.local_model) or cfg.local_model
        self.ollama_url = (env.get("OLLAMA_BASE_URL", cfg.local_url) or cfg.local_url).rstrip("/")
        self.gemini_model = env.get("GEMINI_MODEL", cfg.gemini_model) or cfg.gemini_model
        documents = (env.get("GEMINI_DOCUMENTS", "") or "").strip().lower()
        self.send_documents = documents in ("1", "true", "yes", "on") if documents else bool(cfg.gemini_documents)
        key = env.get("GEMINI_API_KEY", "").strip()
        self.has_key = bool(key)
        self.gemini = gemini if gemini is not None else GeminiClient(key, self.gemini_model, cfg.gemini_timeout_s,
                                                                     cfg.gemini_thinking)
        del key                                          # kept only inside the client
        self._open, self._clock = opener, clock
        self._lock = threading.Lock()
        self._off = "" if (gemini is not None or self.has_key or self.mode == "ollama") else "no_key"
        self._until, self._why = 0.0, self._off
        self.ollama_ok: bool | None = None               # None: not known yet
        self.last = ""                                   # who answered last
        self.log: Counter = Counter()

    # -- state ---------------------------------------------------------------------------------------------------

    def gemini_ready(self) -> bool:
        with self._lock:
            return self.mode != "ollama" and not self._off and self._clock() >= self._until

    @property
    def gemini_reason(self) -> str:
        """Why Gemini is not used now ('' when it is)."""
        with self._lock:
            if self.mode == "ollama":
                return "off"
            if self._off:
                return self._off
            return self._why if self._clock() < self._until else ""

    @property
    def status(self) -> str:
        if self.gemini_ready():
            return "gemini"
        if self.mode != "gemini" and self.ollama_ok is not False:
            return "ollama"
        return "unavailable"

    @property
    def status_text(self) -> str:
        return STATUS_TEXT[self.status]

    def _failed(self, e: ProviderError) -> None:
        with self._lock:
            self.log[f"gemini:{e.kind}"] += 1
            if e.kind in OFF_FOR_SESSION:
                self._off = e.kind
            elif e.kind in COOLDOWN_S:
                self._until, self._why = self._clock() + COOLDOWN_S[e.kind], e.kind

    def probe(self) -> dict:
        """Check both, without generating anything (the key and the model; Ollama's model list). For a status
        before the first question; run it in a background thread."""
        result = {}
        if self.mode != "ollama" and not self._off:
            kind = self.gemini.check()
            result["gemini"] = kind
            if kind != "ok":
                self._failed(ProviderError(kind))
        if self.mode != "gemini":
            try:
                with self._open(self.ollama_url + "/api/tags", timeout=3.0) as r:
                    names = [m.get("name", "") for m in json.loads(r.read().decode("utf-8")).get("models", [])]
                self.ollama_ok = self.ollama_model in names
            except Exception:
                self.ollama_ok = False
            result["ollama"] = self.ollama_ok
        return result

    # -- one request ---------------------------------------------------------------------------------------------

    def chat(self, kind: str, system: str, user: str, schema: dict | None, png: bytes | None = None,
             max_tokens: int = 1024, ollama_options: dict | None = None, timeout_s: float | None = None,
             gemini_timeout_s: float | None = None, private: bool = False) -> Reply:
        """One JSON answer: Gemini, then (mode "auto") the local model. `kind` only labels the request. `private`:
        content that stays on this laptop (a document's page): the local model only, not a Gemini failure."""
        fallback = ""
        if self.mode != "ollama":
            if private:
                fallback = "private"
                self.log[f"private:{kind}"] += 1
            elif self.gemini_ready():
                t0 = time.perf_counter()
                try:
                    text, cut, usage = self.gemini.generate(system, user, schema, png, max_tokens,
                                                            **({"timeout_s": gemini_timeout_s} if gemini_timeout_s else {}))
                    self.last = "gemini"
                    self.log[f"gemini:ok:{kind}"] += 1
                    return Reply(True, text, cut, "gemini", latency_s=time.perf_counter() - t0, usage=usage)
                except ProviderError as e:
                    self._failed(e)
                    fallback = e.kind
            else:
                fallback = self.gemini_reason or "off"
            if self.mode == "gemini":
                return Reply(False, error=f"Gemini could not answer: {gemini_reason(fallback, self.gemini_model)}.",
                             fallback=fallback)
        t0 = time.perf_counter()
        try:
            data = self._ollama(system, user, schema, png, max_tokens, ollama_options, timeout_s)
        except Exception as e:                           # every failure ends as a sentence, never in the loop
            self.ollama_ok = False
            self.log[f"ollama:failed:{kind}"] += 1
            local = local_error_message(e, self.cfg)
            why = f"{gemini_reason(fallback, self.gemini_model)}, and {local[0].lower()}{local[1:]}" if fallback else local
            return Reply(False, error=f"The AI is unavailable: {why}", latency_s=time.perf_counter() - t0,
                         fallback=fallback)
        self.ollama_ok, self.last = True, "ollama"
        self.log[f"ollama:ok:{kind}"] += 1
        usage = {k: data[k] for k in ("prompt_eval_count", "eval_count") if k in data}
        return Reply(True, (data.get("message") or {}).get("content") or "", data.get("done_reason") == "length",
                     "ollama", latency_s=time.perf_counter() - t0, usage=usage, fallback=fallback)

    def _ollama(self, system, user, schema, png, max_tokens, options, timeout_s) -> dict:
        message = {"role": "user", "content": user}
        if png is not None:
            message["images"] = [base64.standard_b64encode(png).decode("ascii")]
        body = {"model": self.ollama_model, "stream": False, "keep_alive": KEEP_ALIVE,
                "options": {"temperature": 0, "num_predict": max_tokens, **(options or {})},
                "messages": [{"role": "system", "content": system}, message]}
        if schema:
            body["format"] = schema
        request = urllib.request.Request(self.ollama_url + "/api/chat", data=json.dumps(body).encode("utf-8"),
                                         headers={"Content-Type": "application/json"}, method="POST")
        with self._open(request, timeout=timeout_s or self.cfg.timeout_s) as response:
            return json.loads(response.read().decode("utf-8"))

    def warm_up(self) -> bool:
        """Load the local model now (best effort): it is the fallback, and the first local answer then comes fast."""
        if self.mode == "gemini":
            return True
        try:
            body = json.dumps({"model": self.ollama_model, "keep_alive": KEEP_ALIVE}).encode("utf-8")
            request = urllib.request.Request(self.ollama_url + "/api/generate", data=body,
                                             headers={"Content-Type": "application/json"}, method="POST")
            with self._open(request, timeout=self.cfg.timeout_s):
                self.ollama_ok = True
                return True
        except Exception:
            self.ollama_ok = False
            return False


_shared: dict = {}


def shared_provider(cfg: AIConfig, root) -> AIProvider:
    """One provider per process (Invisible Canvas and AI Learning share what they learnt, e.g. a used-up quota)."""
    key = (id(cfg), str(root))
    if key not in _shared:
        _shared.clear()
        _shared[key] = AIProvider(cfg, root=root)
    return _shared[key]
