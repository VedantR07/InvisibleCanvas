"""`document-studio` (brain.md D107): Document Studio, a separate application. Opened from the home screen (the
sixth app, key 6: `run_in_home`, the home screen's session, hand cursor, light and windows, as Virtual Lab is) or
alone (`run`: its own session and setup check, then the same loop).

Keys on the laptop: Esc HOME, Tab SWITCH (document <-> dictation board), s / p / e SELECT, PEN, ERASER, v VOICE,
u UPLOAD, 1-4 the AI tools, z / y undo / redo. A click on the projector's window presses as the hand does.

Phase 4: the pointing finger writes with PEN and rubs out with ERASER through the interaction engine (D46, as Invisible
Canvas and AI Learning: `InteractionEngine` on the hand the home screen's `HandCursor` already reads); dictation is
voice writing's own listener (`make_voice`), opened only while dictating and closed when Document Studio closes."""

from __future__ import annotations

import time

import cv2

from ..studio.app import MODES, DocumentStudio
from .tracking_session import draw_skeleton

HELP = ("hold on a button | V: scroll | point: write (Pen / Eraser) | o: open a file | PgUp / PgDn, arrows, + / -, f: "
        "the pages | d: documents | Tab: switch workspace | s / p / e: tools | v: voice | z / y: undo / redo | 1-4: AI "
        "tools | ESC: back")


def add_parser(subparsers) -> None:
    p = subparsers.add_parser("document-studio", help="Document Studio: documents, a dictation board and the AI")
    p.add_argument("--seconds", type=float, default=0, help="close after this long (tests)")
    p.add_argument("--display", help="projector override: EDID name/id or GDI name")
    p.add_argument("--camera", type=int, help="camera index override")
    p.add_argument("--windowed", action="store_true", help="the projector picture in a window (no projector)")
    p.add_argument("--no-light", action="store_true", help="no white light on the hand")
    p.set_defaults(func=run)


def make_ai(config):
    """Document Studio's AI over the project's one AI chain (D93/D94; the local AI unless the Cloud AI switch is on)."""
    from ..ai.provider import shared_provider
    from ..studio.ai import StudioAI
    return StudioAI(shared_provider(config.ai, config.root))


def make_voice(config):
    """Phase 4: dictation through voice writing's own recognizer (D75: `[voice]`: the microphone, faster-whisper, the
    pauses), with no AI fix (the prompt: the AI only when the user asks); None when voice is switched off."""
    v = getattr(config, "voice", None)
    if v is None or not getattr(v, "enabled", True):
        return None
    from ..studio.dictation import Dictation
    from ..voice.listener import VoiceListener, WhisperTranscriber
    transcriber = WhisperTranscriber(v.model, v.threads, root=config.root, vocabulary=getattr(v, "vocabulary", ()))
    listener = VoiceListener(transcriber, gate_dbfs=v.gate_dbfs, pause_ms=v.pause_ms,
                             max_utterance_s=v.max_utterance_s)
    return Dictation(listener, v.device)


def make_session(config):
    """Phase 5: Document Studio's session on this laptop (`data/studio/session.json`, git-ignored)."""
    from ..studio.session import Session
    folder = config.root / "data" / "studio"
    return Session(folder / "session.json", folder / "converted")


def copy_to_clipboard(text: str) -> None:
    """The laptop's clipboard (Win32: Unicode text), for a result's Copy."""
    import ctypes
    from ctypes import wintypes
    k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
    k32.GlobalAlloc.restype = wintypes.HGLOBAL
    k32.GlobalAlloc.argtypes = (wintypes.UINT, ctypes.c_size_t)
    k32.GlobalLock.restype = wintypes.LPVOID
    k32.GlobalLock.argtypes = (wintypes.HGLOBAL,)
    k32.GlobalUnlock.argtypes = (wintypes.HGLOBAL,)
    u32.SetClipboardData.argtypes = (wintypes.UINT, wintypes.HANDLE)
    data = text.encode("utf-16-le") + b"\x00\x00"
    if not u32.OpenClipboard(None):
        return
    try:
        u32.EmptyClipboard()
        handle = k32.GlobalAlloc(0x0002, len(data))          # GMEM_MOVEABLE
        ptr = k32.GlobalLock(handle)
        ctypes.memmove(ptr, data, len(data))
        k32.GlobalUnlock(handle)
        u32.SetClipboardData(13, handle)                     # CF_UNICODETEXT: the clipboard owns it now
    finally:
        u32.CloseClipboard()


def laptop_chooser():
    """The Windows Open dialog on the laptop, with Document Studio's file types (phase 2)."""
    from ..display.file_dialog import choose_file
    from ..studio.documents import FILE_TYPES
    return choose_file("Open a document in Document Studio", file_types=FILE_TYPES + [("All files", "*.*")])


def run_in_home(s, hand, clicks: list, studio: DocumentStudio, seconds: float = 0) -> str:
    """Until HOME (or Esc): "home". The microphone (if dictation opened it) is closed whichever way it ends."""
    try:
        return _loop(s, hand, clicks, studio, seconds)
    finally:
        studio.close()


def _loop(s, hand, clicks: list, studio: DocumentStudio, seconds: float) -> str:
    from ..interaction.engine import InteractionEngine
    from ..learning.controller import two_fingers
    engine = InteractionEngine()                         # phase 4: the pointing finger writes (D46)
    if studio.chooser is None:
        studio.chooser = laptop_chooser
    if studio.clipboard is None:
        studio.clipboard = copy_to_clipboard
    last_operator, start = 0.0, time.perf_counter()
    print("document-studio: " + HELP)
    first = True
    while True:
        cursor, light = hand.read() if hand is not None else (None, None)
        if hand is None:
            time.sleep(1 / 30)
        now = time.perf_counter()
        if first:                                        # the hand that opened it: nothing pressed under it
            studio.ignore_hand_at(cursor, now)
            first = False
        two = hand is not None and two_fingers(hand.shape)
        studio.handle(engine.update(now, getattr(hand, "input", None)).events)
        if studio.update(now, cursor, two) == "home":
            return "home"
        if studio.want_file:                             # OPEN FILE: the wall says to look at the laptop, then the
            s.projector.show(studio.frame(cursor, light))   # dialog (it waits for the user's choice)
            cv2.waitKey(1)
            studio.handle(engine.release(time.perf_counter()))   # a pen lift: nothing joined across the dialog
            studio.choose_file()
            studio.ignore_hand_at(cursor, time.perf_counter())
            continue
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
            doc = studio.document.name if studio.document is not None else "no document"
            voice = "" if studio.voice is None else " | voice: " + studio.voice.display(now)[1]
            s.operator.show(view, lines=["DOCUMENT STUDIO", f"{MODES[studio.mode]} ({doc}), tool: {studio.tool}{voice}",
                                         HELP])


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
        run_in_home(s, hand, clicks, DocumentStudio(s.canvas_size, config.root, ai=make_ai(config),
                                                    voice=make_voice(config), session=make_session(config)),
                    args.seconds)
    return 0
