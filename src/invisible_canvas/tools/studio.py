"""`document-studio` (brain.md D107): Document Studio, a separate application. Opened from the home screen (the
sixth app, key 6: `run_in_home`, the home screen's session, hand cursor, light and windows, as Virtual Lab is) or
alone (`run`: its own session and setup check, then the same loop).

Keys on the laptop: Esc HOME, Tab SWITCH (document <-> dictation board), s / p / e SELECT, PEN, ERASER, v VOICE,
u UPLOAD, 1-4 the AI tools. A click on the projector's window presses as the hand does."""

from __future__ import annotations

import time

import cv2

from ..studio.app import MODES, DocumentStudio
from .tracking_session import draw_skeleton

HELP = "hold on a button | Tab: switch workspace | s / p / e: tools | v: voice | u: upload | 1-4: AI tools | ESC: back"


def add_parser(subparsers) -> None:
    p = subparsers.add_parser("document-studio", help="Document Studio: documents, a dictation board and the AI")
    p.add_argument("--seconds", type=float, default=0, help="close after this long (tests)")
    p.add_argument("--display", help="projector override: EDID name/id or GDI name")
    p.add_argument("--camera", type=int, help="camera index override")
    p.add_argument("--windowed", action="store_true", help="the projector picture in a window (no projector)")
    p.add_argument("--no-light", action="store_true", help="no white light on the hand")
    p.set_defaults(func=run)


def run_in_home(s, hand, clicks: list, studio: DocumentStudio, seconds: float = 0) -> str:
    """Until HOME (or Esc): "home"."""
    last_operator, start = 0.0, time.perf_counter()
    print("document-studio: " + HELP)
    first = True
    while True:
        cursor, light = hand.read() if hand is not None else (None, None)
        if hand is None:
            time.sleep(1 / 30)
        now = time.perf_counter()
        if first:                                        # the hand that opened it: nothing pressed under it
            studio.held = studio.done = getattr(studio.target_at(cursor), "name", None)
            studio.held_since, first = now, False
        if studio.update(now, cursor) == "home":
            return "home"
        for c in clicks:
            studio.now = now
            if studio.click(c) == "home":
                clicks.clear()
                return "home"
        clicks.clear()
        s.projector.show(studio.frame(cursor, light))
        key = cv2.pollKey()
        if key != -1:
            studio.now = now
            if studio.key(key) == "home":
                return "home"
        if seconds and now - start >= seconds:
            return "home"
        seen = hand.frame if hand is not None else s.camera.latest()
        if seen is not None and now - last_operator >= 0.2:
            last_operator = now
            view = seen.image.copy()
            if hand is not None and hand.landmarks is not None:
                draw_skeleton(view, hand.landmarks)
            s.operator.show(view, lines=["DOCUMENT STUDIO", f"{MODES[studio.mode]}, tool: {studio.tool}", HELP])


def run(config, args) -> int:
    """Alone: a session of its own, the setup check, then Document Studio until HOME / Esc."""
    from ..tools.common import open_session
    from ..vision.hands import HandTracker, HandTrackingError
    from .home import HandCursor, prepare
    from .tracking_session import TRACKER_OPTIONS
    try:
        tracker = HandTracker(**TRACKER_OPTIONS)
    except HandTrackingError as e:
        print(f"cannot start hand tracking: {e}")
        return 2
    clicks: list = []
    with tracker, open_session(config, args) as s:
        cv2.setMouseCallback(s.projector.NAME, lambda event, x, y, *_: clicks.append((x, y))
                             if event == cv2.EVENT_LBUTTONDOWN else None)
        prepared, message = prepare(config, s, tracker)
        if prepared is None:
            print(f"document-studio: {message} (the mouse and the keys still work)")
        hand = None if prepared is None else HandCursor(s, tracker, prepared.mapper, not args.no_light)
        run_in_home(s, hand, clicks, DocumentStudio(s.canvas_size, config.root), args.seconds)
    return 0
