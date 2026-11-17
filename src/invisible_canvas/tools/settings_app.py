"""The Settings app (brain.md D96), run inside the home screen's loop (`tools/home.py`): the same session, hand cursor,
light on the hand and windows. A choice is pressed by holding the cursor on it for `DWELL_S` (once: the cursor must
leave it before it can be pressed again), by a click on the projector's window, or with the laptop's keys (Tab: the
next section; the arrows: the wallpaper pages; Esc: back to the home screen). Settings needs no checked setup:
without one it is used with the mouse and the keys."""

from __future__ import annotations

import time

import cv2

from ..canvas import toolbar
from ..settings.screen import SettingsScreen
from .tracking_session import draw_skeleton

HELP = "point at a choice and hold (or click)   Tab: next section   arrows: wallpaper pages   ESC: back home"


def run(s, hand, clicks: list, screen: SettingsScreen) -> str:
    """Until Home is pressed (or Esc): "home"; or "check" (System: CHECK THE SETUP AGAIN, done by the home loop).
    The choices are saved by the screen as they are made."""
    held, since, done, last_operator, first = None, None, None, 0.0, True
    print("settings: " + HELP)
    while True:
        cursor, light = hand.read() if hand is not None else (None, None)
        if hand is None:
            time.sleep(1 / 30)
        now = time.perf_counter()
        at = screen.target_at(cursor)
        if first:                                        # the hand that opened Settings: nothing pressed under it
            held, done, first = at, at, False            # until it has left that place
        if at != held:
            held, since, done = at, (now if at is not None else None), None
        progress = 0.0 if since is None or done == held else (now - since) / toolbar.DWELL_S
        if held is not None and progress >= 1.0:
            done, progress = held, 0.0
            print(f"settings: {held} (held)")
            result = screen.press(held)
            if result is not None:
                return result
        pressed = [screen.target_at(c) for c in clicks]
        clicks.clear()
        for name in pressed:
            if name is not None:
                print(f"settings: {name} (click)")
                result = screen.press(name)
                if result is not None:
                    return result
        s.projector.show(screen.frame(cursor, held, progress, light))
        key = cv2.pollKey()
        if key != -1 and screen.key(key) == "home":
            return "home"
        seen = hand.frame if hand is not None else s.camera.latest()
        if seen is not None and now - last_operator >= 0.2:
            last_operator = now
            view = seen.image.copy()
            if hand is not None and hand.landmarks is not None:
                draw_skeleton(view, hand.landmarks)
            s.operator.show(view, lines=["SETTINGS", f"theme: {screen.settings.theme}   wallpaper: "
                                         f"{screen.settings.wallpaper}", HELP])
