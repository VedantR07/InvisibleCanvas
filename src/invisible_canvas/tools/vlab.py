"""`virtual-lab` (brain.md D104): Virtual Lab, a separate application. Opened from the home screen (the fifth app,
key 5: `run_in_home`, the home screen's session, hand cursor, light and windows, as Settings is) or alone
(`run`: its own session and setup check, then the same loop). `--build-heart` makes the Human Heart from BodyParts3D
(`vlab.build`; `--zip` / `--parts` for files already downloaded); `--build-models` (D105) also the brain, lungs,
digestive and urinary systems, eye and skeleton from the same archive, and fetches the molecules from PubChem.

Keys on the laptop: Esc (from a model: its subjects; from its home: back to the home screen), the arrows turn the
model, + / - zoom, r resets the view, i sees inside. A click on the projector's window presses as the hand does."""

from __future__ import annotations

import time
from pathlib import Path

import cv2

from ..vlab.lab import VirtualLab
from .tracking_session import draw_skeleton

HELP = ("hold on a button or a part's name | two fingers (V): turn the model | one finger still: select | "
        "arrows / + - / r / i | ESC: back")


def add_parser(subparsers) -> None:
    p = subparsers.add_parser("virtual-lab", help="Virtual Lab: explore animated 3D models by hand (Biology, Physics "
                                                  "and Earth, Chemistry, Maths and engineering)")
    p.add_argument("--build-heart", action="store_true", help="make the Human Heart from BodyParts3D (CC BY 4.0)")
    p.add_argument("--build-models", action="store_true",
                   help="make every downloaded model (D105: the heart and the organs, the molecules)")
    p.add_argument("--zip", type=Path, help="BodyParts3D's partof_BP3D_4.0_obj_99.zip, already downloaded")
    p.add_argument("--parts", type=Path, help="BodyParts3D's partof_element_parts.txt, already downloaded")
    p.add_argument("--seconds", type=float, default=0, help="close after this long (tests)")
    p.add_argument("--display", help="projector override: EDID name/id or GDI name")
    p.add_argument("--camera", type=int, help="camera index override")
    p.add_argument("--windowed", action="store_true", help="the projector picture in a window (no projector)")
    p.add_argument("--no-light", action="store_true", help="no white light on the hand")
    p.set_defaults(func=run)


def build(config, args) -> int:
    """--build-heart: the heart (again); --build-models: every downloaded model (the heart if not made yet; the
    brain, lungs, digestive and urinary systems, eye and skeleton from the same BodyParts3D archive; the molecules)."""
    from ..vlab import build as heart
    from ..vlab.catalog import HEART
    from ..vlab.subjects import biology, chemistry
    out = HEART.path(config.root)
    source = out.parent / "source"
    code = 0
    files: list = []

    def sources():                                      # downloaded once, when first needed
        if not files:
            files.extend([Path(args.zip or heart.fetch(heart.ARCHIVE, source)),
                          Path(args.parts or heart.fetch(heart.PARTS, source))])
        return files

    if args.build_heart or not out.is_file():
        try:
            made = heart.build_heart(*sources(), out)
            print(f"virtual-lab: {out} ({sum(made.values())} triangles in {len(made)} parts); credit in "
                  f"{out.parent / 'CREDITS.txt'}")
        except (OSError, ValueError) as e:
            print(f"virtual-lab: the heart could not be made: {e}")
            code = 1
    if getattr(args, "build_models", False):
        for model_id, (within, groups, *options) in biology.BUILD.items():
            try:
                made = heart.build_organ(*sources(), out.parent / f"{model_id}.npz", within, groups, **(options or [{}])[0])
                print(f"virtual-lab: {model_id} ({sum(made.values())} triangles in {len(made)} parts)")
            except (OSError, ValueError, KeyError) as e:
                print(f"virtual-lab: the {model_id} could not be made: {e}")
                code = 1
        try:
            made = chemistry.fetch_molecules(out.parent / "molecules")
            print(f"virtual-lab: {len(made)} molecules from PubChem (public domain): {', '.join(made)}")
        except (OSError, ValueError) as e:
            print(f"virtual-lab: the molecules could not be fetched (internet?): {e}")
            code = 1
    return code


def run_in_home(s, hand, clicks: list, lab: VirtualLab, seconds: float = 0) -> str:
    """Until HOME (or Esc from Virtual Lab's home): "home"."""
    from ..learning.controller import two_fingers
    last_operator, start = 0.0, time.perf_counter()
    print("virtual-lab: " + HELP)
    first = True
    while True:
        cursor, light = hand.read() if hand is not None else (None, None)
        if hand is None:
            time.sleep(1 / 30)
        now = time.perf_counter()
        if first:                                        # the hand that opened it: nothing pressed under it
            lab.held = lab.done = getattr(lab.target_at(cursor), "name", None)
            lab.held_since, first = now, False
        two = hand is not None and two_fingers(hand.shape)
        if lab.update(now, cursor, two) == "home":
            return "home"
        for c in clicks:
            if lab.click(c) == "home":
                clicks.clear()
                return "home"
        clicks.clear()
        s.projector.show(lab.frame(cursor, light))
        key = cv2.pollKey()
        if key != -1 and lab.key(key) == "home":
            return "home"
        if seconds and now - start >= seconds:
            return "home"
        seen = hand.frame if hand is not None else s.camera.latest()
        if seen is not None and now - last_operator >= 0.2:
            last_operator = now
            view = seen.image.copy()
            if hand is not None and hand.landmarks is not None:
                draw_skeleton(view, hand.landmarks)
            where = "its home" if lab.screen == "home" else f"{lab.model.name}: {lab.selected or 'nothing selected'}"
            s.operator.show(view, lines=["VIRTUAL LAB", where, HELP])


def run(config, args) -> int:
    """Alone: a session of its own, the setup check, then Virtual Lab until HOME / Esc."""
    if getattr(args, "build_heart", False) or getattr(args, "build_models", False):
        return build(config, args)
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
            print(f"virtual-lab: {message} (the mouse and the keys still work)")
        hand = None if prepared is None else HandCursor(s, tracker, prepared.mapper, not args.no_light)
        run_in_home(s, hand, clicks, VirtualLab(s.canvas_size, config.root), args.seconds)
    return 0
