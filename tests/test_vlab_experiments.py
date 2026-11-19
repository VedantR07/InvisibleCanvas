"""D106 Virtual Lab's new animations (the user: "add more animations in virtual lab like projectile motion"): the
physics in each one checked against its equations: projectile motion, free fall, circular motion, a spring's SHM,
Newton's cradle, the inclined plane, waves, the prism (Snell's law), the circuit; and the arrow shape."""

import math

import numpy as np
import pytest

from invisible_canvas.vlab import shapes as sh
from invisible_canvas.vlab.subjects import motion as mo
from invisible_canvas.vlab.subjects import waves_light as wl


def _at(pose) -> np.ndarray:
    return np.asarray(pose)[:3, 3]


def test_an_arrow_runs_from_its_start_to_its_end_and_a_zero_one_is_a_speck():
    v, n, f = sh.arrow((0, 0, 0), (0.3, 0, 0))
    assert v[:, 0].min() == pytest.approx(0, abs=1e-6) and v[:, 0].max() == pytest.approx(0.3, abs=1e-6)
    assert np.allclose(np.linalg.norm(n, axis=1), 1, atol=1e-3)
    tiny = sh.arrow((0.1, 0.1, 0), (0.1, 0.1, 0))
    assert np.abs(tiny[0] - (0.1, 0.1, 0)).max() < 0.01


# -- projectile motion -------------------------------------------------------------------------------------------------

def test_projectiles_follow_the_range_and_height_formulas_and_45_degrees_goes_farthest():
    f30, f45, f60 = (mo.flight(a) for a in (30, 45, 60))
    assert f45["range"] == pytest.approx(20 ** 2 / 9.81, rel=1e-6)                 # R = u² sin 2θ / g
    assert f30["range"] == pytest.approx(f60["range"]) and f45["range"] > f30["range"]
    assert f60["height"] == pytest.approx(3 * f30["height"])                      # sin² 60 = 3 sin² 30
    landed = mo._ball_at(45, f45["time"])
    assert landed[1] == pytest.approx(mo.LAUNCH[1], abs=1e-9)                       # back at launch height
    assert landed[0] - mo.LAUNCH[0] == pytest.approx(mo.K * f45["range"])


def test_the_projectile_scene_launches_each_angle_in_turn_and_keeps_the_paths():
    t45 = mo.flight(30)["time"] + mo.GAP_S + 1.0                                    # 1 s into the 45° launch
    scene = mo.PROJECTILE.scene(t45)
    assert np.allclose(_at(scene.poses["ball"]), mo._ball_at(45, 1.0))
    full30 = mo._path(30, mo.flight(30)["time"])[0]
    assert len(scene.geometry["path_30"][0]) == len(full30)                           # the 30° path kept, whole
    assert len(scene.geometry["path_60"][0]) < 50                                      # not launched yet: a speck
    vx = scene.geometry["vx"][0]
    assert vx[:, 0].max() - vx[:, 0].min() == pytest.approx(mo.V_K * mo.flight(45)["vx"], rel=0.02)
    top = mo.PROJECTILE.scene(mo.flight(30)["time"] + mo.GAP_S + mo.flight(45)["time"] / 2)
    assert "At the top" in top.caption and "10.2 m" in top.caption


# -- free fall -----------------------------------------------------------------------------------------------------------

def test_in_a_vacuum_the_feather_falls_with_the_ball_and_in_air_it_lags():
    assert mo.FREE_S == pytest.approx(math.sqrt(2 * 1.0 / 9.81), abs=1e-3)           # s = ½gt²: 0.45 s for 1 m
    assert mo.FEATHER_S > 3 * mo.FREE_S
    mid = mo.READY_S + mo.SLOW * mo.FREE_S * 0.7                                      # during the fall
    scene = mo.FREE_FALL.scene(mid)
    ball_v, feather_v = _at(scene.poses["ball_vacuum"]), _at(scene.poses["feather_vacuum"])
    assert ball_v[1] == pytest.approx(feather_v[1])                                   # together
    assert _at(scene.poses["feather_air"])[1] > _at(scene.poses["ball_air"])[1] + 0.1 # the feather behind
    assert {"tube_air", "tube_vacuum"} <= scene.glass


def test_the_flash_photos_spread_out_as_the_ball_speeds_up():
    scene = mo.FREE_FALL.scene(mo.READY_S + mo.SLOW * mo.FREE_S)
    ys = np.unique(np.round(scene.geometry["flashes"][0][:, 1], 3))
    v = scene.geometry["flashes"][0]
    centres = []
    for k in range(len(v) // 98):                                                      # 8 x 12 spheres: 98 points
        centres.append(v[k * 98:(k + 1) * 98, 1].mean())
    gaps = -np.diff(centres)
    assert len(ys) > 10 and len(gaps) >= 7 and np.all(np.diff(gaps) > 0)                # each gap larger


# -- circular motion -----------------------------------------------------------------------------------------------------

def test_the_whirled_ball_moves_along_the_tangent_and_is_pulled_to_the_centre_then_flies_straight():
    scene = mo.CIRCULAR.scene(0.3)
    ball = _at(scene.poses["ball"])
    assert np.linalg.norm(ball) == pytest.approx(mo.RADIUS)
    velocity = scene.geometry["velocity"][0]
    tip = velocity[np.argmax(np.linalg.norm(velocity - ball, axis=1))] - ball
    assert abs(np.dot(tip, ball)) < 1e-3                                                # at right angles to the radius
    after = [_at(mo.CIRCULAR.scene(mo.TURNS * mo.ROUND_S + s).poses["ball"]) for s in (0.1, 0.3)]
    assert after[0][2] == pytest.approx(after[1][2]) and after[1][0] > after[0][0]       # straight on, to the right
    assert "cut" in mo.CIRCULAR.scene(mo.TURNS * mo.ROUND_S + 0.2).caption


# -- the spring --------------------------------------------------------------------------------------------------------

def test_the_spring_oscillates_with_its_period_and_the_graph_follows_the_mass():
    assert mo.SHM_PERIOD == pytest.approx(2 * math.pi * math.sqrt(1.0 / 10.0))
    low, high = (_at(mo.SPRING.scene(t).poses["mass"])[1] for t in (0.0, mo.SHM_PERIOD / 2))
    assert low == pytest.approx(-mo.AMP) and high == pytest.approx(mo.AMP)
    assert np.allclose(_at(mo.SPRING.scene(mo.SHM_PERIOD).poses["mass"]), _at(mo.SPRING.scene(0.0).poses["mass"]))
    scene = mo.SPRING.scene(1.3)
    trace = scene.geometry["trace"][0]
    at_pen = trace[np.abs(trace[:, 0] - mo.GRAPH_X0) < 0.006]
    assert at_pen[:, 1].mean() == pytest.approx(mo.REST_Y + _at(scene.poses["mass"])[1], abs=0.01)


# -- Newton's cradle ---------------------------------------------------------------------------------------------------

def test_one_ball_lifted_one_flies_out_two_lifted_two_fly_out_and_the_middle_never_moves():
    quarter = mo.CRADLE_S / 4
    one = mo.CRADLE.scene(quarter)
    assert set(one.poses) == {"ball_5"}
    assert set(mo.CRADLE.scene(quarter + mo.CRADLE_S / 2).poses) == {"ball_1"}
    two = mo.CRADLE.scene(mo.CYCLES_EACH * mo.CRADLE_S + quarter)
    assert set(two.poses) == {"ball_4", "ball_5"}
    for k in range(40):
        assert "ball_3" not in mo.CRADLE.scene(k * 0.37).poses


# -- the inclined plane ------------------------------------------------------------------------------------------------

def test_the_inclined_plane_s_forces_add_up_and_the_block_slides_down_the_slope():
    theta = math.radians(30)
    assert mo.NET == pytest.approx(2 * 9.81 * (math.sin(theta) - 0.3 * math.cos(theta)))
    assert mo.ACCEL == pytest.approx(mo.NET / 2)
    total = sum(mo.FORCES.values())                                                    # weight + normal + friction
    assert np.allclose(total - mo.FORCES["net"], mo.FORCES["net"], atol=1e-9)         # = the net force
    start = _at(mo.INCLINED_PLANE.scene(0.5).poses["block"])
    later = _at(mo.INCLINED_PLANE.scene(0.8 + mo.SLOW_SLIDE * mo.SLIDE_S * 0.8).poses["block"])
    step = later - start
    assert step[0] > 0 and step[1] < 0 and abs(step[1] / step[0] + math.tan(theta)) < 1e-6   # along the slope
    assert mo.INCLINED_PLANE.scene(0.5).poses["weight"][0, 0] < 0.01                 # forces shown only sliding
    assert mo.INCLINED_PLANE.scene(1.5).poses["weight"][0, 0] == pytest.approx(1.0)


# -- waves ---------------------------------------------------------------------------------------------------------------

def test_in_each_wave_the_marked_particle_only_moves_across_or_along_and_the_wave_moves_on():
    for t in (0.0, 0.4, 1.1, 1.7):
        s = wl.WAVES.scene(t)
        assert _at(s.poses["marked_t"])[0] == 0.0 and _at(s.poses["marked_l"])[1] == 0.0
        assert abs(_at(s.poses["marked_t"])[1]) <= wl.AMP_T + 1e-9 and abs(_at(s.poses["marked_l"])[0]) <= wl.AMP_L + 1e-9
    # a crest moves on by v x t = f λ t
    def crest(t):
        p = wl._transverse_points(t)
        return p[np.argmax(p[:, 1] * (p[:, 0] < 0.0) - 9 * (p[:, 0] >= 0.0)), 0]
    assert wl.FREQ * wl.WAVELENGTH * 0.25 == pytest.approx(crest(0.25) - crest(0.0), abs=0.05)


# -- the prism -----------------------------------------------------------------------------------------------------------

def test_light_obeys_snell_s_law_at_both_faces_and_violet_bends_most():
    for nm in (680, 530, 410):
        p = wl.light_path(nm)
        n = wl.index_of(nm)
        d_in, d_mid, d_out = (np.subtract(b, a) for a, b in zip(p, p[1:]))
        d_in, d_mid, d_out = (d / np.linalg.norm(d) for d in (d_in, d_mid, d_out))
        a, b, c = wl.PRISM
        for face, d1, d2, n1, n2 in (((a, c), d_in, d_mid, 1.0, n), ((b, c), d_mid, d_out, n, 1.0)):
            t = np.subtract(face[1], face[0])
            t = t / np.linalg.norm(t)
            normal = np.array([-t[1], t[0]])
            sin1, sin2 = (abs(normal[0] * d[1] - normal[1] * d[0]) for d in (d1, d2))      # |normal x d|
            assert n1 * sin1 == pytest.approx(n2 * sin2, abs=1e-6)                       # n1 sin i = n2 sin r
    def turned(nm):
        p = wl.light_path(nm)
        d0, d3 = np.subtract(p[1], p[0]), np.subtract(p[3], p[2])
        return math.atan2(d0[1], d0[0]) - math.atan2(d3[1], d3[0])
    assert turned(410) > turned(530) > turned(680) > math.radians(30)                   # violet most, red least
    assert wl.index_of(410) > wl.index_of(680)


def test_the_light_reaches_the_screen_by_the_end_of_its_reveal():
    for c in wl.COLOURS:
        assert wl.light_path(c[2])[-1][0] == pytest.approx(wl.SCREEN_X - 0.012)
    early, lit = wl.PRISM_MODEL.scene(0.3), wl.PRISM_MODEL.scene(wl.REVEAL_S + 0.5)
    assert len(early.geometry["red"][0]) < 50 and lit.geometry["red"][0][:, 0].max() > wl.SCREEN_X - 0.05
    assert "prism" in lit.glass


# -- the circuit ---------------------------------------------------------------------------------------------------------

def test_electrons_flow_and_the_bulb_lights_only_with_the_switch_closed():
    def electrons(t):
        return wl.CIRCUIT.scene(t).geometry["electrons"][0]
    assert np.allclose(electrons(0.5), electrons(1.4))                                  # open: still
    assert not np.allclose(electrons(3.0), electrons(4.0))                              # closed: flowing
    on, off = wl.CIRCUIT.scene(4.0), wl.CIRCUIT.scene(0.5)
    assert "filament" in on.emissive and "filament" not in off.emissive
    assert on.colours["bulb"] != off.colours["bulb"]
    assert np.allclose(np.asarray(on.poses["lever"])[:3, :3], np.eye(3))               # closed: lever down
    assert np.asarray(off.poses["lever"])[1, 0] > 0.5                                   # open: lifted
    assert np.allclose(electrons(0.5), electrons(wl.CIRCUIT_CYCLE_S + 0.5))             # no jump at the restart
