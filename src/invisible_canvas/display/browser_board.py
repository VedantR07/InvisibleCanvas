"""The built-in browser on the whole board (brain.md D99, the user's choice "Switch board / Chrome"; D100: Invisible
Canvas's own browser instead of the laptop's Chrome; D101: used by hand on the wall). One tile or key shows the
browser on the whole board; the same again (or BOARD on the wall) brings the board back, nothing lost.

- `show()`: the browser's window (`launcher.browser_windows`: Invisible Canvas's own, never Chrome or Edge) brought
  forward, or the browser started (`launcher.start`); then it is told to show the page alone at the wall's page
  size (`wall W H`: one page px to one wall px; again until its state says so), and its page's live picture
  (`windows.capture(client=True)`, about `FPS` times a second, in a thread) fills the board above the dock.
- On the wall (`browser_wall.Wall`): hold still on the page to click, a V to scroll, the dock (BACK, FORWARD, ...,
  BOARD), the wall keyboard, the tab list; all sent to the browser with its token (`link.Remote`). The browser's
  state (address, tabs, a text box typed in) comes back through the session's inbox. The laptop's mouse and the
  app underneath are never touched: it gets no hand while the browser is shown (`tools/draw.py`, ...).
- `hide()`: the browser is told to leave the wall (its bar and tabs back, its window as before).
- The projector's window, its calibration and the camera are never touched; the browser is never put on the
  projector's display, never closed from here. A browser minimised or closed on the laptop is said on the board."""

from __future__ import annotations

import json
import threading
import time

import cv2
import numpy as np

from ..browser import launcher, link
from ..canvas import text as typeset
from ..learning.controller import two_fingers
from . import windows
from .browser_wall import DOCK_H, VOICE_SAYS, Wall

FPS = 15.0                          # live pictures a second (a page capture: ~10 ms at 1920 x 948)
HINT_S = 7.0                        # how long the hint stays after the browser is shown
LAUNCH_WAIT_S = 15.0                # how long a started browser's window is waited for
WALL_AGAIN_S = 1.5                  # the browser is told the wall again while its state does not say so
RING = 38                           # the ring cursor, as the apps' (D50)
INK = (48, 34, 27)                  # D95's near-black (BGR)
WHITE = (255, 255, 255)
UI_SEMIBOLD = "seguisb.ttf"


def _grab_page(hwnd):
    return windows.capture(hwnd, client=True)


class BrowserBoard:
    def __init__(self, size: tuple[int, int], *, inbox=None, remote=None, lister=launcher.browser_windows,
                 starter=launcher.start, grabber=_grab_page, forward=windows.bring_forward, clock=time.monotonic,
                 threaded=True):
        self.size = (int(size[0]), int(size[1]))
        self._inbox = inbox
        self._remote = remote or link.Remote()
        self._windows, self._start, self._grab, self._forward = lister, starter, grabber, forward
        self._clock = clock
        self.threaded = threaded
        self.on = False
        self.hwnd: int | None = None
        self.state = "off"               # off | waiting (started, no window yet) | live | minimised | closed
        self.wall = Wall(self.size, self._send)
        self._waiting_until = 0.0
        self._wall_told = -1e9
        self._latest: np.ndarray | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._hint_until = 0.0
        self.captures = 0
        self.log: list[str] = []

    @property
    def page_size(self) -> tuple[int, int]:
        return self.size[0], self.size[1] - DOCK_H

    def _send(self, word: str, arg: str = "") -> None:
        self._remote.send(word, arg)

    def _tell_wall(self) -> None:
        self._wall_told = self._clock()
        self._send("wall", "%d %d" % self.page_size)

    # -- on and off ----------------------------------------------------------------------------------------------

    def show(self) -> str:
        found = self._windows()
        if found:
            self.hwnd, self.state = found[0], "live"
            self._forward(self.hwnd)
            self._tell_wall()
        else:
            self._start("full")
            self.hwnd, self.state = None, "waiting"
            self._waiting_until = self._clock() + LAUNCH_WAIT_S
            self.log.append("started the browser")
        with self._lock:
            self._latest = None
        self.on = True
        self.wall.hand.reset()
        self._hint_until = self._clock() + HINT_S
        if self.threaded and (self._thread is None or not self._thread.is_alive()):
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="browser-board", daemon=True)
            self._thread.start()
        self.log.append("the browser on the board")
        return "Astraa on the board: hold still to click, two fingers to scroll. W or BOARD returns."

    def hide(self) -> str:
        if not self.on:
            return "The board is shown."
        self.on, self.state = False, "off"
        self._stop.set()
        self.wall.keyboard, self.wall.tabs_open = None, False
        self._send("unwall")
        self.log.append("back to the board")
        return "Back to the board."

    def toggle(self) -> str:
        return self.hide() if self.on else self.show()

    # -- the live picture ----------------------------------------------------------------------------------------

    def grab_once(self) -> None:
        """One picture of the browser's page (or the wait for its window); the thread calls it about FPS a second."""
        if self.hwnd is None:
            found = self._windows()
            if not found:
                if self._clock() > self._waiting_until:
                    self.state = "closed"
                return
            self.hwnd, self.state = found[0], "live"     # its window is there: told the wall, pictured at once
            self._forward(self.hwnd)
            self._tell_wall()
        image = self._grab(self.hwnd)
        if image is None:
            alive = self._windows()
            if self.hwnd not in alive:                   # closed (or its profile switched): another window, or none
                self.hwnd = alive[0] if alive else None
                self.state = "live" if alive else "closed"
                if alive:
                    self._tell_wall()
                else:
                    self._waiting_until = self._clock() + LAUNCH_WAIT_S / 3
            else:
                self.state = "minimised"
            return
        self.state = "live"
        fitted = windows.fit(image, self.page_size)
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

    def _read_state(self) -> None:
        if self._inbox is None:
            return
        for message in self._inbox.take({"state"}):
            try:
                state = json.loads(message.arg)
            except ValueError:
                continue
            if isinstance(state, dict):
                self.wall.set_state(state)
        if (self.on and self.state == "live" and self.wall.state.get("wall") is not True
                and self._clock() - self._wall_told >= WALL_AGAIN_S):
            self._tell_wall()

    def _card(self, text: str) -> np.ndarray:
        w, h = self.page_size
        img = np.full((h, w, 3), WHITE, np.uint8)
        typeset.draw(img, [("text", (w // 2, h // 2), text, typeset.font(UI_SEMIBOLD, 30), INK, "mm")])
        return img

    def frame(self, t: float, pointer=None, light=None, shape=None) -> np.ndarray:
        """What the projector shows while the browser is on: its page's live picture above the dock, the keyboard
        and the tab list when open, the hand's hold, the light on the hand and the ring cursor. The hand acts here
        (`shape`: a V scrolls)."""
        if not self.threaded and self.on:
            self.grab_once()
        self._read_state()
        w, h = self.size
        img = np.empty((h, w, 3), np.uint8)
        img[h - DOCK_H:] = WHITE                         # the dock's place (the dock is laid on it)
        with self._lock:
            latest = self._latest
            if latest is not None:
                img[:h - DOCK_H] = latest
        text = None
        if latest is None or self.state in ("minimised", "closed"):
            text = {"waiting": "Opening Astraa...",
                    "minimised": "Astraa is minimised on the laptop: open it there.",
                    "closed": "Astraa was closed on the laptop: W or BOARD returns."}.get(
                self.state, "Astraa...")
            if latest is None:
                img[:h - DOCK_H] = self._card(text)
        if self.wall.update(t, pointer, two_fingers(shape)) == "board":
            self.hide()
        self.wall.draw(img, t, pointer)
        voice = self.wall.state.get("voice")
        if text is not None and self.state in ("minimised", "closed"):
            self._toast(img, text)
        elif voice in VOICE_SAYS:                        # D103: Astraa's mic, listening
            self._toast(img, VOICE_SAYS[voice])
        elif self._clock() < self._hint_until and self.state == "live":
            self._toast(img, "Hold still to click  ·  two fingers to scroll  ·  BOARD to return")
        if light is not None:
            from .handlight import paint
            paint(img, light)
        if pointer is not None:
            p = (int(round(pointer[0])), int(round(pointer[1])))
            cv2.circle(img, p, RING, (60, 40, 30), 5, cv2.LINE_AA)
            cv2.circle(img, p, RING, WHITE, 3, cv2.LINE_AA)
        return img

    def _toast(self, img: np.ndarray, text: str) -> None:
        from .browser_wall import keyboard_rect
        w, h = self.size
        f = typeset.font(UI_SEMIBOLD, 20)
        tw = int(typeset.width(text, f))
        bottom = keyboard_rect(self.size)[1] - 10 if self.wall.keyboard is not None else h - DOCK_H - 18
        x0, y0 = (w - tw) // 2 - 20, bottom - 46
        typeset.draw(img, [("rrect", (x0, y0, x0 + tw + 40, y0 + 46), 10, INK, None),
                           ("text", (x0 + 20, y0 + 23), text, f, WHITE, "lm")])
