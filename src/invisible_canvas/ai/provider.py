"""The one place every AI request goes through (brain.md D93, D94; the user's requests 2026-11-18): Google Gemini
first, then Groq, then the local model (Ollama, `qwen3-vl:8b-instruct`, D52).

    mode "auto"   (default) Gemini, then Groq, then Ollama: each only when the one before cannot answer
    mode "gemini" Gemini only; mode "groq" Groq only (a failure is said, nothing else is tried)
    mode "ollama" the local model only (as before D93)

Each cloud AI has its own pause after a failure: overloaded 20 s, no internet 30 s, a timeout 60 s, a used-up quota
as long as the AI's retry-after said (else 15 min), a refused key or an unknown model the rest of the session; a
refused request or an unusable answer only moves on for that request. There are no retries inside a request: each AI
once, in order. Groq reads no images unless a vision model is set (`GROQ_VISION_MODEL`; the user's choice
2026-11-18): an image goes from Gemini to the local model. Private content (an opened document's page) goes to the
local model only. Every AI gets the same request (the system prompt, the task with its context, the image, the JSON
schema, the token cap), each in its own format: nothing is lost on a switch. If all fail, `Reply.error` says why, in
a sentence for the wall. `Reply.provider` says which AI wrote the answer and `Reply.skipped` which did not and why;
`status` is what the next answer will most likely come from. A wrong or poor answer is never a reason to switch:
only a failure is.

Thread-safe (the workers of Invisible Canvas and AI Learning call it from their own threads). Nothing here writes a
key anywhere."""

from __future__ import annotations

import base64
import json
import threading
import time
import urllib.request
from collections import Counter, deque
from dataclasses import dataclass, field

from ..config import AIConfig
from .env import EnvSettings
from .errors import ProviderError
from .gemini import GeminiClient
from .groq_client import GroqClient
from .local import KEEP_ALIVE, local_error_message

# 2026-11-18 live: "503 UNAVAILABLE high demand" came and went within a minute ("spikes are usually temporary"),
# while a hanging request ended in "504 DEADLINE_EXCEEDED" at its timeout: a busy model is tried again sooner
COOLDOWN_S = {"offline": 30.0, "timeout": 60.0, "unavailable": 20.0, "quota": 900.0}
QUOTA_WAIT_S = (5.0, 86400.0)          # a retry-after is kept within these (Groq's per-minute limits: a few seconds)
OFF_FOR_SESSION = ("auth", "not_found", "no_key", "no_sdk")
CLOUDS = ("gemini", "groq")            # the order they are asked in
MODES = ("auto", "gemini", "groq", "ollama")
STATUS_TEXT = {"gemini": "Gemini – Connected", "groq": "Groq – Active", "ollama": "Ollama – Offline Mode",
               "unavailable": "AI – Unavailable"}                      # the user's wording (D94)
NAMES = {"gemini": "Gemini", "groq": "Groq", "ollama": "the local AI (Ollama)"}
_SETTING = {"gemini": "GEMINI", "groq": "GROQ"}
_PACKAGE = {"gemini": "google-genai", "groq": "groq"}


def cloud_reason(name: str, kind: str, model: str = "") -> str:
    """Why a cloud AI did not answer, as a few words for the wall."""
    n, env = NAMES.get(name, name), _SETTING.get(name, name.upper())
    return {"offline": "no internet", "timeout": f"{n} did not answer in time",
            "auth": f"the {n} API key was refused (check {env}_API_KEY in .env)",
            "quota": f"{n}'s free quota is used up for now",
            "not_found": " ".join(f"the {n} model {model} was not found (check {env}_MODEL)".split()),
            "unavailable": f"{n} is busy or down", "bad_request": f"{n} refused the request",
            "bad_response": f"{n}'s answer was empty or unreadable", "no_key": f"no {n} API key ({env}_API_KEY in .env)",
            "no_sdk": f"the {_PACKAGE.get(name, name)} package is not installed", "off": f"{n} is switched off",
            "no_vision": f"{n} reads no images",
            "private": "documents stay on this laptop (GEMINI_DOCUMENTS in .env lets the cloud AI read them)",
            }.get(kind, kind)


def gemini_reason(kind: str, model: str = "") -> str:
    return cloud_reason("gemini", kind, model)


def why_text(skipped) -> str:
    """Why the cloud AIs did not answer, for the wall: each reason once ("no internet" once for both); a later AI
    without a key is left out (it was never set up)."""
    out: list[str] = []
    for i, (name, kind) in enumerate(skipped):
        if kind == "off" or (i > 0 and kind == "no_key"):
            continue
        text = cloud_reason(name, kind)
        if text not in out:
            out.append(text)
    return "; ".join(out)


@dataclass
class Reply:
    ok: bool
    text: str = ""
    truncated: bool = False
    provider: str = ""                 # "gemini" | "groq" | "ollama" (who wrote it)
    error: str = ""
    latency_s: float = 0.0
    usage: dict = field(default_factory=dict)
    fallback: str = ""                 # why the first cloud AI (Gemini) did not answer, when another did
    skipped: tuple = ()                # ((name, kind), ...): every cloud AI that did not answer, in order


class _Cloud:
    """One cloud AI and its pause (guarded by the provider's lock)."""

    def __init__(self, name: str, client, off: str = ""):
        self.name, self.client, self.off = name, client, off
        self.until, self.why = 0.0, off


class AIProvider:
    def __init__(self, cfg: AIConfig, env: EnvSettings | None = None, gemini=None, groq=None,
                 opener=urllib.request.urlopen, clock=time.monotonic, root=None, settings=None):
        if env is None:
            env = EnvSettings(root if root is not None else ".")
        self.cfg = cfg
        mode = (env.get("AI_PROVIDER", cfg.provider) or "auto").strip().lower()
        self.mode = mode if mode in MODES else "auto"
        if settings is not None and getattr(settings, "ai_provider", "") in MODES:     # D96: chosen in Settings
            self.mode = settings.ai_provider
        self.ollama_model = env.get("OLLAMA_MODEL", cfg.local_model) or cfg.local_model
        self.ollama_url = (env.get("OLLAMA_BASE_URL", cfg.local_url) or cfg.local_url).rstrip("/")
        self.gemini_model = env.get("GEMINI_MODEL", cfg.gemini_model) or cfg.gemini_model
        self.groq_model = env.get("GROQ_MODEL", cfg.groq_model) or cfg.groq_model
        self.groq_vision_model = (env.get("GROQ_VISION_MODEL", cfg.groq_vision_model) or "").strip()
        documents = (env.get("GEMINI_DOCUMENTS", "") or "").strip().lower()
        self.send_documents = documents in ("1", "true", "yes", "on") if documents else bool(cfg.gemini_documents)
        if settings is not None and getattr(settings, "ai_documents", None) is not None:   # D96: chosen in Settings
            self.send_documents = bool(settings.ai_documents)
        gemini_key, groq_key = env.get("GEMINI_API_KEY", "").strip(), env.get("GROQ_API_KEY", "").strip()
        self.has_key, self.has_groq_key = bool(gemini_key), bool(groq_key)
        self.gemini = gemini if gemini is not None else GeminiClient(gemini_key, self.gemini_model,
                                                                     cfg.gemini_timeout_s, cfg.gemini_thinking)
        self.groq = groq if groq is not None else GroqClient(groq_key, self.groq_model, self.groq_vision_model,
                                                             cfg.groq_timeout_s, cfg.groq_reasoning)
        del gemini_key, groq_key                         # kept only inside the clients
        used = {"auto": CLOUDS, "gemini": ("gemini",), "groq": ("groq",), "ollama": ()}[self.mode]
        ready = {"gemini": gemini is not None or self.has_key, "groq": groq is not None or self.has_groq_key}
        clients = {"gemini": self.gemini, "groq": self.groq}
        self._clouds = [_Cloud(n, clients[n], "" if ready[n] else "no_key") for n in CLOUDS if n in used]
        self._open, self._clock = opener, clock
        self._lock = threading.Lock()
        self.ollama_ok: bool | None = None               # None: not known yet
        self.last = ""                                   # who answered last
        self.log: Counter = Counter()
        self.recent: deque = deque(maxlen=20)            # (who, kind, the error's short text without a key)

    # -- state ---------------------------------------------------------------------------------------------------

    def _cloud(self, name: str) -> _Cloud | None:
        return next((c for c in self._clouds if c.name == name), None)

    def _ready(self, c: _Cloud) -> bool:
        with self._lock:
            return not c.off and self._clock() >= c.until

    def ready(self, name: str) -> bool:
        c = self._cloud(name)
        return c is not None and self._ready(c)

    def gemini_ready(self) -> bool:
        return self.ready("gemini")

    def reason(self, name: str) -> str:
        """Why that cloud AI is not used now ('' when it is)."""
        c = self._cloud(name)
        if c is None:
            return "off"
        with self._lock:
            if c.off:
                return c.off
            return c.why if self._clock() < c.until else ""

    @property
    def gemini_reason(self) -> str:
        return self.reason("gemini")

    @property
    def local_used(self) -> bool:
        return self.mode in ("auto", "ollama")

    @property
    def status(self) -> str:
        for c in self._clouds:
            if self._ready(c):
                return c.name
        if self.local_used and self.ollama_ok is not False:
            return "ollama"
        return "unavailable"

    @property
    def status_text(self) -> str:
        return STATUS_TEXT[self.status]

    def _failed(self, c: _Cloud, e: ProviderError) -> None:
        with self._lock:
            self.log[f"{c.name}:{e.kind}"] += 1
            self.recent.append((c.name, e.kind, e.detail[:160]))
            if e.kind in OFF_FOR_SESSION:
                c.off = e.kind
            elif e.kind == "quota":                      # never asked again at once: as long as it said, else 15 min
                wait = e.retry_after if e.retry_after and e.retry_after > 0 else COOLDOWN_S["quota"]
                c.until, c.why = self._clock() + min(max(wait, QUOTA_WAIT_S[0]), QUOTA_WAIT_S[1]), e.kind
            elif e.kind in COOLDOWN_S:
                c.until, c.why = self._clock() + COOLDOWN_S[e.kind], e.kind

    def probe(self) -> dict:
        """Check them all, without generating anything (each cloud AI's key and model; Ollama's model list). For a
        status before the first question; run it in a background thread."""
        result = {}
        for c in self._clouds:
            if not c.off:
                kind = c.client.check()
                result[c.name] = kind
                if kind != "ok":
                    self._failed(c, ProviderError(kind))
        if self.local_used:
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
             cloud_timeout_s: float | None = None, private: bool = False) -> Reply:
        """One JSON answer: Gemini, then Groq, then (mode "auto") the local model. `kind` only labels the request.
        `cloud_timeout_s`: how long a cloud AI may take on this request. `private`: content that stays on this laptop
        (a document's page): the local model only, not a cloud AI's failure."""
        skipped: list[tuple[str, str]] = []
        if private and self._clouds:
            self.log[f"private:{kind}"] += 1
        for c in self._clouds:
            if private:
                why = "private"
            elif png is not None and not getattr(c.client, "reads_images", True):
                why = "no_vision"
            elif not self._ready(c):
                why = self.reason(c.name) or "off"
            else:
                t0 = time.perf_counter()
                try:
                    text, cut, usage = c.client.generate(system, user, schema, png, max_tokens,
                                                         **({"timeout_s": cloud_timeout_s} if cloud_timeout_s else {}))
                    self.last = c.name
                    self.log[f"{c.name}:ok:{kind}"] += 1
                    return Reply(True, text, cut, c.name, latency_s=time.perf_counter() - t0, usage=usage,
                                 fallback=skipped[0][1] if skipped else "", skipped=tuple(skipped))
                except ProviderError as e:
                    self._failed(c, e)
                    why = e.kind
            skipped.append((c.name, why))
        fallback = skipped[0][1] if skipped else ""
        if not self.local_used:
            model = {"gemini": self.gemini_model, "groq": self.groq_model}.get(self.mode, "")
            return Reply(False, error=f"{NAMES[self.mode]} could not answer: "
                                      f"{cloud_reason(self.mode, fallback, model)}.",
                         fallback=fallback, skipped=tuple(skipped))
        t0 = time.perf_counter()
        try:
            data = self._ollama(system, user, schema, png, max_tokens, ollama_options, timeout_s)
        except Exception as e:                           # every failure ends as a sentence, never in the loop
            self.ollama_ok = False
            self.log[f"ollama:failed:{kind}"] += 1
            local = local_error_message(e, self.cfg)
            why = why_text(skipped)
            why = f"{why}, and {local[0].lower()}{local[1:]}" if why else local
            return Reply(False, error=f"The AI is unavailable: {why}", latency_s=time.perf_counter() - t0,
                         fallback=fallback, skipped=tuple(skipped))
        self.ollama_ok, self.last = True, "ollama"
        self.log[f"ollama:ok:{kind}"] += 1
        usage = {k: data[k] for k in ("prompt_eval_count", "eval_count") if k in data}
        return Reply(True, (data.get("message") or {}).get("content") or "", data.get("done_reason") == "length",
                     "ollama", latency_s=time.perf_counter() - t0, usage=usage, fallback=fallback,
                     skipped=tuple(skipped))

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
        """Load the local model now (best effort): it is the last fallback, and its first answer then comes fast."""
        if not self.local_used:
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
    """One provider per process (Invisible Canvas and AI Learning share what they learnt, e.g. a used-up quota); a new
    one when the AI's choices in Settings changed (D96: they win over AI_PROVIDER and GEMINI_DOCUMENTS in .env)."""
    from ..settings import store
    chosen = store.load(store.path_for(root))
    key = (id(cfg), str(root), chosen.ai_provider, chosen.ai_documents)
    if key not in _shared:
        _shared.clear()
        _shared[key] = AIProvider(cfg, root=root, settings=chosen)
    return _shared[key]
