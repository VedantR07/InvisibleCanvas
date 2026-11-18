"""`learn`: AI Learning, the second app (brain.md §9.20). Phase 1: the learning blackboard.

    index finger only               -> use the tool: PEN writes, ERASER rubs out, SELECT loops round strokes
    anything else (open hand, fist) -> cursor only
    cursor held on a button 1 s (CLEAR 2 s) -> press it

The same hand tracking, gestures, light on the hand (D69) and setup check as `draw`; the board, its bars and its
controller are AI Learning's own (`learning/`), and `draw` is not changed by it. Each board is a learning project
(`data/learning/projects/<id>/`): RECENT lists them, NEW BOARD starts one; the open board is saved every few seconds
after a change, when another is opened, and on exit. HOME (or Esc on the laptop) goes back to the home screen.

D87: CHECK SETUP (held 2 s) or C on the laptop runs the setup check again (a 4-s countdown, the markers, the
validated recovery if the projector or camera moved). D91 (the user's picture): the board is a white card again,
so the in-session setup watch (D58) is back: it watches the white card's corners (`board_corners`; reset when the
sidebar or the AI panel changes the card) and a move runs the same check. RECENT shows "Board n - topic"; its x
(held 2 s) moves a board to data/learning/trash/ (D91, the user).

D89 (the user's three modes): UNDERSTAND reads the board's topic (the selected strokes, or all of them) with the
local model; AI CORE CONCEPTS, DEEP LEARNING and PRACTICE (the bottom row) show it on the lesson sheet; the requests
run in a background worker (`learning/worker.py`, `runner.py`), so drawing goes on while the AI writes. The lesson is
saved with the board (`lesson.json`). TYPE MY ANSWER (PRACTICE) takes the laptop keyboard until Enter or Esc.
`--no-ai` (or `[ai] enabled = false`): the board without UNDERSTAND and the modes.

D90 (user): two fingers held apart (a V: index and middle up, ring curled) over the sheet drag its content up and
down, as on a touch screen; the arrows stay.

Keyboard (laptop): c check the setup, z undo, y redo, s save, ESC back (while an answer is typed, keys type it).
Report: data/reports/learn-*.json.
"""

from __future__ import annotations

import contextlib
import time
from collections import Counter

import cv2
import numpy as np

from ..calibration.store import check_compatible, load_calibration
from ..calibration.watch import MOVE_PX, SetupWatch, canvas_quad
from ..config import Config
from ..display import patterns
from ..display.handlight import HandLight, LightParams
from ..interaction.engine import InteractionEngine
from ..learning import research as research_mod
from ..learning import theme
from ..canvas.toolbar import set_dwell
from ..settings import store as settings_store
from ..ai.provider import shared_provider
from ..learning.ai import LearningAI, board_png
from ..learning.controller import LearningController, two_fingers
from ..learning.layout import LearningLayout
from ..learning.lesson import MODES
from ..learning.project import ProjectError, ProjectStore
from ..learning.render import LearningRenderer
from ..learning.runner import LessonRunner
from ..learning.worker import LearningWorker
from ..vision.hands import HandTracker, HandTrackingError
from .common import add_device_args, current_seq, now_iso, open_session, save_report
from .draw import OPERATOR_HZ, with_message
from .tracking_session import (
    TRACKER_OPTIONS, HandPoints, brightness_check, checked_mapper, draw_skeleton, projector_landmarks,
)

TITLE = "SETUP CHECK before AI Learning"
CHECK_TITLE = "SETUP CHECK asked for in AI Learning"
# D87b (wall test 17:56: the check began 1.5 s after the press, with the user still at the wall: 2 of 4 corners hidden,
# failed): a countdown long enough to step out of the picture, and a failure said in a notice, not a box that stays
CHECK_COUNTDOWN_S = 4
CHECK_TEXT = "Step out of the picture: checking the setup in {n} s."
CHECK_FAILED = "The setup check failed (something in front?): step out of the picture, then CHECK SETUP again."
CHECK_FAILED_S = 10.0
HELP = "index finger = use the tool | open hand or fist = cursor only | hold the cursor on a button 1 s to press it"
AUTOSAVE_S = 5.0       # a changed board is saved this long after the change


def add_parser(subparsers) -> None:
    p = subparsers.add_parser("learn", help="AI Learning: the learning blackboard (the second app, brain.md §9.20)")
    add_device_args(p)
    p.add_argument("--seconds", type=float, default=0.0, help="stop after N seconds (default: until ESC or HOME)")
    p.add_argument("--project", help="open this learning project (its id, as in data/learning/projects/)")
    p.add_argument("--new", action="store_true", help="start a new board")
    p.add_argument("--no-recalibrate", action="store_true", help="stop instead of recalibrating a moved setup")
    p.add_argument("--no-light", action="store_true", help="switch the light on the hand off for this session")
    p.add_argument("--no-ai", action="store_true", help="the board without UNDERSTAND and the three modes (D89)")
    p.set_defaults(func=run)


def projects_dir(config: Config):
    return config.root / "data" / "learning" / "projects"


def board_corners(mapper, rect) -> np.ndarray:
    """Where the calibration puts the board's corners in the camera image (TL, TR, BR, BL): what the setup watch
    would find as the bright region on a bright board (the dark bars are not the projection's edge; M1, R44)."""
    x0, y0, x1, y1 = rect.x, rect.y, rect.right - 1, rect.bottom - 1
    return np.asarray(mapper.projector_to_camera(np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], float)), float)


def _percentiles(values) -> dict | None:
    if not values:
        return None
    a = np.asarray(values, dtype=np.float64)
    return {"median": round(float(np.median(a)), 2), "p95": round(float(np.percentile(a, 95)), 2),
            "max": round(float(a.max()), 2)}


class SheetHand:
    """D90b (wall test 22:05: no V recognised in 11 min): what the hand over the lesson sheet was read as, per frame:
    the shape (POINT / OPEN / PINCH / OTHER), a phantom middle finger (D48), a V, and for the frames with the index
    and middle both straight the measures that decide a V (middle fold, tip gap). Observation only."""

    def __init__(self):
        self.shapes: Counter = Counter()
        self.both_straight: list = []

    def add(self, shape, two: bool) -> None:
        self.shapes["v" if two else shape.shape + ("+phantom" if shape.phantom_middle else "")] += 1
        fold = shape.fold_deg
        if fold["index"] <= 45.0 and fold["middle"] <= 45.0:
            self.both_straight.append((fold["middle"], fold["ring"], shape.tip_gap))

    def summary(self) -> dict:
        def pct(values, q):
            values = [v for v in values if v is not None]
            return round(float(np.percentile(values, q)), 2) if values else None
        b = self.both_straight
        return {"frames": sum(self.shapes.values()), "shapes": dict(self.shapes), "both_straight_frames": len(b),
                "both_straight": {"middle_fold_median": pct([m for m, _, _ in b], 50),
                                  "ring_fold_median": pct([r for _, r, _ in b], 50),
                                  "gap_median": pct([g for _, _, g in b], 50), "gap_p90": pct([g for _, _, g in b], 90)}}


def watch_trust(s, mapper, rect, frames: int = 5) -> dict:
    """D91c: does the setup watch see the board where the calibration puts it, now, in this light? On the wall at
    23:49 (the room light on) it never did (the lit wall about as bright as the projection's dark parts): a watch that
    cannot see the board must not run (no false moves). Trusted when >= 3 of `frames` frames find the corners within
    MOVE_PX. Run while the board itself is projected."""
    expected = board_corners(mapper, rect)
    seq, errors = current_seq(s), []
    for _ in range(frames):
        frame = s.camera.wait_frame(seq, 2.0)
        if frame is None:
            break
        seq = frame.seq
        quad = canvas_quad(frame.image)
        errors.append(None if quad is None else round(float(np.max(np.linalg.norm(quad - expected, axis=1))), 1))
    good = sum(e is not None and e <= MOVE_PX for e in errors)
    return {"trusted": good >= 3, "good": good, "errors_px": errors}


def watched(controller):
    """What the setup watch sees as the bright region. D95: the bars and the workspace are light too, so the whole
    projection is one bright region, as in Invisible Canvas (D58): its outline is watched, the same whatever is open.
    D96, the dark theme: the bars dark again, so the white area (the board card and, joined by a light strip, the AI
    panel) is watched, as D91b did."""
    if theme.CURRENT == "dark":
        return controller.layout.card(controller.board_rect)
    from ..learning.layout import Rect
    w, h = controller.layout.size
    return Rect(0, 0, w, h)


def open_on_laptop(url: str) -> None:
    """D97: a page in the laptop's own browser (the projector keeps the board), without holding up the frame."""
    import threading
    import webbrowser
    threading.Thread(target=webbrowser.open, args=(url, 2), name="open-url", daemon=True).start()


def _busy_fps(records: list, busy: list, state: bool) -> float | None:
    """D89: the frame rate over the frames whose AI-busy flag is `state` (blocks of consecutive frames)."""
    times = [r["t"] for r, b in zip(records, busy) if b == state]
    dts = [b - a for a, b in zip(times, times[1:]) if 0 < b - a < 0.5]
    return round(len(dts) / sum(dts), 1) if dts else None


def open_project(store: ProjectStore, args):
    """The project to start with: --project, --new, else the most recent one, else a new one."""
    if getattr(args, "project", None):
        project = store.get(args.project)
        if project is None:
            raise ProjectError(f"no learning project '{args.project}' in {store.root}")
        return project
    if not getattr(args, "new", False):
        recent = store.projects()
        if recent:
            return recent[0]
    return store.create()


def run(config: Config, args, prepared=None) -> int:
    calibration = prepared.calibration if prepared is not None else load_calibration(config.calibration_dir)
    try:
        tracker = prepared.tracker if prepared is not None else HandTracker(**TRACKER_OPTIONS)
    except HandTrackingError as e:
        print(f"cannot start hand tracking: {e}")
        return 2
    store = ProjectStore(projects_dir(config))
    try:
        project = open_project(store, args)
    except ProjectError as e:
        print(f"learn: {e}")
        return 2
    ai_on = config.ai.enabled and not getattr(args, "no_ai", False)
    worker = runner = None
    if ai_on:                                          # D89: the local model, in a background thread
        provider = shared_provider(config.ai, config.root)      # D93: Gemini first, the local model as fallback
        ai = LearningAI(config.ai, provider=provider)
        worker = LearningWorker()
        worker.submit("warm-up", ai.warm_up)           # the model loaded before the first question
        runner = LessonRunner(ai, worker)
    opened = contextlib.nullcontext(prepared.session) if prepared is not None else open_session(config, args)
    records, setup_checks, saves, deleted = [], [], [], []
    sheet_hand = SheetHand()
    with (contextlib.nullcontext() if prepared is not None else tracker), opened as s:
        check_compatible(calibration, s.camera_info.size, s.canvas_size)
        if prepared is not None:                       # D83: checked by `home` before the home screen
            checked = (prepared.mapper, prepared.calibration, prepared.setup_info)
        else:
            checked = checked_mapper(config, s, calibration, no_recalibrate=args.no_recalibrate, title=TITLE)
        if checked is None:
            return 1
        mapper, calibration, setup_info = checked
        size = s.canvas_size
        chosen = settings_store.load(settings_store.path_for(config.root))   # D96: the Settings app's choices
        theme.use(chosen.theme)
        set_dwell(chosen.dwell_s)                      # before the buttons are laid out: they take the hold time
        layout = LearningLayout(size)
        controller = LearningController(layout)
        controller.ai = ai_on
        renderer = LearningRenderer(size)

        def load(p) -> None:
            nonlocal project
            try:
                canvas = store.load_board(p, size)
            except ProjectError as e:
                controller.show_notice(str(e))
                print(f"learn: {e}")
                return
            project = p
            controller.load(canvas, p.title)
            controller.project_id = p.id
            controller.projects = [(q.id, store.label(q)) for q in store.projects()]
            if runner is not None:                     # D89: the board's own lesson
                runner.load(store.load_lesson(p))
                controller.lesson = runner.lesson
                controller.sheet_open = bool(runner.lesson.topic)

        def save(reason: str) -> None:
            if runner is not None:
                store.save_lesson(project, runner.lesson)
            path = store.save(project, controller.canvas)
            saves.append({"t": round(time.perf_counter() - start, 2), "reason": reason, "project": project.id,
                          "strokes": len(controller.canvas.strokes)})
            return path

        start = time.perf_counter()
        load(project)
        if controller.canvas is None or controller.title != project.title:
            return 2
        engine, points = InteractionEngine(), HandPoints(mapper)
        light = None if getattr(args, "no_light", False) else HandLight(LightParams())
        brightness = brightness_check(s, mapper, renderer.render(controller))
        trust = watch_trust(s, mapper, watched(controller))     # D91c: on only where it sees the board right
        print(f"setup watch: {'on' if trust['trusted'] else 'off'} (the board found where expected in "
              f"{trust['good']} of {len(trust['errors_px'])} frames)" + ("" if trust["trusted"] else
              ": move detection unavailable in this light, use Check Setup (or c) after a move"))
        warning = None

        def check_setup(t: float, how: str) -> None:
            """D87: the setup check again, on request; a moved setup is recalibrated (validated) and used at once."""
            nonlocal mapper, calibration, warning, seq
            controller.handle(engine.release(t))       # a pen lift: nothing bridged across the pause
            board = renderer.render(controller)
            for n in range(CHECK_COUNTDOWN_S, 0, -1):
                s.projector.show(with_message(board, (CHECK_TEXT.format(n=n),
                                                      "Keep hands and objects out of the projection.")))
                end = time.perf_counter() + 1.0
                while time.perf_counter() < end:
                    cv2.waitKey(50)
            checked = checked_mapper(config, s, calibration, no_recalibrate=args.no_recalibrate, title=CHECK_TITLE)
            event = {"t": round(t - start, 2), "how": how}
            if checked is None:
                event["status"] = "failed"
                controller.show_notice(CHECK_FAILED, CHECK_FAILED_S)
            else:
                mapper, calibration, info = checked
                points.mapper = mapper
                points.reset()
                warning = None
                event.update(status="recalibrated" if info["recovery"] else "unchanged",
                             setup_variation_px=round(info["setup_variation_px"], 2))
                controller.show_notice("Setup checked: recalibrated." if info["recovery"] else "Setup checked: OK.")
            setup_checks.append(event)
            print(f"setup check ({how}): {event['status']}")
            seq = current_seq(s)

        print(f"learn: {project.title} ({project.id}). {HELP}. Keys: c check the setup, z undo, y redo, s save, "
              "ESC back.")
        s.camera.reset_stats()
        seq, last_t, last_operator = current_seq(s), None, float("-inf")
        saved_version, changed_at = (id(controller.canvas), controller.canvas.version), None
        lesson_version = None if runner is None else (id(runner.lesson), runner.lesson.version)
        ai_frames = []                                 # D89: per frame, an AI request was running (S3-like)
        start = time.perf_counter()
        ended_by = "seconds"
        watch_rect = watched(controller)              # D91: the white card is what the watch sees
        watch = SetupWatch(board_corners(mapper, watch_rect))
        watch_from, watch_events = 0.0, []
        while True:
            frame = s.camera.wait_frame(seq, 2.0)
            if frame is None:
                print("camera stopped delivering frames")
                ended_by = "camera"
                break
            seq, last_t = frame.seq, frame.timestamp
            t0 = time.perf_counter()
            obs = tracker.process(frame.image, frame.timestamp)
            t1 = time.perf_counter()
            shape, hand = points(frame.timestamp, obs)
            step = engine.update(frame.timestamp, hand)
            controller.handle(step.events)
            two = two_fingers(shape)                    # D90: a V over the sheet scrolls it (and presses nothing)
            if (shape is not None and step.cursor is not None and controller.sheet_shown
                    and controller.sheet_geo().rect.contains(step.cursor)):
                sheet_hand.add(shape, two)              # D90b: what the hand over the sheet was read as
            scrolling = controller.two_finger_scroll(step.cursor, two)
            controller.update_pointer(frame.timestamp, None if scrolling else step.cursor)
            home = check = False
            for request in controller.requests:
                if request == "home":
                    home = True
                elif request == "check_setup":
                    check = True
                elif request == "list_projects":
                    controller.projects = [(q.id, store.label(q)) for q in store.projects()]
                elif request.startswith("delete:"):     # D91: the x in RECENT (held 2 s)
                    target = store.get(request[7:])
                    if target is None:
                        controller.show_notice("That board is no longer there.")
                    else:
                        label = store.label(target)
                        store.delete(target)
                        deleted.append({"t": round(frame.timestamp - start, 2), "project": target.id,
                                        "was_open": target.id == project.id})
                        if target.id == project.id:     # the board on show: the next one (or a new one)
                            remaining = store.projects()
                            load(remaining[0] if remaining else store.create())
                            saved_version = (id(controller.canvas), controller.canvas.version)
                        controller.projects = [(q.id, store.label(q)) for q in store.projects()]
                        controller.panel = "recent"
                        controller.show_notice(f"{label} deleted.")
                elif request == "new_project":
                    save("switch")
                    load(store.create())
                    controller.show_notice(f"{controller.title}: a new board.")
                elif request.startswith("open:"):
                    target = store.get(request[5:])
                    if target is None:
                        controller.show_notice("That board is no longer there.")
                    elif target.id != project.id:
                        save("switch")
                        load(target)
                        controller.show_notice(f"{controller.title} opened.")
                elif runner is not None:                # D89: the three modes
                    if request == "understand":
                        ids = controller.live_selection()
                        strokes = [controller.canvas.strokes[i] for i in ids] or list(controller.canvas.strokes.values())
                        runner.understand(board_png(strokes))
                    elif request.startswith("ensure:"):
                        runner.ensure(request[7:])
                    elif request.startswith("retry:"):
                        runner.retry(request[6:])
                    elif request.startswith("newset:"):
                        controller.scroll["practice"] = 0
                        runner.new_set(request[7:])
                    elif request == "evaluate":
                        runner.evaluate(controller.typed)
                    elif request.startswith("research:"):    # D97: Web Research on the typed query
                        runner.research(request[9:])
                    elif request.startswith("web:source:"):      # D97: a source, in the laptop's browser
                        found = runner.lesson.research or {}
                        source = next((s for s in found.get("sources") or [] if str(s["n"]) == request[11:]), None)
                        if source is not None:
                            open_on_laptop(source["url"])
                            controller.show_notice(f"Opened on the laptop: {source['title']}", 6.0)
                    elif request == "web:search":                # D97: the query searched in the browser
                        query = (runner.lesson.research or {}).get("query") or runner.lesson.topic
                        if query:
                            open_on_laptop(research_mod.search_url(query))
                            controller.show_notice(f"Searching the web on the laptop: {query}", 6.0)
                    elif request.startswith("topic:"):   # D92: another reading chosen, or the topic typed
                        if runner.set_topic(request[6:]):
                            controller.lesson = runner.lesson
                            controller.on_topic()
                            runner.ensure(controller.mode)
            controller.requests.clear()
            if runner is not None:
                for event in runner.poll():
                    if event == "topic":                 # a topic was read: the mode on show, from the top
                        controller.lesson = runner.lesson
                        controller.on_topic()
                        runner.ensure(controller.mode)
                controller.lesson = runner.lesson
                for text in runner.notices:
                    controller.show_notice(text, 8.0)
                runner.notices.clear()
                controller.busy = {m: runner.busy(m) for m in MODES}
                controller.ai_status = provider.status          # D93, D94: Gemini / Groq / Ollama / unavailable
                controller.reading = runner.reading
                if controller.sheet_shown:
                    runner.ensure(controller.mode)       # e.g. the rest of a lesson after a retry
                version = (id(runner.lesson), runner.lesson.version)
                if version != lesson_version:
                    lesson_version, changed_at = version, frame.timestamp
                ai_frames.append(worker.busy)
            ink = (id(controller.canvas), controller.canvas.version)
            if ink != saved_version:
                changed_at, saved_version = frame.timestamp, ink
            if changed_at is not None and frame.timestamp - changed_at >= AUTOSAVE_S:
                save("autosave")
                changed_at = None
            lit = None if light is None else light.update(frame.timestamp, projector_landmarks(mapper, obs))
            img = renderer.render(controller, step.cursor, lit)
            if warning is not None:
                img = with_message(img, warning)
            s.projector.show(img)
            key = cv2.pollKey()
            typed_key = 0 < key < 256 and controller.type_key(key)     # D89: an answer being typed takes the keys
            if typed_key:
                key = -1
            t2 = time.perf_counter()
            records.append({"t": frame.timestamp - start, "hand": obs is not None, "mode": step.mode, "two": two,
                            "inference_ms": (t1 - t0) * 1000, "pipeline_ms": (t2 - frame.timestamp) * 1000})
            if time.perf_counter() - last_operator >= 1.0 / OPERATOR_HZ:   # D73: the laptop's view, not every frame
                last_operator = time.perf_counter()
                view = frame.image.copy()
                if obs is not None:
                    draw_skeleton(view, obs.landmarks)
                recent = records[-60:]
                fps = (len(recent) - 1) / max(recent[-1]["t"] - recent[0]["t"], 1e-6) if len(recent) > 1 else 0.0
                s.operator.show(view, lines=[
                    f"AI LEARNING - {controller.title}", f"mode: {step.mode.upper()}   {fps:.1f} fps",
                    f"tool {controller.tool.upper()} | ink {controller.ink} | size {controller.size} | "
                    f"strokes {len(controller.canvas.strokes)} | selected {len(controller.selection)}",
                    f"AI: {'off' if runner is None else ('working: ' + str(worker.running)) if worker.busy else 'ready'}"
                    + (f" | topic: {runner.lesson.topic}" if runner is not None and runner.lesson.topic else ""),
                    f"TYPE THE ANSWER (Enter sends, Esc cancels): {controller.typed}_" if controller.typing else
                    ("TWO FINGERS: scrolling the sheet" if scrolling else HELP),
                    "keys: c check the setup  z undo  y redo  s save  ESC back to the home screen"])
            if check or key in (ord("c"), ord("C")):
                check_setup(frame.timestamp, "button" if check else "key")
                watch.reset(board_corners(mapper, watched(controller)))
            if watched(controller) != watch_rect:     # D91: the sidebar or the AI panel changed the card
                watch_rect = watched(controller)
                watch.reset(board_corners(mapper, watch_rect))
            moved = (watch.update(frame.timestamp, frame.image)
                     if trust["trusted"] and time.perf_counter() >= watch_from else None)
            if moved is not None:                       # D58 / D91: the projector or the camera moved
                print(f"the projection moved by {[round(float(v), 1) for v in moved]} camera px")
                watch_events.append({"t": round(frame.timestamp - start, 2),
                                     "displacement_px": [round(float(v), 1) for v in moved]})
                check_setup(frame.timestamp, "watch")
                if setup_checks[-1]["status"] == "failed":
                    watch_from = time.perf_counter() + 15.0
                    watch_events[-1]["status"] = "failed"
                else:
                    watch_events[-1]["status"] = setup_checks[-1]["status"]
                watch.reset(board_corners(mapper, watched(controller)))
            now = time.perf_counter()
            if key in (ord("z"), ord("Z")):
                controller.undo()
            elif key in (ord("y"), ord("Y")):
                controller.redo()
            elif key in (ord("s"), ord("S")):
                print(f"saved {save('key')}")
            if key == 27 or home:
                ended_by = "home" if home else "esc"
                break
            if args.seconds and now - start >= args.seconds:
                break
        if last_t is not None:                          # end an open stroke cleanly (no hand, after the hold)
            controller.handle(engine.update(last_t + 1.0, None).events)
        camera_stats = s.camera.stats()
        s.projector.show(patterns.blank(size))
        if prepared is not None:                        # a recalibration during the session stays for the next
            prepared.mapper, prepared.calibration = mapper, calibration
    board_path = save("exit")
    if worker is not None:
        worker.close(timeout=0.2)                       # a request still running is abandoned (daemon thread)
    duration = records[-1]["t"] - records[0]["t"] if len(records) > 1 else 0.0
    hand = [r for r in records if r["hand"]]
    losses = sum(1 for a, b in zip(records, records[1:]) if a["hand"] and not b["hand"] and b["t"] - a["t"] < 0.5)
    report = {
        "created_at": now_iso(), "app": "learn", "calibration_created_at": calibration.created_at,
        "setup_check": setup_info, "brightness": brightness, "board_tone_bgr": list(theme.BOARD),
        "project": {"id": project.id, "title": project.title, "board": str(board_path)},
        "duration_s": duration, "frames": len(records), "ended_by": ended_by,
        "processing_fps": (len(records) - 1) / duration if duration > 0 else 0.0,
        "camera_fps": camera_stats.mean_fps,
        "inference_ms": _percentiles([r["inference_ms"] for r in records]),
        "pipeline_ms": _percentiles([r["pipeline_ms"] for r in records]),
        "hand_found": round(len(hand) / len(records), 4) if records else None,
        "hand_losses_per_1000_hand_frames": round(1000 * losses / max(len(hand), 1), 1),
        "mode_frames": dict(Counter(r["mode"] for r in records)),
        "two_finger_frames": sum(r["two"] for r in records),      # D90
        "sheet_hand": sheet_hand.summary(),                       # D90b
        "actions": dict(controller.log), "strokes_on_board": len(controller.canvas.strokes),
        "tool_at_end": controller.tool, "saves": saves,
        "setup_watch": {**watch.summary(), "events": watch_events, **trust},             # D91, D91c
        "setup_checks": setup_checks,
        "deleted": deleted,
        "ai": None if runner is None else {                       # D89
            "provider": {"mode": provider.mode, "status_at_end": provider.status, "gemini_model": provider.gemini_model,
                         "has_key": provider.has_key, "groq_model": provider.groq_model,
                         "groq_vision_model": provider.groq_vision_model, "has_groq_key": provider.has_groq_key,
                         "calls": dict(provider.log), "errors": list(provider.recent)},   # D93, D94 (never a key)
            "by": dict(runner.lesson.by),
            "topic": runner.lesson.topic, "written": runner.lesson.written, "mode_at_end": controller.mode,
            "requests": dict(runner.log), "latency_s": dict(runner.latency),
            "ready": {m: runner.lesson.ready(m) for m in MODES}, "errors": dict(runner.lesson.errors),
            "deep_sections": len(runner.lesson.sections),
            "practice": {"answered": runner.lesson.answered, "right": runner.lesson.right, "level": runner.lesson.level},
            "fps_while_ai_busy": _busy_fps(records, ai_frames, True),
            "fps_while_ai_idle": _busy_fps(records, ai_frames, False)},
    }
    path = save_report(config, "learn", report)
    print(f"{len(records)} frames over {duration:.1f} s: processing {report['processing_fps']:.1f} fps; "
          f"hand found {report['hand_found']}; strokes on the board {report['strokes_on_board']}")
    print(f"board: {board_path}\nreport: {path}")
    return 0
