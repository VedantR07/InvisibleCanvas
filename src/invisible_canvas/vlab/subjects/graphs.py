"""Maths: curves (brain.md D106), made in code: the sine wave drawn by a point going round a circle, and the conic
sections (a plane tilting through a double cone: circle, ellipse, parabola, hyperbola), the curves worked out here.
Fact cards written here (school level)."""

from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

from .. import shapes as sh
from ..catalog import LabModel, Scene, Structure
from .motion import speck

TAU = 2 * math.pi

# -- the sine wave from a circle ---------------------------------------------------------------------------------------

CX, CY, R = -0.55, 0.0, 0.25
GX0, GX1 = -0.2, 0.8                 # the graph: θ from 0 to 360° across
TURN_S = 8.0


def _angle(t: float) -> float:
    return TAU * (t % TURN_S) / TURN_S


def _graph_point(theta: float):
    return (GX0 + (GX1 - GX0) * theta / TAU, CY + R * math.sin(theta), 0.0)


def _sine_parts() -> dict:
    return {"circle": sh.torus((CX, CY, 0), (0, 0, 1), R, 0.004, 120, 8),
            "axes": sh.merge(sh.cylinder((CX - R - 0.06, CY, -0.005), (CX + R + 0.06, CY, -0.005), 0.0025, 6),
                             sh.cylinder((CX, CY - R - 0.06, -0.005), (CX, CY + R + 0.06, -0.005), 0.0025, 6),
                             sh.arrow((GX0, CY, 0), (GX1 + 0.08, CY, 0), r=0.0035),
                             sh.arrow((GX0, CY - R - 0.06, 0), (GX0, CY + R + 0.08, 0), r=0.0035)),
            "radius": sh.cylinder((CX, CY, 0.004), (CX + R, CY, 0.004), 0.005, 10),
            "point": sh.sphere((CX + R, CY, 0.006), 0.018),
            "sin_line": speck((CX + R, CY, 0)), "cos_line": speck((CX, CY, 0)),
            "angle": speck((CX, CY, 0)), "projection": speck((CX + R, CY, 0)),
            "sine_curve": speck(_graph_point(0.0))}


def _sine_scene(t: float) -> Scene:
    theta = _angle(t)
    p = (CX + R * math.cos(theta), CY + R * math.sin(theta), 0.006)
    head = _graph_point(theta)
    turn = sh.about(sh.rotate((0, 0, 1), theta), (CX, CY, 0))
    geometry = {"sin_line": sh.cylinder((p[0], CY, 0.008), (p[0], p[1], 0.008), 0.006, 10)
                if abs(p[1] - CY) > 1e-4 else speck((p[0], CY, 0)),
                "cos_line": sh.cylinder((CX, CY, 0.01), (p[0], CY, 0.01), 0.006, 10)
                if abs(p[0] - CX) > 1e-4 else speck((CX, CY, 0)),
                "projection": sh.cylinder((p[0], p[1], 0), head, 0.0018, 6),
                "angle": sh.tube([(CX + 0.07 * math.cos(a), CY + 0.07 * math.sin(a), 0.012)
                                  for a in np.linspace(0, theta, max(2, int(theta * 10)))], 0.0035, 6)
                if theta > 0.03 else speck((CX, CY, 0))}
    pts = [_graph_point(a) for a in np.linspace(0.0, theta, max(2, int(theta * 24)))]
    curve = sh.tube(pts, 0.005, 8) if theta > 0.01 else speck(head)
    geometry["sine_curve"] = sh.merge(curve, sh.sphere(head, 0.013, 10, 14))
    deg = int(round(math.degrees(theta) / 15.0)) * 15 % 360
    caption = (f"θ = {deg}°: sin θ = {math.sin(math.radians(deg)):+.2f} (the red height), cos θ = "
               f"{math.cos(math.radians(deg)):+.2f} (the blue width). P's height draws the sine wave.")
    return Scene(poses={"radius": turn, "point": turn}, geometry=geometry, caption=caption,
                 emissive=frozenset({"sin_line", "cos_line", "sine_curve", "angle"}))


SINE = LabModel(
    id="sine_circle", name="Sine Wave from a Circle", subject="maths",
    blurb="A point going round a circle draws the sine curve: sin θ and cos θ as lengths",
    make=_sine_parts, animation=_sine_scene, view=(0.0, 0.0, 1.0),
    structures=(
        Structure("circle", "Unit circle", (150, 156, 170), "Radius 1",
                  "A circle of radius 1 around the origin: the coordinates of a point on it are (cos θ, sin θ)."),
        Structure("axes", "Axes", (120, 126, 140), "x, y and θ",
                  "The circle's x and y axes, and the graph's axes: the angle θ across, from 0° to 360°, and the "
                  "height up."),
        Structure("radius", "Radius", (60, 64, 72), "Length 1",
                  "Turns anticlockwise from the x axis: the angle it has turned through is θ."),
        Structure("point", "Point P", (230, 90, 50), "(cos θ, sin θ)",
                  "Goes round once every 8 s. After a full turn (360°, or 2π radians) everything repeats: sine and "
                  "cosine are periodic."),
        Structure("sin_line", "sin θ", (220, 60, 60), "P's height",
                  "The height of P above the x axis. It is 0 at 0°, 1 at 90°, 0 at 180°, -1 at 270°."),
        Structure("cos_line", "cos θ", (60, 110, 230), "P's distance across",
                  "How far P is to the right of the centre (negative to the left): 1 at 0°, 0 at 90°, -1 at 180°."),
        Structure("angle", "Angle θ", (240, 150, 40), "From the x axis",
                  "Measured anticlockwise from the positive x axis, in degrees or radians (360° = 2π)."),
        Structure("projection", "Projection", (170, 176, 190), "Same height",
                  "Carries P's height across to the graph at the angle it has turned: the graph records the height "
                  "for each angle."),
        Structure("sine_curve", "Sine graph", (200, 40, 90), "y = sin θ",
                  "The wave traced by the height: the shape of sound waves, alternating current and a swinging "
                  "pendulum's motion."),
    ),
)

# -- the conic sections ------------------------------------------------------------------------------------------------

ALPHA = math.radians(30)             # the cone's half-angle: its side makes 60° with the horizontal
NAPPE_H = 0.42
OFFSET = 0.2                         # the plane's distance from the cone's tip
PLANE_HALF = (0.42, 0.32)
HOLDS = ((0.0, "Circle", "the plane cuts straight across the cone, at right angles to its axis."),
         (30.0, "Ellipse", "the plane is tilted, but less steeply than the cone's side: a closed oval (the "
                           "planets' orbits are ellipses)."),
         (60.0, "Parabola", "the plane is exactly as steep as the cone's side, so the curve never closes (the path "
                            "of a thrown ball)."),
         (90.0, "Hyperbola", "the plane is steeper than the side and cuts both halves of the cone: two separate "
                             "branches."))
HOLD_S, MOVE_S = 3.0, 1.5
CONIC_CYCLE_S = len(HOLDS) * (HOLD_S + MOVE_S)


def _tilt(t: float):
    """(the plane's tilt in degrees, the hold it is at or None while moving)"""
    t = t % CONIC_CYCLE_S
    k, u = int(t // (HOLD_S + MOVE_S)), t % (HOLD_S + MOVE_S)
    here, nxt = HOLDS[k][0], HOLDS[(k + 1) % len(HOLDS)][0]
    if u < HOLD_S:
        return here, k
    s = (u - HOLD_S) / MOVE_S
    s = s * s * (3 - 2 * s)
    return here + (nxt - here) * s, None


def _plane_normal(phi_deg: float) -> np.ndarray:
    phi = math.radians(phi_deg)
    return np.array([-math.sin(phi), math.cos(phi), 0.0])


def conic_points(phi_deg: float, samples: int = 720) -> list[np.ndarray]:
    """The cone's intersection with the plane n.p = OFFSET: its pieces (runs of points), within the drawn cone."""
    n = _plane_normal(phi_deg)
    psi = np.linspace(0, TAU, samples, endpoint=False)
    u = np.stack([math.sin(ALPHA) * np.cos(psi), np.full(samples, math.cos(ALPHA)),
                  math.sin(ALPHA) * np.sin(psi)], axis=1)
    nu = u @ n
    with np.errstate(divide="ignore", invalid="ignore"):
        t = OFFSET / nu
    ok = np.isfinite(t) & (np.abs(t * math.cos(ALPHA)) <= NAPPE_H)
    pts = t[:, None] * u
    if ok.all():
        return [pts]                                         # closed: a circle or an ellipse
    runs, cur, sign = [], [], 0
    start = int(np.argmin(ok)) if not ok.all() else 0        # begin just after a gap, so no run wraps
    for k in range(samples):
        i = (start + k) % samples
        s = int(np.sign(t[i])) if ok[i] else 0
        if ok[i] and (not cur or s == sign):
            cur.append(pts[i])
            sign = s
        else:
            if len(cur) > 1:
                runs.append(np.array(cur))
            cur, sign = ([pts[i]], s) if ok[i] else ([], 0)
    if len(cur) > 1:
        runs.append(np.array(cur))
    return runs


def _curve(phi_deg: float):
    return _curve_at(round(phi_deg, 1))


@lru_cache(maxsize=1024)
def _curve_at(phi_deg: float):
    """The same tilt, the same curve: made once (a 720-point tube took most of a frame)."""
    runs = conic_points(phi_deg)
    meshes = [sh.tube([tuple(p) for p in run], 0.006, 8, closed=len(runs) == 1 and len(run) == 720) for run in runs]
    return sh.merge(*meshes) if meshes else speck()


def _conics_parts() -> dict:
    top_r = NAPPE_H * math.tan(ALPHA)
    return {"cone": sh.merge(sh.cylinder((0, NAPPE_H, 0), (0, 0, 0), top_r, 64, caps=False, r2=0.0),
                             sh.cylinder((0, -NAPPE_H, 0), (0, 0, 0), top_r, 64, caps=False, r2=0.0)),
            "axis": sh.cylinder((0, -NAPPE_H - 0.03, 0), (0, NAPPE_H + 0.03, 0), 0.003, 8),
            "plane": sh.box((0, 0, 0), (2 * PLANE_HALF[0], 0.004, 2 * PLANE_HALF[1])),
            "curve": _curve(0.0)}


def _conics_scene(t: float) -> Scene:
    phi, hold = _tilt(t)
    n = _plane_normal(phi)
    plane = sh.translate(*(n * OFFSET)) @ sh.rotate((0, 0, 1), math.radians(phi))
    if hold is not None:
        caption = f"{HOLDS[hold][1]}: {HOLDS[hold][2]}"
    else:
        caption = f"Tilting the cutting plane: {phi:.0f}° from horizontal (the cone's side is at 60°)."
    return Scene(poses={"plane": plane}, geometry={"curve": _curve(phi)}, caption=caption,
                 glass=frozenset({"cone", "plane"}), emissive=frozenset({"curve"}))


CONICS = LabModel(
    id="conic_sections", name="Conic Sections", subject="maths",
    blurb="Slice a double cone with a tilting plane: circle, ellipse, parabola, hyperbola",
    make=_conics_parts, animation=_conics_scene, view=(-0.55, 0.22, 0.95),
    structures=(
        Structure("cone", "Double cone", (190, 200, 215), "Two halves (nappes)",
                  "Two cones tip to tip, its side at 30° to the axis. Every conic section is a slice through it, as "
                  "the Greek mathematician Apollonius showed."),
        Structure("axis", "Axis", (60, 64, 72), "The line of symmetry",
                  "The cone is the same all the way round this line; tilting the plane against it changes the "
                  "curve."),
        Structure("plane", "Cutting plane", (120, 170, 230), "Tilts from 0° to 90°",
                  "Its tilt compared with the cone's side decides the curve: less steep, an ellipse; as steep, a "
                  "parabola; steeper, a hyperbola."),
        Structure("curve", "The conic section", (220, 60, 60), "Where they meet",
                  "Circle x² + y² = r², ellipse x²/a² + y²/b² = 1, parabola y = ax², hyperbola x²/a² - y²/b² = 1."),
    ),
)

MODELS = (SINE, CONICS)
