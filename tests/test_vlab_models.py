"""D105 Virtual Lab's models made in code and their animations: the shapes, the renderer's scene (poses, glowing
parts, a light at a point, a part's new shape; real OpenGL, skipped without it), every model's parts, facts and
animation, and the lab's subject tabs, pages and animation controls (a stand-in renderer)."""

import math
from pathlib import Path

import numpy as np
import pytest

from invisible_canvas.vlab import catalog, shapes as sh
from invisible_canvas.vlab.lab import SPEEDS, VIEW, VirtualLab

SIZE = (1280, 720)
MADE = [m for m in catalog.all_models() if m.make is not None and m.file is None]     # made in code alone


# -- the shapes ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("mesh", [
    sh.sphere((0.1, 0, 0), 0.2), sh.cylinder((0, 0, 0), (0, 0.3, 0), 0.05), sh.cone((0, 0, 0), (0.2, 0, 0), 0.04),
    sh.torus((0, 0, 0), (0, 1, 0), 0.3, 0.02), sh.box((0, 0, 0), (0.1, 0.2, 0.3)),
    sh.tube([(0, 0, 0), (0.1, 0.05, 0), (0.2, 0, 0.05)], 0.01), sh.ring((0, 0, 0), (0, 1, 0), 0.1, 0.2),
    sh.polygon([(0, 0, 0), (0.1, 0, 0), (0.1, 0.1, 0), (0, 0.1, 0)]), sh.gear(20, 0.2, 0.05),
    sh.extrude([(0, 0), (0.2, 0), (0.2, 0.1), (0, 0.1)], 0.05),
], ids=["sphere", "cylinder", "cone", "torus", "box", "tube", "ring", "polygon", "gear", "extrude"])
def test_every_shape_is_a_valid_mesh_with_unit_normals(mesh):
    v, n, f = mesh
    assert v.shape == n.shape and v.shape[1] == 3 and f.shape[1] == 3 and len(f)
    assert f.min() >= 0 and f.max() < len(v)
    assert np.allclose(np.linalg.norm(n, axis=1), 1.0, atol=1e-3)


def test_shapes_are_where_and_as_large_as_asked():
    v, _, _ = sh.sphere((0.1, 0.2, 0.3), 0.05)
    assert np.allclose(np.linalg.norm(v - (0.1, 0.2, 0.3), axis=1), 0.05, atol=1e-6)
    v, _, _ = sh.box((0, 0, 0), (0.2, 0.4, 0.6))
    assert np.allclose(v.max(axis=0), (0.1, 0.2, 0.3)) and np.allclose(v.min(axis=0), (-0.1, -0.2, -0.3))
    v, _, _ = sh.cylinder((0, 0, 0), (0, 0.5, 0), 0.1)
    assert v[:, 1].min() == pytest.approx(0) and v[:, 1].max() == pytest.approx(0.5)
    m = sh.about(sh.rotate((0, 0, 1), math.pi / 2), (1, 0, 0))
    assert np.allclose((m @ [2, 0, 0, 1])[:3], (1, 1, 0), atol=1e-6)      # a turn about a point, not the origin


# -- every model made in code ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("model", MADE, ids=[m.id for m in MADE])
def test_each_model_s_parts_are_its_structures_with_facts_and_its_animation_stays_in_view(model):
    parts = model.make()
    ids = [s.id for s in model.structures]
    assert set(parts) == set(ids) and len(ids) == len(set(ids)) and len(ids) <= 16    # the panel lists 16
    assert all(len(s.fact) > 40 and s.kind for s in model.structures) and model.blurb and model.subject in {
        s.id for s in catalog.SUBJECTS}
    for t in np.linspace(0, 20, 9):
        scene = model.scene(float(t))
        assert set(scene.poses) <= set(ids) and scene.emissive <= set(ids) and set(scene.colours) <= set(ids)
        for pid, (v, n, f) in parts.items():
            pose = np.asarray(scene.poses.get(pid, np.eye(4)))
            moved = v @ pose[:3, :3].T + pose[:3, 3]
            assert np.abs(moved[:, 0]).max() < 0.95 and np.abs(moved[:, 1]).max() < 0.62, (pid, t)   # in view


def test_the_planets_go_round_at_their_true_relative_speeds():
    from invisible_canvas.vlab.subjects import physics
    year = physics.YEAR_S
    scene = physics.SOLAR.scene(year)
    earth = np.asarray(scene.poses["earth"])
    assert np.allclose(earth, np.eye(4), atol=1e-5)                         # one Earth year: Earth back where it began
    mars = np.asarray(scene.poses["mars"])
    angle = math.atan2(-mars[2, 0], mars[0, 0]) % (2 * math.pi)
    assert angle == pytest.approx(2 * math.pi / 1.881, abs=1e-3)            # Mars: about half way round
    assert scene.light == (0, 0, 0) and "sun" in scene.emissive


def test_the_seasons_follow_the_orbit_and_the_axis_keeps_its_direction():
    from invisible_canvas.vlab.subjects import physics as p
    year = p.SEASON_YEAR_S
    assert "June solstice" in p.SEASONS.scene(0.0).caption
    assert "September equinox" in p.SEASONS.scene(0.25 * year).caption
    assert "December solstice" in p.SEASONS.scene(0.5 * year).caption
    assert "March equinox" in p.SEASONS.scene(0.75 * year).caption
    june, dec = (np.asarray(p.SEASONS.scene(t).poses["axis"]) for t in (0.0, 0.5 * year))
    assert np.allclose(june[:3, :3], dec[:3, :3])                           # moved, never turned
    assert june[0, 3] < 0 < dec[0, 3]                                        # June: Earth on the far side from December
    v = p._seasons_parts()["axis"][0]
    top = v[np.argmax(v[:, 1])]
    assert top[0] > 0                                                       # the north pole leans towards +x ...
    assert june[0, 3] < 0                                                   # ... which is towards the Sun in June


def test_the_pendulum_swings_with_the_period_of_a_one_metre_string():
    from invisible_canvas.vlab.subjects import physics as p
    assert p.PERIOD_S == pytest.approx(2 * math.pi * math.sqrt(1 / 9.81))
    start, half = (np.asarray(p.PENDULUM.scene(t).poses["bob"]) for t in (0.0, p.PERIOD_S / 2))
    assert math.atan2(start[1, 0], start[0, 0]) == pytest.approx(p.AMPLITUDE, abs=1e-6)
    assert math.atan2(half[1, 0], half[0, 0]) == pytest.approx(-p.AMPLITUDE, abs=1e-6)   # the other side
    assert "potential" in p.PENDULUM.scene(0.0).caption and "kinetic" in p.PENDULUM.scene(p.PERIOD_S / 4).caption


def test_the_generator_s_lamp_brightens_and_dims_with_the_coil_and_the_motor_turns():
    from invisible_canvas.vlab.subjects import physics as p
    quarter = 2.5 / 4
    dark, bright = p.AC_GENERATOR.scene(0.0), p.AC_GENERATOR.scene(quarter)
    assert sum(bright.colours["lamp"]) > sum(dark.colours["lamp"]) + 200 and "lamp" in bright.emissive
    assert "lamp" not in dark.emissive
    turned = np.asarray(p.DC_MOTOR.scene(quarter).poses["coil"])
    assert np.allclose(np.asarray(p.DC_MOTOR.scene(quarter).poses["commutator"]), turned)   # the ring with the coil


# -- the renderer's scene (real OpenGL) -------------------------------------------------------------------------------

@pytest.fixture
def gl():
    moderngl = pytest.importorskip("moderngl")
    try:
        ctx = moderngl.create_standalone_context()
    except Exception as e:
        pytest.skip(f"no OpenGL context: {e}")
    yield ctx
    ctx.release()


def test_a_part_moves_glows_is_lit_from_a_point_and_changes_shape(gl):
    from invisible_canvas.vlab.renderer import Renderer
    r = Renderer({"ball": sh.sphere((0, 0, 0), 0.1), "lamp": sh.sphere((-0.4, 0, 0), 0.08)}, (320, 200), ctx=gl)
    colours = {"ball": (200, 60, 60), "lamp": (250, 220, 90)}
    assert r.pick(160, 100) == "ball"
    r.set_scene({"ball": sh.translate(0.35, 0, 0)})
    assert r.pick(160, 100) is None and r.pick(225, 100) == "ball"             # moved: picked where it is now
    flat = r.render(colours)
    lamp_x = int(np.argmax((r.id_image() == 2).any(axis=0)))
    r.set_scene({"ball": sh.translate(0.35, 0, 0)}, emissive={"lamp"})
    glowing = r.render(colours)
    row = (r.id_image()[:, lamp_x + 8] == 2).nonzero()[0]
    y = int(row.mean())
    assert tuple(glowing[y, lamp_x + 8]) == (90, 220, 250)                     # drawn flat, its own colour (BGR)
    assert tuple(flat[y, lamp_x + 8]) != (90, 220, 250)
    r.set_scene({}, light=(-1.0, 0, 0))                                       # lit from the left only
    lit = r.render(colours)
    left, right = lit[100, 160 - 10].astype(int).sum(), lit[100, 160 + 10].astype(int).sum()   # on the ball
    assert left > right + 60
    r.set_geometry("ball", *sh.box((0, 0, 0), (0.6, 0.05, 0.05)))             # a new shape
    assert r.pick(160 + 40, 100) == "ball" and r.pick(160 + 40, 60) is None   # wide and flat now
    r.release()


# -- the lab: tabs, pages, animation ---------------------------------------------------------------------------------

class FakeRenderer:
    def __init__(self):
        self.yaw = self.pitch = 0.0
        self.zoom = 1.0
        self.home = (0.0, 0.0, 1.0)
        self.scenes, self.geometry = [], []

    def render(self, colours, selected=None, see_through=frozenset()):
        self.colours = colours
        return np.full((VIEW.h, VIEW.w, 3), 230, np.uint8)

    def set_scene(self, poses=None, emissive=frozenset(), light=None):
        self.scenes.append((dict(poses or {}), frozenset(emissive), light))

    def set_geometry(self, pid, v, n, f):
        self.geometry.append(pid)

    def pick(self, x, y, see_through=frozenset()):
        return None

    def centre_of(self, pid, see_through=frozenset()):
        return None

    def turn(self, a, b):
        pass

    def zoom_by(self, f):
        pass

    def reset(self):
        self.yaw, self.pitch, self.zoom = self.home


def test_the_subjects_are_tabs_and_their_models_come_six_to_a_page(tmp_path):
    lab = VirtualLab(SIZE, tmp_path, renderer_for=lambda m: FakeRenderer())
    tabs = [t.name for t in lab.targets() if t.name.startswith("subject:")]
    assert tabs == [f"subject:{s.id}" for s in catalog.SUBJECTS]
    lab.press("subject:physics")
    physics = catalog.of_subject(lab.models, "physics")
    assert len(physics) == 16 and lab.pages() == 3                          # D106: 7 + 6 motion + 3 waves, light
    cards = [t.name for t in lab.targets() if t.name.startswith("open:")]
    assert cards == [f"open:{m.id}" for m in physics[:6]] and "page:next" in [t.name for t in lab.targets()]
    lab.press("page:next")
    lab.press("page:next")
    assert [t.name for t in lab.targets() if t.name.startswith("open:")] == [f"open:{m.id}" for m in physics[12:]]
    lab.press("page:next")                                                     # no page after the last
    assert lab.page == 2
    lab.key(9)                                                                 # Tab: the next subject, its first page
    assert lab.subject == "chemistry" and lab.page == 0
    lab.frame()


def test_an_animated_model_plays_pauses_changes_speed_and_shows_its_caption(tmp_path):
    from invisible_canvas.vlab.subjects import physics
    fake = FakeRenderer()
    lab = VirtualLab(SIZE, tmp_path, renderer_for=lambda m: fake, models=[physics.PENDULUM])
    assert lab.open("pendulum") and lab.playing and lab.anim_t == 0.0
    assert fake.home == physics.PENDULUM.view
    tools = [t.name for t in lab.tool_rects()]
    assert tools == ["zoom_out", "zoom_in", "reset", "play", "speed"]       # no inside to see in a pendulum
    for k in range(11):
        lab.update(k * 0.1, None)
    assert lab.anim_t == pytest.approx(1.0) and len(fake.scenes) >= 10
    lab.press("speed")
    assert lab.speed == SPEEDS[2]
    lab.update(1.1, None)
    assert lab.anim_t == pytest.approx(1.2)                                   # twice as fast
    lab.press("play")                                                          # pause
    lab.update(1.2, None)
    lab.update(1.3, None)
    assert lab.anim_t == pytest.approx(1.2) and not lab.playing
    assert "Play" in [t.label for t in lab.tool_rects()]
    img = lab.frame()
    assert lab.scene.caption and (img[VIEW.y + 14:VIEW.y + 40, VIEW.x + 20:VIEW.x + 300] < 100).any()   # the caption


def test_a_lamp_s_colour_from_the_animation_reaches_the_renderer(tmp_path):
    from invisible_canvas.vlab.subjects import physics
    fake = FakeRenderer()
    lab = VirtualLab(SIZE, tmp_path, renderer_for=lambda m: fake, models=[physics.AC_GENERATOR])
    lab.open("ac_generator")
    lab.anim_t = 2.5 / 4
    lab._apply_scene()
    lab.frame()
    assert fake.colours["lamp"] == physics.AC_GENERATOR.scene(2.5 / 4).colours["lamp"]
    assert "lamp" in fake.scenes[-1][1]


# -- chemistry: PubChem's records, molecules, crystals, DNA -----------------------------------------------------------

WATER_SDF = """962
  -OEChem-

  3  2  0     0  0  0  0  0  0999 V2000
    0.0000    0.0000    0.0000 O   0  0  0  0  0  0  0  0  0  0  0  0
    0.2774    0.8929    0.2544 H   0  0  0  0  0  0  0  0  0  0  0  0
    0.6068   -0.2383   -0.7169 H   0  0  0  0  0  0  0  0  0  0  0  0
  1  2  1  0  0  0  0
  1  3  1  0  0  0  0
M  END
$$$$
"""


def test_pubchem_records_are_read_and_fetched_into_small_files(tmp_path):
    from invisible_canvas.vlab.subjects import chemistry as ch
    atoms, bonds = ch.parse_sdf(WATER_SDF)
    assert [a[0] for a in atoms] == ["O", "H", "H"] and bonds == [(0, 1, 1), (0, 2, 1)]
    asked = []

    class Reply:
        def __init__(self, body):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return self.body

    def opener(req, timeout):
        asked.append(req.full_url)
        return Reply(WATER_SDF.encode())

    made = ch.fetch_molecules(tmp_path, opener=opener, pause_s=0)
    assert made == [m["id"] for m in ch.MOLECULES] and len(asked) == len(ch.MOLECULES)
    assert all("pubchem.ncbi.nlm.nih.gov" in u and "record_type=3d" in u for u in asked)   # PubChem only
    water = next(m for m in ch.MODELS if m.id == "water")
    assert not water.installed(tmp_path / "elsewhere")                        # not fetched: not offered
    root = tmp_path / "root"
    (root / "models" / "vlab" / "molecules").mkdir(parents=True)
    (root / "models" / "vlab" / "molecules" / "water.json").write_text((tmp_path / "water.json").read_text())
    assert water.installed(root)
    parts = water.parts(root)
    assert set(parts) == {"oxygen", "hydrogen", "bonds"} == {s.id for s in water.structures}
    o, h = parts["oxygen"][0], parts["hydrogen"][0]
    assert len(o) * 2 == len(h)                                                # one oxygen, two hydrogens
    still, moved = water.scene(0.0), water.scene(ch.VIBRATE_S / 4)
    assert set(moved.geometry) == set(parts)
    gap0 = np.linalg.norm(still.geometry["hydrogen"][0].mean(0) - still.geometry["oxygen"][0].mean(0))
    gap1 = np.linalg.norm(moved.geometry["hydrogen"][0].mean(0) - moved.geometry["oxygen"][0].mean(0))
    assert gap1 > gap0 * 1.05                                                  # the bonds stretched


def test_a_double_bond_is_two_tubes_and_atoms_are_spheres_where_asked():
    from invisible_canvas.vlab.subjects import chemistry as ch
    pos = np.array([[0, 0, 0], [0.2, 0, 0]], float)
    assert len(ch.bond_segments(pos, [(0, 1, 1)])) == 1 and len(ch.bond_segments(pos, [(0, 1, 2)])) == 2
    v, n, f = ch.bonds_mesh(ch.bond_segments(pos, [(0, 1, 1)]))
    assert v[:, 0].min() == pytest.approx(0, abs=1e-6) and v[:, 0].max() == pytest.approx(0.2, abs=1e-6)
    v, n, f = ch.atoms_mesh([(0.1, 0, 0), (-0.1, 0, 0)], [0.05, 0.02])
    assert v[:, 0].max() == pytest.approx(0.15, abs=1e-5) and v[:, 0].min() == pytest.approx(-0.12, abs=1e-5)


def test_salt_alternates_its_ions_and_dna_pairs_a_with_t_and_g_with_c():
    from invisible_canvas.vlab.subjects import chemistry as ch
    na, cl, lines = ch._salt_layout(1.0)
    assert len(na) == 14 and len(cl) == 13 and len(lines) == 27
    nearest = min(np.linalg.norm(np.subtract(a, b)) for a in na for b in na if a != b)
    assert nearest > min(np.linalg.norm(np.subtract(a, b)) for a in na for b in cl)   # neighbours are the other ion
    assert all(ch.PAIR[ch.PAIR[b]] == b for b in ch.SEQUENCE)
    at = sum(b in "AT" for b in ch.SEQUENCE)
    parts = ch._dna_parts()
    tube = len(ch._UNIT_TUBE[0])
    assert len(parts["at_pairs"][0]) == 2 * at * tube and len(parts["gc_pairs"][0]) == 2 * (20 - at) * tube
    pts, pairs = ch._diamond_points()
    degree = np.bincount(np.array(pairs).ravel(), minlength=len(pts))
    assert degree.max() == 4                                                    # each carbon: at most four bonds


# -- maths and engineering ---------------------------------------------------------------------------------------------

def test_the_cube_net_folds_into_a_closed_cube():
    from invisible_canvas.vlab.subjects import maths as m
    parts, scene = m._cube_parts(), m.CUBE.scene(m.NET_S / 2)                  # half a cycle: folded
    s, y = m.CUBE_S, m.CUBE_Y
    corners = []
    for pid, (v, n, f) in parts.items():
        pose = np.asarray(scene.poses.get(pid, np.eye(4)))
        corners.append(v @ pose[:3, :3].T + pose[:3, 3])
    allv = np.vstack(corners)
    assert np.allclose(allv.min(axis=0), (-s / 2, y, -s / 2), atol=1e-5)
    assert np.allclose(allv.max(axis=0), (s / 2, y + s, s / 2), atol=1e-5)      # a cube of side s, closed
    flat = m.CUBE.scene(0.0)
    assert all(np.allclose(np.asarray(p), np.eye(4), atol=1e-6) for p in flat.poses.values())   # t = 0: the net


def test_the_cylinder_unrolls_to_a_rectangle_2_pi_r_wide_and_the_cone_to_a_sector_of_radius_l():
    from invisible_canvas.vlab.subjects import maths as m
    v, _, _ = m._cylinder_sheet(1.0)
    assert v[:, 0].max() - v[:, 0].min() == pytest.approx(2 * math.pi * m.CYL_R, rel=1e-3)
    assert np.allclose(v[:, 2], 0, atol=1e-6)                                    # flat
    v, _, _ = m._cylinder_sheet(0.0)
    centre = np.array([0.0, 0.0, -m.CYL_R])
    assert np.allclose(np.hypot(v[:, 0] - centre[0], v[:, 2] - centre[2]), m.CYL_R, atol=1e-6)   # a circle
    v, _, _ = m._cone_sheet(1.0)
    dist = np.linalg.norm(v - np.array(m.CONE_APEX), axis=1)
    assert dist.max() == pytest.approx(m.CONE_L, rel=1e-4) and np.allclose(v[:, 2], m.CONE_APEX[2], atol=1e-6)
    R, d = m._cone_frame(0.0)
    assert (R, d) == (pytest.approx(m.CONE_R), pytest.approx(m.CONE_H))         # closed: the cone itself


def test_the_engine_s_piston_valves_and_spark_follow_the_four_strokes():
    from invisible_canvas.vlab.subjects import maths as m
    top, bottom = m._piston_pin(0.0)[1], m._piston_pin(math.pi)[1]
    assert top - bottom == pytest.approx(2 * m.CRANK_R)                          # the stroke: twice the crank
    turn = m.TURN_S
    at = lambda t: m.ENGINE.scene(t)                                              # noqa: E731
    assert at(turn * 0.25).caption.startswith("1 Intake") and at(turn * 0.75).caption.startswith("2 Compression")
    assert at(turn * 1.25).caption.startswith("3 Power") and at(turn * 1.75).caption.startswith("4 Exhaust")
    lift = lambda s, valve: np.asarray(s.poses[valve])[1, 3]                     # noqa: E731
    assert lift(at(turn * 0.25), "intake_valve") < -0.02 and lift(at(turn * 0.25), "exhaust_valve") == 0
    assert lift(at(turn * 1.75), "exhaust_valve") < -0.02 and lift(at(turn * 0.75), "intake_valve") == 0
    assert "spark_plug" in at(turn * 1.02).emissive and "spark_plug" not in at(turn * 1.5).emissive
    assert at(turn * 1.02).colours["gas"][0] > 240                              # burning: orange


def test_the_gears_turn_at_their_ratio_and_meshing_gears_turn_opposite_ways():
    from invisible_canvas.vlab.subjects import maths as m
    scene = m.GEAR_TRAIN.scene(m.GEAR_TURN_S / 4)                               # the driver: a quarter turn
    angle = lambda g: math.atan2(np.asarray(scene.poses[g])[1, 0], np.asarray(scene.poses[g])[0, 0])   # noqa: E731
    assert angle("driver") == pytest.approx(math.pi / 2, abs=1e-6)
    assert angle("driven") == pytest.approx(-math.pi / 4 + math.pi / 24, abs=1e-6)   # half as far, the other way
    assert angle("third") == pytest.approx(math.pi / 2, abs=1e-6)                 # as the driver
