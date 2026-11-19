"""Physics: waves, light and current (brain.md D106), made in code: transverse and longitudinal waves, white light
split by a glass prism (Snell's law at each face, for seven colours), and a simple electric circuit with its switch,
electrons and current. Fact cards written here (school level).

Coordinates: the model's unit-box space (x right, y up, z towards the viewer); the view shows about x +-0.9,
y +-0.6."""

from __future__ import annotations

import math

import numpy as np

from .. import shapes as sh
from ..catalog import LabModel, Scene, Structure
from .motion import speck

TAU = 2 * math.pi

# -- transverse and longitudinal waves ---------------------------------------------------------------------------------

COUNT = 32
XS = np.linspace(-0.78, 0.78, COUNT)
WAVELENGTH = 0.52
FREQ = 0.5                           # Hz: one wave passes each point every 2 s
K_WAVE, OMEGA_WAVE = TAU / WAVELENGTH, TAU * FREQ
ROW_T, ROW_L = 0.22, -0.24
AMP_T, AMP_L = 0.09, 0.034
MARKED = 10                          # the particle drawn red in each row
DOT_R = 0.014


def _phase(x, t):
    return K_WAVE * np.asarray(x) - OMEGA_WAVE * t


def _transverse_points(t):
    return np.stack([XS, ROW_T + AMP_T * np.sin(_phase(XS, t)), np.zeros(COUNT)], axis=1)


def _longitudinal_points(t):
    return np.stack([XS + AMP_L * np.sin(_phase(XS, t)), np.full(COUNT, ROW_L), np.zeros(COUNT)], axis=1)


def _dots(points, r=DOT_R):
    from .chemistry import atoms_mesh                    # one array operation for all of them (each frame)
    return atoms_mesh(points, [r] * len(points))


def _wavelength_bracket(t):
    """A bracket from one crest to the next, moving with the wave."""
    first = (math.pi / 2 + OMEGA_WAVE * t) / K_WAVE                    # a crest: phase = pi/2
    x0 = first - WAVELENGTH * math.ceil((first - (-0.62)) / WAVELENGTH)
    x0 = x0 if x0 >= -0.62 else x0 + WAVELENGTH
    y = ROW_T + AMP_T + 0.05
    return sh.merge(sh.cylinder((x0, y, 0), (x0 + WAVELENGTH, y, 0), 0.004, 8),
                    *(sh.cylinder((x, y - 0.025, 0), (x, y + 0.012, 0), 0.004, 8) for x in (x0, x0 + WAVELENGTH)))


def _waves_parts() -> dict:
    return {"transverse": _dots(np.delete(_transverse_points(0), MARKED, axis=0)),
            "rope": sh.tube(_transverse_points(0), 0.004, 6),
            "marked_t": sh.sphere((XS[MARKED], ROW_T, 0), DOT_R * 1.5, 12, 16),
            "longitudinal": _dots(np.delete(_longitudinal_points(0), MARKED, axis=0)),
            "axis_l": sh.cylinder((-0.8, ROW_L, -0.02), (0.8, ROW_L, -0.02), 0.003, 6),
            "marked_l": sh.sphere((XS[MARKED], ROW_L, 0), DOT_R * 1.5, 12, 16),
            "wavelength": _wavelength_bracket(0),
            "direction": sh.arrow((-0.16, -0.01, 0), (0.16, -0.01, 0), r=0.008)}


def _waves_scene(t: float) -> Scene:
    tp, lp = _transverse_points(t), _longitudinal_points(t)
    geometry = {"transverse": _dots(np.delete(tp, MARKED, axis=0)), "rope": sh.tube(tp, 0.004, 6),
                "longitudinal": _dots(np.delete(lp, MARKED, axis=0)), "wavelength": _wavelength_bracket(t)}
    poses = {"marked_t": sh.translate(0, tp[MARKED, 1] - ROW_T, 0), "marked_l": sh.translate(lp[MARKED, 0] - XS[MARKED], 0, 0)}
    step = int(t // 6) % 3
    caption = ("Both waves travel to the right and carry energy, yet each particle only moves to and fro about its "
               "own place: watch the red ones.",
               "Top, transverse: the particles move across the direction of travel (light, ripples, a shaken rope). "
               "Bottom, longitudinal: along it (sound), in compressions and rarefactions.",
               f"One wave passes each point every {1 / FREQ:.0f} s (frequency f = {FREQ} Hz); wave speed = "
               "frequency x wavelength, v = fλ.")[step]
    return Scene(poses=poses, geometry=geometry, caption=caption,
                 emissive=frozenset({"wavelength", "direction", "marked_t", "marked_l"}))


WAVES = LabModel(
    id="waves", name="Transverse and Longitudinal Waves", subject="physics",
    blurb="Particles passing a wave on: across the direction of travel, and along it (sound)",
    make=_waves_parts, animation=_waves_scene, view=(0.0, 0.1, 1.0),
    structures=(
        Structure("transverse", "Transverse wave", (60, 120, 230), "Across the travel",
                  "The particles move up and down while the wave moves sideways: crests and troughs. Light, water "
                  "ripples and waves on a string are transverse."),
        Structure("rope", "Rope (the medium)", (150, 156, 170), "What the wave moves through",
                  "The wave travels along it; the rope itself does not travel, it only moves up and down where the "
                  "wave passes."),
        Structure("marked_t", "One particle (top)", (230, 60, 60), "Moves up and down only",
                  "It rises and falls in the same place, once every 2 s, as each wave passes: the energy moves on, "
                  "the particle does not."),
        Structure("longitudinal", "Longitudinal wave", (40, 160, 120), "Along the travel",
                  "The particles move back and forth along the direction of travel, bunching up (compressions) and "
                  "spreading out (rarefactions). Sound in air is longitudinal."),
        Structure("axis_l", "Rest positions", (170, 176, 190), "Undisturbed",
                  "Where the particles sit with no wave: each one moves only a little way either side of its own "
                  "place."),
        Structure("marked_l", "One particle (bottom)", (230, 60, 60), "Moves back and forth only",
                  "It moves left and right about its own place: a sound wave passes through air without carrying "
                  "the air along with it."),
        Structure("wavelength", "Wavelength λ", (240, 150, 40), "Crest to crest",
                  "The length of one whole wave, from a crest to the next (or a compression to the next). Speed = "
                  "frequency x wavelength."),
        Structure("direction", "Direction of travel", (60, 64, 72), "Energy moves this way",
                  "Waves carry energy from place to place without carrying the material with them."),
    ),
)

# -- white light through a prism ---------------------------------------------------------------------------------------

PRISM = (np.array([-0.25, -0.2165]), np.array([0.25, -0.2165]), np.array([0.0, 0.2165]))   # equilateral, 60°
SPREAD = 5.0                         # the colours' spread drawn this many times wider than real
SCREEN_X = 0.78
COLOURS = (   # id, name, wavelength (nm), colour, fact
    ("red", "Red", 680, (230, 40, 40), "About 620-750 nm, the longest visible wavelengths: glass slows red least, so "
                                       "it bends least."),
    ("orange", "Orange", 610, (250, 140, 30), "About 590-620 nm: between red and yellow."),
    ("yellow", "Yellow", 580, (240, 205, 30), "About 570-590 nm: our eyes are most sensitive near here (yellow-green)."),
    ("green", "Green", 530, (40, 180, 70), "About 495-570 nm: in the middle of the spectrum."),
    ("blue", "Blue", 470, (40, 110, 230), "About 450-495 nm: bent more than green. Blue sky is sunlight's blue "
                                           "scattered by air."),
    ("indigo", "Indigo", 445, (75, 50, 170), "About 425-450 nm: Newton named seven colours, ROYGBIV; indigo is often "
                                             "counted with blue today."),
    ("violet", "Violet", 410, (150, 60, 200), "About 380-425 nm, the shortest visible wavelengths: slowed most by "
                                              "glass, so it bends most."),
)


def index_of(nm: float) -> float:
    """Crown glass (Cauchy's formula), its spread from the middle (550 nm) widened SPREAD times."""
    def n(w):
        return 1.5046 + 0.00420 / (w / 1000.0) ** 2
    return n(550) + SPREAD * (n(nm) - n(550))


def refract(d, normal, n1: float, n2: float):
    """Snell's law as vectors: `normal` faces the side the light comes from."""
    d = np.asarray(d, float) / np.linalg.norm(d)
    cos_i = -float(np.dot(normal, d))
    eta = n1 / n2
    k = 1 - eta * eta * (1 - cos_i * cos_i)
    if k < 0:
        return None                                  # total internal reflection
    return eta * d + (eta * cos_i - math.sqrt(k)) * np.asarray(normal, float)


def _meet(p, d, a, b):
    """Where the ray p + s d crosses the segment a-b."""
    m = np.array([[d[0], a[0] - b[0]], [d[1], a[1] - b[1]]])
    s, u = np.linalg.solve(m, a - p)
    return p + s * d


ENTRY = (PRISM[0] + PRISM[2]) / 2                    # the middle of the left face
IN_DIR = np.array([math.cos(math.radians(19.5)), math.sin(math.radians(19.5))])   # least deviation for green
START = ENTRY - IN_DIR * 0.6


def light_path(nm: float):
    """The colour's path: the lamp, into the prism, out of it, onto the screen (2D points)."""
    a, b, c = PRISM
    left_out = np.array([-(c - a)[1], (c - a)[0]])
    left_out = -left_out / np.linalg.norm(left_out) if np.dot(left_out, ENTRY - (a + b + c) / 3) < 0 else \
        left_out / np.linalg.norm(left_out)
    n = index_of(nm)
    inside = refract(IN_DIR, left_out, 1.0, n)
    exit_point = _meet(ENTRY, inside, b, c)
    right_out = np.array([(c - b)[1], -(c - b)[0]])
    right_out = right_out / np.linalg.norm(right_out)
    if np.dot(right_out, exit_point - (a + b + c) / 3) < 0:
        right_out = -right_out
    out = refract(inside, -right_out, n, 1.0)
    hit = exit_point + out * ((SCREEN_X - 0.012 - exit_point[0]) / out[0])
    return [START, ENTRY, exit_point, hit]


def _3d(p, z=0.0):
    return (float(p[0]), float(p[1]), z)


def _cut(path, length):
    """The first `length` of a path (the light still on its way)."""
    out, left = [path[0]], length
    for a, b in zip(path, path[1:]):
        seg = float(np.linalg.norm(np.asarray(b) - np.asarray(a)))
        if left >= seg:
            out.append(b)
            left -= seg
        else:
            out.append(np.asarray(a) + (np.asarray(b) - np.asarray(a)) * (left / seg))
            break
    return out


def _ray(points, r=0.0045, spot=False):
    pts = [_3d(p) for p in points]
    mesh = sh.tube(pts, r, 8) if len(pts) > 1 and np.linalg.norm(np.subtract(pts[-1], pts[0])) > 1e-6 else speck(pts[0])
    return sh.merge(mesh, sh.sphere(pts[-1], 0.014, 10, 14)) if spot else mesh


REVEAL_S, PRISM_CYCLE_S = 2.2, 9.0


def _length(points) -> float:
    return sum(float(np.linalg.norm(np.asarray(b) - np.asarray(a))) for a, b in zip(points, points[1:]))


FULL_LENGTH = max(_length(light_path(c[2])) for c in COLOURS)       # lamp to screen, the longest colour


def _prism_parts() -> dict:
    a, b, c = PRISM
    lamp_back = START - IN_DIR * 0.13
    parts = {"lamp": sh.merge(sh.cylinder(_3d(lamp_back), _3d(START), 0.045, 24),
                              sh.cylinder(_3d(lamp_back - IN_DIR * 0.02), _3d(lamp_back), 0.03, 16)),
             "white": _ray([START, ENTRY], r=0.008),
             "prism": sh.extrude([tuple(a), tuple(b), tuple(c)], 0.3),
             "screen": sh.box((SCREEN_X + 0.012, -0.22, 0), (0.024, 0.4, 0.3))}
    for cid, _, nm, _, _ in COLOURS:
        parts[cid] = _ray(light_path(nm)[1:], spot=True)
    return parts


def _prism_scene(t: float) -> Scene:
    t = t % PRISM_CYCLE_S
    travelled = FULL_LENGTH * min(t, REVEAL_S) / REVEAL_S   # model units of path lit so far
    first = float(np.linalg.norm(ENTRY - START))
    geometry = {"white": _ray(_cut([START, ENTRY], travelled), r=0.008)}
    for cid, _, nm, _, _ in COLOURS:
        path = light_path(nm)[1:]
        geometry[cid] = _ray(_cut(path, travelled - first), spot=travelled >= _length(path) + first - 1e-9) \
            if travelled > first else speck(_3d(ENTRY))
    caption = ("White light enters the prism: glass slows light, so it bends towards the normal (refraction)."
               if travelled < first + 0.3 else
               "Each colour is slowed by a different amount, so each bends by a different angle: violet most, red "
               "least. White light is all the colours together (dispersion).")
    if t > 6.0:
        caption = (f"Newton showed this in 1666. The colours' spread is drawn {SPREAD:.0f} times wider than real "
                   "glass makes it, to see it here.")
    return Scene(geometry=geometry, caption=caption, glass=frozenset({"prism"}),
                 emissive=frozenset(c[0] for c in COLOURS))


PRISM_MODEL = LabModel(
    id="prism", name="Light through a Prism", subject="physics",
    blurb="White light split into the colours of the spectrum: refraction and dispersion",
    make=_prism_parts, animation=_prism_scene, view=(0.0, 0.08, 1.0),
    structures=(
        Structure("lamp", "Lamp", (90, 96, 110), "A narrow beam",
                  "Sends a narrow beam of white light, like sunlight through a slit, at the prism."),
        Structure("white", "White light", (205, 205, 212), "All colours together",
                  "Sunlight or lamplight: a mixture of every visible colour. Our eyes see the mixture as white."),
        Structure("prism", "Glass prism", (190, 215, 235), "60° triangle",
                  "Light slows from 300,000 km/s to about 200,000 km/s in glass, so it bends at each face. The two "
                  "faces bend it the same way, adding up."),
        Structure("screen", "Screen", (236, 236, 240), "Shows the spectrum",
                  "The colours land side by side: the visible spectrum, red at the top, violet at the bottom."),
    ) + tuple(Structure(cid, name, colour, f"{nm} nm (drawn)", fact) for cid, name, nm, colour, fact in COLOURS),
)

# -- a simple electric circuit -----------------------------------------------------------------------------------------

LEFT, RIGHT, BOTTOM, TOP_Y = -0.6, 0.6, -0.3, 0.3
BATTERY_LOW, BATTERY_HIGH = -0.12, 0.13
HINGE, CONTACT = (-0.08, BOTTOM), (0.08, BOTTOM)
OPEN_ANGLE = math.radians(38)
CLOSE_AT, OPEN_AT, CIRCUIT_CYCLE_S = 2.0, 7.5, 10.0
ELECTRONS = 30
# the electrons' way, outside the battery: from its - end (bottom) round to its + end (top)
LOOP = [(LEFT, BATTERY_LOW, 0), (LEFT, BOTTOM, 0), (RIGHT, BOTTOM, 0), (RIGHT, TOP_Y, 0), (LEFT, TOP_Y, 0),
        (LEFT, BATTERY_HIGH, 0)]
LOOP_LEN = sum(float(np.linalg.norm(np.subtract(b, a))) for a, b in zip(LOOP, LOOP[1:]))
SPACING = LOOP_LEN / ELECTRONS
DRIFT = round(0.07 * (OPEN_AT - CLOSE_AT) / SPACING) * SPACING / (OPEN_AT - CLOSE_AT)   # whole spacings per cycle


def _along_loop(u: float):
    d = (u % 1.0) * LOOP_LEN
    for a, b in zip(LOOP, LOOP[1:]):
        seg = float(np.linalg.norm(np.subtract(b, a)))
        if d <= seg:
            return tuple(np.asarray(a) + (np.asarray(b) - np.asarray(a)) * (d / seg))
        d -= seg
    return LOOP[-1]


def _closed(t: float) -> float:
    """0 open ... 1 closed (the lever moving in between)."""
    if t < CLOSE_AT - 0.5 or t > OPEN_AT + 0.5:
        return 0.0
    if t < CLOSE_AT:
        return (t - (CLOSE_AT - 0.5)) / 0.5
    if t <= OPEN_AT:
        return 1.0
    return 1.0 - (t - OPEN_AT) / 0.5


def _circuit_parts() -> dict:
    wire = [[(LEFT, BATTERY_HIGH, 0), (LEFT, TOP_Y, 0), (-0.035, TOP_Y, 0)],
            [(0.035, TOP_Y, 0), (RIGHT, TOP_Y, 0), (RIGHT, BOTTOM, 0), (CONTACT[0], BOTTOM, 0)],
            [(HINGE[0], BOTTOM, 0), (LEFT, BOTTOM, 0), (LEFT, BATTERY_LOW, 0)]]
    zig = [(-0.03 + 0.06 * k / 8, 0.36 + (0.012 if k % 2 else -0.012), 0) for k in range(9)]
    arrows = [((LEFT, 0.17, 0.02), (LEFT, 0.25, 0.02)), ((0.3, TOP_Y, 0.02), (0.42, TOP_Y, 0.02)),
              ((RIGHT, 0.06, 0.02), (RIGHT, -0.06, 0.02)), ((0.42, BOTTOM, 0.02), (0.3, BOTTOM, 0.02))]
    return {"battery": sh.merge(sh.cylinder((LEFT, BATTERY_LOW, 0), (LEFT, 0.1, 0), 0.06, 28),
                                sh.cylinder((LEFT, 0.1, 0), (LEFT, BATTERY_HIGH, 0), 0.022, 16)),
            "switch": sh.merge(sh.box((0.0, BOTTOM - 0.035, 0), (0.24, 0.02, 0.1)),
                               sh.cylinder((HINGE[0], BOTTOM - 0.025, 0), (HINGE[0], BOTTOM + 0.012, 0), 0.014, 12),
                               sh.cylinder((CONTACT[0], BOTTOM - 0.025, 0), (CONTACT[0], BOTTOM + 0.012, 0), 0.014,
                                           12)),
            "lever": sh.merge(sh.cylinder((HINGE[0], BOTTOM + 0.012, 0), (CONTACT[0] + 0.01, BOTTOM + 0.012, 0), 0.008,
                                          10), sh.sphere((CONTACT[0] + 0.03, BOTTOM + 0.012, 0), 0.016, 10, 14)),
            "bulb": sh.sphere((0, 0.37, 0), 0.07, 24, 32),
            "holder": sh.cylinder((0, 0.27, 0), (0, 0.31, 0), 0.035, 20),
            "filament": sh.merge(sh.tube(zig, 0.003, 6), sh.cylinder((-0.03, 0.31, 0), (-0.03, 0.348, 0), 0.0025, 6),
                                 sh.cylinder((0.03, 0.31, 0), (0.03, 0.348, 0), 0.0025, 6)),
            "wires": sh.merge(*(sh.tube(w, 0.008, 8) for w in wire)),
            "electrons": speck((LEFT, BATTERY_LOW, 0)),
            "current": sh.merge(*(sh.arrow(a, b, r=0.007) for a, b in arrows))}


def _circuit_scene(t: float) -> Scene:
    t = t % CIRCUIT_CYCLE_S
    closed = _closed(t)
    flowed = DRIFT * max(0.0, min(t, OPEN_AT) - CLOSE_AT) / LOOP_LEN
    dots = [_along_loop(k / ELECTRONS + flowed) for k in range(ELECTRONS)]
    electrons = sh.merge(*(sh.sphere((x, y, 0.02), 0.013, 8, 12) for x, y, _ in dots))
    lever = sh.about(sh.rotate((0, 0, 1), OPEN_ANGLE * (1 - closed)), (HINGE[0], BOTTOM + 0.012, 0))
    on = closed >= 1.0
    glow = (255, 214, 90) if on else (130, 120, 100)
    if on:
        caption = ("Switch closed, a complete loop: electrons (blue) flow out of the battery's - end and round to its "
                   "+ end. The current (red arrows) is drawn the other way, + to -, by convention.")
        if t > 4.8:
            caption = ("Electrons drift only about a millimetre a second, but all of them start moving at once, so "
                       "the bulb lights the moment the switch closes.")
    else:
        caption = "The switch is open: the loop is broken, so no current flows and the bulb is dark."
    return Scene(poses={"lever": lever}, geometry={"electrons": electrons}, caption=caption,
                 colours={"filament": glow, "current": (220, 60, 60) if on else (170, 172, 180),
                          "bulb": (255, 226, 120) if on else (240, 240, 232)},
                 emissive=frozenset({"electrons"} | ({"filament", "current"} if on else set())),
                 glass=frozenset({"bulb"}))


CIRCUIT = LabModel(
    id="circuit", name="Simple Electric Circuit", subject="physics",
    blurb="A battery, a switch and a bulb: electrons flow only round a complete loop",
    make=_circuit_parts, animation=_circuit_scene, view=(0.0, 0.3, 1.0),
    structures=(
        Structure("battery", "Battery (cell)", (60, 64, 72), "1.5 V",
                  "Pushes the electrons round the circuit: its voltage is the push. The long thin end is + and the "
                  "flat bottom -."),
        Structure("switch", "Switch", (150, 156, 166), "Makes and breaks the loop",
                  "A gap that can be closed: current flows only round a complete, unbroken loop."),
        Structure("lever", "Switch lever", (196, 150, 70), "Closes the gap",
                  "Made of metal, a conductor: pressed down onto the contact, it completes the circuit."),
        Structure("bulb", "Bulb", (240, 240, 232), "Glass",
                  "The glass keeps air (oxygen) away from the hot filament, so it does not burn through."),
        Structure("holder", "Bulb holder", (150, 156, 166), "Connects the bulb",
                  "The bulb's metal base: one wire meets its side, the other its tip, so the current must pass "
                  "through the filament."),
        Structure("filament", "Filament", (130, 120, 100), "Glows when current flows",
                  "A thin tungsten coil: the current heats it to about 2,500 °C, so hot it glows white."),
        Structure("wires", "Wires", (200, 120, 60), "Copper",
                  "Copper conducts electricity well: its electrons are free to move. A plastic coat insulates it."),
        Structure("electrons", "Electrons", (60, 110, 240), "Negative charges",
                  "Free electrons in the metal: with the switch closed they all drift from - to +, slowly, but "
                  "together."),
        Structure("current", "Current direction", (220, 60, 60), "+ to - (conventional)",
                  "Chosen before electrons were discovered: the current is drawn from + to -, the opposite way to the "
                  "electrons' flow."),
    ),
)

MODELS = (WAVES, PRISM_MODEL, CIRCUIT)
