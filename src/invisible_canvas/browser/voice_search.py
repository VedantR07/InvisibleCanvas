"""Astraa's mic (brain.md D103; the user: "add mike option in the browser"; the choices: English, "Search right
away"). Press the mic (the start page's search box, the bar on the laptop, the wall's dock), say what to look for:
when you pause, the words are searched (or opened, when they are an address).

- The words come from voice writing's own recognizer (D75: faster-whisper `base.en` on this laptop: free, offline,
  English), through its `VoiceListener` (the microphone, the pauses, the worker thread); nothing is sent anywhere.
- The microphone: `[voice] device` (a part of its name), else Windows' default input when that one is not there.
- One question at a time: it stops by itself after the first thing said, after `LISTEN_S` without a word, or when
  the mic is pressed again (`cancel`).
- `poll()` gives the window what happened: ("state", "loading" | "listening" | "hearing" | "writing", detail),
  ("heard", the words), ("failed", why). `query()` tidies the words (the full stop Whisper adds, "search for ...").
"""

from __future__ import annotations

import re
import time

LISTEN_S = 8.0                    # nothing said in this long (after the model is ready): it stops
STATES = ("loading", "listening", "hearing", "writing")
_LEAD = re.compile(r"^(?:please\s+)?(?:search(?:\s+for)?|look\s+up|google|find|show\s+me)\s+", re.I)
_DOT = re.compile(r"\s+dot\s+", re.I)


def query(heard: str) -> str:
    """What was said -> what to search or open: no trailing full stop, no "search for", "youtube dot com" ->
    "youtube.com"."""
    text = " ".join(heard.split()).strip().strip(" .,!?;:\"'")
    text = _LEAD.sub("", text)
    if " " not in _DOT.sub(".", text) and _DOT.search(text):
        text = _DOT.sub(".", text).lower()
    return text


class VoiceSearch:
    """`listener`: a `voice.listener.VoiceListener` (or the tests' stand-in): start(device) -> bool, stop(), poll(),
    status.level."""

    def __init__(self, listener, device: str = "", clock=time.monotonic):
        self.listener, self.device, self.clock = listener, device, clock
        self.active = False
        self.state = ""
        self._since = 0.0
        self._ready_at: float | None = None
        self._failed: str | None = None

    def start(self) -> bool:
        """Open the microphone; False (and a "failed" event) when none could be opened."""
        if self.active:
            return True
        self.listener.poll()                             # anything left from before
        ok = self.listener.start(self.device)
        if not ok and self.device:                       # that mic is not plugged in: Windows' default one
            self.listener.poll()                         # (live: its "no such microphone" had stopped the default's)
            ok = self.listener.start("")
        if not ok:
            self._failed = "No microphone could be opened: check one is plugged in and switched on."
            return False
        self.active, self.state, self._since, self._ready_at = True, "loading", self.clock(), None
        return True

    def preload(self) -> None:
        """The speech model loaded in the background (live: 4.3 s the first time), so the first press listens at
        once; a failure is said when the mic is pressed."""
        transcriber = getattr(self.listener, "transcriber", None)
        if transcriber is not None and hasattr(transcriber, "preload"):
            import threading
            threading.Thread(target=transcriber.preload, name="voice-preload", daemon=True).start()

    def cancel(self) -> None:
        if self.active:
            self.active, self.state = False, ""
            self.listener.stop()

    @property
    def level(self) -> float:
        return float(getattr(getattr(self.listener, "status", None), "level", -120.0))

    def poll(self) -> list[tuple]:
        out: list[tuple] = []
        if self._failed:
            out.append(("failed", self._failed))
            self._failed = None
        if not self.active:
            return out
        for event in self.listener.poll():
            if event[0] == "status":
                state, detail = event[1], event[2]
                if state in ("unavailable", "error"):
                    self.cancel()
                    why = ("The speech model is missing: voice search is not available."
                           if "model" in detail else "The microphone stopped: press the mic to try again.")
                    out.append(("failed", why))
                    return out
                if state == "silent":
                    state = "listening"
                if state in STATES and state != self.state:
                    self.state = state
                    if state == "listening" and self._ready_at is None:
                        self._ready_at = self.clock()
                    out.append(("state", state, detail))
            elif event[0] == "text":
                words = query(event[2])
                if words:
                    self.cancel()
                    out.append(("heard", words))
                    return out
        if self._ready_at is not None and self.state == "listening" and self.clock() - self._ready_at > LISTEN_S:
            self.cancel()
            out.append(("failed", "Nothing heard: press the mic and speak."))
        return out


def from_config(config) -> VoiceSearch | None:
    """The program's mic, from `[voice]` (None when voice is switched off there)."""
    voice = getattr(config, "voice", None)
    if voice is None or not getattr(voice, "enabled", True):
        return None
    from ..voice.listener import VoiceListener, WhisperTranscriber
    transcriber = WhisperTranscriber(voice.model, threads=voice.threads, root=config.root,
                                     vocabulary=getattr(voice, "vocabulary", ()))
    listener = VoiceListener(transcriber, gate_dbfs=voice.gate_dbfs, pause_ms=voice.pause_ms, max_utterance_s=10.0)
    return VoiceSearch(listener, voice.device)
