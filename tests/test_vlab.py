"""D104 Virtual Lab, phase 1: the catalogue, the heart's build (BodyParts3D's files, here tiny stand-ins), the 3D
renderer (real OpenGL on two boxes; skipped without moderngl), the app's screens and the hand (a stand-in renderer),
and the home screen's fifth app."""

import io
import zipfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from invisible_canvas.canvas.home import APPS, VLAB_NAME, HomeScreen
from invisible_canvas.vlab import build, catalog
from invisible_canvas.vlab.lab import (SELECT_HOLD_S, TOOLS_Y, VIEW, ViewHand, VirtualLab)

SIZE = (1280, 720)


# -- the catalogue ---------------------------------------------------------------------------------------------------

def test_the_heart_has_fifteen_named_structures_each_with_a_fact_and_a_credit(tmp_path):
    h = catalog.HEART
    ids = [s.id for s in h.structures]
    assert len(ids) == 15 == len(set(ids)) and {s.kind for s in h.structures} == {
        "Chamber", "Great vessel", "Valve", "The heart's own vessels"}
    assert set(h.see_inside) == {s.id for s in h.structures if s.kind == "Chamber"}
    assert all(len(s.fact) > 60 and s.fact.endswith(".") for s in h.structures)
    assert "BodyParts3D" in h.credit and "CC Attribution 4.0" in h.credit
    assert {sid for sid, _ in build.GROUPS} == set(ids)                       # every structure is built
    assert "heart" not in {m.id for m in catalog.available(tmp_path)}         # not installed: not offered
    h.path(tmp_path).parent.mkdir(parents=True)
    h.path(tmp_path).write_bytes(b"x")
    offered = [m for m in catalog.available(tmp_path) if m.id == "heart"]
    assert len(offered) == 1 and offered[0].animation is not None              # D105: the beating heart, once


# -- the build -------------------------------------------------------------------------------------------------------

def _obj(points, faces) -> str:
    return "".join(f"v {x} {y} {z}\n" for x, y, z in points) + "".join(f"f {a} {b} {c}\n" for a, b, c in faces)


def test_a_triangle_is_cut_straight_on_a_plane():
    v = np.array([[0, 0, 0], [10, 0, 0], [0, 10, 0], [10, 10, 0]], np.float32)
    f = np.array([[0, 1, 2], [1, 3, 2]], np.int32)
    cv, cf = build.clip_plane(v, f, 0, 4.0, False)                           # keep x <= 4
    used = cv[np.unique(cf)]
    assert used[:, 0].max() == pytest.approx(4.0) and used[:, 0].min() == 0.0
    tri = cv[cf]
    area = 0.5 * np.abs(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])[:, 2]).sum()
    assert area == pytest.approx(4 * 10, abs=1e-3)                          # the 10 x 10 square: a 4 x 10 strip
    assert build.clip_plane(v, f, 0, 20.0, True)[1].size == 0                 # all outside: nothing


def test_the_heart_is_built_from_the_archive_grouped_cut_and_credited(tmp_path):
    parts = tmp_path / "parts.txt"
    parts.write_text("concept id\tname\telement file id\n"
                     "FMA7088\theart\tFJ1\nFMA7088\theart\tFJ2\nFMA7088\theart\tFJ3\n"
                     "FMA1\tleft ventricle\tFJ1\nFMA2\tmitral valve\tFJ2\nFMA3\tleft ventricle\tFJ2\n"
                     "FMA4\tright atrium\tFJ3\nFMA5\tsuperior vena cava\tFJ9\n", encoding="utf-8")
    box = [(0, 0, 0), (10, 0, 0), (0, 10, 0), (0, 0, 10)]
    tet = [(1, 2, 3), (1, 2, 4), (1, 3, 4), (2, 3, 4)]
    archive = tmp_path / "a.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("p/FJ1.obj", _obj(box, tet))
        z.writestr("p/FJ2.obj", _obj([(x + 1, y + 1, z + 1) for x, y, z in box], tet))
        z.writestr("p/FJ3.obj", _obj([(x - 5, y, z) for x, y, z in box], tet))
        z.writestr("p/FJ9.obj", _obj([(0, 0, 5), (2, 0, 5), (0, 2, 5), (0, 0, 200)], tet))   # far above: cut
    made = build.build_heart(archive, parts, tmp_path / "out" / "heart.npz")
    assert set(made) == {"left_ventricle", "mitral_valve", "right_atrium", "superior_vena_cava"}
    assert made["mitral_valve"] == 4                                           # the valve, not the ventricle
    data = np.load(tmp_path / "out" / "heart.npz")
    allv = np.vstack([data[k] for k in data.files if k.endswith("_v")])
    assert np.abs(allv).max() <= 0.5 + 1e-5                                    # in a unit box, centred
    credits = (tmp_path / "out" / "CREDITS.txt").read_text(encoding="utf-8")
    assert credits.startswith("Human body models (the heart,") and "BodyParts3D" in credits and "CC" in credits


def test_a_download_that_stops_is_resumed_from_where_it_stopped(tmp_path):
    payload = bytes(range(256)) * 40
    asked = []

    class Reply(io.BytesIO):
        def __init__(self, body, status, headers):
            super().__init__(body)
            self.status, self.headers = status, headers

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def opener(req, timeout):
        rng = req.get_header("Range")
        asked.append(rng)
        start = int(rng.split("=")[1].rstrip("-")) if rng else 0
        part = payload[start:start + 3000]                                     # the connection drops after 3 KB
        if rng:
            return Reply(part, 206, {"Content-Range": f"bytes {start}-{start + len(part) - 1}/{len(payload)}"})
        return Reply(part, 200, {"Content-Length": str(len(payload))})

    path = build.fetch("x.zip", tmp_path, opener=opener, chunk=512)
    assert path.read_bytes() == payload and asked[0] is None and asked[1] == "bytes=3000-"


# -- the renderer (real OpenGL) --------------------------------------------------------------------------------------

def _boxes():
    def box(cx, size):
        corners = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], np.float32) * size
        corners[:, 0] += cx
        faces = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
                          [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]], np.int32)
        return corners, build.normals(corners, faces), faces
    inner = box(0.0, 0.08)                                                      # a small box inside ...
    outer = box(0.0, 0.2)                                                       # ... a large one (the wall)
    side = box(0.42, 0.06)
    return {"outer": outer, "inner": inner, "side": side}


@pytest.fixture
def gl():
    moderngl = pytest.importorskip("moderngl")
    try:
        ctx = moderngl.create_standalone_context()
    except Exception as e:                                                      # no OpenGL here
        pytest.skip(f"no OpenGL context: {e}")
    yield ctx
    ctx.release()


def test_the_renderer_draws_picks_sees_through_walls_and_points_at_what_shows(gl):
    from invisible_canvas.vlab.renderer import BACKGROUND, Renderer
    r = Renderer(_boxes(), (320, 200), ctx=gl)
    colours = {"outer": (200, 40, 40), "inner": (40, 200, 40), "side": (40, 40, 200)}
    img = r.render(colours)
    cx, cy = 160, 100
    assert img.shape == (200, 320, 3) and img[cy, cx, 2] > img[cy, cx, 1]          # red in the middle (BGR)
    assert tuple(img[5, 5]) == tuple(BACKGROUND[::-1])                              # the background
    assert r.pick(cx, cy) == "outer" and r.pick(5, 5) is None
    assert r.pick(cx, cy, frozenset({"outer"})) == "inner"                          # see-through: what is inside
    inside = r.render(colours, see_through=frozenset({"outer"}))
    assert inside[cy, cx, 1] > inside[cy, cx, 2]                                    # the green box shows through
    faded = r.render(colours, selected="side")
    assert faded[cy, cx].astype(int).sum() > img[cy, cx].astype(int).sum() + 150  # the others fade to the background
    at = r.centre_of("side")
    assert at is not None and r.pick(*at) == "side"                                 # on the part itself
    assert r.render(colours, selected="side") is faded and r.renders == 3           # nothing changed: not drawn again
    r.turn(0.5, 0.2)
    r.zoom_by(10)
    assert r.zoom == 4.0 and r.render(colours) is not faded
    r.reset()
    assert (r.yaw, r.pitch, r.zoom) == (0.0, 0.0, 1.0)
    r.release()


# -- the app ---------------------------------------------------------------------------------------------------------

class FakeRenderer:
    def __init__(self, at_view=None):
        self.yaw = self.pitch = 0.0
        self.zoom = 1.0
        self.at_view = at_view or {}
        self.turns, self.picks = [], []

    def render(self, colours, selected=None, see_through=frozenset()):
        self.last = (selected, see_through)
        return np.full((VIEW.h, VIEW.w, 3), 230, np.uint8)

    def pick(self, x, y, see_through=frozenset()):
        self.picks.append((x, y, see_through))
        return self.at_view.get((int(x), int(y)))

    def centre_of(self, pid, see_through=frozenset()):
        return (100.0, 100.0)

    def turn(self, dyaw, dpitch):
        self.turns.append((dyaw, dpitch))
        self.yaw += dyaw
        self.pitch += dpitch

    def zoom_by(self, f):
        self.zoom *= f

    def reset(self):
        self.yaw = self.pitch = 0.0
        self.zoom = 1.0


def installed(tmp_path) -> Path:
    path = catalog.HEART.path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"model")
    return tmp_path


def lab_with(tmp_path, renderer=None):
    r = renderer or FakeRenderer()
    return VirtualLab(SIZE, installed(tmp_path), renderer_for=lambda model: r, models=[catalog.HEART]), r


def _hold(lab, point, start, seconds, two=False, step=0.05):
    t, result = start, None
    while t <= start + seconds + 1e-9:
        result = lab.update(t, point, two) or result
        t += step
    return t, result


def _centre(t):
    return t.rect.x + t.rect.w / 2, t.rect.y + t.rect.h / 2


def test_its_home_offers_the_installed_heart_and_holding_its_card_opens_it(tmp_path):
    from invisible_canvas.canvas import toolbar
    lab, r = lab_with(tmp_path)
    assert lab.screen == "home" and [t.name for t in lab.targets() if not t.name.startswith("subject:")] == [
        "home", "open:heart"]
    img = lab.frame((640, 360))
    assert img.shape == (720, 1280, 3) and lab.problem == ""
    card = next(t for t in lab.targets() if t.name == "open:heart")
    _hold(lab, _centre(card), 0.0, toolbar.DWELL_S + 0.1)
    assert lab.screen == "model" and lab.model is catalog.HEART and lab.selected is None


def test_nothing_is_offered_as_working_when_the_heart_or_opengl_is_missing(tmp_path):
    lab = VirtualLab(SIZE, tmp_path, renderer_for=lambda m: FakeRenderer(), models=[catalog.HEART])
    assert lab.models == [] and lab.missing == [catalog.HEART] and lab.on_page() == [(catalog.HEART, False)]
    assert [t.name for t in lab.targets() if not t.name.startswith("subject:")] == ["home"]   # a grey card only
    lab.frame()

    def broken(model):
        raise RuntimeError("no OpenGL 3.3 here")
    lab2 = VirtualLab(SIZE, installed(tmp_path), renderer_for=broken, models=[catalog.HEART])
    assert lab2.open("heart") is False and lab2.screen == "home" and "no OpenGL" in lab2.problem


def test_a_v_turns_the_model_and_a_still_finger_selects_the_part_under_it(tmp_path):
    lab, r = lab_with(tmp_path)
    lab.open("heart")
    p = (VIEW.x + 300, VIEW.y + 250)
    r.at_view[(300, 250)] = "left_ventricle"
    t = 0.0
    for k in range(10):                                                         # a V dragged right and up
        lab.update(t, (p[0] + 12 * k, p[1] - 6 * k), True)
        t += 0.05
    assert r.turns and sum(d[0] for d in r.turns) > 0 and sum(d[1] for d in r.turns) < 0
    assert lab.selected is None
    lab.update(t, None, False)
    t, _ = _hold(lab, p, t + 0.1, SELECT_HOLD_S + 0.1)
    assert lab.selected == "left_ventricle"
    assert lab.hovered == "left_ventricle"                                      # named under a still finger
    lab.update(t, (p[0] + 5, p[1]), False)
    t, _ = _hold(lab, (p[0] + 5, p[1]), t, SELECT_HOLD_S + 0.2)
    assert lab.selected == "left_ventricle" and lab.log.count("select:left_ventricle") == 1   # once, until it moves
    lab.update(t, None, False)
    t, _ = _hold(lab, (VIEW.x + 20, VIEW.y + 20), t + 0.1, SELECT_HOLD_S + 0.1)  # on the background: cleared
    assert lab.selected is None


def test_the_parts_names_the_tools_see_inside_subjects_and_home(tmp_path):
    from invisible_canvas.canvas import toolbar
    lab, r = lab_with(tmp_path)
    lab.open("heart")
    t = 0.0

    def press(name):
        nonlocal t
        target = next(x for x in lab.targets() if x.name == name)
        t, result = _hold(lab, _centre(target), t, toolbar.DWELL_S + 0.1)
        lab.update(t, None, False)
        t += 0.1
        return result

    press("part:mitral_valve")
    assert lab.selected == "mitral_valve"
    press("inside")
    chambers = set(catalog.HEART.see_inside)
    assert lab.inside and lab.see_through() == frozenset(chambers)             # the walls see-through
    lab.frame()
    assert r.last == ("mitral_valve", frozenset(chambers))
    press("part:left_ventricle")
    assert lab.see_through() == frozenset(chambers - {"left_ventricle"})       # a selected chamber stays solid
    press("zoom_in")
    press("zoom_in")
    press("zoom_out")
    assert r.zoom == pytest.approx(1.25)
    press("reset")
    assert r.zoom == 1.0
    assert all(x.rect.y == TOOLS_Y for x in lab.tool_rects())
    press("subjects")
    assert lab.screen == "home"
    assert press("home") == "home"


def test_the_laptop_s_keys_and_a_click_work_as_the_hand(tmp_path):
    lab, r = lab_with(tmp_path)
    assert lab.key(27) == "home"                                                # its home: Esc back to the home screen
    lab.open("heart")
    lab.key(0x270000)
    lab.key(ord("+"))
    lab.key(ord("i"))
    assert r.turns == [(0.2, 0)] and r.zoom == pytest.approx(1.25) and lab.inside
    r.at_view[(50, 60)] = "aorta"
    lab.click((VIEW.x + 50, VIEW.y + 60))
    assert lab.selected == "aorta"
    part = next(x for x in lab.targets() if x.name == "part:aorta")
    lab.click(_centre(part))                                                    # its name again: unselected
    assert lab.selected is None
    assert lab.key(27) is None and lab.screen == "home"                         # from the model: its subjects
    assert lab.click(_centre(next(x for x in lab.targets() if x.name == "home"))) == "home"


def test_a_v_never_selects_and_the_hand_that_pressed_a_button_selects_nothing_under_it():
    h = ViewHand()
    t, acts = 0.0, []
    while t < 2.0:
        acts += h.update(t, (300, 300), True)[0]
        t += 0.05
    assert not any(a[0] == "select" for a in acts)
    h2 = ViewHand()
    h2.fired_at = (300.0, 300.0)                                                # a button was just pressed here
    t, acts = 0.0, []
    while t < 2.0:
        acts += h2.update(t, (305, 300), False)[0]
        t += 0.05
    assert acts == []


# -- the home screen ---------------------------------------------------------------------------------------------------

def test_virtual_lab_is_the_fifth_app_with_its_own_icon_and_the_row_is_centred():
    assert APPS[4] == VLAB_NAME == "Virtual Lab" and len(APPS) == 6               # D107: Document Studio sixth
    home = HomeScreen(SIZE, "Raipur")
    xs = [home.centre_of(i)[0] for i in range(len(APPS))]
    assert abs((xs[0] + xs[-1]) / 2 - 640) <= 1 and xs[0] - 112 // 2 > 0 and xs[-1] + 112 // 2 < 1280
    img = home.frame(None or __import__("datetime").datetime(2026, 11, 19, 10, 42), None, {})
    x0, y0, _, _ = home.tiles[4]
    teal = img[y0 + 30:y0 + 36, x0 + 6:x0 + 12].reshape(-1, 3).mean(axis=0)     # BGR
    assert teal[1] > teal[2] + 60 and teal[0] > teal[2] + 50                      # teal
    assert home.app_at(home.centre_of(4)) == 4


def test_key_5_or_holding_its_icon_opens_virtual_lab_in_the_home_loop_and_home_comes_back(monkeypatch):
    from test_home import run_home
    from invisible_canvas.tools import home as home_tool
    opened = []

    def run_in_home(s, hand, clicks, lab, seconds=0):
        opened.append((lab.size, hand is not None))
        return "home"
    monkeypatch.setattr(home_tool.vlab_tool, "run_in_home", run_in_home)
    code, log = run_home(monkeypatch, [], [-1, ord("5"), -1, -1])
    assert code == 0 and opened == [(SIZE, True)] and not log["launched"]       # neither Canvas nor AI Learning
    assert log["checks"] == 1 and log["shown"]                                    # the checked setup; home again after
