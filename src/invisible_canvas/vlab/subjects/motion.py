"""Physics: motion and forces (brain.md D106, the user: "add more animations in virtual lab like projectile motion"),
made in code: projectile motion, free fall in air and in a vacuum, circular motion, a spring's oscillation, Newton's
cradle and an inclined plane. Each moves by the equations of motion (g = 9.81 m/s², no air resistance unless said),
its numbers worked out here and shown in its caption; its parts' fact cards written here (school level).

Coordinates: the model's unit-box space (x right, y up, z towards the viewer); the view shows about x +-0.9,
y +-0.6."""

from __future__ import annotations

import math

import numpy as np

from .. import shapes as sh
from ..catalog import LabModel, Scene, Structure

TAU = 2 * math.pi
G = 9.81


def speck(at=(0.0, 0.0, 0.0)):
    """A part with nothing to show for now (a path not drawn yet, an arrow with no force)."""
    return sh.sphere(at, 0.0005, 4, 6)


def hidden(at=(0.0, 0.0, 0.0)) -> np.ndarray:
    """A pose that shrinks a part to nothing at `at`."""
    return sh.translate(*at) @ sh.scale(1e-4)


# -- projectile motion -------------------------------------------------------------------------------------------------

SPEED = 20.0                         # m/s at launch
ANGLES = (30, 45, 60)                # degrees above the horizontal, one launch each
LAUNCH = (-0.75, -0.27, 0.0)         # where the ball leaves the launcher (model units)
K = 0.036                            # model units per metre
V_K = 0.011                          # model units per m/s (the velocity arrows)
BALL_R = 0.025
GAP_S = 1.6                          # the ball rests where it landed, the path stays


def flight(angle_deg: float) -> dict:
    a = math.radians(angle_deg)
    vx, vy = SPEED * math.cos(a), SPEED * math.sin(a)
    t = 2 * vy / G
    return {"vx": vx, "vy": vy, "time": t, "range": vx * t, "height": vy * vy / (2 * G)}


CYCLE_S = sum(flight(a)["time"] + GAP_S for a in ANGLES)


def _launch_at(t: float):
    """(which launch, seconds since it, in the air?)"""
    t = t % CYCLE_S
    for k, a in enumerate(ANGLES):
        f = flight(a)
        if t < f["time"] + GAP_S:
            return k, min(t, f["time"]), t < f["time"]
        t -= f["time"] + GAP_S
    return len(ANGLES) - 1, flight(ANGLES[-1])["time"], False


def _ball_at(angle: float, s: float) -> tuple:
    f = flight(angle)
    return (LAUNCH[0] + K * f["vx"] * s, LAUNCH[1] + K * (f["vy"] * s - 0.5 * G * s * s), 0.0)


def _path(angle: float, upto: float):
    f = flight(angle)
    n = max(2, int(48 * upto / f["time"]) + 2)
    return sh.tube([_ball_at(angle, s) for s in np.linspace(0.0, upto, n)], 0.0045, 8)


def _projectile_parts() -> dict:
    ground_y = LAUNCH[1] - BALL_R
    parts = {"ground": sh.merge(sh.box((0.0, ground_y - 0.015, 0.0), (1.8, 0.03, 0.3)),
                                sh.box((LAUNCH[0] - 0.02, ground_y + 0.012, 0), (0.12, 0.024, 0.12))),
             "launcher": sh.cylinder((LAUNCH[0] - 0.035, LAUNCH[1], 0), (LAUNCH[0] + 0.07, LAUNCH[1], 0), 0.031, 20),
             "ball": sh.sphere((0, 0, 0), BALL_R)}
    for a in ANGLES:
        parts[f"path_{a}"] = _path(a, flight(a)["time"])
    for pid in ("vx", "vy", "v"):
        parts[pid] = speck(LAUNCH)
    return parts


def _projectile_scene(t: float) -> Scene:
    k, s, flying = _launch_at(t)
    angle = ANGLES[k]
    f = flight(angle)
    ball = _ball_at(angle, s)
    geometry = {f"path_{a}": (_path(a, flight(a)["time"]) if j < k else _path(a, s) if j == k and s > 0.02
                              else speck(LAUNCH)) for j, a in enumerate(ANGLES)}
    vy = f["vy"] - G * s
    if flying:
        geometry["vx"] = sh.arrow(ball, (ball[0] + V_K * f["vx"], ball[1], 0))
        geometry["vy"] = sh.arrow(ball, (ball[0], ball[1] + V_K * vy, 0))
        geometry["v"] = sh.arrow(ball, (ball[0] + V_K * f["vx"], ball[1] + V_K * vy, 0), r=0.008)
    else:
        geometry.update({pid: speck(ball) for pid in ("vx", "vy", "v")})
    turn = sh.about(sh.rotate((0, 0, 1), math.radians(angle)), (LAUNCH[0], LAUNCH[1], 0))
    if flying and abs(vy) < 1.6:
        caption = (f"At the top, {f['height']:.1f} m up: the vertical speed is 0, the horizontal speed still "
                   f"{f['vx']:.1f} m/s.")
    elif flying:
        caption = (f"{angle}° at 20 m/s: the horizontal speed stays {f['vx']:.1f} m/s; the vertical speed is now "
                   f"{vy:+.1f} m/s (gravity changes it by 9.8 m/s every second).")
    else:
        caption = f"{angle}°: range {f['range']:.1f} m, height {f['height']:.1f} m, {f['time']:.2f} s in the air."
        caption += {45: " 45° goes farthest on level ground.",
                    60: " The same range as 30°: angles that add up to 90° land at the same place."}.get(angle, "")
    return Scene(poses={"ball": sh.translate(*ball), "launcher": turn}, geometry=geometry, caption=caption,
                 emissive=frozenset({"path_30", "path_45", "path_60", "vx", "vy", "v"}))


def _path_fact(a: int) -> str:
    f = flight(a)
    extra = {30: "A low angle: a flat, quick trip.",
             45: "The longest range on level ground: R = u² sin 2θ / g is largest when 2θ = 90°.",
             60: "The same range as 30°, but three times as high and longer in the air."}[a]
    return f"Range {f['range']:.1f} m, height {f['height']:.1f} m, {f['time']:.2f} s in the air. {extra}"


PROJECTILE = LabModel(
    id="projectile", name="Projectile Motion", subject="physics",
    blurb="A ball launched at 20 m/s at 30°, 45° and 60°: its parabola, range and velocity",
    make=_projectile_parts, animation=_projectile_scene, view=(0.0, 0.12, 1.0),
    structures=(
        Structure("ground", "Level ground", (120, 170, 100), "Launch height = landing height",
                  "The ball lands at the height it left from, so R = u² sin 2θ / g holds. Air resistance is left "
                  "out: in real air every path would be shorter and lower."),
        Structure("launcher", "Launcher", (90, 96, 110), "20 m/s",
                  "Fires the ball at 20 m/s, at 30°, then 45°, then 60° above the horizontal."),
        Structure("ball", "Ball", (230, 90, 50), "The projectile",
                  "Once launched only gravity acts on it: it moves sideways at a steady speed while falling 9.8 m/s "
                  "faster every second. Together these make a parabola."),
        Structure("path_30", "Path at 30°", (60, 140, 230), "A parabola", _path_fact(30)),
        Structure("path_45", "Path at 45°", (235, 130, 40), "The longest range", _path_fact(45)),
        Structure("path_60", "Path at 60°", (150, 90, 210), "A parabola", _path_fact(60)),
        Structure("vx", "Horizontal velocity", (40, 170, 90), "Constant",
                  "No force acts sideways, so the horizontal speed u cos θ never changes: the ball covers equal "
                  "distances across in equal times."),
        Structure("vy", "Vertical velocity", (220, 60, 60), "Changes by g each second",
                  "Gravity changes it by 9.8 m/s every second: it shrinks to zero at the top, then grows downwards. "
                  "Going up and coming down take the same time."),
        Structure("v", "Velocity", (40, 50, 70), "Along the path",
                  "The ball's actual velocity: the two parts added as vectors. It always points along the path "
                  "(the tangent)."),
    ),
)

# -- free fall: air and a vacuum ---------------------------------------------------------------------------------------

DROP_M = 1.0                         # the fall, in metres
FALL_UNITS = 0.82                    # ... in model units
TOP_Y = 0.39                         # where both fall from
TUBE_X = {"air": -0.3, "vacuum": 0.3}
TUBE_R = 0.12
SLOW = 4.0                           # shown this many times slower than real
READY_S, AFTER_S = 1.2, 2.2
TERMINAL = 0.6                       # the feather's top speed in air, m/s
FLASH_S = 0.05                       # the flash photos: one every 0.05 s


def _fallen_free(s: float) -> float:
    return min(DROP_M, 0.5 * G * s * s)


def _fallen_feather(s: float) -> float:
    """In air: drag grows with speed until it balances the weight (speed TERMINAL)."""
    vt = TERMINAL
    return min(DROP_M, vt * s - vt * vt / G * (1 - math.exp(-G * s / vt)))


def _time_to(fallen, metres: float = DROP_M) -> float:
    lo, hi = 0.0, 10.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if fallen(mid) < metres else (lo, mid)
    return hi


FREE_S = _time_to(_fallen_free)                       # 0.45 s
FEATHER_S = _time_to(_fallen_feather)
FALL_CYCLE_S = READY_S + SLOW * FEATHER_S + AFTER_S


def _feather(at=(0, 0, 0)):
    vane = sh.transform(sh.sphere((0, 0, 0), 1.0, 10, 16), sh.scale(0.05, 0.008, 0.022))
    return sh.transform(sh.merge(vane, sh.cylinder((-0.06, 0, 0), (0.055, 0, 0), 0.0025, 8)), sh.translate(*at))


def _free_fall_parts() -> dict:
    parts = {}
    for side, x in TUBE_X.items():
        parts[f"tube_{side}"] = sh.cylinder((x, -0.47, 0), (x, 0.47, 0), TUBE_R, 40, caps=False)
        parts[f"ball_{side}"] = sh.sphere((0, 0, 0), 0.028)
        parts[f"feather_{side}"] = _feather()
    parts["stoppers"] = sh.merge(*(sh.cylinder((x, y0, 0), (x, y1, 0), TUBE_R + 0.012, 40)
                                   for x in TUBE_X.values() for y0, y1 in ((0.47, 0.5), (-0.5, -0.47))))
    parts["pump"] = sh.merge(sh.box((0.62, -0.42, 0), (0.14, 0.14, 0.12)),
                             sh.tube([(0.55, -0.4, 0), (0.48, -0.4, 0), (0.42, -0.49, 0), (0.33, -0.49, 0)], 0.008, 8))
    parts["flashes"] = speck((TUBE_X["vacuum"] - 0.05, TOP_Y, 0))
    return parts


def _free_fall_scene(t: float) -> Scene:
    t = t % FALL_CYCLE_S
    s = max(0.0, (t - READY_S) / SLOW)                  # real seconds since the drop
    poses = {}
    for side, x in TUBE_X.items():
        free = _fallen_free(s) / DROP_M * FALL_UNITS
        poses[f"ball_{side}"] = sh.translate(x - 0.05, TOP_Y - free, 0)
        if side == "air":
            fallen = _fallen_feather(s) / DROP_M * FALL_UNITS
            landed = _fallen_feather(s) >= DROP_M - 1e-6
            sway = 0.0 if landed or s == 0 else math.sin(TAU * 1.4 * s)
            poses[f"feather_{side}"] = (sh.translate(x + 0.05 + 0.03 * sway, TOP_Y - fallen, 0)
                                        @ sh.rotate((0, 0, 1), 0.35 * sway))
        else:
            poses[f"feather_{side}"] = sh.translate(x + 0.05, TOP_Y - free, 0)
    shots = [k * FLASH_S for k in range(int(min(s, FREE_S) / FLASH_S) + 1)]
    x = TUBE_X["vacuum"] - 0.05
    flashes = sh.merge(*(sh.sphere((x, TOP_Y - _fallen_free(q) / DROP_M * FALL_UNITS, -0.03), 0.02, 8, 12)
                         for q in shots)) if s > 0 else speck((x, TOP_Y, 0))
    if s == 0:
        caption = "The same two tubes, but the air has been pumped out of the right one. Dropped together..."
    elif s < FREE_S:
        caption = f"Falling (shown {SLOW:.0f} times slower): in the vacuum the feather keeps up with the ball."
    elif s < FEATHER_S:
        caption = (f"In the vacuum both landed together after {FREE_S:.2f} s. In air, drag holds the feather back "
                   f"to about {TERMINAL} m/s.")
    else:
        caption = ("Without air everything falls with the same acceleration, g = 9.8 m/s², whatever its mass "
                   "(Galileo's idea; shown on the Moon by Apollo 15 with a hammer and a feather).")
    return Scene(poses=poses, geometry={"flashes": flashes}, caption=caption, emissive=frozenset({"flashes"}),
                 glass=frozenset({"tube_air", "tube_vacuum"}))


FREE_FALL = LabModel(
    id="free_fall", name="Free Fall: Air and Vacuum", subject="physics",
    blurb="A ball and a feather dropped in air and in a vacuum: why they fall together without air",
    make=_free_fall_parts, animation=_free_fall_scene, view=(0.0, 0.1, 1.0),
    structures=(
        Structure("tube_air", "Tube with air", (200, 220, 236), "Normal air inside",
                  "Air pushes back on anything moving through it (drag). The feather's large, light surface feels "
                  "it most, so it soon stops speeding up."),
        Structure("tube_vacuum", "Tube with a vacuum", (200, 220, 236), "The air pumped out",
                  "With no air there is no drag: the only force is the weight, and everything falls with the same "
                  "acceleration g."),
        Structure("ball_air", "Ball in air", (200, 80, 60), "Heavy and small",
                  "Drag on a small heavy ball is tiny over 1 m, so it falls almost exactly as in the vacuum: 1 m in "
                  "0.45 s."),
        Structure("feather_air", "Feather in air", (236, 230, 214), "Held back by drag",
                  "Drag soon balances its tiny weight; it then drifts down at a steady speed (terminal velocity), "
                  "here about 0.6 m/s."),
        Structure("ball_vacuum", "Ball in the vacuum", (200, 80, 60), "Falls freely",
                  "Free fall: the speed grows by 9.8 m/s every second, so the distance grows with the square of the "
                  "time: s = ½gt²."),
        Structure("feather_vacuum", "Feather in the vacuum", (236, 230, 214), "Falls with the ball",
                  "Its weight is tiny, but so is its mass: the acceleration, weight ÷ mass, is the same g as the "
                  "ball's."),
        Structure("flashes", "Flash photos", (240, 170, 110), "Every 0.05 s",
                  "Where the ball was every 0.05 s: the gaps grow because it is speeding up (accelerating)."),
        Structure("stoppers", "Stoppers", (70, 74, 84), "Seal the tubes",
                  "Rubber stoppers seal the ends, so the right tube keeps its vacuum."),
        Structure("pump", "Vacuum pump", (110, 120, 140), "Removes the air",
                  "Pumped the air out of the right tube before the drop, through the hose at its bottom."),
    ),
)

# -- circular motion ---------------------------------------------------------------------------------------------------

RADIUS = 0.36                        # model units, standing for 0.5 m
ROUND_S = 2.0                        # one turn
TURNS = 2.75                         # turns before the string is cut (the ball then at the front, moving right)
FLY_TO_X = 0.55                      # then caught (near the viewer, farther would leave the view)
HOLD_S = 1.2
MASS_KG, RADIUS_M = 0.1, 0.5
V_MS = TAU * RADIUS_M / ROUND_S
SPEED_UNITS = TAU * RADIUS / ROUND_S
FLY_S = FLY_TO_X / SPEED_UNITS
CIRCLE_CYCLE_S = TURNS * ROUND_S + FLY_S + HOLD_S


def _circle_parts() -> dict:
    return {"post": sh.merge(sh.cylinder((0, -0.3, 0), (0, 0.0, 0), 0.018), sh.sphere((0, 0.0, 0), 0.026),
                             sh.cylinder((0, -0.32, 0), (0, -0.3, 0), 0.09)),
            "string": sh.cylinder((0, 0, 0), (RADIUS, 0, 0), 0.0035, 8),
            "ball": sh.sphere((0, 0, 0), 0.04),
            "path": sh.torus((0, 0, 0), (0, 1, 0), RADIUS, 0.002, 120, 6),
            "velocity": speck(), "force": speck()}


def _circle_scene(t: float) -> Scene:
    t = t % CIRCLE_CYCLE_S
    cut = TURNS * ROUND_S
    if t < cut:
        theta = TAU * t / ROUND_S
        pos = np.array([RADIUS * math.cos(theta), 0.0, -RADIUS * math.sin(theta)])
        tangent = np.array([-math.sin(theta), 0.0, -math.cos(theta)])
        inward = -pos / RADIUS
        geometry = {"velocity": sh.arrow(pos, pos + 0.2 * tangent),
                    "force": sh.arrow(pos, pos + 0.15 * inward, r=0.008)}
        string = sh.rotate((0, 1, 0), theta)
        caption = (f"Steady speed {V_MS:.2f} m/s, but the direction keeps changing: the string pulls the ball towards "
                   f"the centre (F = mv²/r = {MASS_KG * V_MS ** 2 / RADIUS_M:.2f} N for 0.1 kg on 0.5 m).")
    else:
        theta = TAU * TURNS
        s = min(t - cut, FLY_S)
        pos = np.array([SPEED_UNITS * s, 0.0, RADIUS])  # at the front, moving right: straight on
        geometry = {"velocity": sh.arrow(pos, pos + np.array([0.2, 0.0, 0.0])), "force": speck(pos)}
        string = sh.rotate((0, 1, 0), theta) @ sh.scale(0.25, 1, 1)
        caption = ("The string is cut: no force pulls towards the centre, so the ball goes straight on along the "
                   "tangent (Newton's first law), not outwards.")
    return Scene(poses={"ball": sh.translate(*pos), "string": string}, geometry=geometry, caption=caption,
                 emissive=frozenset({"velocity", "force", "path"}))


CIRCULAR = LabModel(
    id="circular_motion", name="Circular Motion", subject="physics",
    blurb="A ball whirled on a string: velocity along the tangent, force towards the centre, and the string cut",
    make=_circle_parts, animation=_circle_scene, view=(0.0, 0.75, 1.05),
    structures=(
        Structure("post", "Centre post", (110, 116, 128), "The centre",
                  "The string is tied here: the centre of the circle, where the centripetal force points."),
        Structure("string", "String", (60, 64, 72), "Its tension: the centripetal force",
                  "Its pull (tension) is the force towards the centre that keeps the ball turning. Faster, or a "
                  "shorter string, needs a stronger pull: F = mv²/r."),
        Structure("ball", "Ball", (220, 90, 60), "0.1 kg",
                  "Moves at a steady speed, yet it is accelerating, because its direction keeps changing. The "
                  "acceleration v²/r points to the centre."),
        Structure("path", "Circular path", (170, 180, 200), "Radius 0.5 m",
                  "One turn every 2 s on a 0.5 m radius: a speed of about 1.57 m/s and an acceleration of about "
                  "4.9 m/s² towards the centre."),
        Structure("velocity", "Velocity", (40, 170, 90), "Along the tangent",
                  "Always at right angles to the string, along the tangent: the way the ball would go if the pull "
                  "stopped."),
        Structure("force", "Centripetal force", (220, 60, 60), "Towards the centre",
                  "Not a new kind of force: here it is the string's tension. For the Moon it is gravity, for a car "
                  "on a bend friction."),
    ),
)

# -- a spring's oscillation (SHM) --------------------------------------------------------------------------------------

MASS, SPRING_K = 1.0, 10.0           # kg, N/m
OMEGA = math.sqrt(SPRING_K / MASS)
SHM_PERIOD = TAU / OMEGA             # 1.99 s
AMP = 0.1                            # model units (standing for 10 cm)
SPRING_X, TOP = -0.55, 0.42
REST_LEN = 0.4
BOX_H = 0.12
REST_Y = TOP - REST_LEN - BOX_H / 2   # the mass's centre at rest
GRAPH_X0, GRAPH_X1 = -0.36, 0.82
SPAN_S = 2.6                         # the graph shows this much time
PAPER = (GRAPH_X1 - GRAPH_X0) / SPAN_S


def _shm_offset(t: float) -> float:
    """How far below its rest position the mass is (pulled down 10 cm and let go at t = 0)."""
    return AMP * math.cos(OMEGA * t)


def _helix(turns: float = 9, r: float = 0.045):
    pts = [(SPRING_X + r * math.cos(TAU * turns * u), TOP - REST_LEN * u, r * math.sin(TAU * turns * u))
           for u in np.linspace(0, 1, int(turns * 24))]
    return sh.tube([(SPRING_X, TOP, 0)] + pts + [(SPRING_X, TOP - REST_LEN, 0)], 0.006, 8)


def _shm_parts() -> dict:
    return {"support": sh.box((SPRING_X, TOP + 0.02, 0), (0.3, 0.04, 0.16)),
            "spring": _helix(),
            "mass": sh.box((SPRING_X, REST_Y, 0), (0.12, BOX_H, 0.12)),
            "pen": sh.merge(sh.cylinder((SPRING_X + 0.06, REST_Y, 0), (GRAPH_X0, REST_Y, 0), 0.005, 8),
                            sh.sphere((GRAPH_X0, REST_Y, 0), 0.014)),
            "axes": sh.merge(sh.arrow((GRAPH_X0, REST_Y, 0), (GRAPH_X1 + 0.06, REST_Y, 0), r=0.004),
                             sh.arrow((GRAPH_X0 - 0.02, REST_Y - 0.17, 0), (GRAPH_X0 - 0.02, REST_Y + 0.17, 0),
                                      r=0.004)),
            "trace": speck((GRAPH_X0, REST_Y, 0))}


def _shm_scene(t: float) -> Scene:
    d = _shm_offset(t)
    stretch = sh.about(sh.scale(1, (REST_LEN + d) / REST_LEN, 1), (SPRING_X, TOP, 0))
    move = sh.translate(0, -d, 0)
    past = np.linspace(max(0.0, t - SPAN_S), t, 64) if t > 0.02 else np.array([0.0])
    pts = [(GRAPH_X0 + (t - q) * PAPER, REST_Y - _shm_offset(q), 0) for q in past]
    trace = sh.tube(pts, 0.005, 8) if len(pts) > 1 else speck(pts[0])
    c = math.cos(OMEGA * t)
    if c > 0.93:
        caption = "At the bottom: the spring is stretched most and pulls up hardest; the mass stops for an instant."
    elif c < -0.93:
        caption = "At the top: the spring pulls least; the mass stops for an instant and falls back."
    elif abs(c) < 0.3:
        caption = "Passing the middle: no net force here, so the mass moves fastest."
    else:
        caption = (f"Simple harmonic motion: 1 kg on a spring of 10 N/m: one oscillation takes "
                   f"T = 2π√(m/k) = {SHM_PERIOD:.2f} s, however far it swings.")
    return Scene(poses={"spring": stretch, "mass": move, "pen": move}, geometry={"trace": trace}, caption=caption,
                 emissive=frozenset({"trace", "axes"}))


SPRING = LabModel(
    id="spring_shm", name="Spring Oscillation (SHM)", subject="physics",
    blurb="A mass bouncing on a spring draws its own sine curve: simple harmonic motion",
    make=_shm_parts, animation=_shm_scene, view=(0.0, 0.06, 1.0),
    structures=(
        Structure("support", "Support", (110, 116, 128), "Fixed",
                  "Holds the top of the spring still; only the mass and the spring's coils move."),
        Structure("spring", "Spring", (150, 156, 170), "k = 10 N/m",
                  "Pulls back with a force proportional to how far it is stretched from rest (Hooke's law, F = -kx): "
                  "the cause of simple harmonic motion."),
        Structure("mass", "Mass", (214, 120, 52), "1 kg",
                  "Pulled down 10 cm and let go: it oscillates about its rest position. A heavier mass would "
                  "oscillate more slowly, T = 2π√(m/k)."),
        Structure("pen", "Pen", (60, 64, 72), "Draws the graph",
                  "Fixed to the mass, it marks the mass's height on paper moving steadily sideways: the paper "
                  "becomes a time axis."),
        Structure("axes", "Axes", (120, 126, 140), "Displacement and time",
                  "Up and down: the displacement from the rest position; across: time. The horizontal line is the "
                  "rest (equilibrium) position."),
        Structure("trace", "Displacement-time graph", (60, 120, 230), "A cosine curve",
                  "x = A cos(ωt): the same shape as a point going round a circle seen side on. The time for one "
                  "wave is the period, about 2 s here."),
    ),
)

# -- Newton's cradle ---------------------------------------------------------------------------------------------------

STRING_L, PIVOT_Y, BALL_RADIUS = 0.42, 0.3, 0.05
FRAME_X, BASE_Y = 0.52, -0.34            # the legs clear of a ball swung out (to x = +-0.42)
BALL_X = (-0.2, -0.1, 0.0, 0.1, 0.2)
SWING = math.radians(32)
CRADLE_S = TAU * math.sqrt(0.3 / G)  # a 30 cm string: one ball out and back, then the other, in 1.1 s
CYCLES_EACH = 3


def _cradle_parts() -> dict:
    frame = [sh.box((0, BASE_Y, 0), (2 * FRAME_X + 0.06, 0.04, 0.34))]
    for z in (-0.13, 0.13):
        frame.append(sh.cylinder((-FRAME_X, PIVOT_Y, z), (FRAME_X, PIVOT_Y, z), 0.01, 12))
        frame += [sh.cylinder((x, BASE_Y + 0.02, z), (x, PIVOT_Y, z), 0.01, 12) for x in (-FRAME_X, FRAME_X)]
    parts = {"frame": sh.merge(*frame)}
    for k, x in enumerate(BALL_X, start=1):
        centre = (x, PIVOT_Y - STRING_L, 0)
        parts[f"ball_{k}"] = sh.merge(sh.sphere(centre, BALL_RADIUS, 20, 28),
                                      *(sh.cylinder((x, PIVOT_Y, z), centre, 0.0025, 6) for z in (-0.13, 0.13)))
    return parts


def _cradle_scene(t: float) -> Scene:
    cycle = int(t // CRADLE_S)
    lifted = 1 if (cycle // CYCLES_EACH) % 2 == 0 else 2
    p = (t % CRADLE_S) / CRADLE_S
    poses = {}
    if p < 0.5:                                      # the right end's ball(s) out and back
        angle, moving = SWING * math.sin(TAU * p), range(6 - lifted, 6)
    else:                                            # then the left end's
        angle, moving = -SWING * math.sin(TAU * (p - 0.5)), range(1, 1 + lifted)
    for k in moving:
        poses[f"ball_{k}"] = sh.about(sh.rotate((0, 0, 1), angle), (BALL_X[k - 1], PIVOT_Y, 0))
    caption = ("Lift one ball and let go: one ball flies out at the far end, at the same speed. Momentum and "
               "kinetic energy both pass through the middle balls, which hardly move." if lifted == 1 else
               "Lift two: two fly out. One ball at twice the speed would keep the momentum but not the kinetic "
               "energy; only two at the same speed keep both.")
    return Scene(poses=poses, caption=caption)


def _ball(k: int, fact: str) -> Structure:
    return Structure(f"ball_{k}", f"Ball {k}", (190, 196, 206), "Steel ball", fact)


CRADLE = LabModel(
    id="newtons_cradle", name="Newton's Cradle", subject="physics",
    blurb="Steel balls passing on momentum and energy: lift one, one flies out; lift two, two fly out",
    make=_cradle_parts, animation=_cradle_scene, view=(0.0, 0.15, 1.0),
    structures=(
        Structure("frame", "Frame", (120, 126, 140), "Holds the strings",
                  "Each ball hangs on two strings in a V, so it can only swing in one plane, in line with the "
                  "others."),
        _ball(1, "An end ball: it swings in, hits the row and stops dead, handing all its momentum on."),
        _ball(2, "Joins ball 1 when two are lifted; otherwise it only passes the push on through its own steel."),
        _ball(3, "The middle ball never moves here: the collision's push travels through it as a compression "
                 "wave, in well under a millisecond."),
        _ball(4, "Joins ball 5 when two are lifted; otherwise it only passes the push on."),
        _ball(5, "The other end ball: it leaves with the speed ball 1 arrived with. Hard steel makes the collisions "
                 "nearly elastic, so little energy is lost each time."),
    ),
)

# -- the inclined plane ------------------------------------------------------------------------------------------------

THETA = math.radians(30)
MU = 0.3
M_BLOCK = 2.0
SLOPE_TOP = np.array([-0.62, 0.3, 0.0])
DOWN = np.array([math.cos(THETA), -math.sin(THETA), 0.0])        # down the slope
NORMAL = np.array([math.sin(THETA), math.cos(THETA), 0.0])       # out of the surface
SLOPE_LEN = 1.25
SLOPE_BOTTOM = SLOPE_TOP + DOWN * SLOPE_LEN
BLOCK_H = 0.1
UNITS_PER_M = 0.5
F_K = 0.014                          # model units per newton
FRONT = np.array([0.0, 0.0, 0.2])    # the force diagram just in front of the ramp (inside it, it was hidden)
WEIGHT = M_BLOCK * G
N_FORCE = WEIGHT * math.cos(THETA)
FRICTION = MU * N_FORCE
NET = WEIGHT * math.sin(THETA) - FRICTION
ACCEL = NET / M_BLOCK
S0, S1 = 0.12, SLOPE_LEN - 0.12      # where the block starts and stops (model units along the slope)
SLIDE_S = math.sqrt(2 * (S1 - S0) / UNITS_PER_M / ACCEL)
SLOW_SLIDE = 2.0
PLANE_CYCLE_S = 0.8 + SLOW_SLIDE * SLIDE_S + 1.6
FORCES = {"weight": np.array([0.0, -WEIGHT, 0.0]), "normal": NORMAL * N_FORCE, "friction": -DOWN * FRICTION,
          "net": DOWN * NET}


def _plane_parts() -> dict:
    corner = (SLOPE_TOP[0], SLOPE_BOTTOM[1])
    ramp = sh.extrude([corner, (SLOPE_BOTTOM[0], SLOPE_BOTTOM[1]), (SLOPE_TOP[0], SLOPE_TOP[1])], 0.3)
    arc = [(SLOPE_BOTTOM[0] - 0.16 * math.cos(a), SLOPE_BOTTOM[1] + 0.16 * math.sin(a), 0.152)
           for a in np.linspace(0, THETA, 16)]
    block = sh.transform(sh.box((0, 0, 0), (0.16, BLOCK_H, 0.16)), sh.rotate((0, 0, 1), -THETA))
    parts = {"ramp": ramp, "ground": sh.box((0.0, SLOPE_BOTTOM[1] - 0.015, 0), (1.76, 0.03, 0.4)),
             "block": block, "angle": sh.tube(arc, 0.004, 8)}
    for pid, f in FORCES.items():
        parts[pid] = sh.arrow((0, 0, 0), f * F_K, r=0.0065 if pid != "net" else 0.008)
    return parts


def _block_centre(s: float) -> np.ndarray:
    return SLOPE_TOP + DOWN * s + NORMAL * (BLOCK_H / 2)


def _plane_scene(t: float) -> Scene:
    t = t % PLANE_CYCLE_S
    slide = SLOW_SLIDE * SLIDE_S
    if t < 0.8:
        s, moving = S0, False
    elif t < 0.8 + slide:
        q = (t - 0.8) / SLOW_SLIDE
        s, moving = S0 + 0.5 * ACCEL * q * q * UNITS_PER_M, True
    else:
        s, moving = S1, False
    centre = _block_centre(min(s, S1))
    poses = {"block": sh.translate(*centre)}
    for pid in FORCES:
        poses[pid] = sh.translate(*(centre + FRONT)) if moving else hidden(centre)
    if moving:
        caption = (f"Sliding down a 30° slope: weight {WEIGHT:.1f} N, normal force {N_FORCE:.1f} N, friction "
                   f"{FRICTION:.1f} N (μ = {MU}); net force {NET:.1f} N down the slope, so a = {ACCEL:.2f} m/s².")
    elif t < 0.8:
        caption = f"A 2 kg block on a 30° slope, about to be let go (the slide is shown {SLOW_SLIDE:.0f} times slower)."
    else:
        caption = (f"Without friction it would speed up faster, a = g sin θ = {G * math.sin(THETA):.1f} m/s². "
                   f"A steeper slope: a larger push down the slope, a smaller normal force.")
    return Scene(poses=poses, caption=caption, emissive=frozenset(set(FORCES) | {"angle"}))


INCLINED_PLANE = LabModel(
    id="inclined_plane", name="Inclined Plane: Forces", subject="physics",
    blurb="A block sliding down a slope: weight, normal force, friction and the net force",
    make=_plane_parts, animation=_plane_scene, view=(0.0, 0.12, 1.0),
    structures=(
        Structure("ramp", "Ramp (inclined plane)", (196, 170, 130), "30° slope",
                  "A slope lets a smaller force move a load upwards over a longer distance: one of the simple "
                  "machines, with the lever and the pulley."),
        Structure("ground", "Ground", (150, 156, 166), "Level",
                  "The horizontal the slope's angle is measured from."),
        Structure("block", "Block", (70, 120, 210), "2 kg",
                  "It slides because the part of its weight along the slope (mg sin θ = 9.8 N) is larger than the "
                  "friction that holds it back."),
        Structure("weight", "Weight (mg)", (220, 60, 60), "19.6 N, straight down",
                  "Gravity's pull, always straight down. Split into two parts: mg sin θ along the slope and "
                  "mg cos θ into it."),
        Structure("normal", "Normal force", (60, 110, 230), "17.0 N, out of the surface",
                  "The ramp pushing back on the block, at right angles to its surface; it balances mg cos θ, so "
                  "the block does not sink into the ramp."),
        Structure("friction", "Friction", (240, 150, 40), "5.1 N, up the slope",
                  "Opposes the sliding: μ × normal force = 0.3 × 17.0 N. Rougher surfaces have a larger μ."),
        Structure("net", "Net force", (40, 170, 90), f"{NET:.1f} N down the slope",
                  f"What is left over: {WEIGHT * math.sin(THETA):.1f} N - {FRICTION:.1f} N = {NET:.1f} N. By "
                  f"Newton's second law, a = F/m = {ACCEL:.2f} m/s²."),
        Structure("angle", "Angle θ", (120, 126, 140), "30°",
                  "The steeper the slope, the larger mg sin θ and the smaller mg cos θ (and so the smaller the "
                  "friction)."),
    ),
)

MODELS = (PROJECTILE, FREE_FALL, CIRCULAR, SPRING, CRADLE, INCLINED_PLANE)
