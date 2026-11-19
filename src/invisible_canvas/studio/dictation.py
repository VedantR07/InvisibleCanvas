"""Document Studio's dictation (brain.md D107, phase 4): voice writing's own recognizer (D75: the microphone,
utterances cut at pauses, faster-whisper `base.en` on this laptop: free, offline, English; `voice.listener`) for the
dictation board. Nothing is sent anywhere, and the AI never touches what is dictated until the user asks (the
prompt: "AI processing should happen only when the user chooses an AI action"), so D77's AI fix is not used here.

- The camera loop never waits: `start` / `stop` are asked of the listener's control thread (`request`); `poll` hands
  over the texts and keeps the state.
- The microphone: `[voice] device` (a part of its name); when it is not plugged in, Windows' default input (as
  Astraa's mic, D103), without showing the first one's "unavailable" on the way.
- What the board shows (the prompt's states): Getting ready, Listening, Processing, Transcription complete,
  Paused, Microphone unavailable, Recognition error, Voice off.
- Pause keeps the microphone open (D79: "resume listening", said, must be heard); the board writes nothing else
  while paused.
"""

from __future__ import annotations

import threading

DONE_S = 1.6                      # "Transcription complete" is shown this long after a text arrives


class Dictation:
    def __init__(self, listener, device: str = ""):
        self.listener, self.device = listener, device
        self.active = False                              # the microphone is open (or being opened) for dictation
        self.paused = False
        self.state, self.detail = "off", ""             # the listener's last state
        self.done_until = 0.0
        self.texts = 0
        self._fallback = False                          # the named microphone not found: Windows' default next
        self._preloaded = False
        self._closed = False

    # -- asked by the board ------------------------------------------------------------------------------------------

    def preload(self) -> None:
        """The speech model loaded in the background (once), before the first VOICE."""
        if self._preloaded:
            return
        self._preloaded = True
        transcriber = getattr(self.listener, "transcriber", None)
        if transcriber is not None and hasattr(transcriber, "preload"):
            threading.Thread(target=transcriber.preload, name="studio-voice-preload", daemon=True).start()

    def start(self) -> None:
        if self.active:
            return
        self._closed = False
        self.active, self.paused = True, False
        self.listener.paused = False
        self._fallback = bool(self.device)
        self.state, self.detail = "starting", ""
        self.listener.request("start", self.device)

    def stop(self) -> None:
        if not self.active:
            return
        self.active, self.paused = False, False
        self.listener.paused = False
        self.listener.request("stop")
        self.state, self.detail = "off", ""

    def pause(self) -> None:
        if self.active:
            self.paused = self.listener.paused = True

    def resume(self) -> None:
        if self.active:
            self.paused = self.listener.paused = False

    def close(self) -> None:
        """At the end: the microphone closed in the background (a transcription under way would hold it ~1 s); once."""
        self.active = self.paused = False
        if self._closed:
            return
        self._closed = True
        threading.Thread(target=self.listener.close, name="studio-voice-close", daemon=True).start()

    # -- every frame -------------------------------------------------------------------------------------------------

    def poll(self, now: float) -> list[tuple[int, str, float | None]]:
        """The texts heard since the last poll: (number, text, ms from the end of speech)."""
        texts = []
        for event in self.listener.poll():
            if event[0] == "text":
                texts.append((event[1], event[2], event[3] if len(event) > 3 else None))
                self.texts += 1
                self.done_until = now + DONE_S
                continue
            if event[0] != "status":
                continue
            state, detail = event[1], event[2]
            if state == "unavailable" and self._fallback and "no microphone named" in detail:
                self._fallback = False                   # that one is not plugged in: Windows' default input
                self.listener.request("start", "")
                continue
            if not self.active:
                if state in ("unavailable", "error"):
                    self.state, self.detail = state, detail
                continue
            self.state, self.detail = state, detail
            if state == "unavailable" or (state == "error" and "could not be loaded" in detail):
                self.active = self.paused = False        # nothing listens now: Voice tries again
        return texts

    @property
    def level(self) -> float:
        return float(getattr(getattr(self.listener, "status", None), "level", -120.0))

    @property
    def microphone(self) -> str:
        return str(getattr(getattr(self.listener, "status", None), "device", "") or "")

    def display(self, now: float) -> tuple[str, str, str]:
        """(kind, label, detail) for the board: kind "off", "busy", "listening", "hearing", "done", "paused", "bad"."""
        state = self.state
        if state == "unavailable":
            return "bad", "Microphone unavailable", _tidy(self.detail) or "No microphone could be opened."
        if state == "error":
            if "could not be loaded" in self.detail:
                return "bad", "Recognition error", "The speech model could not be loaded."
            return "bad", "Recognition error", _tidy(self.detail) or "The speech could not be turned into text."
        if not self.active:
            return "off", "Voice off", "Press Voice to dictate."
        if self.paused:
            return "paused", "Paused", 'Press Resume, or say "resume listening".'
        if state == "writing":
            return "busy", "Processing", "Turning your words into text..."
        if now < self.done_until and state in ("listening", "silent"):
            return "done", "Transcription complete", "Listening for more..."
        if state == "hearing":
            return "hearing", "Listening", "Hearing you..."
        if state == "listening":
            return "listening", "Listening", self.microphone or "Speak, then pause."
        if state == "silent":
            return "listening", "Listening", "Nothing heard yet: is the microphone on and near you?"
        if state == "loading":
            return "busy", "Getting ready", "Loading speech recognition..."
        return "busy", "Getting ready", "Opening the microphone..."


def _tidy(detail: str) -> str:
    detail = (detail or "").strip()
    return detail[:1].upper() + detail[1:] if detail else ""
