"""`draw` and `gestures` tools (Phase 2) with a fake session: real setup check on the synthetic camera, a fake
tracker that returns synthetic hands of a scheduled shape, and the real engine, controller and canvas."""

import argparse
import contextlib
import copy
import dataclasses
import json
import threading
import time
import tomllib
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from synthetic_camera import CAMERA, FakeSession, SyntheticScene
from synthetic_hand import CURLED, EXTENDED, hand, to_image
from test_auto import auto_calibration

from invisible_canvas.ai.client import AIAnswer
from invisible_canvas.ai.recognize import LineRecognizer
from invisible_canvas.calibration.store import save_calibration
from invisible_canvas.config import DEFAULT_CONFIG_PATH, config_from_dict
from invisible_canvas.interaction.engine import EngineParams
from invisible_canvas.mapping.mapper import CoordinateMapper
from invisible_canvas.tools import draw as draw_tool
from invisible_canvas.tools import gestures as gestures_tool
from invisible_canvas.tools import tracking_session
from invisible_canvas.vision.gestures import OPEN, OTHER, PINCH, POINT
from invisible_canvas.vision.hands import AcquisitionStats, HandObservation

SHAPES = {
    POINT: dict(index=EXTENDED, middle=CURLED, ring=CURLED, pinky=CURLED, thumb="tucked"),
    OPEN: dict(thumb="spread"),
    PINCH: dict(index=(20, 25, 10), thumb="pinch"),
    OTHER: dict(index=CURLED, middle=CURLED, ring=CURLED, pinky=CURLED, thumb="tucked"),
}


def observation(shape, tip_camera):
    world = hand(**SHAPES[shape])
    lm = to_image(world, scale_px_per_m=900.0)
    lm = lm - lm[8] + np.asarray(tip_camera)
    return HandObservation((float(lm[8, 0]), float(lm[8, 1])), lm, "Right", 0.9, world=world)


class OfflineRecognizer:
    """The Smart Lines reader of `draw` tests that do not bring their own (D67): its warm-up runs at every `draw`
    start with the AI on, and must not reach a real Ollama in a test."""

    def __init__(self, cfg):
        pass

    def warm_up(self):
        return {"answered": False, "error": "offline test", "latency_s": 0.0}

    def read(self, png):
        return {"ok": False, "written": "", "text": "", "error": "offline test", "latency_s": 0.0}


def run_tool(tool, tmp_path, monkeypatch, argv, schedule, ai_enabled=False, keys=None, voice_enabled=False,
             browser=None, split=None):
    """schedule(seconds since the first tracked frame, mapper) -> (shape, tip in projector px) or None.
    ai_enabled: `[ai] enabled` for the run (default False: no test reaches a real Ollama unless it asks with
    `--ai` and a fake assistant); None keeps the shipped config's value (D57: on).
    keys(seconds) -> a key code or -1: what cv2.pollKey and cv2.waitKey return (default: no key).
    voice_enabled: `[voice] enabled` (D75; default False: the toolbar as the tests lay it out, no microphone)."""
    with open(DEFAULT_CONFIG_PATH, "rb") as f:
        data = copy.deepcopy(tomllib.load(f))
    if ai_enabled is not None:
        data["ai"]["enabled"] = ai_enabled
    data["voice"]["enabled"] = voice_enabled
    config = config_from_dict(data, root=tmp_path)
    scene = SyntheticScene()
    calibration = auto_calibration(scene)
    save_calibration(calibration, config.calibration_dir)
    mapper = CoordinateMapper.from_calibration(calibration)

    class Camera:
        def __init__(self):
            self.seq, self.frame = 0, None
            self.image = np.full((CAMERA[1], CAMERA[0], 3), 140, np.uint8)

        def wait_frame(self, after_seq=0, timeout=1.0):
            time.sleep(0.004)                       # a frame every few ms: time-based schedules stay stable
            self.seq += 1
            self.frame = SimpleNamespace(image=self.image, seq=self.seq, timestamp=time.perf_counter())
            return self.frame

        def latest(self):
            return self.frame or self.wait_frame()

        reset_stats = lambda self: None                                       # noqa: E731
        stats = lambda self: SimpleNamespace(mean_fps=60.0, read_failures=0)  # noqa: E731

    shown = []
    state = {}

    class FakeTracker:
        stats = AcquisitionStats()
        action = "fake"

        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *e):
            pass

        def process(self, image, t):
            state.setdefault("t0", t)
            planned = schedule(t - state["t0"], mapper)
            if planned is None:
                return None
            shape, tip, *in_view = planned                      # optional 3rd item: the fingertip in view
            obs = observation(shape, mapper.projector_to_camera([tip])[0])
            return obs if not in_view or in_view[0] else dataclasses.replace(obs, tip_in_view=False)

    @contextlib.contextmanager
    def fake_session(config, args, **kw):
        s = FakeSession()
        s.camera = Camera()
        s.projector = SimpleNamespace(show=lambda image: shown.append(image))
        s.browser = browser                                # D99, D100: the browser on the board (a stand-in), or none
        s.split = split                                    # D100: the laptop's split screen (a stand-in), or none
        yield s

    monkeypatch.setattr(tool, "open_session", fake_session)
    monkeypatch.setattr(tool, "HandTracker", FakeTracker)
    if getattr(tool, "LineRecognizer", None) is LineRecognizer:          # D67: unless the test brought its own
        monkeypatch.setattr(tool, "LineRecognizer", OfflineRecognizer)
    monkeypatch.setattr(tracking_session, "CameraMeasure", lambda s, title, **k: scene)
    key = (lambda *a: -1) if keys is None else (lambda *a: keys(time.perf_counter() - state["t0"]) if state else -1)
    monkeypatch.setattr(cv2, "waitKey", key)
    monkeypatch.setattr(cv2, "pollKey", key)
    parser = argparse.ArgumentParser()
    tool.add_parser(parser.add_subparsers())
    code = tool.run(config, parser.parse_args(argv))
    return code, config, shown


def test_draw_draws_one_stroke_and_saves_the_canvas(tmp_path, monkeypatch):
    def schedule(s, mapper):
        if s < 0.25:
            return OTHER, (300.0, 300.0)
        if s < 0.75:
            return POINT, (300.0 + 600 * (s - 0.25), 300.0)        # a horizontal line, 300 px long
        return OTHER, (600.0, 300.0)

    code, config, shown = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "1.2"], schedule)
    assert code == 0
    report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
    assert report["actions"].get("strokes") == 1 and report["strokes_on_canvas"] == 1
    assert report["setup_check"]["setup_variation_px"] < 2.0 and report["mode_entries"].get("draw") == 1
    canvas = json.loads(open(report["canvas"]["json"]).read())
    (stroke,) = canvas["strokes"]
    xs = [p[0] for p in stroke["points"]]
    assert min(xs) < 320 and max(xs) > 560 and all(abs(p[1] - 300) < 3 for p in stroke["points"])
    assert shown and shown[-1].shape == (720, 1280, 3)


def test_draw_erases_with_the_eraser_tool_and_undoes_by_dwell(tmp_path, monkeypatch):
    from invisible_canvas.canvas.toolbar import Toolbar
    tb = Toolbar((1280, 720))
    eraser, undo = tb.button("eraser").centre, tb.button("undo").centre

    def schedule(s, mapper):
        if s < 0.5:
            return POINT, (300.0 + 600 * s, 200.0)                  # pen: a line from x 300 to 600
        if s < 0.6:
            return OTHER, (640.0, 400.0)
        if s < 1.9:
            return OTHER, eraser                                     # rest on ERASER for 1.3 s: press
        if s < 2.0:
            return OTHER, (450.0, 120.0)
        if s < 2.4:
            return POINT, (450.0, 120.0 + 400 * (s - 2.0))          # swipe down across the line at x 450
        if s < 2.5:
            return OTHER, (640.0, 400.0)
        if s < 3.8:
            return OTHER, undo                                       # rest on UNDO: the erase is undone
        return OTHER, (640.0, 400.0)

    code, config, _ = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "4.2"], schedule)
    report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
    actions = report["actions"]
    assert actions.get("strokes") == 1 and actions.get("press:eraser") == 1
    assert actions.get("erase_strokes") == 1 and actions.get("press:undo") == 1 and actions.get("undo") == 1
    assert report["strokes_on_canvas"] == 1 and report["tool_at_end"] == "eraser"


def test_open_hand_and_fist_never_draw(tmp_path, monkeypatch):
    def schedule(s, mapper):
        return (OPEN if int(s * 4) % 2 else OTHER), (300.0 + 200 * s, 300.0)

    code, config, _ = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "1.5"], schedule)
    report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
    assert report["strokes_on_canvas"] == 0 and "draw" not in report["mode_entries"]


def test_g1_prime_evaluation_pass_and_failures():
    shape_for = {"point": POINT, "open": OPEN, "fist": OTHER}

    def records(rate_ok=True, draw_glitch=False, hand=True):
        out, t = [], 0.0
        for name in gestures_tool.EXPECTED:
            for phase, n in (("wait", 5), ("prepare", 40), ("hold", 60)):    # prepare 0.74 s > lift_s
                for k in range(n):
                    shape = shape_for[name]
                    if phase == "hold" and not rate_ok and name == "point" and k % 10 == 0:
                        shape = OTHER                                # 90 % POINT
                    if draw_glitch and name == "fist" and phase == "hold" and 20 <= k < 28:
                        shape = POINT                                # 8 frames: long enough to enter DRAW
                    out.append({"t": t, "prompt": name, "phase": phase, "shape": shape if hand else None})
                    t += 1 / 54
        return out

    ok = gestures_tool.evaluate(records())
    assert ok["pass"] and all(p["rate"] == 1.0 for p in ok["prompts"].values())
    assert gestures_tool.evaluate(records())["prompts"]["fist"]["expected"] == gestures_tool.NOT_POINT
    low = gestures_tool.evaluate(records(rate_ok=False))
    assert not low["pass"] and low["prompts"]["point"]["rate"] == pytest.approx(0.9) and low["evaluable"]
    glitch = gestures_tool.evaluate(records(draw_glitch=True))
    assert glitch["draw_frames_in_non_point_holds"] > 0 and not glitch["pass"]
    assert glitch["prompts"]["fist"]["rate"] == pytest.approx(52 / 60)
    none = gestures_tool.evaluate(records(hand=False))
    assert not none["evaluable"] and not none["pass"]


def test_gestures_tool_records_frames_and_reports(tmp_path, monkeypatch):
    plan = [POINT, OPEN, OTHER]

    def schedule(s, mapper):                     # roughly each prompt's shape (prompts last ~0.55 s each)
        return plan[min(int(s / 0.55), len(plan) - 1)], (640.0, 360.0)

    code, config, _ = run_tool(gestures_tool, tmp_path, monkeypatch,
                               ["gestures", "--rounds", "1", "--prepare", "0.15", "--hold", "0.35"], schedule)
    report = json.loads(sorted(config.reports_dir.glob("gestures-*.json"))[-1].read_text())
    assert report["completed"]
    frames = [json.loads(l) for l in open(report["frames_file"])]
    assert {f["prompt"] for f in frames} == set(gestures_tool.EXPECTED)
    with_hand = [f for f in frames if f["shape"] is not None]
    assert with_hand and len(with_hand[0]["landmarks"]) == 21 and len(with_hand[0]["world"]) == 21
    assert set(report["g1"]["prompts"]) == set(gestures_tool.EXPECTED)
    assert code in (0, 1)


def test_g1_prime_evaluation_runs_the_engine_with_the_keep_drawing_flag():
    # A hand still inside the keep-drawing band when the OPEN hold starts keeps the engine in DRAW (D47).
    out, t = [], 0.0
    for name, phase, n, shape, keeps in (("point", "hold", 30, POINT, True), ("open", "prepare", 40, OTHER, True),
                                         ("open", "hold", 60, OPEN, False)):
        for _ in range(n):
            out.append({"t": t, "prompt": name, "phase": phase, "shape": shape, "keeps": keeps})
            t += 1 / 54
    kept = gestures_tool.evaluate(out)["draw_frames_in_non_point_holds"]
    assert kept == pytest.approx(EngineParams().lift_s * 54, abs=2)          # D49: the pen lifts 0.6 s later
    for r in out:
        r.pop("keeps")
    assert gestures_tool.evaluate(out)["draw_frames_in_non_point_holds"] == 0


def angle_records(found=1.0, rate_ok=True):
    """Synthetic G1'' records: every pointing angle POINT, open/fist not; `found` of the hold frames with a hand."""
    out, t = [], 0.0
    for name, expected in gestures_tool.ANGLE_EXPECTED.items():
        for phase, n in (("prepare", 40), ("hold", 60)):
            for k in range(n):
                shape = POINT if expected == POINT else (OPEN if name == "open" else OTHER)
                if phase == "hold" and k >= round(60 * found) and expected == POINT:
                    shape = None
                if not rate_ok and name == "up" and phase == "hold" and k % 10 == 0:
                    shape = OTHER
                out.append({"t": t, "prompt": name, "round": 1, "phase": phase, "shape": shape,
                            "keeps": shape == POINT})
                t += 1 / 54
    return out


def test_g1_double_prime_needs_the_hand_found_at_every_angle():
    args = dict(expected=gestures_tool.ANGLE_EXPECTED, min_found=gestures_tool.G1PP_FOUND)
    ok = gestures_tool.evaluate(angle_records(), **args)
    assert ok["pass"] and "G1''" in ok["criterion"] and ok["prompts"]["up"]["found_rate"] == 1.0
    lost = gestures_tool.evaluate(angle_records(found=0.8), **args)                # 48 of 60 hold frames
    assert not lost["pass"] and lost["evaluable"]
    assert lost["prompts"]["sideways"]["rate"] == 1.0 and not lost["prompts"]["sideways"]["pass"]
    assert gestures_tool.evaluate(angle_records(found=0.8), expected=gestures_tool.ANGLE_EXPECTED)["pass"]  # G1' rule
    rare = gestures_tool.evaluate(angle_records(found=0.3), **args)                # 18 hand frames: still a FAIL
    assert rare["evaluable"] and not rare["prompts"]["up"]["pass"]
    assert not gestures_tool.evaluate(angle_records(rate_ok=False), **args)["pass"]


def test_timing_uses_the_g6_limits():
    fast = [{"t": k / 50, "pipeline_ms": 20.0} for k in range(100)]
    assert gestures_tool.timing(fast)["pass"] and gestures_tool.timing(fast)["processing_fps"] == pytest.approx(50)
    assert not gestures_tool.timing([{"t": k / 50, "pipeline_ms": 40.0} for k in range(100)])["pass"]
    assert not gestures_tool.timing([{"t": k / 20, "pipeline_ms": 20.0} for k in range(100)])["pass"]


def test_angles_recording_with_video_then_replay(tmp_path, monkeypatch):
    from invisible_canvas.tools import replay as replay_tool
    names = [p[0] for p in gestures_tool.ANGLE_PROMPTS]
    shape_of = {name: (POINT if e == POINT else OPEN if name == "open" else OTHER)
                for name, e in gestures_tool.ANGLE_EXPECTED.items()}

    def schedule(s, mapper):                     # roughly each prompt's shape (prompts last ~0.55 s each)
        return shape_of[names[min(int(s / 0.55), len(names) - 1)]], (640.0, 360.0)

    code, config, shown = run_tool(gestures_tool, tmp_path, monkeypatch,
                                   ["gestures", "--angles", "--video", "--rounds", "1", "--prepare", "0.15",
                                    "--hold", "0.35"], schedule)
    report = json.loads(sorted(config.reports_dir.glob("gestures-*.json"))[-1].read_text())
    assert report["test"] == "G1''" and report["prompt_set"] == "angles" and report["completed"]
    assert set(report["g1"]["prompts"]) == set(names) and "processing_fps" in report["timing"]
    rows = [json.loads(l) for l in open(report["frames_file"])]
    with_video = [r for r in rows if r["video_index"] is not None]
    assert report["video"]["frames"] == len(with_video) > 0
    assert report["video"]["frames"] + report["video"]["dropped"] == len(rows)
    assert [r["video_index"] for r in with_video] == list(range(len(with_video)))
    assert all("pipeline_ms" in r and "keeps" in r for r in rows)

    folder = config.reports_dir.parent / "diagnostics" / report["frames_file"].replace("\\", "/").split("/")[-2]
    prompt_at = {r["t"]: r["prompt"] for r in rows}

    class PromptTracker:                         # stands in for MediaPipe: the prompted shape, every frame
        def __init__(self, *a, **k):
            self.frames = 0

        def __enter__(self):
            return self

        def __exit__(self, *e):
            pass

        def process(self, image, t):
            assert image.shape == (1080, 1920, 3)
            self.frames += 1
            return observation(shape_of[prompt_at[t]], (900.0, 500.0))

    tracker = PromptTracker()
    records = replay_tool.replay(folder, tracker)
    assert tracker.frames == len(records) == len(with_video)
    summary = replay_tool.summarize(records, gestures_tool.ANGLE_EXPECTED, gestures_tool.G1PP_FOUND)
    assert all(p["rate"] == 1.0 for p in summary["overall"]["prompts"].values() if p["hand_frames"])
    assert set(summary["rounds"]) == {"1"} and 0.0 <= summary["shape_agreement_with_live"] <= 1.0

    monkeypatch.setattr(replay_tool, "HandTracker", PromptTracker)
    parser = argparse.ArgumentParser()
    replay_tool.add_parser(parser.add_subparsers())
    replay_tool.run(config, parser.parse_args(["replay", str(folder)]))
    saved = json.loads(sorted(config.reports_dir.glob("replay-*.json"))[-1].read_text())
    assert saved["test"] == "G1''" and saved["frames"] == len(with_video)


def test_replay_refuses_a_recording_without_video(tmp_path):
    from invisible_canvas.tools import replay as replay_tool
    (tmp_path / "frames.jsonl").write_text("")
    with pytest.raises(replay_tool.ReplayError):
        replay_tool.load_rows(tmp_path)


def test_g8_evaluation_compares_light_off_and_on():
    def recs(found_off, found_on, fps=50.0, pipe=20.0):
        out, t = [], 0.0
        for rnd in (1, 2, 3, 4):
            on = rnd % 2 == 0
            for name, expected in gestures_tool.ANGLE_EXPECTED.items():
                for k in range(60):
                    seen = k < round(60 * (found_on if on else found_off))
                    shape = (POINT if expected == POINT else OPEN) if seen else None
                    out.append({"t": t, "prompt": name, "round": rnd, "phase": "hold", "shape": shape,
                                "light": on, "pipeline_ms": pipe})
                    t += 1 / fps
                t += 3.0                                                 # the next prompt's gate and prepare
        return out
    ok = gestures_tool.evaluate_light(recs(0.7, 0.95), gestures_tool.ANGLE_EXPECTED)
    assert ok["pass"] and ok["off"]["found_rate"] == pytest.approx(0.7, abs=0.01)
    assert ok["on"]["found_rate"] == pytest.approx(0.95, abs=0.01) and ok["timing_light_on"]["processing_fps"] == pytest.approx(50)
    assert not gestures_tool.evaluate_light(recs(0.7, 0.85), gestures_tool.ANGLE_EXPECTED)["pass"]   # < 90 %
    assert not gestures_tool.evaluate_light(recs(0.98, 0.93), gestures_tool.ANGLE_EXPECTED)["pass"]  # worse than off
    assert not gestures_tool.evaluate_light(recs(0.7, 0.95, pipe=40.0), gestures_tool.ANGLE_EXPECTED)["pass"]


def test_gestures_busy_light_ab_records_the_light_per_round(tmp_path, monkeypatch):
    names = [p[0] for p in gestures_tool.ANGLE_PROMPTS]
    shape_of = {n: (POINT if e == POINT else OPEN if n == "open" else OTHER) for n, e in gestures_tool.ANGLE_EXPECTED.items()}

    def schedule(s, mapper):
        return shape_of[names[min(int(s / 0.55), len(names) - 1) % len(names)]], (640.0, 400.0)

    code, config, shown = run_tool(gestures_tool, tmp_path, monkeypatch,
                                   ["gestures", "--angles", "--busy", "--light", "ab", "--rounds", "2",
                                    "--prepare", "0.15", "--hold", "0.35"], schedule)
    report = json.loads(sorted(config.reports_dir.glob("gestures-*.json"))[-1].read_text())
    assert report["test"] == "G8" and report["busy"] and report["light"] == "ab" and report["g8"] is not None
    rows = [json.loads(l) for l in open(report["frames_file"])]
    assert {r["light"] for r in rows if r["round"] == 1} == {False} and {r["light"] for r in rows if r["round"] == 2} == {True}
    assert shown[-2].shape == (720, 1280, 3)


def test_draw_light_is_on_by_default_and_no_light_turns_it_off(tmp_path, monkeypatch):
    # D69 (user decision 2026-10-29): the light on the hand is on by default; --no-light switches it off for a
    # session; --light is still accepted. A stroke under the hovering hand shows only without the light.
    def schedule(s, mapper):
        if s < 0.4:
            return POINT, (580.0 + 300 * s, 360.0)                # a stroke along y = 360 ...
        return OTHER, (640.0, 360.0)                              # ... then the hand hovers over it
    for name, argv, lit in (("default", [], True), ("light", ["--light"], True), ("no-light", ["--no-light"], False)):
        code, config, shown = run_tool(draw_tool, tmp_path / name, monkeypatch, ["draw", "--seconds", "1.2", *argv],
                                       schedule)
        report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
        assert code == 0 and report["light"] is lit and report["strokes_on_canvas"] == 1, name
        assert (report["light_ab"]["on" if lit else "off"]["frames"] > 0 and report["light_ab"]["toggles"] == []), name
        frame = shown[-2]                                     # the last canvas frame before the closing blank
        assert (frame[360, 640].tolist() == [255, 255, 255]) is lit, name     # white over the stroke under the hand


def test_the_l_key_switches_the_light_on_the_hand_and_both_states_are_reported(tmp_path, monkeypatch):
    # D68: a stroke, then the hand hovering over it; `l` at 1.5 s (on) and 3.0 s (off). The light covers the stroke
    # under the hand only while on, the stroke is stored unchanged, the key makes no ink, both states are reported.
    def schedule(s, mapper):
        if s < 0.6:
            return POINT, (560.0 + 300 * s, 360.0)                # a stroke along y = 360
        return OTHER, (650.0, 360.0)                              # then hovering over it

    queue = [(1.5, ord("l")), (3.0, ord("L"))]

    def keys(s):
        return queue.pop(0)[1] if queue and s >= queue[0][0] else -1

    code, config, shown = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "4.0", "--trace", "--no-light"],
                                   schedule, keys=keys)            # (D69: on by default; started off here)
    report, trace = draw_report(config)
    ab = report["light_ab"]
    assert code == 0 and report["light"] is False and queue == []
    assert [t["on"] for t in ab["toggles"]] == [True, False] and 1.4 < ab["toggles"][0]["t"] < ab["toggles"][1]["t"]
    assert ab["on"]["frames"] > 20 and ab["on"]["lit_frames"] > 20 and ab["on"]["ink_points"] == 0
    assert ab["off"]["lit_frames"] == 0 and ab["off"]["ink_points"] > 0 and ab["off"]["hand_found"] > 0.9
    assert sum(line["light_on"] for line in trace) == ab["on"]["frames"]
    assert report["actions"]["strokes"] == 1 and report["strokes_on_canvas"] == 1          # no ink from the key
    stroke_pixel = [f[360, 650].tolist() for f in shown if f.shape[:2] == (720, 1280)]
    assert [255, 255, 255] in stroke_pixel                     # under the hand while the light was on ...
    assert shown[-2][360, 650].tolist() != [255, 255, 255]     # ... and the stroke back after it was switched off


def test_the_bracket_keys_make_the_light_tighter_or_looser(tmp_path, monkeypatch):
    # D70: [ tighter, ] looser (4 px a step, 0 .. 32 px): recorded, and the light drawn with it
    def schedule(s, mapper):
        return OTHER, (640.0, 360.0)

    queue = [(0.5, ord("[")), (0.7, ord("[")), (0.9, ord("[")), (1.1, ord("]"))]

    def keys(s):
        return queue.pop(0)[1] if queue and s >= queue[0][0] else -1

    code, config, shown = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "1.6"], schedule, keys=keys)
    report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
    m = report["light_margin_px"]
    assert code == 0 and queue == [] and m["start"] == 8.0 and m["end"] == 4.0
    assert [c["margin_px"] for c in m["changes"]] == [4.0, 0.0, 0.0, 4.0]                 # never below 0
    assert report["light"] is True and report["light_ab"]["on"]["lit_frames"] > 0


def test_the_light_keys_are_text_while_a_question_or_a_line_is_typed():
    from invisible_canvas.canvas.model import Canvas
    from invisible_canvas.canvas.toolbar import Toolbar
    from invisible_canvas.interaction.drawing import DrawingController
    from invisible_canvas.interaction.engine import STROKE_END, STROKE_POINT, STROKE_START, Event
    ctl = DrawingController(Canvas((1280, 720)), Toolbar((1280, 720), ai=True))
    ctl.handle([Event(STROKE_START, 0.0, (300, 150)), Event(STROKE_POINT, 0.0, (400, 150)), Event(STROKE_END, 0.0)])
    toggled, sized = [], []
    draw_tool.handle_keys([ord("l"), ord("["), ord("]")], ctl, 0.0, {"until": 0.0}, [], lambda: None,
                          lambda: toggled.append(1), sized.append)
    assert toggled == [1] and sized == [-1, 1]
    ctl.press("ai")
    ctl.press("ai:ask")
    draw_tool.handle_keys([ord("l"), ord("["), ord("]")], ctl, 0.0, {"until": 0.0}, [], lambda: None,
                          lambda: toggled.append(1), sized.append)
    assert toggled == [1] and sized == [-1, 1] and ctl.panel["question"] == "l[]"   # typed, not the light


def test_draw_with_ai_asks_through_the_panel_and_reports_the_answer(tmp_path, monkeypatch):
    # D51 end to end with a fake Claude: a stroke, AI button by dwell, SUMMARIZE by dwell, the answer back.
    from invisible_canvas.ai.client import AIAnswer
    from invisible_canvas.canvas.panel import AIPanel
    from invisible_canvas.canvas.toolbar import Toolbar
    tb = Toolbar((1280, 720), ai=True)
    ai_button = tb.button("ai").centre
    summarize = next(b for b in AIPanel((1280, 720), tb.top).buttons if b.name == "ai:summarize").centre
    asked = []

    class FakeAssistant:
        def __init__(self, cfg, client=None):
            pass

        def ask(self, action, png, context=None):
            asked.append((action, png))
            time.sleep(0.3)                                       # the frame loop keeps running meanwhile
            return AIAnswer(action, ok=True, transcription="hi", result="A greeting.", latency_s=0.3)

    monkeypatch.setattr(draw_tool, "ClaudeAssistant", FakeAssistant)
    monkeypatch.setattr(draw_tool, "LocalAssistant", FakeAssistant)               # D52: local is the default
    monkeypatch.setattr(draw_tool, "ProviderAssistant", FakeAssistant)   # D93

    def schedule(s, mapper):
        if s < 0.5:
            return POINT, (300.0 + 400 * s, 300.0)                # a stroke
        if s < 1.4:
            return OTHER, (500.0, 400.0)                          # pen lifts (D49: 0.6 s)
        if s < 2.7:
            return OTHER, ai_button                               # AI button: open the panel
        if s < 2.8:
            return OTHER, (500.0, 400.0)
        if s < 4.1:
            return OTHER, summarize                               # SUMMARIZE
        return OTHER, (500.0, 400.0)

    code, config, shown = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "5.0", "--ai", "--trace"],
                                   schedule)
    report, trace = draw_report(config)
    ai = report["ai"]
    assert sum(line["ai_busy"] for line in trace) == ai["busy_frames"]       # per frame in the trace (§9.13)
    assert report["actions"].get("press:ai") == 1 and report["actions"].get("press:ai:summarize") == 1
    assert ai["requests"] == 1 and len(ai["answers"]) == 1 and ai["answers"][0]["ok"]
    assert asked and asked[0][0] == "summarize" and asked[0][1][:4] == b"\x89PNG"
    assert ai["busy_frames"] > 5 and ai["busy_processing_fps"] > 30            # S3 in the fake session
    assert list((config.root / "data" / "ai").glob("*-summarize.json"))


# -- D59: pages ---------------------------------------------------------------------------------------------------

def test_pages_by_dwell_are_saved_and_resumed(tmp_path, monkeypatch):
    from invisible_canvas.canvas.panel import BoardPanel
    from invisible_canvas.canvas.toolbar import Toolbar
    pages = Toolbar((1280, 720)).button("pages").centre
    add = next(b for b in BoardPanel((1280, 720)).buttons if b.name == "board:add").centre

    def schedule(s, mapper):
        if s < 0.6:
            return POINT, (200.0 + 300 * s, 300.0)                 # page 1
        if s < 1.4:
            return OTHER, (500.0, 400.0)                           # pen lifts
        if s < 2.6:
            return OTHER, pages                                    # PAGES: the board panel opens
        if s < 2.7:
            return OTHER, (500.0, 400.0)
        if s < 3.9:
            return OTHER, add                                      # + PAGE
        if s < 4.0:
            return OTHER, (300.0, 450.0)
        if s < 4.6:
            return POINT, (200.0 + 300 * (s - 4.0), 450.0)         # page 2
        return OTHER, (500.0, 500.0)

    code, config, _ = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "5.8"], schedule)
    report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
    board = report["board"]
    assert code == 0 and report["actions"]["page:add"] == 1 and report["actions"]["press:pages"] == 1
    assert board["pages"] == 2 and board["current"] == 2 and board["strokes_per_page"] == [1, 1]
    assert report["strokes_on_canvas"] == 1                                        # the current page
    saved = json.load(open(board["json"], encoding="utf-8"))
    assert saved["format"] == "invisible-canvas/board" and len(saved["pages"]) == 2
    assert len(list((config.root / "data" / "canvas").glob("board-*-p*.png"))) == 2

    time.sleep(1.1)                                                                # a new report / board stamp
    code, config, _ = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "0.4", "--resume"],
                               lambda s, mapper: (OTHER, (640.0, 360.0)))
    report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
    assert code == 0 and report["board"]["pages"] == 2 and report["board"]["strokes_per_page"] == [1, 1]
    assert report["board"]["current"] == 2


# -- D62: Smart Lines ------------------------------------------------------------------------------------------------

def test_smart_lines_by_dwell_are_saved_and_resumed(tmp_path, monkeypatch):
    from invisible_canvas.canvas.lines import LinesLayout
    from invisible_canvas.canvas.toolbar import Toolbar
    tb = Toolbar((1280, 720))
    lines_button = tb.button("lines").centre
    complete = LinesLayout((1280, 720), tb.top).buttons[0].centre

    def schedule(s, mapper):
        if s < 1.2:
            return OTHER, lines_button                             # LINES
        if s < 1.4:
            return OTHER, (300.0, 480.0)
        if s < 2.0:
            return POINT, (300.0 + 300 * (s - 1.4), 480.0)         # a line in the writing zone
        if s < 3.0:
            return OTHER, (600.0, 480.0)                           # pen lifts
        if s < 4.2:
            return OTHER, complete                                 # COMPLETE LINE
        if s < 4.4:
            return OTHER, (300.0, 520.0)
        if s < 5.0:
            return POINT, (300.0 + 300 * (s - 4.4), 520.0)         # the next line, left unfinished
        return OTHER, (600.0, 520.0)

    code, config, _ = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "6.2", "--trace"], schedule)
    report, trace = draw_report(config)
    assert code == 0 and report["actions"]["press:lines"] == 1 and report["actions"]["lines:complete"] == 1
    expected = {"page": 1, "lines": 1, "line_ids": [1], "line_strokes": [1], "unfinished_strokes": 1,
                "status": {"failed": 1}}                                           # D64: the AI is off here
    (entry,) = report["smart_lines"]
    assert {k: entry[k] for k in expected} == expected and "AI is off" in entry["line_details"][0]["error"]
    assert report["line_recognition"] is None
    assert report["strokes_on_canvas"] == 0 and report["tool_at_end"] == "lines"   # no freehand ink
    assert any(line["tool"] == "lines" for line in trace)
    saved = json.load(open(report["board"]["json"], encoding="utf-8"))
    assert len(saved["smart_lines"][0]["lines"]) == 1 and len(saved["smart_lines"][0]["unfinished"]) == 1

    time.sleep(1.1)                                                                # a new report / board stamp
    code, config, _ = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "0.4", "--resume"],
                               lambda s, mapper: (OTHER, (640.0, 300.0)))
    report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
    (entry,) = report["smart_lines"]
    assert code == 0 and {k: entry[k] for k in expected} == expected


def test_a_smart_line_is_read_in_the_background_and_confirmed_with_ok(tmp_path, monkeypatch):
    # D64 end to end with a fake reader (no Ollama): LINES, a line, DONE; the reading comes back while the frames
    # go on; OK by dwell. The report, the board file and data/ai/lines/ have it.
    from invisible_canvas.canvas.lines import LinesLayout
    from invisible_canvas.canvas.toolbar import Toolbar
    tb = Toolbar((1280, 720), ai=True)
    lines_button = tb.button("lines").centre
    layout = LinesLayout((1280, 720), tb.top)
    done, ok_button = layout.button("lines:complete").centre, layout.button("lines:ok").centre
    read = []

    warmed, frames_started = [], threading.Event()

    class FakeRecognizer:
        def __init__(self, cfg):
            pass

        def warm_up(self):                                        # D67: at the start, in the reader's thread
            warmed.append(time.perf_counter())
            frames_started.wait(30)                               # (it began before the setup check: here it is
            time.sleep(0.5)                                       # made to last into the frame loop, which keeps
            return {"answered": True, "error": "", "latency_s": 0.5}   # running meanwhile)

        def read(self, png):
            read.append(png)
            time.sleep(0.4)                                       # the frame loop keeps running meanwhile
            return {"ok": True, "written": "CAT", "text": "CAT", "error": "", "model": "fake", "latency_s": 0.4}

    monkeypatch.setattr(draw_tool, "LineRecognizer", FakeRecognizer)
    monkeypatch.setattr(draw_tool, "LocalAssistant", RecordingAssistant)      # the AI panel's backend (not used)
    monkeypatch.setattr(draw_tool, "ProviderAssistant", RecordingAssistant)   # D93

    def schedule(s, mapper):
        frames_started.set()
        if s < 1.2:
            return OTHER, lines_button
        if s < 1.4:
            return OTHER, (300.0, 480.0)
        if s < 2.0:
            return POINT, (300.0 + 300 * (s - 1.4), 480.0)         # a line in the writing zone
        if s < 3.0:
            return OTHER, (600.0, 480.0)
        if s < 4.2:
            return OTHER, done                                     # DONE: read in the background
        if s < 5.0:
            return OTHER, (600.0, 480.0)
        if s < 6.2:
            return OTHER, ok_button                                # OK: the teacher accepts the suggestion
        return OTHER, (600.0, 480.0)

    code, config, _ = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "6.6", "--ai", "--trace"],
                               schedule)
    report, trace = draw_report(config)
    assert code == 0 and report["actions"]["lines:complete"] == 1 and report["actions"]["lines:ok"] == 1
    (entry,) = report["smart_lines"]
    assert entry["status"] == {"confirmed": 1}
    detail = entry["line_details"][0]
    assert (detail["decision"], detail["text"], detail["written"], detail["suggestion"]) == ("ok", "CAT", "CAT", "CAT")
    rec = report["line_recognition"]
    assert (rec["requests"], rec["readings"], rec["read"], rec["stale_ignored"]) == (1, 1, 1, 0)
    assert len(read) == 1 and read[0][:4] == b"\x89PNG"
    assert rec["busy_frames"] > 5 and rec["busy_processing_fps"] > 30            # the loop did not wait
    assert sum(line["lines_busy"] for line in trace) == rec["busy_frames"]
    # D67: one warm-up at the start, the loop running meanwhile; no line or note from it; the first reading's time
    assert len(warmed) == 1 and rec["warm_up"] == {"answered": True, "error": "", "latency_s": 0.5}
    assert rec["warm_up_frames"] > 5 and rec["warm_up_processing_fps"] > 30
    assert sum(line["lines_warming"] for line in trace) == rec["warm_up_frames"]
    assert rec["first_reading_latency_s"] == 0.4 and rec["later_reading_latency_s"] is None
    assert 0 <= rec["first_reading_waited_s"] < 1.0                            # (the warm-up was over by then)
    saved = json.load(open(report["board"]["json"], encoding="utf-8"))["smart_lines"][0]["lines"][0]
    assert saved["decision"] == {"kind": "ok", "text": "CAT"} and saved["reading"]["written"] == "CAT"
    assert len(list((config.root / "data" / "ai" / "lines").glob("*-p1-l1.json"))) == 1


def test_smart_lines_done_and_ok_work_beside_the_open_ai_panel(tmp_path, monkeypatch):
    # D65 end to end: the AI panel opened first and left open; LINES, a line, DONE and OK by dwell where they stand
    # beside the panel. Their own places lie under the panel (nothing pressed there).
    from invisible_canvas.canvas.lines import LinesLayout
    from invisible_canvas.canvas.panel import AIPanel
    from invisible_canvas.canvas.toolbar import Toolbar
    tb = Toolbar((1280, 720), ai=True)
    layout, panel = LinesLayout((1280, 720), tb.top), AIPanel((1280, 720), tb.top)
    beside = layout.beside(panel.rect)
    done, ok_button = beside.button("lines:complete").centre, beside.button("lines:ok").centre
    assert panel.contains(layout.button("lines:complete").centre) and not panel.contains(done)

    class FakeRecognizer:
        def __init__(self, cfg):
            pass

        def read(self, png):
            time.sleep(0.2)
            return {"ok": True, "written": "SUN", "text": "SUN", "error": "", "model": "fake", "latency_s": 0.2}

    monkeypatch.setattr(draw_tool, "LineRecognizer", FakeRecognizer)
    monkeypatch.setattr(draw_tool, "LocalAssistant", RecordingAssistant)
    monkeypatch.setattr(draw_tool, "ProviderAssistant", RecordingAssistant)   # D93

    def schedule(s, mapper):
        if s < 1.2:
            return OTHER, tb.button("ai").centre                   # the AI panel opens and stays open
        if s < 1.3:
            return OTHER, (300.0, 480.0)
        if s < 2.5:
            return OTHER, tb.button("lines").centre
        if s < 2.7:
            return OTHER, (300.0, 480.0)
        if s < 3.3:
            return POINT, (300.0 + 300 * (s - 2.7), 480.0)         # a line, left of the panel
        if s < 4.3:
            return OTHER, (500.0, 480.0)
        if s < 5.5:
            return OTHER, done                                     # DONE beside the panel
        if s < 6.1:
            return OTHER, (500.0, 480.0)
        if s < 7.3:
            return OTHER, ok_button                                # OK beside the panel
        return OTHER, (500.0, 480.0)

    code, config, _ = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "7.7", "--ai"], schedule)
    report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
    actions = report["actions"]
    assert code == 0 and actions["press:ai"] == 1 and "press:ai:close" not in actions        # open throughout
    assert actions["lines:complete"] == 1 and actions["lines:ok"] == 1
    (entry,) = report["smart_lines"]
    assert entry["status"] == {"confirmed": 1} and entry["line_details"][0]["text"] == "SUN"


# -- D60: documents --------------------------------------------------------------------------------------------------

def open_file_schedule(after_open, ai=False):
    """PAGES, then OPEN FILE by dwell; then `after_open(s)` from 3.0 s (`ai`: the toolbar has the AI button)."""
    from invisible_canvas.canvas.panel import BoardPanel
    from invisible_canvas.canvas.toolbar import Toolbar
    pages = Toolbar((1280, 720), ai=ai).button("pages").centre
    open_ = next(b for b in BoardPanel((1280, 720)).buttons if b.name == "board:open").centre

    def schedule(s, mapper):
        if s < 1.2:
            return OTHER, pages
        if s < 1.3:
            return OTHER, (500.0, 400.0)
        if s < 2.5:
            return OTHER, open_
        if s < 3.0:
            return OTHER, (400.0, 400.0)
        return after_open(s)
    return schedule


def test_a_document_is_opened_by_dwell_annotated_and_reported(tmp_path, monkeypatch):
    picture = np.zeros((400, 600, 3), np.uint8)
    picture[:, :, 2] = 220
    path = tmp_path / "diagram.png"
    cv2.imencode(".png", picture)[1].tofile(str(path))
    monkeypatch.setattr(draw_tool, "choose_file", lambda *a, **k: path)
    after = lambda s: (POINT, (300.0 + 300 * (s - 3.0), 350.0)) if s < 3.6 else (OTHER, (500.0, 500.0))  # noqa: E731
    code, config, shown = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "4.6", "--trace"],
                                   open_file_schedule(after))
    report, trace = draw_report(config)
    ref = report["reference"]
    assert code == 0 and report["actions"]["doc:open"] == 1 and ref["kind"] == "image" and ref["view"] == "doc"
    assert ref["annotated_pages"] == [1] and report["board"]["strokes_per_page"] == [0]   # on the document only
    assert any(line["view"] == "doc" for line in trace)
    assert ref["zoom_at_end"] == 1.0 and {line["zoom"] for line in trace if line["view"] == "doc"} == {1.0}   # D72
    assert np.allclose(shown[-1][360, 640], [0, 0, 220], atol=3) or (shown[-1][360, 640] != 255).any()
    saved = json.load(open(report["board"]["json"], encoding="utf-8"))
    assert saved["reference"]["path"] == str(path) and saved["view"] == "doc"


def test_a_damaged_document_shows_a_message_and_drawing_goes_on(tmp_path, monkeypatch):
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"%PDF-1.4 not really a pdf")
    calls = []
    monkeypatch.setattr(draw_tool, "choose_file", lambda *a, **k: calls.append(1) or path)
    after = lambda s: (POINT, (300.0 + 300 * (s - 3.0), 350.0)) if s < 3.6 else (OTHER, (500.0, 500.0))  # noqa: E731
    code, config, shown = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "4.6"],
                                   open_file_schedule(after))
    report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
    assert code == 0 and calls == [1] and report["actions"]["open_failed"] == 1 and report["reference"] is None
    assert report["board"]["strokes_per_page"] == [1]                         # drawing went on, on the whiteboard


def test_a_cancelled_open_dialog_changes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(draw_tool, "choose_file", lambda *a, **k: None)
    code, config, shown = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "3.4"],
                                   open_file_schedule(lambda s: (OTHER, (500.0, 500.0))))
    report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
    assert code == 0 and report["actions"]["open_cancelled"] == 1 and report["reference"] is None


# -- D61: the AI on documents, and ASK -------------------------------------------------------------------------------

class RecordingAssistant:
    """A fake AI backend that records what it was asked (no network)."""
    asked = []

    def __init__(self, cfg, client=None):
        pass

    def ask(self, action, png, context=None):
        RecordingAssistant.asked.append((action, png, context))
        time.sleep(0.2)
        return AIAnswer(action, ok=True, transcription="Red page", result="It is red.", latency_s=0.2)


def test_the_ai_reads_an_opened_document_page_by_dwell(tmp_path, monkeypatch):
    from invisible_canvas.canvas.panel import AIPanel
    from invisible_canvas.canvas.toolbar import Toolbar
    tb = Toolbar((1280, 720), ai=True)
    ai_button = tb.button("ai").centre
    summarize = next(b for b in AIPanel((1280, 720), tb.top).buttons if b.name == "ai:summarize").centre
    picture = np.zeros((400, 600, 3), np.uint8)
    picture[:, :, 2] = 220
    path = tmp_path / "diagram.png"
    cv2.imencode(".png", picture)[1].tofile(str(path))
    monkeypatch.setattr(draw_tool, "choose_file", lambda *a, **k: path)
    RecordingAssistant.asked = []
    monkeypatch.setattr(draw_tool, "LocalAssistant", RecordingAssistant)
    monkeypatch.setattr(draw_tool, "ProviderAssistant", RecordingAssistant)   # D93
    monkeypatch.setattr(draw_tool, "ClaudeAssistant", RecordingAssistant)

    def after_open(s):
        if s < 4.3:
            return OTHER, ai_button                                # AI: the panel opens over the document
        if s < 4.4:
            return OTHER, (400.0, 400.0)
        if s < 5.6:
            return OTHER, summarize
        return OTHER, (400.0, 400.0)

    code, config, shown = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "6.4", "--ai"],
                                   open_file_schedule(after_open, ai=True))
    report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
    assert code == 0 and report["actions"]["doc:open"] == 1 and report["actions"]["ai_on_document"] == 1
    (action, png, context), = RecordingAssistant.asked
    assert action == "summarize" and context == {"source": "document", "page": "Image - diagram.png"}
    sent = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    assert sent.shape == picture.shape and np.array_equal(sent, picture)        # the picture itself
    answer, = report["ai"]["answers"]
    assert answer["ok"] and answer["context"]["source"] == "document"


def test_ask_is_typed_on_the_laptop_keyboard_and_letters_do_not_trigger_the_keys(tmp_path, monkeypatch):
    from invisible_canvas.canvas.panel import AIPanel
    from invisible_canvas.canvas.toolbar import Toolbar
    tb = Toolbar((1280, 720), ai=True)
    ai_button = tb.button("ai").centre
    ask = next(b for b in AIPanel((1280, 720), tb.top).buttons if b.name == "ai:ask").centre
    RecordingAssistant.asked = []
    monkeypatch.setattr(draw_tool, "LocalAssistant", RecordingAssistant)
    monkeypatch.setattr(draw_tool, "ProviderAssistant", RecordingAssistant)   # D93
    monkeypatch.setattr(draw_tool, "ClaudeAssistant", RecordingAssistant)

    def schedule(s, mapper):
        if s < 0.5:
            return POINT, (300.0 + 400 * s, 300.0)                # a stroke
        if s < 1.4:
            return OTHER, (500.0, 400.0)
        if s < 2.7:
            return OTHER, ai_button
        if s < 2.8:
            return OTHER, (500.0, 400.0)
        if s < 4.1:
            return OTHER, ask                                     # ASK: the panel waits for the question
        if s < 4.5:
            return OTHER, (500.0, 400.0)                          # (Esc at 4.3 s cancels it)
        if s < 5.8:
            return OTHER, ask                                     # ASK again
        return OTHER, (500.0, 400.0)

    queue = [(4.3, 27)] + [(5.9, k) for k in (*map(ord, "z?"), 8, 8, *map(ord, "Why z s?"), 13)]

    def keys(s):                                                  # one key per poll, each from its time on
        return queue.pop(0)[1] if queue and s >= queue[0][0] else -1

    code, config, shown = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "7.0", "--ai"], schedule,
                                   keys=keys)
    report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
    assert code == 0 and report["actions"]["ask_cancelled"] == 1 and report["actions"]["press:ai:ask"] == 2
    (action, png, context), = RecordingAssistant.asked
    assert action == "ask" and context == {"source": "canvas", "question": "Why z s?"}
    assert report["strokes_on_canvas"] == 1 and report["actions"].get("undo") is None     # z was text, not undo
    assert len(list((config.root / "data" / "canvas").glob("canvas-*.json"))) == 1      # s was text: the exit save only
    assert report["ai"]["answers"][0]["context"]["question"] == "Why z s?" and queue == []
    assert report["duration_s"] > 6.5                                                   # Esc did not end the session


# -- D58: the projector or camera moved during the session ---------------------------------------------------------

class MovedOnce:
    """Stands in for SetupWatch: reports a move once, `after` s into the session."""
    after = 0.8

    def __init__(self, expected):
        self.expected, self.resets, self.fired, self.t0 = np.asarray(expected), [], False, None

    def update(self, t, frame):
        self.t0 = t if self.t0 is None else self.t0
        if not self.fired and t - self.t0 >= self.after:
            self.fired = True
            return np.array([85.0, -5.0])
        return None

    def reset(self, expected):
        self.resets.append(np.asarray(expected))

    def summary(self):
        return {"checks": 1, "no_canvas": 0, "moved_checks": 1, "check_ms_mean": 0.0, "check_ms_max": 0.0}


def moved_session(monkeypatch, recheck_result):
    """The watch fires during drawing; `recheck_result(real result)` -> what the second setup check returns."""
    real_checked, real_message = draw_tool.checked_mapper, draw_tool.with_message
    rechecks, messages = [], []

    def checked(config, s, calibration, *, no_recalibrate, title):
        result = real_checked(config, s, calibration, no_recalibrate=no_recalibrate, title=title)
        if title == draw_tool.RECHECK_TITLE:
            rechecks.append(title)
            return recheck_result(result)
        return result

    monkeypatch.setattr(draw_tool, "checked_mapper", checked)
    monkeypatch.setattr(draw_tool, "with_message", lambda img, lines: (messages.append(lines), real_message(img, lines))[1])
    monkeypatch.setattr(draw_tool, "SetupWatch", MovedOnce)
    monkeypatch.setattr(draw_tool, "COUNTDOWN_S", 0.0)
    return rechecks, messages


def pointing_right(s, mapper):
    return (POINT, (200.0 + 150 * s, 300.0)) if s < 2.4 else (OTHER, (600.0, 500.0))


def test_a_move_lifts_the_pen_recalibrates_and_drawing_goes_on_with_the_new_calibration(tmp_path, monkeypatch):
    shift = np.array([[1.0, 0.0, 100.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]])     # the new calibration: +100 px in x

    def recalibrated(result):
        mapper, cal, info = result
        return CoordinateMapper(shift @ mapper.homography, mapper.canvas_size), cal, {**info, "recovery": {"status": "accepted"}}

    rechecks, messages = moved_session(monkeypatch, recalibrated)
    code, config, shown = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "3.2", "--trace"],
                                   pointing_right)
    report, trace = draw_report(config)
    (event,) = report["setup_watch"]["events"]
    assert code == 0 and rechecks == [draw_tool.RECHECK_TITLE] and draw_tool.MOVED_TEXT in messages
    assert event["status"] == "recalibrated" and event["displacement_px"] == [85.0, -5.0] and event["pause_s"] >= 0
    strokes = json.load(open(report["canvas"]["json"], encoding="utf-8"))["strokes"]
    assert len(strokes) == 2 and report["actions"]["strokes"] == 2      # ended at the move, a new one after it
    before, after = ([p[0] for p in s_["points"]] for s_ in strokes)
    assert max(before) < 200 + 150 * 1.0                                 # the first ends where the move was seen
    def offsets(lines):                                                 # mapped fingertip - where it really was
        return [line["raw_proj"][0] - (200.0 + 150 * (line["t"] - trace[0]["t"])) for line in lines
                if line["raw_proj"] and line["t"] - trace[0]["t"] < 2.4]
    before_move = offsets([line for line in trace if line["t"] < event["t"]])
    after_move = offsets([line for line in trace if line["t"] > event["t"] + 0.1])
    assert len(before_move) >= 5 and len(after_move) >= 5
    assert abs(np.median(before_move)) < 15 and abs(np.median(after_move) - 100) < 15    # the new calibration in use
    assert draw_tool.FAILED_WARNING not in messages and draw_tool.MOVED_WARNING not in messages


def test_a_failed_recalibration_keeps_drawing_warns_and_waits_before_retrying(tmp_path, monkeypatch):
    rechecks, messages = moved_session(monkeypatch, lambda result: None)
    code, config, shown = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "2.5"], pointing_right)
    report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
    (event,) = report["setup_watch"]["events"]
    assert code == 0 and event["status"] == "failed" and rechecks == [draw_tool.RECHECK_TITLE]
    assert draw_tool.FAILED_WARNING in messages and report["actions"]["strokes"] >= 1


def test_with_no_recalibrate_a_move_is_only_warned_about(tmp_path, monkeypatch):
    rechecks, messages = moved_session(monkeypatch, lambda result: result)
    code, config, shown = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "1.6", "--no-recalibrate"],
                                   pointing_right)
    report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
    (event,) = report["setup_watch"]["events"]
    assert event["status"] == "warned" and rechecks == [] and draw_tool.MOVED_WARNING in messages


def test_draw_without_ai_has_no_ai_report(tmp_path, monkeypatch):
    code, config, shown = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "0.3"],
                                   lambda s, mapper: (OTHER, (640.0, 360.0)))
    report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
    assert report["ai"] is None


def test_the_ai_is_on_by_default_and_no_ai_switches_it_off(tmp_path, monkeypatch):
    # D57: the shipped config switches the AI on (button, worker, report); --no-ai turns it off for one session
    from invisible_canvas.canvas.toolbar import Toolbar
    made = []

    class FakeAssistant:                                          # no network: the real backend is tested in test_ai
        def __init__(self, cfg, client=None):
            made.append(cfg)

        def ask(self, action, png, context=None):
            raise AssertionError("no request is made in this test")

    toolbars = []
    monkeypatch.setattr(draw_tool, "LocalAssistant", FakeAssistant)
    monkeypatch.setattr(draw_tool, "ProviderAssistant", FakeAssistant)   # D93
    monkeypatch.setattr(draw_tool, "ClaudeAssistant", FakeAssistant)
    monkeypatch.setattr(draw_tool, "Toolbar", lambda size, ai=False: toolbars.append(Toolbar(size, ai=ai)) or toolbars[-1])
    hover = lambda s, mapper: (OTHER, (640.0, 360.0))                                     # noqa: E731

    code, config, shown = run_tool(draw_tool, tmp_path / "on", monkeypatch, ["draw", "--seconds", "0.3"], hover,
                                   ai_enabled=None)
    report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
    assert code == 0 and config.ai.enabled and len(made) == 1
    assert made[0].backend == "local" and made[0].local_model == "qwen3-vl:8b-instruct"
    assert report["ai"] is not None and report["ai"]["model"] == "qwen3-vl:8b-instruct"
    assert report["line_recognition"]["warm_up"]["error"] == "offline test"     # D67: started with the session
    assert toolbars[-1].ai and toolbars[-1].button("ai").kind == "ai"            # the AI button is on the toolbar

    code, config, shown = run_tool(draw_tool, tmp_path / "off", monkeypatch,
                                   ["draw", "--seconds", "0.3", "--no-ai"], hover, ai_enabled=None)
    report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
    assert code == 0 and report["ai"] is None and len(made) == 1                # no assistant, no worker
    assert not toolbars[-1].ai and all(b.name != "ai" for b in toolbars[-1].buttons)


# -- §9.12 Stage 3 item 1: diagnostics in `draw` (observation only) ------------------------------------------

OLD_TRACE_KEYS = {"t", "seq", "mode", "pending", "shape", "cursor", "events", "source", "lit"}
OLD_REPORT_KEYS = {"created_at", "calibration_created_at", "setup_check", "brightness", "duration_s", "frames",
                   "processing_fps", "camera_fps", "inference_ms", "pipeline_ms", "pipeline_ms_with_hand",
                   "mode_frames", "mode_entries", "shape_frames", "actions", "tool_at_end", "strokes_on_canvas",
                   "canvas", "trace", "light", "selections", "ai"}


def draw_report(config):
    report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
    trace = [json.loads(line) for line in open(report["trace"])] if report["trace"] else []
    return report, trace


def test_diagnostics_record_the_toolbar_trap_without_changing_it(tmp_path, monkeypatch):
    def schedule(s, mapper):
        if s < 0.3:
            return OTHER, (300.0, 690.0)                          # hovering over the toolbar strip
        if s < 0.7:
            return POINT, (300.0, 690.0)                          # pointing there: the stroke starts in the band
        if s < 1.3:
            return POINT, (300.0, 690.0 - 650 * (s - 0.7))        # still pointing, up onto the canvas
        return OTHER, (600.0, 300.0)

    code, config, _ = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "2.3", "--trace"], schedule)
    report, trace = draw_report(config)
    assert code == 0 and OLD_REPORT_KEYS <= set(report)
    assert report["strokes_on_canvas"] == 0 and report["actions"].get("strokes_refused_on_toolbar") == 1
    assert "strokes" not in report["actions"]                     # behaviour as before: nothing drawn
    d = report["diagnostics"]
    assert d["strokes"]["attempts"] == 1 and d["strokes"]["refused"] == {"refused_band": 1}
    assert d["strokes"]["attempts_with_points_after_refusal"] == 1
    assert d["ink"]["refused_band:toolbar"] == 1 and d["ink"]["after_refused_start:canvas"] > 10
    assert all(OLD_TRACE_KEYS <= set(line) for line in trace)
    start = next(line for line in trace if "stroke_start" in line["events"])
    assert start["state"] == "start" and start["ink"]["refused_band:toolbar"] == 1 and start["stroke"] == 1
    dead = [line for line in trace if line["ink"] and "after_refused_start:canvas" in line["ink"]]
    assert dead and all(line["stroke"] == 1 and line["stroke_id"] is None for line in dead)
    assert all(line["state"] == "blocked" and line["blocked"] == "toolbar" for line in dead)     # D56: shown
    assert all(line["status"] in ("ok", "no-hand") and line["action"] == "fake" for line in trace)


def test_diagnostics_record_the_bottom_strip_a_hand_loss_and_the_lift(tmp_path, monkeypatch):
    def schedule(s, mapper):
        if s < 0.2:
            return OTHER, (200.0, 600.0)
        if s < 1.0:                                               # along the bottom strip, dipping to y 690
            x = 200.0 + 500 * (s - 0.2)
            return POINT, (x, 600.0 + (90.0 if 0.45 < s < 0.65 else 0.0))
        if s < 1.25:
            return None                                           # hand lost 0.25 s (< the 0.6-s window)
        if s < 1.7:
            return POINT, (600.0 + 500 * (s - 1.25), 600.0)
        if s < 2.6:
            return None                                           # gone: the pen lifts
        return OTHER, (640.0, 300.0)

    code, config, _ = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "3.0", "--trace"], schedule)
    report, trace = draw_report(config)
    # D56: the stroke ends at the dip into the toolbar; the writing after it (and after the dropout) is not drawn
    assert report["strokes_on_canvas"] == 1 and report["actions"]["strokes"] == 1
    assert report["actions"]["strokes_ended_on_toolbar"] == 1
    d = report["diagnostics"]
    assert d["ink"]["ended_band:toolbar"] == 1 and d["ink"]["added:canvas"] > 20
    assert d["strokes"]["ended_on_ui"] == 1 and d["strokes"]["points_after_ui_end"] > 20
    (stroke,) = json.load(open(report["canvas"]["json"], encoding="utf-8"))["strokes"]
    assert max(p[0] for p in stroke["points"]) < 200 + 500 * 0.45 and all(p[1] < 648 for p in stroke["points"])
    blocked = [line for line in trace if line["state"] == "blocked"]
    assert blocked and all(line["blocked"] == "toolbar" and line["mode"] == "draw" for line in blocked)
    assert d["states"]["held"] > 0 and d["states"]["lifted"] == 1 and d["states"]["start"] == 1
    assert d["bands"]["bottom"]["losses"] >= 1 and d["bands"]["bottom"]["hand_frames"] > 0
    assert d["hand_status"]["no-hand"] > 0
    held = [line for line in trace if line["state"] == "held"]
    assert held and all(line["mode"] == "draw" and line["status"] == "no-hand" for line in held)


def test_diagnostics_record_a_fingertip_outside_the_view_and_below_the_canvas(tmp_path, monkeypatch):
    def schedule(s, mapper):
        if s < 0.4:
            return POINT, (640.0, 300.0), False                   # fingertip outside MediaPipe's view
        if s < 0.6:
            return OTHER, (640.0, 760.0)
        if s < 1.2:
            return POINT, (640.0, 760.0)                          # pointing below the canvas
        return OTHER, (640.0, 300.0)

    code, config, _ = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "1.8", "--trace"], schedule)
    report, trace = draw_report(config)
    d = report["diagnostics"]
    assert d["hand_status"]["tip-outside-view"] > 0 and d["states"]["tip-outside-view"] > 0
    assert d["ink"]["refused_band:below"] == 1 and report["strokes_on_canvas"] == 0
    outside = [line for line in trace if line["status"] == "tip-outside-view"]
    assert outside and all(line["tip_in_view"] is False and line["raw_proj"] is None for line in outside)
    below = [line for line in trace if line["where"] == "below"]
    assert below and all(line["raw_proj"][1] > 719 for line in below if line["raw_proj"])


def test_diagnostics_timing_and_overhead_are_reported(tmp_path, monkeypatch):
    code, config, _ = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "0.8", "--trace"],
                               lambda s, mapper: (POINT, (300.0 + 300 * s, 300.0)))
    report, trace = draw_report(config)
    d = report["diagnostics"]
    assert set(d["stage_ms"]) == {"queue", "inference", "hand", "engine", "controller", "ai", "render", "show",
                                  "diag", "trace", "post"}
    assert all(d["stage_ms"][s]["count"] >= len(trace) - 1 for s in ("hand", "engine", "render", "diag", "post"))
    assert d["overhead"]["diag_ms"]["median"] is not None and d["loop_ms"]["count"] == len(trace) - 1
    line = trace[-1]
    assert set(line["stage_ms"]) == {"hand", "engine", "controller", "ai", "render", "show"}
    assert line["pipeline_ms"] >= line["inference_ms"] and line["queue_ms"] >= 0


def test_voice_writing_in_draw_with_a_fake_microphone(tmp_path, monkeypatch):
    """D75: VOICE pressed by holding the cursor on it opens the chosen microphone; each utterance is written on the
    page (a command edits), saved with the board and reported; the microphone is closed at the end."""
    from invisible_canvas.canvas.toolbar import Toolbar

    class FakeListener:
        instances = []

        def __init__(self, transcriber, **kwargs):
            self.kwargs = kwargs
            self.status = SimpleNamespace(state="off", detail="", device="", level=-120.0)
            self.started, self.stopped, self.sent, self.t0 = [], 0, False, None
            self.stats = {"utterances": 0, "texts": 0, "empty": 0, "errors": 0, "transcribe_ms": [],
                          "latency_ms": [], "audio_s": 0.0}
            FakeListener.instances.append(self)

        def devices(self):
            return [(1, "Microphone (Realtek(R) Audio)")]

        def start(self, device):
            self.started.append(device)
            self.status.state, self.status.device = "listening", "Microphone (Realtek(R) Audio)"
            self.t0 = time.perf_counter()
            return True

        def stop(self):
            self.stopped += 1
            self.status.state = "off"

        def close(self):
            self.stop()

        def request(self, kind, device=""):
            self.start(device) if kind == "start" else self.stop()

        def poll(self):
            if self.t0 is not None and not self.sent and time.perf_counter() - self.t0 > 0.3:
                self.sent = True
                self.stats.update(utterances=2, texts=2, transcribe_ms=[480.0, 520.0], latency_ms=[600.0, 650.0],
                                  audio_s=4.2)
                return [("status", "writing", ""), ("text", 1, "Photosynthesis makes food.", 600.0),
                        ("text", 2, "New line.", 650.0), ("text", 1, "Photosynthesis makes food.", 600.0)]
            return []

    class FakeTranscriber:
        def __init__(self, *args, **kwargs):
            pass

        def preload(self):
            pass

    monkeypatch.setattr(draw_tool, "VoiceListener", FakeListener)
    monkeypatch.setattr(draw_tool, "WhisperTranscriber", FakeTranscriber)
    voice = Toolbar((1280, 720), voice=True).button("voice").centre
    schedule = lambda s, mapper: (OTHER, voice) if s < 1.2 else (OTHER, (500.0, 400.0))   # noqa: E731
    code, config, shown = run_tool(draw_tool, tmp_path, monkeypatch,
                                   ["draw", "--seconds", "2.6", "--trace", "--mic", "Realtek"], schedule,
                                   voice_enabled=True)
    report, trace = draw_report(config)
    v, listener = report["voice"], FakeListener.instances[0]
    assert code == 0 and listener.started == ["Realtek"] and listener.stopped >= 1   # opened on VOICE, closed at end
    assert report["actions"]["voice:open"] == 1 and report["actions"]["voice:duplicates"] == 1
    assert [e.get("command") for e in v["log"]] == [None, "new_line"] and v["texts"] == 2
    assert v["words_on_pages"] == [3] and v["latency_ms"]["median"] == 625.0 and v["chosen"] == "Realtek"
    assert listener.kwargs["fixer"] is None and v["fix"]["on"] is False      # D77: the AI is off in this run
    assert any(line["voice_state"] == "listening" for line in trace)
    saved = json.load(open(report["board"]["json"], encoding="utf-8"))
    assert saved["voice"] == [{"tokens": ["Photosynthesis", "makes", "food.", "\n"]}]
