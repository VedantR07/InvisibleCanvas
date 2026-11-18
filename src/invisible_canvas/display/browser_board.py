"""The built-in browser on the whole board (brain.md D99, the user's choice "Switch board / Chrome"; D100: Invisible
Canvas's own browser instead of the laptop's Chrome). One tile or key shows the browser on the whole board, large
and readable, used with the laptop's mouse and keyboard; the same again brings the board back, nothing lost.

- `show()`: the browser's window (`launcher.browser_windows`: Invisible Canvas's own, never Chrome or Edge) brought
  forward on the laptop, or the browser started (`launcher.start`: full screen on the laptop) when it has none; then
  its live picture (`windows.capture`, about `FPS` times a second, in a thread) is what the projector shows, fitted
  on white. The browser is not moved: it stays as it is on the laptop (full screen, a window, or the split's left
  half). The app underneath keeps running, untouched: it only gets no hand while the browser is shown
  (`tools/draw.py`, `tools/learn.py`, `tools/home.py`).
- On the board: BACK TO BOARD at the top right (held, as any button, `toolbar.DWELL_S`), the light on the hand and
  the ring cursor; a short hint after `show()`. W on the laptop, or BACK, returns to the board (`hide()`).
- The projector's window, its calibration and the camera are never touched; the browser is never put on the
  projector's display, never closed from here. A browser minimised or closed on the laptop is said on the board."""

from __future__ import annotations

import threading
import time

import cv2
import numpy as np

from ..browser import launcher
from ..canvas import text as typeset
from ..canvas import toolbar
from . import windows

FPS = 12.0                          # live pictures a second (a capture: 16-18 ms, live 2026-11-18)
HINT_S = 6.0                        # how long the hint stays after the browser is shown
LAUNCH_WAIT_S = 15.0                # how long a started browser's window is waited for
RING = 38                           # the ring cursor, as the apps' (D50)
INK, ACCENT, PAPER = (48, 34, 27), (163, 79, 30), (249, 247, 246)     # D95's near-black, ink blue, off-white (BGR)
WHITE = (255, 255, 255)
UI_FONT, UI_SEMIBOLD, ICON_FONT = "segoeui.ttf", "seguisb.ttf", "SegoeIcons.ttf"
BACK_ICON = ""                # Segoe Fluent Icons: a back arrow
NAME = "The browser"


class BrowserBoard:
    def __init__(self, size: tuple[int, int], *, lister=launcher.browser_windows, starter=launcher.start,
                 grabber=windows.capture, forward=windows.bring_forward, clock=time.monotonic, threaded=True):
        self.size = (int(size[0]), int(size[1]))
        self._windows, self._start, self._grab, self._forward = lister, starter, grabber, forward
        self._clock = clock
        self.threaded = threaded
        self.on = False
        self.hwnd: int | None = None
        self.state = "off"               # off | waiting (started, no window yet) | live | minimised | closed
        self._waiting_until = 0.0
        self._latest: np.ndarray | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._hint_until = 0.0
        self._held_since: float | None = None
        self.captures = 0
        self.log: list[str] = []

    # -- on and off ----------------------------------------------------------------------------------------------

    @property
    def back_rect(self) -> tuple[int, int, int, int]:
        w = self.size[0]
        return w - 12 - 220, 8, 220, 50

    def show(self) -> str:
        found = self._windows()
        if found:
            self.hwnd, self.state = found[0], "live"
            self._forward(self.hwnd)
        else:
            self._start("full")
            self.hwnd, self.state = None, "waiting"
            self._waiting_until = self._clock() + LAUNCH_WAIT_S
            self.log.append("started the browser")
        with self._lock:
            self._latest = None
        self.on, self._held_since = True, None
        self._hint_until = self._clock() + HINT_S
        if self.threaded and (self._thread is None or not self._thread.is_alive()):
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="browser-board", daemon=True)
            self._thread.start()
        self.log.append("the browser on the board")
        return "The browser on the board: use it with the laptop's mouse and keyboard. W (or hold Back) returns."

    def hide(self) -> str:
        if not self.on:
            return "The board is shown."
        self.on, self.state, self._held_since = False, "off", None
        self._stop.set()
        self.log.append("back to the board")
        return "Back to the board."

    def toggle(self) -> str:
        return self.hide() if self.on else self.show()

    # -- the live picture ----------------------------------------------------------------------------------------

    def grab_once(self) -> None:
        """One picture of the browser (or the wait for its window); the thread calls it about FPS times a second."""
        if self.hwnd is None:
            found = self._windows()
            if not found:
                if self._clock() > self._waiting_until:
                    self.state = "closed"
                return
            self.hwnd, self.state = found[0], "live"     # its window is there: pictured at once
            self._forward(self.hwnd)
        image = self._grab(self.hwnd)
        if image is None:
            alive = self._windows()
            if self.hwnd not in alive:                   # closed (or its profile switched): another window, or none
                self.hwnd = alive[0] if alive else None
                self.state = "live" if alive else "closed"
                if not alive:
                    self._waiting_until = self._clock() + LAUNCH_WAIT_S / 3
            else:
                self.state = "minimised"
            return
        self.state = "live"
        fitted = windows.fit(image, self.size)
        with self._lock:
            self._latest = fitted
        self.captures += 1

    def _run(self) -> None:
        while not self._stop.is_set():
            t0 = time.perf_counter()
            try:
                self.grab_once()
            except Exception as e:                       # never stop the board: say it, try again
                self.log.append(f"capture failed: {type(e).__name__}")
            self._stop.wait(max(1.0 / FPS - (time.perf_counter() - t0), 0.005))

    # -- the board -----------------------------------------------------------------------------------------------

    def _card(self, text: str) -> np.ndarray:
        w, h = self.size
        img = np.full((h, w, 3), WHITE, np.uint8)
        typeset.draw(img, [("text", (w // 2, h // 2), text, typeset.font(UI_SEMIBOLD, 30), INK, "mm")])
        return img

    def frame(self, t: float, pointer=None, light=None) -> np.ndarray:
        """What the projector shows while the browser is on: its live picture, BACK TO BOARD (held: back), a hint,
        the light on the hand and the ring cursor."""
        if not self.threaded:
            self.grab_once()
        with self._lock:
            latest = None if self._latest is None else self._latest.copy()
        if latest is None or self.state in ("minimised", "closed"):
            text = {"waiting": "Opening the browser on the laptop...",
                    "minimised": "The browser is minimised on the laptop: open it there.",
                    "closed": "The browser was closed on the laptop: W returns to the board."}.get(
                self.state, "The browser on the laptop...")
            latest = self._card(text) if latest is None else latest
            if self.state in ("minimised", "closed"):
                self._toast(latest, text)
        img = latest
        bx, by, bw, bh = self.back_rect
        f = typeset.font
        typeset.draw(img, [("rrect", (bx, by, bx + bw - 1, by + bh - 1), 10, PAPER, (200, 206, 216), 2),
                           ("text", (bx + 30, by + bh // 2), BACK_ICON, f(ICON_FONT, 20), INK, "mm"),
                           ("text", (bx + 54, by + bh // 2), "Back to board", f(UI_SEMIBOLD, 18), INK, "lm")])
        inside = pointer is not None and bx <= pointer[0] < bx + bw and by <= pointer[1] < by + bh
        if inside:
            self._held_since = t if self._held_since is None else self._held_since
            progress = (t - self._held_since) / toolbar.DWELL_S
            cv2.line(img, (bx + 10, by + bh - 6), (bx + 10 + int((bw - 20) * min(progress, 1.0)), by + bh - 6),
                     ACCENT, 4, cv2.LINE_AA)
            if progress >= 1.0:
                self.hide()
        else:
            self._held_since = None
        if self._clock() < self._hint_until and self.state == "live":
            self._toast(img, "Use the browser on the laptop. W or hold Back to board to return.")
        if light is not None:
            from .handlight import paint
            paint(img, light)
        if pointer is not None:
            p = (int(round(pointer[0])), int(round(pointer[1])))
            cv2.circle(img, p, RING, (60, 40, 30), 5, cv2.LINE_AA)
            cv2.circle(img, p, RING, WHITE, 3, cv2.LINE_AA)
        return img

    def _toast(self, img: np.ndarray, text: str) -> None:
        w, h = self.size
        f = typeset.font(UI_SEMIBOLD, 20)
        tw = int(typeset.width(text, f))
        x0, y0 = (w - tw) // 2 - 20, h - 70
        typeset.draw(img, [("rrect", (x0, y0, x0 + tw + 40, y0 + 46), 8, INK, None),
                           ("text", (x0 + 20, y0 + 23), text, f, WHITE, "lm")])
