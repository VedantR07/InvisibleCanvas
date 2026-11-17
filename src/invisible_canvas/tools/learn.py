"""`learn`: AI Learning, the second app (brain.md §9.20). Phase 1: the learning blackboard.

    index finger only               -> use the tool: PEN writes, ERASER rubs out, SELECT loops round strokes
    anything else (open hand, fist) -> cursor only
    cursor held on a button 1 s (CLEAR 2 s) -> press it

The same hand tracking, gestures, light on the hand (D69) and setup check as `draw`; the board, its bars and its
controller are AI Learning's own (`learning/`), and `draw` is not changed by it. Each board is a learning project
(`data/learning/projects/<id>/`): RECENT lists them, NEW BOARD starts one; the open board is saved every few seconds
after a change, when another is opened, and on exit. HOME (or Esc on the laptop) goes back to the home screen.

D87 (the user's choice after M1, 2026-11-17): the board is dark slate, which the in-session setup watch (D58) cannot
see (R44), so there is no automatic move detection here. CHECK SETUP (held 2 s) or C on the laptop runs the setup
check again (the markers; the validated recovery if the projector or camera moved).

Keyboard (laptop): c check the setup, z undo, y redo, s save, ESC back. Report: data/reports/learn-*.json.
"""

from __future__ import annotations

import contextlib
import time
from collections import Counter

import cv2
import numpy as np

from ..calibration.store import check_compatible, load_calibration
from ..config import Config
from ..display import patterns
from ..display.handlight import HandLight, LightParams
from ..interaction.engine import InteractionEngine
from ..learning import theme
from ..learning.controller import LearningController
from ..learning.layout import LearningLayout
from ..learning.project import ProjectError, ProjectStore
from ..learning.render import LearningRenderer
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
    opened = contextlib.nullcontext(prepared.session) if prepared is not None else open_session(config, args)
    records, setup_checks, saves = [], [], []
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
        layout = LearningLayout(size)
        controller = LearningController(layout)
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
            controller.projects = [(q.id, q.title) for q in store.projects()]

        def save(reason: str) -> None:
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
        start = time.perf_counter()
        ended_by = "seconds"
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
            controller.update_pointer(frame.timestamp, step.cursor)
            home = check = False
            for request in controller.requests:
                if request == "home":
                    home = True
                elif request == "check_setup":
                    check = True
                elif request == "list_projects":
                    controller.projects = [(q.id, q.title) for q in store.projects()]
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
            controller.requests.clear()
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
            t2 = time.perf_counter()
            records.append({"t": frame.timestamp - start, "hand": obs is not None, "mode": step.mode,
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
                    HELP, "keys: c check the setup  z undo  y redo  s save  ESC back to the home screen"])
            if check or key in (ord("c"), ord("C")):
                check_setup(frame.timestamp, "button" if check else "key")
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
        "actions": dict(controller.log), "strokes_on_board": len(controller.canvas.strokes),
        "tool_at_end": controller.tool, "saves": saves,
        "setup_watch": "off (D87: the dark board, R44)", "setup_checks": setup_checks,
    }
    path = save_report(config, "learn", report)
    print(f"{len(records)} frames over {duration:.1f} s: processing {report['processing_fps']:.1f} fps; "
          f"hand found {report['hand_found']}; strokes on the board {report['strokes_on_board']}")
    print(f"board: {board_path}\nreport: {path}")
    return 0
