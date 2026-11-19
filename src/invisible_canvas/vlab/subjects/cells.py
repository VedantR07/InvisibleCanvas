"""Biology: a cell dividing (brain.md D106), made in code: mitosis from interphase to two daughter cells, with its
chromosomes (as pairs of sister chromatids), the nucleus, the spindle and the centrosomes. Four chromosomes are
drawn (a human cell has 46). Fact cards written here (school level)."""

from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

from .. import shapes as sh
from ..catalog import LabModel, Scene, Structure
from .motion import speck

TAU = 2 * math.pi
PHASES = (   # name, ends at (s), caption
    ("Interphase", 3.0, "Interphase: the cell grows and copies its DNA; each chromosome becomes two identical sister "
                        "chromatids, still loose (chromatin) inside the nucleus."),
    ("Prophase", 6.0, "Prophase: the chromosomes coil up and become visible, the nuclear membrane breaks down and the "
                      "centrosomes move to opposite ends of the cell."),
    ("Metaphase", 9.0, "Metaphase: spindle fibres from each end attach to every chromosome and line them up across "
                       "the middle of the cell."),
    ("Anaphase", 12.0, "Anaphase: the sister chromatids are pulled apart to opposite ends, so each end gets one copy "
                       "of every chromosome."),
    ("Telophase", 15.5, "Telophase and cytokinesis: a nucleus forms at each end and the cell pinches in two."),
    ("Daughter cells", 18.0, "Two daughter cells, each with exactly the same chromosomes as the parent (4 here; 46 in "
                             "a human cell): for growth and repair."),
)
CYCLE_S = PHASES[-1][1]
CELL_R, DAUGHTER_R, DAUGHTER_X = 0.32, 0.25, 0.26
NUCLEUS_R = 0.17
POLE_X = 0.27
CHROMOSOMES = (   # home (interphase) centre, its length, its tilt (radians), its place on the metaphase plate
    ((-0.05, 0.06, 0.02), 0.10, 0.6, 0.13),
    ((0.06, 0.03, -0.03), 0.08, -0.9, 0.045),
    ((-0.02, -0.07, 0.04), 0.12, 2.1, -0.045),
    ((0.05, -0.05, -0.02), 0.07, 0.2, -0.13),
)


def _phase(t: float):
    t = t % CYCLE_S
    start = 0.0
    for k, (_, end, _) in enumerate(PHASES):
        if t < end:
            return k, (t - start) / (end - start)
        start = end
    return len(PHASES) - 1, 1.0


def _smooth(u: float) -> float:
    u = min(max(u, 0.0), 1.0)
    return u * u * (3 - 2 * u)


def _chromatids(k: int, u: float):
    """Each chromatid: (centre, direction, length, radius, side -1 / +1)."""
    out = []
    for home, length, tilt, plate in CHROMOSOMES:
        home = np.asarray(home)
        for side in (-1, 1):
            loose = np.array([math.cos(tilt), math.sin(tilt), 0.0])
            upright = np.array([0.0, 1.0, 0.0])
            at_plate = np.array([side * 0.013, plate, 0.0])
            if k == 0:                                             # chromatin: long, thin, loose
                c, d, ln, r = home + side * np.array([0.01, 0, 0]), loose, length * 1.7, 0.0035
            elif k == 1:                                           # condensing
                s = _smooth(u)
                c, d = home + side * np.array([0.01, 0, 0]) * (1 - s) + side * np.array([0.013, 0, 0]) * s, loose
                ln, r = length * (1.7 - 0.7 * s), 0.0035 + 0.0095 * s
            elif k == 2:                                           # to the plate, standing up
                s = _smooth(u / 0.7)
                c = (home + side * np.array([0.013, 0, 0])) * (1 - s) + at_plate * s
                d = loose * (1 - s) + upright * s
                ln, r = length, 0.013
            elif k == 3:                                           # pulled apart
                s = _smooth(u)
                c = np.array([side * (0.013 + (POLE_X - 0.06) * s), plate * (1 - 0.35 * s), 0.0])
                d, ln, r = upright, length, 0.013
            else:                                                  # at the poles, loosening
                s = _smooth(u) if k == 4 else 1.0
                c = np.array([side * (POLE_X - 0.047 + 0.03 * s), plate * 0.65, 0.0])
                d, ln, r = upright * (1 - s) + loose * s, length * (1 + 0.5 * s), 0.013 - 0.008 * s
            d = d / np.linalg.norm(d)
            out.append((c, d, ln, r, side))
    return out


def _cell(k: int, u: float):
    """The membrane: one sphere, then two pulling apart."""
    if k < 4:
        return sh.sphere((0, 0, 0), CELL_R, 28, 40)
    s = _smooth(u) if k == 4 else 1.0
    x, r = DAUGHTER_X * s, CELL_R + (DAUGHTER_R - CELL_R) * s
    return sh.merge(sh.sphere((-x, 0, 0), r, 28, 40), sh.sphere((x, 0, 0), r, 28, 40))


def _envelope(centre, r: float, whole: float):
    """The nuclear membrane drawn as its outline (a see-through ball inside the see-through cell hardly showed):
    `whole` 1 a full ring, less: broken into ever shorter pieces."""
    if whole <= 0.02 or r < 0.005:
        return speck(centre)
    v, n, f = _ring(r)
    if whole < 0.999:                                   # 16 pieces, each `whole` of its share of the ring
        rows = np.arange(len(f)) // (2 * (RING_SIDES1 - 1))   # the step round the ring (triangles come in order)
        f = f[(rows % (RING_SEGMENTS // 16)) < whole * (RING_SEGMENTS // 16)]
    return v + np.asarray(centre, np.float32), n, f


RING_SEGMENTS, RING_SIDES1 = 96, 9


@lru_cache(maxsize=8)
def _ring(r: float):
    return sh.torus((0, 0, 0), (0, 0, 1), r, 0.006, RING_SEGMENTS, RING_SIDES1 - 1)


def _nucleus(k: int, u: float):
    if k == 0:
        return _envelope((0, 0, 0), NUCLEUS_R, 1.0)
    if k == 1:
        return _envelope((0, 0, 0), NUCLEUS_R, 1.0 - _smooth(u / 0.8))
    if k in (2, 3):
        return speck()
    whole = _smooth(u) if k == 4 else 1.0
    return sh.merge(*(_envelope((side * (POLE_X - 0.02), 0, 0), 0.1, whole) for side in (-1, 1)))


def _centrosomes(k: int, u: float):
    if k == 0:
        spots = [(-0.03, 0.22, 0), (0.03, 0.22, 0)]
    elif k == 1:
        s = _smooth(u)
        spots = [(side * (0.03 + (POLE_X - 0.03) * s), 0.22 * (1 - s), 0) for side in (-1, 1)]
    else:
        spots = [(side * POLE_X, 0, 0) for side in (-1, 1)]
    return sh.merge(*(sh.merge(sh.cylinder((x - 0.012, y, z), (x + 0.012, y, z), 0.007, 10),
                               sh.cylinder((x, y - 0.012, z), (x, y + 0.012, z), 0.007, 10)) for x, y, z in spots))


def _spindle(k: int, u: float, chromatids):
    if k not in (1, 2, 3) or (k == 1 and u < 0.6):
        return speck()
    lines = []
    for c, d, ln, r, side in chromatids:
        pole = np.array([side * POLE_X, 0.0, 0.0])
        lines.append(sh.cylinder(pole, c, 0.0018, 6))
    for side in (-1, 1):                                           # fibres from pole to pole
        lines += [sh.cylinder((side * POLE_X, 0, 0), (-side * 0.05, dy, 0), 0.0015, 6) for dy in (-0.2, 0.2)]
    return sh.merge(*lines)


def _chromatid(c, d, ln, r, wiggle: float):
    """A rod; loose chromatin (`wiggle` > 0) drawn as a wavy thread."""
    if wiggle < 0.02:
        return sh.merge(sh.cylinder(c - d * ln / 2, c + d * ln / 2, r, 12, caps=False),
                        sh.sphere(c - d * ln / 2, r, 8, 12), sh.sphere(c + d * ln / 2, r, 8, 12))
    side = np.cross(d, (0.0, 0.0, 1.0))
    side = side / max(np.linalg.norm(side), 1e-9)
    pts = [tuple(c + d * ln * (s - 0.5) + side * 0.014 * wiggle * math.sin(TAU * 2.5 * s)) for s in np.linspace(0, 1, 30)]
    return sh.tube(pts, r, 6)


def _chromosome_mesh(chromatids, wiggle: float = 0.0):
    return sh.merge(*(_chromatid(c, d, ln, r, wiggle) for c, d, ln, r, _ in chromatids))


def _wiggle(k: int, u: float) -> float:
    return 1.0 if k == 0 else 1.0 - _smooth(u / 0.7) if k == 1 else _smooth(u) if k == 5 else 0.0


def _parts_at(t: float) -> dict:
    k, u = _phase(t)
    ch = _chromatids(k, u)
    return {"membrane": _cell(k, u), "nucleus": _nucleus(k, u), "chromosomes": _chromosome_mesh(ch, _wiggle(k, u)),
            "spindle": _spindle(k, u, ch), "centrosomes": _centrosomes(k, u)}


def _mitosis_scene(t: float) -> Scene:
    k, _ = _phase(t)
    return Scene(geometry=_parts_at(t), caption=PHASES[k][2], glass=frozenset({"membrane"}),
                 emissive=frozenset({"spindle", "nucleus"}))


MITOSIS = LabModel(
    id="mitosis", name="Cell Division (Mitosis)", subject="biology",
    blurb="One cell becomes two identical cells: prophase, metaphase, anaphase, telophase",
    make=lambda: _parts_at(0.0), animation=_mitosis_scene, view=(0.0, 0.15, 1.05),
    structures=(
        Structure("membrane", "Cell membrane", (236, 170, 186), "The cell's edge",
                  "A thin, flexible layer around the cell that controls what goes in and out. In cytokinesis it "
                  "pinches in to make two cells."),
        Structure("nucleus", "Nucleus", (90, 130, 220), "Its membrane, drawn as an outline",
                  "Its membrane breaks down in prophase so the spindle can reach the chromosomes, and re-forms around "
                  "each new set in telophase."),
        Structure("chromosomes", "Chromosomes", (150, 70, 190), "DNA, coiled up",
                  "Each is a long DNA molecule. Copied before division, it is two identical sister chromatids joined "
                  "at the centromere: one goes to each daughter cell."),
        Structure("spindle", "Spindle fibres", (90, 170, 110), "Protein threads",
                  "Microtubules from each end of the cell attach to the chromosomes' centromeres and pull the "
                  "chromatids apart."),
        Structure("centrosomes", "Centrosomes", (240, 150, 40), "Organise the spindle",
                  "A pair of centrioles each: they move to opposite ends of the cell and grow the spindle fibres."),
    ),
)

MODELS = (MITOSIS,)
