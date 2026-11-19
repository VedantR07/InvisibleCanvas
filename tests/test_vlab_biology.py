"""D105 Virtual Lab's Biology: the body models built from BodyParts3D (here tiny stand-in archives and built files),
their parts and facts, each animation (the heartbeat and blood flow, the brain's exploded view, breathing, food on its
way, urine, light in the eye, the turning skeleton), the lung outlines, the parts list's room for 18, a part made
see-through by the animation for a moment, and `virtual-lab --build-models`."""

import math
import zipfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from invisible_canvas.vlab import build, catalog, shapes as sh
from invisible_canvas.vlab.lab import MAX_PARTS, PANEL, VirtualLab
from invisible_canvas.vlab.subjects import biology as bio

SIZE = (1280, 720)


def _built(root: Path, model: catalog.LabModel, parts: dict) -> Path:
    """A stand-in for a built file (`build._save`'s format)."""
    arrays = {}
    for pid, (v, n, f) in parts.items():
        arrays[f"{pid}_v"] = np.asarray(v, np.float32)
        arrays[f"{pid}_n"] = np.asarray(n, np.float16)
        arrays[f"{pid}_f"] = np.asarray(f, np.int32)
    path = model.path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, **arrays)
    return path


def _scale_of(m) -> float:
    return float(np.linalg.norm(np.asarray(m)[:3, 0]))


# -- the catalogue -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("model_id", list(bio.BUILD))
def test_every_body_model_is_built_into_the_structures_it_lists(model_id):
    model = next(m for m in bio.MODELS if m.id == model_id)
    within, groups, *options = bio.BUILD[model_id]
    ids = [s.id for s in model.structures]
    assert {sid for sid, _ in groups} <= set(ids)                              # every built part has a card
    assert len(ids) == len(set(ids)) <= MAX_PARTS and set(model.see_inside) <= set(ids)
    assert all(len(s.fact) > 40 and s.fact.endswith(".") for s in model.structures)
    assert model.file == f"{model_id}.npz" and "BodyParts3D" in model.credit and model.animation is not None
    assert groups[-1][1] == ("*",)                                             # nothing in the organ left out
    assert options in ([], [{"one_side": "iris"}])


def test_the_beating_heart_takes_the_still_hearts_place_with_its_blood_added():
    assert catalog.all_models()[0] is bio.HEART_LIVE
    assert [m.id for m in catalog.all_models()].count("heart") == 1
    assert bio.HEART_LIVE.structures[:15] == catalog.HEART.structures
    assert [s.id for s in bio.HEART_LIVE.structures[15:]] == ["blood_poor", "blood_rich"]
    assert bio.HEART_LIVE.file == catalog.HEART.file and bio.HEART_LIVE.inside_at_start
    assert len(catalog.of_subject(catalog.all_models(), "biology")) == 8        # D106: + mitosis


# -- the build ---------------------------------------------------------------------------------------------------------

def _obj(points, faces) -> str:
    return "".join(f"v {x} {y} {z}\n" for x, y, z in points) + "".join(f"f {a} {b} {c}\n" for a, b, c in faces)


TET = [(1, 2, 3), (1, 2, 4), (1, 3, 4), (2, 3, 4)]


def _tet(dx=0.0, dy=0.0, dz=0.0):
    return [(dx, dy, dz), (dx + 10, dy, dz), (dx, dy + 10, dz), (dx, dy, dz + 10)]


def test_an_organ_is_built_by_named_groups_most_specific_first_and_the_rest_last(tmp_path):
    parts = tmp_path / "parts.txt"
    parts.write_text("concept id\tname\telement file id\n" + "".join(
        f"C\t{name}\t{fj}\n" for name, fj in [
            ("organ", "FJ1"), ("organ", "FJ2"), ("organ", "FJ3"), ("organ", "FJ4"), ("organ", "FJ5"),
            ("part a", "FJ1"), ("b of the organ", "FJ2"), ("part c", "FJ3"), ("part a", "FJ8")]), encoding="utf-8")
    archive = tmp_path / "a.zip"
    with zipfile.ZipFile(archive, "w") as z:
        for k in (1, 2, 3, 4, 5, 8):
            z.writestr(f"p/FJ{k}.obj", _obj(_tet(dx=20 * k), TET))
    made = build.build_organ(archive, parts, tmp_path / "out" / "x.npz", ("organ",), (
        ("a", ("part a",)), ("b", ("re:^b of",)), ("a", ("part c",)), ("rest", ("*",))))
    assert made == {"a": 8, "b": 4, "rest": 8}             # a: FJ1 + FJ3 (FJ8 is not in the organ); rest: FJ4, FJ5
    data = np.load(tmp_path / "out" / "x.npz")
    assert sorted(k[:-2] for k in data.files if k.endswith("_v")) == ["a", "b", "rest"]
    assert data["a_f"].max() < len(data["a_v"])                              # the merged part's triangles: its own
    with pytest.raises(ValueError):
        build.build_organ(archive, parts, tmp_path / "out" / "y.npz", ("no such organ",), (("a", ("*",)),))


def test_an_organ_with_pieces_across_the_body_keeps_one_side(tmp_path):
    parts = tmp_path / "parts.txt"
    parts.write_text("concept id\tname\telement file id\n"
                     "C\teyeball\tFJ1\nC\teyeball\tFJ2\nC\tiris\tFJ2\n", encoding="utf-8")
    archive = tmp_path / "a.zip"
    with zipfile.ZipFile(archive, "w") as z:
        both = _obj(_tet(dx=-60) + _tet(dx=50), TET + [(a + 4, b + 4, c + 4) for a, b, c in TET])
        z.writestr("p/FJ1.obj", both)                                          # the sclera: a piece far across too
        z.writestr("p/FJ2.obj", _obj(_tet(dx=52), TET))                         # the iris: the right-hand eye only
    groups = (("iris", ("iris",)), ("sclera", ("*",)))

    def width(file, part):
        v = np.load(tmp_path / file)[f"{part}_v"]
        return float(v[:, 0].max() - v[:, 0].min())

    assert build.build_organ(archive, parts, tmp_path / "both.npz", ("eyeball",), groups)["sclera"] == 8
    assert width("both.npz", "sclera") > 0.95 and width("both.npz", "iris") < 0.1          # as wide as both pieces
    made = build.build_organ(archive, parts, tmp_path / "one.npz", ("eyeball",), groups, one_side="iris")
    assert made == {"iris": 4, "sclera": 4}
    assert width("one.npz", "iris") > 0.8                                       # one eye: it fills the model


# -- the helpers -------------------------------------------------------------------------------------------------------

def test_a_point_is_found_along_a_path_with_its_segment():
    path = [(0, 0, 0), (1, 0, 0), (1, 1, 0)]
    assert np.allclose(bio._along(path, 0.25), (0.5, 0, 0))
    p, k = bio._along(path, 0.75, segment=True)
    assert np.allclose(p, (1, 0.5, 0)) and k == 1
    assert np.allclose(bio._along(path, 1.25), (0.5, 0, 0))                   # round again


def test_a_tubes_centre_line_follows_its_bend_from_the_top_down():
    bend = [(0, 0.4, 0), (0, 0.0, 0), (0.2, -0.3, 0.05)]
    dense = [np.add(a, np.subtract(b, a) * s) for a, b in zip(bend, bend[1:]) for s in np.linspace(0, 1, 30)[:-1]]
    v, _, _ = sh.tube(dense + [bend[-1]], 0.02)
    line = bio.centreline(v, 12)
    assert len(line) >= 10 and all(a[1] > b[1] for a, b in zip(line, line[1:]))
    for p in line:                                                              # each on the tube's axis
        d = min(np.linalg.norm(np.cross(np.subtract(b, a), np.subtract(a, p))) / np.linalg.norm(np.subtract(b, a))
                if 0 <= np.dot(np.subtract(p, a), np.subtract(b, a)) <= np.dot(np.subtract(b, a), np.subtract(b, a))
                else 1.0 for a, b in zip(bend, bend[1:]))
        assert d < 0.02


def test_an_outline_wraps_a_cloud_of_points_smoothly():
    rng = np.random.default_rng(1)
    u = rng.normal(size=(3000, 3))
    u /= np.linalg.norm(u, axis=1, keepdims=True)
    cloud = u * (0.2, 0.3, 0.12) * rng.uniform(0.4, 1.0, size=(3000, 1)) + (0.3, 0.1, 0)
    v, n, f = bio.outline(cloud)
    assert f.min() >= 0 and f.max() < len(v) and np.allclose(np.linalg.norm(n, axis=1), 1, atol=1e-2)
    lo, hi = v.min(0), v.max(0)
    assert np.all(hi - lo >= (cloud.max(0) - cloud.min(0)) * 0.95)            # round all of it
    assert np.all(hi - lo <= (cloud.max(0) - cloud.min(0)) * 1.25)            # ... and close to it
    outward = ((v - (lo + hi) / 2) * n).sum(axis=1) > 0
    assert outward.mean() > 0.95                                               # lit on the outside


# -- the animations (on stand-in built files) --------------------------------------------------------------------------

HEART_AT = {"superior_vena_cava": (-0.2, 0.35, 0), "right_atrium": (-0.2, 0.1, 0), "tricuspid_valve": (-0.1, 0, 0),
            "right_ventricle": (-0.05, -0.15, 0.1), "pulmonary_valve": (0, 0.1, 0.1), "pulmonary_trunk": (0, 0.3, 0.1),
            "pulmonary_veins": (0.3, 0.15, -0.1), "left_atrium": (0.2, 0.1, -0.1), "mitral_valve": (0.12, 0, -0.05),
            "left_ventricle": (0.1, -0.2, 0), "aortic_valve": (0.05, 0.05, 0), "aorta": (0.05, 0.35, 0)}


def test_the_heart_beats_atria_then_ventricles_and_its_blood_flows_both_ways(tmp_path):
    _built(tmp_path, bio.HEART_LIVE, {pid: sh.box(c, (0.06, 0.06, 0.06)) for pid, c in HEART_AT.items()})
    parts = bio.HEART_LIVE.parts(tmp_path)
    assert {"blood_poor", "blood_rich"} <= set(parts) and set(HEART_AT) <= set(parts)
    atria = bio.HEART_LIVE.scene(0.09 * bio.BEAT_S)
    assert _scale_of(atria.poses["right_atrium"]) < 0.96 and _scale_of(atria.poses["left_ventricle"]) == 1.0
    ventricles = bio.HEART_LIVE.scene(0.36 * bio.BEAT_S)
    assert _scale_of(ventricles.poses["left_ventricle"]) < 0.95 and _scale_of(ventricles.poses["left_atrium"]) == 1.0
    rest = bio.HEART_LIVE.scene(0.8 * bio.BEAT_S)
    assert len({atria.caption, ventricles.caption, rest.caption}) == 3 and "'dub'" in rest.caption
    assert {"blood_poor", "blood_rich"} <= rest.emissive
    poor = rest.geometry["blood_poor"][0]
    assert poor[:, 0].mean() < 0.1 and rest.geometry["blood_rich"][0][:, 0].mean() > 0   # right side, left side
    later = bio.HEART_LIVE.scene(0.8 * bio.BEAT_S + 0.5).geometry["blood_poor"][0]
    assert not np.allclose(poor, later)                                          # it moves


def test_the_brains_lobes_draw_apart_and_back(tmp_path):
    at = {"frontal_lobe": (0, 0.1, 0.3), "occipital_lobe": (0, 0.1, -0.3), "cerebellum": (0, -0.2, -0.25),
          "brainstem": (0, -0.3, 0), "deep": (0, 0, 0)}
    _built(tmp_path, bio.BRAIN, {pid: sh.box(c, (0.1, 0.1, 0.1)) for pid, c in at.items()})
    bio.BRAIN.parts(tmp_path)
    assert not bio.BRAIN.scene(0.0).poses["frontal_lobe"][:3, 3].any()          # together at the start
    apart = bio.BRAIN.scene(4.0).poses                                          # half way: the farthest apart
    assert apart["frontal_lobe"][2, 3] > 0.05 and apart["occipital_lobe"][2, 3] < -0.05
    assert "brainstem" not in apart                                             # the middle stays


def test_the_lungs_breathe_round_their_airways_with_an_outline_each(tmp_path):
    two_sides = sh.merge(sh.sphere((-0.25, 0, 0), 0.12), sh.sphere((0.25, 0, 0), 0.1))
    _built(tmp_path, bio.LUNGS, {"trachea": sh.box((0, 0.3, 0), (0.04, 0.2, 0.04)), "bronchi": two_sides,
                                 "arteries": two_sides, "veins": two_sides,
                                 "diaphragm": sh.box((0, -0.25, 0), (0.6, 0.05, 0.3))})
    parts = bio.LUNGS.parts(tmp_path)
    assert parts["right_lung"][0][:, 0].max() < 0 < parts["left_lung"][0][:, 0].min()    # the patient's right: left
    out = bio.LUNGS.scene(0.0)
    assert _scale_of(out.poses["bronchi"]) == pytest.approx(1.0)
    full = bio.LUNGS.scene(bio.BREATH_S / 2)                                    # breathed in
    assert _scale_of(full.poses["right_lung"]) > 1.04 and full.poses["diaphragm"][1, 3] < -0.04
    assert bio.LUNGS.scene(bio.BREATH_S * 0.25).caption.startswith("Breathing in")
    assert bio.LUNGS.scene(bio.BREATH_S * 0.75).caption.startswith("Breathing out")


DIGESTIVE_AT = {"esophagus": ((0, 0.3, 0), (0.03, 0.3, 0.03)), "liver": ((-0.1, 0.05, 0.05), (0.3, 0.15, 0.2)),
                "stomach": ((0.1, 0.05, 0), (0.12, 0.12, 0.1)), "duodenum": ((0.0, -0.02, 0), (0.06, 0.06, 0.06)),
                "small_intestine": ((0, -0.2, 0.05), (0.25, 0.2, 0.15)),
                "large_intestine": ((0, -0.2, -0.05), (0.4, 0.35, 0.1)),
                "rectum": ((0, -0.42, 0), (0.04, 0.08, 0.04))}


def test_food_passes_through_each_organ_in_turn_seen_through_what_covers_it(tmp_path):
    _built(tmp_path, bio.DIGESTIVE, {pid: sh.box(c, s) for pid, (c, s) in DIGESTIVE_AT.items()})
    bio._CACHE.pop("digestive", None)
    bio.DIGESTIVE.parts(tmp_path)
    seen, glass = [], {}
    for k in range(200):
        scene = bio.DIGESTIVE.scene(bio.FOOD_S * k / 200)
        where = next(pid for pid, words in bio.WHERE.items() if words in scene.caption)
        if not seen or seen[-1] != where:
            seen.append(where)
        glass.setdefault(where, scene.glass)
        assert "food" in scene.geometry and "food" in scene.emissive
    assert seen == ["esophagus", "stomach", "duodenum", "small_intestine", "large_intestine", "rectum"]
    assert glass["stomach"] == {"stomach", "liver"} and "esophagus" not in glass["esophagus"]
    assert glass["large_intestine"] == {"small_intestine", "large_intestine"}


def test_urine_runs_down_each_ureter_and_the_bladder_fills(tmp_path):
    at = {"right_kidney": ((-0.25, 0.3, 0), (0.1, 0.15, 0.08)), "left_kidney": ((0.25, 0.3, 0), (0.1, 0.15, 0.08)),
          "right_ureter": ((-0.2, 0, 0), (0.01, 0.4, 0.01)), "left_ureter": ((0.2, 0, 0), (0.01, 0.4, 0.01)),
          "bladder": ((0, -0.3, 0), (0.15, 0.1, 0.1))}
    _built(tmp_path, bio.URINARY, {pid: sh.box(c, s) for pid, (c, s) in at.items()})
    bio._CACHE.pop("urinary", None)
    bio.URINARY.parts(tmp_path)
    early, late = bio.URINARY.scene(1.0), bio.URINARY.scene(10.0)
    assert _scale_of(late.poses["bladder"]) > _scale_of(early.poses["bladder"]) > 1.0
    v = early.geometry["urine"][0]
    assert (v[:, 0] < 0).any() and (v[:, 0] > 0).any() and "urine" in early.emissive     # down both sides


def test_light_is_bent_through_the_eye_onto_its_back(tmp_path):
    _built(tmp_path, bio.EYE, {"sclera": sh.sphere((0, 0, 0), 0.5), "lens": sh.sphere((0, 0, 0.3), 0.1),
                               "cornea": sh.sphere((0, 0, 0.42), 0.08)})
    parts = bio.EYE.parts(tmp_path)
    assert "light" in parts
    rays = bio._CACHE["eye_rays"]
    assert len(rays) == 5 and all(np.allclose(r[-1], rays[0][-1]) for r in rays)    # all meet at one point
    focus = rays[0][-1]
    assert focus[2] < -0.4 and all(r[0][2] > 0.5 for r in rays)                 # at the back; from in front
    assert "light" in bio.EYE.scene(1.0).geometry and "light" in bio.EYE.scene(1.0).emissive


def test_the_skeleton_turns_all_of_a_piece():
    scene = bio.SKELETON.scene(5.0)
    assert set(scene.poses) == set(bio.SKELETON_PARTS)
    turn = scene.poses["skull"]
    assert np.allclose(turn, scene.poses["feet"]) and turn[0, 2] == pytest.approx(math.sin(math.tau * 5 / 20), abs=1e-6)


# -- the lab -----------------------------------------------------------------------------------------------------------

class PartsRenderer:
    """A stand-in renderer that knows which parts it has."""
    def __init__(self, parts):
        self.parts = list(parts)
        self.yaw = self.pitch = 0.0
        self.zoom = 1.0
        self.home = (0.0, 0.0, 1.0)

    def render(self, colours, selected=None, see_through=frozenset()):
        return np.full((568, 864, 3), 230, np.uint8)

    def set_scene(self, poses=None, emissive=frozenset(), light=None):
        pass

    def set_geometry(self, pid, v, n, f):
        pass

    def pick(self, x, y, see_through=frozenset()):
        return None

    def centre_of(self, pid, see_through=frozenset()):
        return None

    def turn(self, a, b):
        pass

    def zoom_by(self, f):
        pass

    def reset(self):
        pass


def test_the_parts_list_holds_the_beating_hearts_seventeen_inside_the_panel(tmp_path):
    _built(tmp_path, bio.HEART_LIVE, {pid: sh.box(c, (0.06, 0.06, 0.06)) for pid, c in HEART_AT.items()})
    ids = [s.id for s in bio.HEART_LIVE.structures]
    lab = VirtualLab(SIZE, tmp_path, renderer_for=lambda m: PartsRenderer(ids), models=[bio.HEART_LIVE])
    assert lab.open("heart")
    rects = lab.part_rects()
    assert [t.name for t in rects] == [f"part:{i}" for i in ids] and len(rects) == 17
    assert max(t.rect.bottom for t in rects) <= PANEL.bottom and min(t.rect.h for t in rects) >= 30
    for a, b in zip(rects, rects[2:]):                                          # the rows do not overlap
        assert b.rect.y >= a.rect.bottom
    lab.frame()


def test_the_parts_list_shows_only_the_parts_the_model_has(tmp_path):
    _built(tmp_path, bio.HEART_LIVE, {pid: sh.box(c, (0.06, 0.06, 0.06)) for pid, c in HEART_AT.items()})
    have = [s.id for s in bio.HEART_LIVE.structures][:15]                        # no blood: an older build
    lab = VirtualLab(SIZE, tmp_path, renderer_for=lambda m: PartsRenderer(have), models=[bio.HEART_LIVE])
    lab.open("heart")
    assert [t.name for t in lab.part_rects()] == [f"part:{i}" for i in have]


def test_an_animation_can_make_a_part_see_through_for_a_moment(tmp_path):
    model = catalog.LabModel(id="m", name="M", subject="biology", blurb="b", make=lambda: {
        "a": sh.box((0, 0, 0), (0.1, 0.1, 0.1)), "b": sh.box((0.2, 0, 0), (0.1, 0.1, 0.1))},
        structures=(catalog.Structure("a", "A", (1, 2, 3), "k", "f."), catalog.Structure("b", "B", (1, 2, 3), "k",
                                                                                           "f.")),
        animation=lambda t: catalog.Scene(glass=frozenset({"a"}) if t < 1 else frozenset()))
    lab = VirtualLab(SIZE, tmp_path, renderer_for=lambda m: PartsRenderer(["a", "b"]), models=[model])
    lab.open("m")
    assert not lab.inside and lab.see_through() == {"a"}
    lab.selected = "a"
    assert lab.see_through() == frozenset()                                     # the chosen part: always solid
    lab.selected = None
    lab.anim_t = 2.0
    lab._apply_scene()
    assert lab.see_through() == frozenset()


# -- the command -------------------------------------------------------------------------------------------------------

def test_build_models_builds_every_body_model_from_one_archive(tmp_path, monkeypatch):
    from invisible_canvas.tools import vlab as tool
    from invisible_canvas.vlab.subjects import chemistry
    heart = catalog.HEART.path(tmp_path)
    heart.parent.mkdir(parents=True)
    heart.write_bytes(b"built already")
    calls = []
    monkeypatch.setattr(build, "build_organ", lambda archive, parts, out, within, groups, **kw: calls.append(
        (archive, parts, out.name, kw)) or {"x": 1})
    monkeypatch.setattr(build, "fetch", lambda *a, **k: pytest.fail("nothing is downloaded when given"))
    monkeypatch.setattr(chemistry, "fetch_molecules", lambda folder: {})
    args = SimpleNamespace(build_heart=False, build_models=True, zip=tmp_path / "a.zip", parts=tmp_path / "p.txt")
    assert tool.build(SimpleNamespace(root=tmp_path), args) == 0
    assert [c[2] for c in calls] == [f"{m}.npz" for m in bio.BUILD]
    assert all(c[0] == tmp_path / "a.zip" and c[1] == tmp_path / "p.txt" for c in calls)
    assert dict((c[2], c[3]) for c in calls)["eye.npz"] == {"one_side": "iris"}
    assert heart.read_bytes() == b"built already"                               # the heart is not made again
