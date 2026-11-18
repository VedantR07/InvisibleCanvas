"""Physics and Earth (brain.md D105), made in code: the Solar System, the seasons, Earth's layers, an atom, a pendulum,
a DC motor and an AC generator, each with its animation and its parts' fact cards (written here, school level).

Coordinates: the model's unit-box space (x right, y up, z towards the viewer); the view shows about x +-0.9,
y +-0.6."""

from __future__ import annotations

import math

import numpy as np

from .. import shapes as sh
from ..catalog import LabModel, Scene, Structure

TAU = 2 * math.pi

# -- the Solar System --------------------------------------------------------------------------------------------------

YEAR_S = 8.0                        # one Earth year at 1x: the planets' speeds to scale
PLANETS = (   # id, name, orbit radius, size, colour, period (Earth years), fact
    ("mercury", "Mercury", 0.15, 0.013, (170, 160, 150), 0.241,
     "The smallest planet and the closest to the Sun: a year of 88 days. With almost no atmosphere, its surface "
     "swings from about 430 °C by day to -180 °C at night."),
    ("venus", "Venus", 0.21, 0.02, (226, 196, 140), 0.615,
     "Nearly Earth's size, but its thick carbon dioxide atmosphere traps heat: at about 465 °C it is the "
     "hottest planet. It spins backwards, very slowly."),
    ("earth", "Earth", 0.27, 0.021, (70, 130, 210), 1.0,
     "The only planet known to have life, with liquid water on its surface. One orbit takes 365.25 days; its tilted "
     "axis gives the seasons."),
    ("mars", "Mars", 0.33, 0.016, (206, 96, 60), 1.881,
     "The red planet: iron oxide (rust) colours its dust. It has the largest volcano known, Olympus Mons, and a "
     "year of 687 days."),
    ("jupiter", "Jupiter", 0.47, 0.05, (214, 170, 128), 11.86,
     "The largest planet, more massive than all the others together: a gas giant of hydrogen and helium. Its Great "
     "Red Spot is a storm wider than Earth."),
    ("saturn", "Saturn", 0.6, 0.042, (226, 200, 140), 29.46,
     "A gas giant famous for its rings, so light for its size that it would float in water. A year lasts about "
     "29.5 Earth years."),
    ("uranus", "Uranus", 0.71, 0.03, (150, 210, 220), 84.0,
     "An ice giant tipped on its side (its axis tilted about 98°): each pole has about 42 years of sunlight, "
     "then 42 years of darkness."),
    ("neptune", "Neptune", 0.8, 0.029, (80, 110, 220), 164.8,
     "The farthest planet: an ice giant with the fastest winds measured in the Solar System. One orbit takes about "
     "165 Earth years."),
)
SATURN_TILT = math.radians(27)


def _solar_parts() -> dict:
    parts = {"sun": sh.sphere((0, 0, 0), 0.09)}
    for pid, _, r, size, *_ in PLANETS:
        parts[pid] = sh.sphere((r, 0, 0), size)
    ring_axis = (math.sin(SATURN_TILT), math.cos(SATURN_TILT), 0)
    parts["saturn_rings"] = sh.ring((0.6, 0, 0), ring_axis, 0.055, 0.085)
    parts["orbits"] = sh.merge(*(sh.torus((0, 0, 0), (0, 1, 0), r, 0.0016, 120, 6) for _, _, r, *_ in PLANETS))
    return parts


def _solar_scene(t: float) -> Scene:
    poses = {}
    for pid, _, _, _, _, period, _ in PLANETS:
        angle = TAU * t / (YEAR_S * period)
        poses[pid] = sh.rotate((0, 1, 0), angle)
        if pid == "saturn":
            poses["saturn_rings"] = poses[pid]
    return Scene(poses=poses, emissive=frozenset({"sun", "orbits", "saturn_rings"}), light=(0, 0, 0),
                 caption="Speeds to scale: one Earth year = 8 s. Sizes and distances are not to scale.")


SOLAR = LabModel(
    id="solar_system", name="The Solar System", subject="physics",
    blurb="The Sun and its eight planets, each orbiting at its true relative speed",
    make=_solar_parts, animation=_solar_scene, view=(0.0, 0.5, 1.0),
    structures=(Structure("sun", "The Sun", (255, 196, 64), "Star",
                          "The star at the centre: a ball of hot plasma about 109 times as wide as Earth. Fusion in "
                          "its core turns hydrogen into helium; its light reaches us in about 8 minutes."),)
    + tuple(Structure(pid, name, colour, "Planet", fact) for pid, name, _, _, colour, _, fact in PLANETS)
    + (Structure("saturn_rings", "Saturn's rings", (214, 196, 160), "Rings",
                 "Billions of pieces of ice and rock, from dust to the size of houses, orbiting Saturn in a disc "
                 "hundreds of thousands of kilometres wide but mostly less than a kilometre thick."),
       Structure("orbits", "Orbits", (190, 196, 210), "Paths",
                 "Each planet moves round the Sun on an ellipse that is nearly a circle, almost in one plane and all "
                 "the same way round. The farther out, the slower it moves (Kepler's laws).")),
)

# -- the seasons -------------------------------------------------------------------------------------------------------

SEASON_YEAR_S = 12.0
ORBIT_R, EARTH_R = 0.6, 0.085
TILT = math.radians(23.4)
EVENTS = (   # the orbit's phase (0 = the June solstice), what happens
    (0.0, "June solstice (about 21 June): the north leans towards the Sun: summer and the longest day in the "
          "Northern Hemisphere, winter in the south."),
    (0.25, "September equinox (about 23 September): neither pole leans towards the Sun: day and night nearly "
           "equal everywhere."),
    (0.5, "December solstice (about 21 December): the south leans towards the Sun: winter and the shortest day in "
          "the Northern Hemisphere."),
    (0.75, "March equinox (about 20 March): day and night nearly equal everywhere; spring begins in the north."),
)


def _earth_group(at=(0.0, 0.0, 0.0)) -> dict:
    """Earth, its axis, its equator and its north pole, tilted towards +x (fixed in space all year)."""
    tilt = sh.rotate((0, 0, 1), -TILT)                 # the north pole leans towards +x
    place = sh.translate(*at) @ tilt
    return {"earth": sh.transform(sh.sphere((0, 0, 0), EARTH_R, 28, 40), place),
            "axis": sh.transform(sh.merge(sh.cylinder((0, -0.14, 0), (0, 0.14, 0), 0.006),
                                          sh.cone((0, 0.14, 0), (0, 0.17, 0), 0.014)), place),
            "equator": sh.transform(sh.torus((0, 0, 0), (0, 1, 0), EARTH_R + 0.002, 0.0035, 80, 8), place)}


def _seasons_parts() -> dict:
    parts = {"sun": sh.sphere((0, 0, 0), 0.11)}
    parts.update(_earth_group())
    parts["orbit"] = sh.torus((0, 0, 0), (0, 1, 0), ORBIT_R, 0.0025, 160, 6)
    return parts


def _seasons_scene(t: float) -> Scene:
    phase = (t / SEASON_YEAR_S) % 1.0                  # 0: June solstice
    theta = math.pi + TAU * phase                      # Earth at -x in June; anticlockwise seen from above
    pos = (ORBIT_R * math.cos(theta), 0.0, -ORBIT_R * math.sin(theta))
    move = sh.translate(*pos)
    near = min(EVENTS, key=lambda e: min(abs(phase - e[0]), 1 - abs(phase - e[0])))
    off = min(abs(phase - near[0]), 1 - abs(phase - near[0]))
    caption = near[1] if off < 0.07 else "Earth's axis keeps pointing the same way as it goes round the Sun."
    return Scene(poses={"earth": move, "axis": move, "equator": move},
                 emissive=frozenset({"sun", "axis", "equator", "orbit"}), light=(0, 0, 0), caption=caption)


SEASONS = LabModel(
    id="seasons", name="Earth's Seasons", subject="physics",
    blurb="Why we have summer and winter: Earth's tilted axis as it orbits the Sun",
    make=_seasons_parts, animation=_seasons_scene, view=(0.0, 0.38, 1.0),
    structures=(
        Structure("sun", "The Sun", (255, 196, 64), "Star",
                  "Its rays reach Earth almost parallel. Where they strike the ground more directly, each square "
                  "metre gets more energy, and the days are longer: that is summer."),
        Structure("earth", "Earth", (70, 130, 210), "Planet",
                  "Seasons come from the tilt of Earth's axis, not from its distance to the Sun: Earth is in fact "
                  "closest to the Sun in early January."),
        Structure("axis", "Earth's axis", (220, 70, 60), "Tilt 23.4°",
                  "Tilted 23.4° and always pointing the same way in space (towards the Pole Star). For half "
                  "the year the north leans towards the Sun, for the other half away. The arrow is the north pole."),
        Structure("equator", "Equator", (250, 230, 120), "Line of latitude 0°",
                  "Halfway between the poles: here day and night are about 12 hours each all year, and the "
                  "seasons change least."),
        Structure("orbit", "Orbit", (190, 196, 210), "One year",
                  "One trip round the Sun takes about 365.25 days; the extra quarter day is why a leap year adds "
                  "29 February every four years."),
    ),
)

# -- Earth's layers ----------------------------------------------------------------------------------------------------

EARTH_RADIUS = 0.42
LAYERS = (   # id, name, outer radius (fraction of Earth's), colour, kind, fact
    ("crust", "Crust", 1.0, (140, 172, 108), "0-70 km",
     "The thin rocky outer shell: 5-10 km thick under the oceans, 30-70 km under the continents. Drawn here much "
     "thicker than it is: to scale it would be thinner than a line."),
    ("mantle", "Mantle", 0.955, (214, 110, 64), "About 2,900 km thick",
     "Hot rock, solid but able to flow very slowly over millions of years. Its slow currents move the tectonic "
     "plates."),
    ("outer_core", "Outer core", 3480 / 6371, (238, 160, 52), "About 2,200 km thick",
     "Liquid iron and nickel at about 4,000-5,000 °C. Its swirling makes Earth's magnetic field."),
    ("inner_core", "Inner core", 1220 / 6371, (252, 222, 120), "Radius about 1,220 km",
     "A solid ball of iron and nickel, about 5,400 °C (as hot as the Sun's surface), kept solid by the "
     "enormous pressure."),
)


def _cut_sphere(r: float, rings: int = 32, segments: int = 64):
    """A sphere without its x > 0, y > 0, z > 0 eighth (grid lines on the cut: straight edges)."""
    v, n, f = sh.sphere((0, 0, 0), r, rings, segments)
    keep = []
    for k in range(len(f)):
        cell = k // 2                                   # `sphere` makes two triangles per grid cell, in order
        i, j = cell // segments, cell % segments        # ring i (from the top), segment j (from +x towards +z)
        upper = i < rings // 2                          # y > 0
        quarter = j < segments // 4                     # x > 0, z > 0 (the azimuth's first quarter)
        if not (upper and quarter):
            keep.append(k)
    return v, n, f[keep]


def _quarter(r_in: float, r_out: float, plane: str, steps: int = 24):
    """The cut's flat face of a layer: a quarter of a ring on the plane x = 0, y = 0 or z = 0."""
    a = np.linspace(0, math.pi / 2, steps + 1)
    pts = []
    for rr in (r_out, r_in):
        seq = a if rr == r_out else a[::-1]
        for t in seq:
            u, w = rr * math.cos(t), rr * math.sin(t)
            pts.append({"x": (0, u, w), "y": (u, 0, w), "z": (u, w, 0)}[plane])
    normal = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}[plane]
    outer, inner = pts[:steps + 1], pts[steps + 1:]
    faces = []
    for k in range(steps):                             # quads between the two arcs
        q = [outer[k], outer[k + 1], inner[steps - k - 1] if r_in > 0 else (0, 0, 0),
             inner[steps - k] if r_in > 0 else (0, 0, 0)]
        faces.append(sh.polygon([q[0], q[1], q[2], q[3]] if r_in > 0 else [q[0], q[1], q[2]], normal))
    return sh.merge(*faces)


def _layers_parts() -> dict:
    parts = {}
    radii = [frac * EARTH_RADIUS for _, _, frac, *_ in LAYERS] + [0.0]
    for k, (pid, *_rest) in enumerate(LAYERS):
        r_out, r_in = radii[k], radii[k + 1]
        cut = [_quarter(r_in, r_out, p) for p in ("x", "y", "z")]
        parts[pid] = sh.merge(_cut_sphere(r_out), *cut) if k == 0 else sh.merge(*cut)
    return parts


def _layers_scene(t: float) -> Scene:
    swing = sh.rotate((0, 1, 0), 0.5 * math.sin(TAU * t / 14.0))
    return Scene(poses={pid: swing for pid, *_ in LAYERS},
                 caption="Thicknesses to scale, except the crust (drawn thicker).")


EARTH_LAYERS = LabModel(
    id="earth_layers", name="Earth's Layers", subject="physics",
    blurb="Inside our planet: the crust, the mantle, the liquid outer core and the solid inner core",
    make=_layers_parts, animation=_layers_scene, view=(-math.pi / 4, 0.42, 1.05),
    structures=tuple(Structure(pid, name, colour, kind, fact) for pid, name, _, colour, kind, fact in LAYERS),
)

# -- the atom ----------------------------------------------------------------------------------------------------------

def _fib(n: int, r: float, seed: float = 0.0):
    out = []
    for k in range(n):
        y = 1 - 2 * (k + 0.5) / n
        rr = math.sqrt(max(0.0, 1 - y * y))
        a = k * 2.399963 + seed
        out.append((r * rr * math.cos(a), r * y, r * rr * math.sin(a)))
    return out


SHELL_K, SHELL_L = 0.22, 0.4
AXIS_K = (0.3, 0.55, 1.0)                # tipped towards the viewer: the shells seen open
AXIS_L = (-0.55, 0.9, 0.7)


def _shell_point(axis, r, angle):
    d, u, w = sh._frame(axis)
    return tuple(r * (math.cos(angle) * u + math.sin(angle) * w))


def _atom_parts() -> dict:
    nucleons = _fib(12, 0.045)
    protons = [p for k, p in enumerate(nucleons) if k % 2 == 0]
    neutrons = [p for k, p in enumerate(nucleons) if k % 2 == 1]
    return {"protons": sh.merge(*(sh.sphere(p, 0.03, 14, 20) for p in protons)),
            "neutrons": sh.merge(*(sh.sphere(p, 0.03, 14, 20) for p in neutrons)),
            "shell_k": sh.torus((0, 0, 0), AXIS_K, SHELL_K, 0.0025, 120, 6),
            "shell_l": sh.torus((0, 0, 0), AXIS_L, SHELL_L, 0.0025, 160, 6),
            "electrons_k": sh.merge(*(sh.sphere(_shell_point(AXIS_K, SHELL_K, a), 0.02, 14, 20)
                                      for a in (0, math.pi))),
            "electrons_l": sh.merge(*(sh.sphere(_shell_point(AXIS_L, SHELL_L, a), 0.02, 14, 20)
                                      for a in (0, math.pi / 2, math.pi, 3 * math.pi / 2)))}


def _atom_scene(t: float) -> Scene:
    return Scene(poses={"electrons_k": sh.rotate(AXIS_K, TAU * t / 1.6), "electrons_l": sh.rotate(AXIS_L, TAU * t / 3.2)},
                 caption="A simple model (Bohr's): electrons really spread out in clouds (orbitals), not paths.")


ATOM = LabModel(
    id="atom", name="The Atom (carbon)", subject="physics",
    blurb="Protons, neutrons and electrons in their shells: carbon-12, the Bohr model",
    make=_atom_parts, animation=_atom_scene, view=(0.0, 0.25, 1.3),
    structures=(
        Structure("protons", "Protons", (220, 70, 64), "Nucleus, charge +1 each",
                  "Six protons, each with a positive charge. Their number, the atomic number (6), is what makes this "
                  "atom carbon."),
        Structure("neutrons", "Neutrons", (150, 156, 166), "Nucleus, no charge",
                  "Six neutrons, with no charge and about the mass of a proton. Protons plus neutrons give the mass "
                  "number: 12 for carbon-12."),
        Structure("shell_k", "K shell", (170, 180, 200), "First shell",
                  "The shell closest to the nucleus holds at most 2 electrons; carbon's is full."),
        Structure("shell_l", "L shell", (170, 180, 200), "Second shell",
                  "The second shell holds at most 8 electrons. Carbon has 4 here, its valence electrons, so it "
                  "forms 4 bonds, as in methane (CH4)."),
        Structure("electrons_k", "Electrons (K shell)", (90, 150, 255), "Charge -1 each",
                  "Two electrons, each with a negative charge and about 1/1836 of a proton's mass."),
        Structure("electrons_l", "Electrons (L shell)", (90, 150, 255), "Valence electrons",
                  "Four outer electrons: the ones carbon shares with other atoms in its bonds."),
    ),
)

# -- the pendulum ------------------------------------------------------------------------------------------------------

PIVOT = (0.0, 0.42, 0.0)
LENGTH = 0.62                       # model units, standing for 1 m
AMPLITUDE = math.radians(25)
PERIOD_S = TAU * math.sqrt(1.0 / 9.81)


def _pendulum_parts() -> dict:
    px, py, pz = PIVOT
    bob = (px, py - LENGTH, pz)
    arc = [(px + (LENGTH + 0.06) * math.sin(a), py - (LENGTH + 0.06) * math.cos(a), pz)
           for a in np.linspace(-AMPLITUDE, AMPLITUDE, 40)]
    return {"stand": sh.merge(sh.box((0, -0.52, 0), (0.6, 0.04, 0.24)), sh.cylinder((-0.26, -0.5, 0), (-0.26, 0.46, 0), 0.016),
                              sh.cylinder((-0.27, 0.45, 0), (0.04, 0.45, 0), 0.014)),
            "string": sh.cylinder(PIVOT, bob, 0.004, 10),
            "bob": sh.sphere(bob, 0.055),
            "arc": sh.tube(arc, 0.004, 8)}


def _pendulum_scene(t: float) -> Scene:
    angle = AMPLITUDE * math.cos(TAU * t / PERIOD_S)
    swing = sh.about(sh.rotate((0, 0, 1), angle), PIVOT)
    edge = abs(angle) > 0.85 * AMPLITUDE
    middle = abs(angle) < 0.2 * AMPLITUDE
    caption = ("At the end of the swing: still for an instant, its energy all potential." if edge else
               "At the bottom: fastest, its energy all kinetic." if middle else
               f"A 1 m pendulum: one swing there and back takes T = 2π√(L/g) = {PERIOD_S:.2f} s.")
    return Scene(poses={"string": swing, "bob": swing}, caption=caption)


PENDULUM = LabModel(
    id="pendulum", name="Simple Pendulum", subject="physics",
    blurb="A 1 m pendulum swinging in real time: its period, and energy changing form",
    make=_pendulum_parts, animation=_pendulum_scene, view=(0.0, 0.05, 1.0),
    structures=(
        Structure("stand", "Stand and pivot", (150, 156, 166), "Support",
                  "Holds the pivot still. The period of a pendulum does not depend on how heavy its bob is."),
        Structure("string", "String", (60, 64, 72), "Length L = 1 m",
                  "Its length sets the period: T = 2π√(L/g). This one is 1 m long, so T is about 2.0 s; "
                  "four times as long would swing twice as slowly."),
        Structure("bob", "Bob", (214, 120, 52), "The swinging weight",
                  "Gravity pulls it back towards the middle. At the ends it stops for an instant; at the bottom it "
                  "moves fastest."),
        Structure("arc", "Swing (amplitude)", (64, 120, 230), "25° each side",
                  "For small swings the period hardly depends on the amplitude, which is why pendulums kept clocks "
                  "accurate."),
    ),
)

# -- the DC motor and the AC generator -----------------------------------------------------------------------------

COIL_PATH = [(0.025, 0, 0.27), (0.16, 0, 0.18), (0.16, 0, -0.25), (-0.16, 0, -0.25), (-0.16, 0, 0.18),
             (-0.025, 0, 0.27)]


def _polyline(points, per: int = 10):
    out = []
    for a, b in zip(points, points[1:]):
        for k in range(per):
            out.append(tuple(np.asarray(a) + (np.asarray(b) - np.asarray(a)) * k / per))
    out.append(points[-1])
    return out


def _half_ring(z0: float, z1: float, r: float, a0: float, a1: float, steps: int = 24):
    ang = np.linspace(a0, a1, steps + 1)
    faces = []
    for k in range(steps):
        p = [(r * math.cos(ang[k]), r * math.sin(ang[k]), z0), (r * math.cos(ang[k + 1]), r * math.sin(ang[k + 1]), z0),
             (r * math.cos(ang[k + 1]), r * math.sin(ang[k + 1]), z1), (r * math.cos(ang[k]), r * math.sin(ang[k]), z1)]
        mid = (ang[k] + ang[k + 1]) / 2
        faces.append(sh.polygon(p, (math.cos(mid), math.sin(mid), 0)))
    return sh.merge(*faces)


def _machine_common() -> dict:
    field = []
    for y in (-0.12, 0.0, 0.12):
        field += [sh.cylinder((-0.25, y, -0.05), (0.22, y, -0.05), 0.0035, 8), sh.cone((0.22, y, -0.05), (0.26, y, -0.05), 0.012, 12)]
    return {"magnet_n": sh.box((-0.34, 0, -0.05), (0.16, 0.42, 0.5)),
            "magnet_s": sh.box((0.34, 0, -0.05), (0.16, 0.42, 0.5)),
            "field": sh.merge(*field),
            "coil": sh.tube(_polyline(COIL_PATH), 0.011, 10),
            "axle": sh.cylinder((0, 0, -0.36), (0, 0, 0.44), 0.012)}


def _motor_parts() -> dict:
    parts = _machine_common()
    gap = math.radians(14)
    parts["commutator"] = sh.merge(_half_ring(0.26, 0.34, 0.045, gap / 2, math.pi - gap / 2),
                                   _half_ring(0.26, 0.34, 0.045, math.pi + gap / 2, TAU - gap / 2))
    parts["brushes"] = sh.merge(sh.box((0.072, 0, 0.30), (0.05, 0.03, 0.05)), sh.box((-0.072, 0, 0.30), (0.05, 0.03, 0.05)))
    parts["battery"] = sh.merge(sh.box((0, -0.43, 0.30), (0.22, 0.08, 0.1)),
                                sh.tube([(0.097, 0, 0.30), (0.12, -0.2, 0.30), (0.08, -0.39, 0.30)], 0.005, 8),
                                sh.tube([(-0.097, 0, 0.30), (-0.12, -0.2, 0.30), (-0.08, -0.39, 0.30)], 0.005, 8))
    return parts


def _motor_scene(t: float) -> Scene:
    turn = sh.rotate((0, 0, 1), -TAU * t / 2.5)
    return Scene(poses={"coil": turn, "commutator": turn, "axle": turn},
                 caption="The field pushes the coil's two sides opposite ways (Fleming's left-hand rule); the split "
                         "ring reverses the current every half turn, so it keeps turning one way.")


MAGNET_N = Structure("magnet_n", "North pole", (214, 64, 60), "Magnet",
                     "The magnet's north pole. The magnetic field runs from north to south across the coil.")
MAGNET_S = Structure("magnet_s", "South pole", (64, 96, 210), "Magnet",
                     "The magnet's south pole: the field lines end here.")
FIELD = Structure("field", "Magnetic field", (150, 170, 200), "Field lines",
                  "The lines show the field's direction, from N to S; the closer the lines, the stronger the field.")

DC_MOTOR = LabModel(
    id="dc_motor", name="DC Electric Motor", subject="physics",
    blurb="How a current in a magnetic field makes a coil turn: the split-ring commutator",
    make=_motor_parts, animation=_motor_scene, view=(-0.55, 0.3, 0.88),
    structures=(MAGNET_N, MAGNET_S, FIELD,
                Structure("coil", "Coil (armature)", (205, 120, 60), "Carries the current",
                          "A loop of wire carrying current. In the field its two long sides are pushed in opposite "
                          "directions, so the loop turns."),
                Structure("commutator", "Split-ring commutator", (196, 150, 70), "Reverses the current",
                          "Two half-rings that turn with the coil: every half turn they swap which brush feeds each "
                          "end, so the current reverses and the coil keeps turning the same way."),
                Structure("brushes", "Carbon brushes", (60, 60, 64), "Sliding contacts",
                          "Carbon blocks pressed on the turning ring: they carry the current into the coil."),
                Structure("axle", "Axle", (150, 156, 166), "The output",
                          "The shaft the coil turns: what the motor drives, such as a fan or a wheel."),
                Structure("battery", "Battery and wires", (90, 96, 110), "Direct current",
                          "Supplies direct current (DC), always the same way, through the brushes to the coil.")),
)


def _generator_parts() -> dict:
    parts = _machine_common()
    parts["slip_rings"] = sh.merge(sh.cylinder((0, 0, 0.25), (0, 0, 0.29), 0.045), sh.cylinder((0, 0, 0.33), (0, 0, 0.37), 0.045))
    parts["brushes"] = sh.merge(sh.box((0.072, 0, 0.27), (0.05, 0.03, 0.04)), sh.box((-0.072, 0, 0.35), (0.05, 0.03, 0.04)))
    parts["lamp"] = sh.merge(sh.sphere((0, -0.4, 0.3), 0.055), sh.cylinder((0, -0.5, 0.3), (0, -0.45, 0.3), 0.03))
    parts["wires"] = sh.merge(sh.tube([(0.097, 0, 0.27), (0.12, -0.25, 0.30), (0.02, -0.48, 0.30)], 0.005, 8),
                              sh.tube([(-0.097, 0, 0.35), (-0.12, -0.25, 0.30), (-0.02, -0.48, 0.30)], 0.005, 8))
    return parts


def _generator_scene(t: float) -> Scene:
    angle = TAU * t / 2.5
    turn = sh.rotate((0, 0, 1), -angle)
    current = abs(math.sin(angle))                     # the coil's sides crossing the field: the most current
    lit = tuple(int(round(120 + (255 - 120) * current * c)) for c in (1.0, 0.9, 0.35))
    return Scene(poses={"coil": turn, "slip_rings": turn, "axle": turn},
                 emissive=frozenset({"lamp"}) if current > 0.5 else frozenset(),
                 colours={"lamp": lit if current > 0.05 else (120, 120, 110)},
                 caption="Turning the coil in the field induces a current that reverses every half turn: "
                         "alternating current (AC). The lamp is brightest when the sides cut the field fastest.")


AC_GENERATOR = LabModel(
    id="ac_generator", name="AC Generator", subject="physics",
    blurb="Turning a coil in a magnetic field makes electricity: slip rings and alternating current",
    make=_generator_parts, animation=_generator_scene, view=(-0.55, 0.3, 0.88),
    structures=(MAGNET_N, MAGNET_S, FIELD,
                Structure("coil", "Coil (armature)", (205, 120, 60), "Turned by a turbine",
                          "Turned in the field by water, steam or wind, it cuts the field lines, and a current is "
                          "induced in it (Faraday's law)."),
                Structure("slip_rings", "Slip rings", (196, 150, 70), "Keep the connection",
                          "Two whole rings, one for each end of the coil: each end stays on the same brush, so the "
                          "current out reverses every half turn: alternating current."),
                Structure("brushes", "Carbon brushes", (60, 60, 64), "Sliding contacts",
                          "Carry the induced current out of the turning rings to the circuit."),
                Structure("axle", "Axle", (150, 156, 166), "The input",
                          "Turned by an engine or a turbine: the work put in becomes electrical energy."),
                Structure("lamp", "Lamp", (250, 230, 120), "The load",
                          "Lit by the induced current: brightest when the coil cuts the field fastest, dark for an "
                          "instant twice a turn as the current reverses."),
                Structure("wires", "Wires", (90, 96, 110), "The circuit",
                          "Complete the circuit from the brushes through the lamp.")),
)

MODELS = (SOLAR, SEASONS, EARTH_LAYERS, ATOM, PENDULUM, DC_MOTOR, AC_GENERATOR)
