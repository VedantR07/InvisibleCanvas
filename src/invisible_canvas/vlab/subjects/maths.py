"""Maths and engineering (brain.md D105), made in code: solids folding out of their nets (a cube, a square pyramid,
a cylinder and a cone unrolling) and two machines (a four-stroke engine, a gear train), each animated, with its
parts' fact cards (written here).

- The nets: each face hinged on its neighbour and turned about the shared edge (`about`); the cylinder's and the
  cone's curved surfaces unroll (their shapes made again each frame: a circle opening to a straight line; a cone
  opening to a flat sector), the circles swinging out on their hinges.
- The engine: a crank, a connecting rod and a piston (the crank-slider: the piston's height from the crank's angle);
  the valves open on their strokes, the spark fires at the top of the compression stroke, the gas changes colour
  (fuel and air, burning, exhaust); one cycle is two turns of the crank. It opens with its cylinder see-through.
- The gear train: 12, 24 and 12 teeth, turning at the speeds and in the directions their teeth make them."""

from __future__ import annotations

import math

import numpy as np

from .. import shapes as sh
from ..build import normals
from ..catalog import LabModel, Scene, Structure

TAU = 2 * math.pi
NET_S = 8.0                          # one fold out and back


def _fold(t: float) -> float:
    """0: the flat net; 1: the solid (out and back every NET_S seconds, starting flat)."""
    return 0.5 - 0.5 * math.cos(TAU * t / NET_S)


def _fold_caption(f: float, solid: str) -> str:
    return (f"The net: the flat shape that folds into a {solid}." if f < 0.08 else
            f"Folded: the {solid}." if f > 0.92 else f"Folding the net into a {solid}...")


# -- the cube ----------------------------------------------------------------------------------------------------------

CUBE_S, CUBE_Y = 0.24, -0.16


def _square(cx: float, cz: float, s: float = CUBE_S, y: float = CUBE_Y):
    h = s / 2
    return sh.polygon([(cx - h, y, cz - h), (cx + h, y, cz - h), (cx + h, y, cz + h), (cx - h, y, cz + h)], (0, 1, 0))


def _cube_parts() -> dict:
    s = CUBE_S
    return {"base": _square(0, 0), "front": _square(0, s), "back": _square(0, -s), "left": _square(-s, 0),
            "right": _square(s, 0), "top": _square(0, -2 * s)}


def _cube_scene(t: float) -> Scene:
    f = _fold(t)
    a = f * math.pi / 2
    s, y = CUBE_S, CUBE_Y
    back = sh.about(sh.rotate((1, 0, 0), a), (0, y, -s / 2))
    poses = {"front": sh.about(sh.rotate((1, 0, 0), -a), (0, y, s / 2)), "back": back,
             "left": sh.about(sh.rotate((0, 0, 1), -a), (-s / 2, y, 0)),
             "right": sh.about(sh.rotate((0, 0, 1), a), (s / 2, y, 0)),
             "top": back @ sh.about(sh.rotate((1, 0, 0), a), (0, y, -1.5 * s))}
    return Scene(poses=poses, caption=_fold_caption(f, "cube") + "  Surface area = 6a², volume = a³.")


CUBE = LabModel(
    id="cube_net", name="Cube and its Net", subject="maths",
    blurb="Six squares fold into a cube: faces, edges, vertices, area and volume",
    make=_cube_parts, animation=_cube_scene, view=(0.5, 0.62, 1.15),
    structures=(
        Structure("base", "Base", (64, 120, 230), "Square face",
                  "One of six equal squares. A cube's surface area is the area of its net: 6a² for side a."),
        Structure("front", "Front face", (96, 160, 240), "Square face",
                  "Neighbouring faces meet at right angles along the cube's 12 equal edges."),
        Structure("back", "Back face", (120, 176, 240), "Square face",
                  "In this net the top is hinged to it. Eleven different nets fold into a cube."),
        Structure("left", "Left face", (80, 140, 236), "Square face",
                  "Where three faces meet is a vertex: a cube has 8."),
        Structure("right", "Right face", (140, 190, 244), "Square face",
                  "Opposite faces are parallel. The volume is a × a × a = a³."),
        Structure("top", "Top face", (44, 96, 210), "Square face",
                  "It closes the cube. Faces + vertices - edges = 6 + 8 - 12 = 2: Euler's formula, true for "
                  "every convex solid."),
    ),
)

# -- the square pyramid ------------------------------------------------------------------------------------------------

PYR_S, PYR_H, PYR_Y = 0.3, 0.27, -0.14


def _pyramid_parts() -> dict:
    s, y = PYR_S, PYR_Y
    h = s / 2
    slant = math.hypot(PYR_H, h)
    tri = {"front": [(-h, y, h), (h, y, h), (0, y, h + slant)], "back": [(h, y, -h), (-h, y, -h), (0, y, -h - slant)],
           "left": [(-h, y, -h), (-h, y, h), (-h - slant, y, 0)], "right": [(h, y, h), (h, y, -h), (h + slant, y, 0)]}
    parts = {"base": sh.polygon([(-h, y, -h), (h, y, -h), (h, y, h), (-h, y, h)], (0, 1, 0))}
    parts.update({f"face_{k}": sh.polygon(v, (0, 1, 0)) for k, v in tri.items()})
    return parts


def _pyramid_scene(t: float) -> Scene:
    f = _fold(t)
    s, y = PYR_S, PYR_Y
    a = f * (math.pi - math.atan2(PYR_H, s / 2))       # up past upright until the four tips meet at the apex
    return Scene(poses={"face_front": sh.about(sh.rotate((1, 0, 0), -a), (0, y, s / 2)),
                        "face_back": sh.about(sh.rotate((1, 0, 0), a), (0, y, -s / 2)),
                        "face_left": sh.about(sh.rotate((0, 0, 1), -a), (-s / 2, y, 0)),
                        "face_right": sh.about(sh.rotate((0, 0, 1), a), (s / 2, y, 0))},
                 caption=_fold_caption(f, "square pyramid") + "  Volume = ⅓ × base area × height.")


TRIANGLE = (240, 150, 70)
PYRAMID = LabModel(
    id="pyramid_net", name="Square Pyramid and its Net", subject="maths",
    blurb="A square and four triangles fold up to meet at the apex",
    make=_pyramid_parts, animation=_pyramid_scene, view=(0.5, 0.62, 1.05),
    structures=(
        Structure("base", "Square base", (64, 120, 230), "Base",
                  "Area a². Every pyramid's volume is a third of the prism on the same base with the same "
                  "height: ⅓ × a² × h."),
        Structure("face_front", "Front triangle", TRIANGLE, "Triangular face",
                  "One of four equal isosceles triangles; its height along the face is the slant height l."),
        Structure("face_back", "Back triangle", (232, 136, 60), "Triangular face",
                  "The four triangles' area, 4 × ½ × a × l = 2al, is the lateral surface "
                  "area."),
        Structure("face_left", "Left triangle", (246, 166, 90), "Triangular face",
                  "A square pyramid has 5 faces, 8 edges and 5 vertices: 5 + 5 - 8 = 2 (Euler)."),
        Structure("face_right", "Right triangle", (226, 126, 52), "Triangular face",
                  "The tips meet at the apex, straight above the base's centre."),
    ),
)

# -- the cylinder ------------------------------------------------------------------------------------------------------

CYL_R, CYL_H = 0.1, 0.3


def _cylinder_sheet(f: float):
    """The curved surface: a circle (f = 0) opening into a flat rectangle (f = 1), its front line fixed."""
    r, h = CYL_R, CYL_H
    s = np.linspace(-math.pi * r, math.pi * r, 64)
    if f > 0.999:
        x, z, nx, nz = s, np.zeros_like(s), np.zeros_like(s), np.ones_like(s)
    else:
        R = r / (1 - f)
        th = s / R
        x, z = R * np.sin(th), -R * (1 - np.cos(th))
        nx, nz = np.sin(th), np.cos(th)
    v, n, faces = [], [], []
    for y in (-h / 2, h / 2):
        for k in range(len(s)):
            v.append((x[k], y, z[k]))
            n.append((nx[k], 0.0, nz[k]))
    m = len(s)
    for k in range(m - 1):
        faces += [(k, k + 1, m + k), (k + 1, m + k + 1, m + k)]
    return sh.merge(sh._mesh(v, n, faces), sh._mesh(v, -np.asarray(n), [(a, c, b) for a, b, c in faces]))


def _cylinder_parts() -> dict:
    r, h = CYL_R, CYL_H
    return {"curved": _cylinder_sheet(0.0),
            "top": sh.cylinder((0, h / 2, -r), (0, h / 2 + 0.004, -r), r, 48),
            "bottom": sh.cylinder((0, -h / 2 - 0.004, -r), (0, -h / 2, -r), r, 48)}


def _cylinder_scene(t: float) -> Scene:
    f = _fold(t + NET_S / 2)                           # starts as the solid, then unrolls
    r, h = CYL_R, CYL_H
    a = f * math.pi / 2
    return Scene(geometry={"curved": _cylinder_sheet(f)},
                 poses={"top": sh.about(sh.rotate((1, 0, 0), a), (0, h / 2, 0)),
                        "bottom": sh.about(sh.rotate((1, 0, 0), -a), (0, -h / 2, 0))},
                 caption=("Unrolled: a rectangle 2πr wide and two circles." if f > 0.92 else
                          "A cylinder: total surface area = 2πr² + 2πrh, volume = πr²h."))


CYLINDER = LabModel(
    id="cylinder_net", name="Cylinder Unrolled", subject="maths",
    blurb="Its curved surface unrolls into a rectangle, its ends into two circles",
    make=_cylinder_parts, animation=_cylinder_scene, view=(0.55, 0.3, 1.2),
    structures=(
        Structure("curved", "Curved surface", (64, 160, 150), "A rectangle, rolled",
                  "Unrolled, a rectangle as wide as the circumference, 2πr, and as tall as the cylinder: "
                  "curved surface area = 2πrh."),
        Structure("top", "Top circle", (232, 150, 64), "Circular face",
                  "A circle of radius r, area πr². The volume is this area times the height: "
                  "πr²h."),
        Structure("bottom", "Bottom circle", (220, 120, 60), "Circular face",
                  "The same circle again: total surface area = 2πr² + 2πrh = 2πr(r + h)."),
    ),
)

# -- the cone ----------------------------------------------------------------------------------------------------------

CONE_R, CONE_H, CONE_APEX = 0.12, 0.32, (0.0, 0.2, 0.18)
CONE_L = math.hypot(CONE_R, CONE_H)


def _cone_frame(f: float):
    """The base circle's radius R and distance d from the apex now (R = r, d = h: the cone; R = l, d = 0: flat)."""
    R = CONE_R + f * (CONE_L - CONE_R)
    return R, math.sqrt(max(CONE_L ** 2 - R * R, 0.0))


def _cone_sheet(f: float):
    ax, ay, az = CONE_APEX
    R, d = _cone_frame(f)
    s = np.linspace(-math.pi * CONE_R, math.pi * CONE_R, 64)
    phi = s / R
    base = np.stack([ax + R * np.sin(phi), ay - R * np.cos(phi), np.full_like(phi, az - d)], axis=1)
    apex = np.array(CONE_APEX)
    rows = np.linspace(0, 1, 10)
    v = np.vstack([apex + t * (base - apex) for t in rows])
    m = len(s)
    faces = []
    for i in range(len(rows) - 1):
        for k in range(m - 1):
            a, b, c, e = i * m + k, i * m + k + 1, (i + 1) * m + k, (i + 1) * m + k + 1
            faces += [(a, c, b), (b, c, e)]
    f_ = np.array(faces)
    n = normals(v.astype(np.float32), f_)
    return sh.merge(sh._mesh(v, n, f_), sh._mesh(v, -n, f_[:, ::-1]))


def _cone_parts() -> dict:
    ax, ay, az = CONE_APEX
    disc = sh.cylinder((ax, ay, az - CONE_H - 0.004), (ax, ay, az - CONE_H), CONE_R, 48)
    return {"curved": _cone_sheet(0.0), "base": disc}


def _cone_scene(t: float) -> Scene:
    f = _fold(t + NET_S / 2)
    ax, ay, az = CONE_APEX
    R, d = _cone_frame(f)
    hinge0 = np.array([ax, ay - CONE_R, az - CONE_H])
    hinge = np.array([ax, ay - R, az - d])
    pose = sh.translate(*hinge) @ sh.rotate((1, 0, 0), f * math.pi) @ sh.translate(*(-hinge0))
    return Scene(geometry={"curved": _cone_sheet(f)}, poses={"base": pose},
                 caption=("Unrolled: a sector of a circle of radius l (the slant height) and the base circle."
                          if f > 0.92 else "A cone: curved surface area = πrl, volume = ⅓πr²h."))


CONE = LabModel(
    id="cone_net", name="Cone Unrolled", subject="maths",
    blurb="Its curved surface opens into a sector of a circle",
    make=_cone_parts, animation=_cone_scene, view=(0.65, 0.25, 1.1),
    structures=(
        Structure("curved", "Curved surface", (150, 100, 210), "A sector, rolled",
                  "Unrolled, a sector of a circle whose radius is the slant height l = √(r² + h²): "
                  "curved surface area = πrl."),
        Structure("base", "Base circle", (232, 150, 64), "Circular face",
                  "Area πr². A cone holds a third of the cylinder with the same base and height: "
                  "volume = ⅓πr²h."),
    ),
)

# -- the four-stroke engine ----------------------------------------------------------------------------------------

CRANK = (0.0, -0.36, 0.0)
CRANK_R, ROD_L, PISTON_H, BORE = 0.085, 0.27, 0.1, 0.12
HEAD_Y = 0.105                       # the cylinder head's underside
TURN_S = 2.0                         # one turn of the crank at 1x: a cycle (two turns) in 4 s
STROKES = (
    ("Intake", "1 Intake: the piston moves down and draws in the fuel and air through the open intake valve.",
     (150, 200, 240)),
    ("Compression", "2 Compression: both valves shut; the piston moves up and squeezes the mixture.",
     (110, 160, 230)),
    ("Power", "3 Power: the spark plug fires; the burning gas expands and drives the piston down: the only stroke "
              "that does work.", (250, 140, 50)),
    ("Exhaust", "4 Exhaust: the exhaust valve opens and the piston pushes the burnt gases out.", (150, 140, 130)),
)


def _piston_pin(theta: float) -> tuple[float, float]:
    """The crank pin (x) and the piston pin's height (the crank-slider) at crank angle theta (0: the top)."""
    cx = CRANK_R * math.sin(theta)
    cy = CRANK[1] + CRANK_R * math.cos(theta)
    return cx, cy + math.sqrt(ROD_L ** 2 - cx * cx)


def _engine_parts() -> dict:
    wall_top, wall_bottom = HEAD_Y + 0.0, -0.24
    valve = lambda x: sh.merge(sh.cylinder((x, HEAD_Y + 0.13, 0), (x, HEAD_Y + 0.005, 0), 0.008),       # noqa: E731
                               sh.cylinder((x, HEAD_Y + 0.012, 0), (x, HEAD_Y, 0), 0.035))
    return {
        "cylinder": sh.merge(sh.cylinder((0, wall_bottom, 0), (0, wall_top, 0), BORE + 0.02, 40, caps=False),
                             sh.cylinder((0, wall_bottom, 0), (0, wall_top, 0), BORE + 0.002, 40, caps=False),
                             sh.box((0, HEAD_Y + 0.03, 0), (0.32, 0.06, 0.3))),
        "piston": sh.merge(sh.cylinder((0, -PISTON_H / 2, 0), (0, PISTON_H / 2, 0), BORE - 0.003, 40),
                           *(sh.torus((0, y, 0), (0, 1, 0), BORE - 0.002, 0.004, 48, 6) for y in (0.025, 0.035))),
        "connecting_rod": sh.merge(sh.box((0, ROD_L / 2, 0), (0.03, ROD_L, 0.025)),
                                   sh.cylinder((0, 0, -0.02), (0, 0, 0.02), 0.025),
                                   sh.cylinder((0, ROD_L, -0.02), (0, ROD_L, 0.02), 0.02)),
        "crankshaft": sh.merge(sh.cylinder((0, CRANK[1], -0.12), (0, CRANK[1], -0.03), 0.03),
                               sh.cylinder((0, CRANK[1], -0.035), (0, CRANK[1], -0.02), 0.1),
                               sh.cylinder((0, CRANK[1] + CRANK_R, -0.025), (0, CRANK[1] + CRANK_R, 0.025), 0.018)),
        "intake_valve": valve(-0.06), "exhaust_valve": valve(0.06),
        "spark_plug": sh.merge(sh.cylinder((0, HEAD_Y + 0.15, 0), (0, HEAD_Y + 0.02, 0), 0.012),
                               sh.cylinder((0, HEAD_Y + 0.02, 0), (0, HEAD_Y, 0), 0.006)),
        "gas": sh.cylinder((0, 0.0, 0), (0, 0.1, 0), BORE - 0.006, 40),
    }


def _engine_scene(t: float) -> Scene:
    theta = TAU * t / TURN_S
    cycle = theta % (2 * TAU)
    stroke = int(cycle // math.pi)                     # 0 intake, 1 compression, 2 power, 3 exhaust
    within = (cycle % math.pi) / math.pi
    cx, py = _piston_pin(theta)
    cy = CRANK[1] + CRANK_R * math.cos(theta)
    lift = 0.03 * math.sin(math.pi * within)
    top = py + PISTON_H / 2
    gas_colour = STROKES[stroke][2]
    if stroke == 2:                                    # burning, then fading as it expands
        gas_colour = tuple(int(a + (b - a) * within) for a, b in zip((255, 170, 40), (200, 90, 60)))
    spark = stroke == 2 and within < 0.12
    return Scene(
        poses={"piston": sh.translate(0, py, 0),
               "connecting_rod": sh.translate(cx, cy, 0) @ sh.rotate((0, 0, 1), math.asin(cx / ROD_L)),
               "crankshaft": sh.about(sh.rotate((0, 0, 1), -theta), CRANK),
               "intake_valve": sh.translate(0, -lift if stroke == 0 else 0, 0),
               "exhaust_valve": sh.translate(0, -lift if stroke == 3 else 0, 0)},
        geometry={"gas": sh.cylinder((0, top + 0.002, 0), (0, HEAD_Y - 0.002, 0), BORE - 0.006, 40)},
        colours={"gas": gas_colour, "spark_plug": (255, 240, 140) if spark else (200, 200, 206)},
        emissive=frozenset({"spark_plug", "gas"}) if spark else frozenset(),
        caption=STROKES[stroke][1])


ENGINE = LabModel(
    id="engine", name="Four-Stroke Engine", subject="maths",
    blurb="Intake, compression, power, exhaust: a petrol engine's cycle",
    make=_engine_parts, animation=_engine_scene, view=(0.45, 0.18, 1.12),
    see_inside=("cylinder",), inside_at_start=True,
    structures=(
        Structure("cylinder", "Cylinder and head", (160, 166, 178), "The engine block",
                  "The piston slides inside it; the head on top holds the valves and the spark plug. SEE INSIDE "
                  "makes it see-through."),
        Structure("piston", "Piston", (190, 196, 206), "Moves up and down",
                  "Sealed by its rings, it is pushed down by the burning gas on the power stroke, and moves the "
                  "gas on the other three."),
        Structure("connecting_rod", "Connecting rod", (130, 136, 150), "Links piston and crank",
                  "Joins the piston to the crankshaft, turning its push into a turning force."),
        Structure("crankshaft", "Crankshaft", (100, 106, 120), "Turns",
                  "Turns the up-and-down motion into rotation; it turns twice in every four-stroke cycle."),
        Structure("intake_valve", "Intake valve", (90, 150, 230), "Opens on stroke 1",
                  "Opens to let the fuel and air in while the piston moves down; shut on the other strokes."),
        Structure("exhaust_valve", "Exhaust valve", (230, 120, 70), "Opens on stroke 4",
                  "Opens to let the burnt gases out while the piston moves up."),
        Structure("spark_plug", "Spark plug", (200, 200, 206), "Ignites the mixture",
                  "Makes a spark just as the piston reaches the top of the compression stroke. (A diesel engine "
                  "has none: the squeezed air alone is hot enough to light its fuel.)"),
        Structure("gas", "Gas in the cylinder", (150, 200, 240), "Changes each stroke",
                  "Fuel and air coming in (blue), squeezed, burning (orange) and pushed out as exhaust (grey)."),
    ),
)

# -- the gear train ----------------------------------------------------------------------------------------------------

GEARS = (("driver", 12, 0.105, -0.315), ("driven", 24, 0.21, 0.0), ("third", 12, 0.105, 0.315))
GEAR_TURN_S = 4.0                    # the 12-tooth driver: one turn


def _gear_parts() -> dict:
    parts = {}
    for gid, teeth, r, x in GEARS:
        parts[gid] = sh.gear(teeth, r, 0.05, (x, 0.0, 0.0))
    parts["axles"] = sh.merge(*(sh.cylinder((x, 0, -0.08), (x, 0, 0.08), 0.018) for _, _, _, x in GEARS))
    return parts


def _gear_scene(t: float) -> Scene:
    a = TAU * t / GEAR_TURN_S
    poses = {}
    for gid, teeth, r, x in GEARS:
        ratio = 12 / teeth
        direction = -1 if gid == "driven" else 1       # meshing gears turn opposite ways
        offset = math.pi / teeth if gid == "driven" else 0.0      # its teeth between the driver's
        poses[gid] = sh.about(sh.rotate((0, 0, 1), direction * a * ratio + offset), (x, 0, 0))
    return Scene(poses=poses, caption="The 24-tooth gear turns once for every two turns of the 12-tooth driver: "
                                      "half the speed, twice the turning force (torque).")


GEAR_TRAIN = LabModel(
    id="gears", name="Gear Train", subject="maths",
    blurb="12, 24 and 12 teeth: gear ratio, speed and direction",
    make=_gear_parts, animation=_gear_scene, view=(0.35, 0.3, 1.05),
    structures=(
        Structure("driver", "Driver gear (12 teeth)", (232, 150, 60), "Input",
                  "Turned by the motor. Its teeth push the next gear's teeth, so that gear turns the other way."),
        Structure("driven", "Driven gear (24 teeth)", (64, 130, 220), "Gear ratio 2 : 1",
                  "Twice as many teeth: it turns half as fast as the driver but with twice the torque. Gear ratio "
                  "= its teeth / the driver's = 24 / 12 = 2."),
        Structure("third", "Third gear (12 teeth)", (96, 180, 110), "Output",
                  "Turns the same way as the driver and as fast (12/24 x 24/12 = 1): the middle gear only carries "
                  "the motion over and reverses it."),
        Structure("axles", "Axles", (150, 156, 166), "Fixed centres",
                  "Each gear turns on its own axle; their distance apart is the sum of the gears' radii."),
    ),
)

MODELS = (CUBE, PYRAMID, CYLINDER, CONE, ENGINE, GEAR_TRAIN)
