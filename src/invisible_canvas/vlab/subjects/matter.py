"""Chemistry: particles and reactions (brain.md D106), made in code: the states of matter (the particles in a solid,
a liquid and a gas) and methane burning (CH4 + 2O2 -> CO2 + 2H2O: bonds breaking, atoms rearranging, new bonds
forming). Fact cards written here (school level)."""

from __future__ import annotations

import math

import numpy as np

from .. import shapes as sh
from ..catalog import LabModel, Scene, Structure
from .chemistry import CPK, RADIUS, atoms_mesh, bond_segments, bonds_mesh
from .motion import hidden, speck

TAU = 2 * math.pi

# -- the states of matter ----------------------------------------------------------------------------------------------

BOX_W, BOX_H, BOX_D = 0.42, 0.42, 0.3
BOX_Y = -0.05
CENTRE_X = {"solid": -0.58, "liquid": 0.0, "gas": 0.58}
P_R = 0.024
_rng = np.random.default_rng(106)


def _lattice():
    xs, ys, zs = np.meshgrid(np.arange(4) - 1.5, np.arange(4) - 1.5, np.arange(2) - 0.5, indexing="ij")
    pts = np.stack([xs, ys, zs], axis=-1).reshape(-1, 3) * 2.2 * P_R
    return pts + np.array([0.0, BOX_Y - BOX_H / 2 + 4 * 2.2 * P_R / 2 + 0.005, 0.0])


SOLID_HOME = _lattice()
SOLID_PHASE = _rng.uniform(0, TAU, (len(SOLID_HOME), 3))
def _scattered(n: int, lo, hi, gap: float):
    """`n` points in a box, none closer than `gap` (the same every run)."""
    pts = []
    while len(pts) < n:
        p = _rng.uniform(lo, hi)
        if all(np.linalg.norm(p - q) >= gap for q in pts):
            pts.append(p)
    return np.array(pts)


_FLOOR = BOX_Y - BOX_H / 2 + P_R
LIQUID_HOME = _scattered(32, (-0.17, _FLOOR, -0.11), (0.17, _FLOOR + 0.22, 0.11), 2.05 * P_R)
LIQUID_PHASE = _rng.uniform(0, TAU, (32, 3))
LIQUID_RATE = _rng.uniform(0.5, 1.1, (32, 3))
GAS_START = _rng.uniform(0, 1, (16, 3))
GAS_VEL = _rng.normal(0, 1, (16, 3))
GAS_VEL = GAS_VEL / np.linalg.norm(GAS_VEL, axis=1, keepdims=True) * 0.55        # fractions of the box a second


def _bounce(u):
    """A coordinate bouncing between 0 and 1."""
    u = np.mod(u, 2.0)
    return np.where(u > 1.0, 2.0 - u, u)


def _particles(state: str, t: float):
    cx = CENTRE_X[state]
    if state == "solid":
        pts = SOLID_HOME + 0.007 * np.sin(TAU * 2.2 * t + SOLID_PHASE)
    elif state == "liquid":
        pts = LIQUID_HOME + np.array([0.035, 0.012, 0.03]) * np.sin(TAU * 0.35 * LIQUID_RATE * t + LIQUID_PHASE)
        lo, hi = -BOX_W / 2 + P_R, BOX_W / 2 - P_R
        pts[:, 0] = np.clip(pts[:, 0], lo, hi)
        pts[:, 1] = np.maximum(pts[:, 1], BOX_Y - BOX_H / 2 + P_R)
    else:
        span = np.array([BOX_W - 2 * P_R, BOX_H - 2 * P_R, BOX_D - 2 * P_R])
        pts = (_bounce(GAS_START + GAS_VEL * t) - 0.5) * span + np.array([0.0, BOX_Y, 0.0])
    return atoms_mesh(pts + np.array([cx, 0.0, 0.0]), [P_R] * len(pts))


MATTER_CAPTIONS = (
    "Solid: the particles are packed in a regular pattern and only vibrate about fixed places, so a solid keeps its "
    "shape.",
    "Liquid: the particles are still close together but slide past one another, so a liquid flows and takes the "
    "shape of its container.",
    "Gas: the particles are far apart and move fast in every direction, filling the whole container and hitting its "
    "walls (gas pressure).",
    "Heating gives the particles more energy: a solid melts into a liquid, a liquid boils into a gas. Cooling "
    "reverses it.",
)


def _matter_parts() -> dict:
    parts = {}
    for state, cx in CENTRE_X.items():
        parts[f"{state}_box"] = sh.box((cx, BOX_Y, 0), (BOX_W, BOX_H, BOX_D))
        parts[state] = _particles(state, 0.0)
    y = BOX_Y + BOX_H / 2 + 0.07
    parts["heating"] = sh.merge(sh.arrow((-0.47, y, 0), (-0.11, y, 0), r=0.008),
                                sh.arrow((0.11, y, 0), (0.47, y, 0), r=0.008))
    return parts


def _matter_scene(t: float) -> Scene:
    return Scene(geometry={s: _particles(s, t) for s in CENTRE_X}, caption=MATTER_CAPTIONS[int(t // 5) % 4],
                 glass=frozenset(f"{s}_box" for s in CENTRE_X), emissive=frozenset({"heating"}))


STATES = LabModel(
    id="states_of_matter", name="States of Matter", subject="chemistry",
    blurb="The particles in a solid, a liquid and a gas: how they are arranged and how they move",
    make=_matter_parts, animation=_matter_scene, view=(0.0, 0.3, 1.0),
    structures=(
        Structure("solid_box", "Container (solid)", (200, 220, 236), "Glass", "A closed glass box; the solid sits "
                  "in its own shape at the bottom, not filling it."),
        Structure("solid", "Solid", (90, 130, 220), "Fixed shape and volume",
                  "Strong forces hold each particle in place in a lattice: it can only vibrate. Heating makes it "
                  "vibrate harder until, at the melting point, the pattern breaks up."),
        Structure("liquid_box", "Container (liquid)", (200, 220, 236), "Glass",
                  "The liquid takes the container's shape at the bottom, with a level surface."),
        Structure("liquid", "Liquid", (60, 160, 200), "Fixed volume, no fixed shape",
                  "The particles touch but are not locked in place: they move past one another, so a liquid flows "
                  "and is hard to squash."),
        Structure("gas_box", "Container (gas)", (200, 220, 236), "Glass",
                  "A gas fills all of its container, whatever its size: the walls are hit billions of times a "
                  "second."),
        Structure("gas", "Gas", (230, 120, 60), "No fixed shape or volume",
                  "Particles far apart, moving fast in straight lines until they collide. Mostly empty space, so a "
                  "gas is easy to squash."),
        Structure("heating", "Heating", (240, 150, 40), "Melting, then boiling",
                  "Energy in: melting (solid to liquid) and boiling (liquid to gas). Taking energy out reverses each "
                  "change: condensing, freezing."),
    ),
)

# -- methane burning ---------------------------------------------------------------------------------------------------

ELEMENTS = ("C", "H", "H", "H", "H", "O", "O", "O", "O")
_TET = np.array([(1, 1, 1), (1, -1, -1), (-1, 1, -1), (-1, -1, 1)], float) / math.sqrt(3)


def _water(o, up=1.0):
    half = math.radians(104.5 / 2)
    return [np.array([o[0] + s * 0.12 * math.sin(half), o[1] + up * 0.12 * math.cos(half), 0.0]) for s in (-1, 1)]


C0 = np.array([-0.4, 0.0, 0.0])
REACTANTS = np.array([C0] + [C0 + 0.13 * d for d in _TET]
                     + [(0.215, 0.2, 0.0), (0.345, 0.2, 0.0), (0.215, -0.2, 0.0), (0.345, -0.2, 0.0)])
_W1, _W2 = np.array([-0.36, -0.24, 0.0]), np.array([0.36, -0.24, 0.0])
_h_order = np.argsort(REACTANTS[1:5, 0]) + 1          # the two hydrogens farthest left go to the left water
_products = {0: (0.0, 0.2, 0.0), 5: (-0.15, 0.2, 0.0), 6: (0.15, 0.2, 0.0), 7: tuple(_W1), 8: tuple(_W2)}
for _k, _h in enumerate(_h_order):
    _products[int(_h)] = tuple((_water(_W1) if _k < 2 else _water(_W2))[_k % 2])
PRODUCTS = np.array([_products[k] for k in range(9)])
BONDS_BEFORE = [(0, 1, 1), (0, 2, 1), (0, 3, 1), (0, 4, 1), (5, 6, 2), (7, 8, 2)]
BONDS_AFTER = [(0, 5, 2), (0, 6, 2)] + [(7 if k < 2 else 8, int(h), 1) for k, h in enumerate(_h_order)]
STAGES = (2.5, 3.3, 5.8, 6.6, 12.0)                     # bonds break, atoms move, bonds form, products shown, again


def _smooth(u: float) -> float:
    u = min(max(u, 0.0), 1.0)
    return u * u * (3 - 2 * u)


def _reaction(t: float):
    """(atom positions, the bonds drawn with their thickness, the stage 0-4)"""
    t = t % STAGES[-1]
    stage = next(k for k, end in enumerate(STAGES) if t < end)
    move = _smooth((t - STAGES[1]) / (STAGES[2] - STAGES[1]))
    pos = REACTANTS + (PRODUCTS - REACTANTS) * move
    if stage == 0:
        bonds = [(b, 1.0) for b in BONDS_BEFORE]
    elif stage == 1:
        bonds = [(b, 1.0 - (t - STAGES[0]) / (STAGES[1] - STAGES[0])) for b in BONDS_BEFORE]
    elif stage == 2:
        bonds = []
    elif stage == 3:
        bonds = [(b, (t - STAGES[2]) / (STAGES[3] - STAGES[2])) for b in BONDS_AFTER]
    else:
        bonds = [(b, 1.0) for b in BONDS_AFTER]
    return pos, bonds, stage


def _element_mesh(pos, element):
    idx = [k for k, e in enumerate(ELEMENTS) if e == element]
    return atoms_mesh(pos[idx], [RADIUS[element] * 1.15] * len(idx))


def _bonds(pos, bonds):
    segs = []
    for (i, j, order), scale in bonds:
        if scale > 0.02:
            segs += bond_segments(pos, [(i, j, order)], radius=0.013 * scale)
    return bonds_mesh(segs) if segs else speck(tuple(pos[0]))


def _burning_parts() -> dict:
    pos, bonds, _ = _reaction(0.0)
    return {"carbon": _element_mesh(pos, "C"), "hydrogen": _element_mesh(pos, "H"),
            "oxygen": _element_mesh(pos, "O"), "bonds": _bonds(pos, bonds), "energy": _burst()}


def _burst():
    """Heat and light given out: spikes all round, from radius 1 to 1.35 (scaled by the scene). A see-through glow
    ball covered the atoms and banded."""
    dirs = [(math.cos(a), math.sin(a), 0.0) for a in np.linspace(0, TAU, 14, endpoint=False)]
    dirs += [(0.6 * math.cos(a), 0.6 * math.sin(a), s * 0.8) for a in np.linspace(0.3, TAU + 0.3, 6, endpoint=False)
             for s in (-1, 1)]
    return sh.merge(*(sh.cone(np.asarray(d) / np.linalg.norm(d), 1.35 * np.asarray(d) / np.linalg.norm(d), 0.05, 12)
                      for d in dirs))


def _burning_scene(t: float) -> Scene:
    pos, bonds, stage = _reaction(t)
    tt = t % STAGES[-1]
    glow = 0.0                                          # energy comes out as the new bonds form, not before
    if STAGES[2] <= tt < STAGES[3] + 2.0:
        glow = math.sin(math.pi * (tt - STAGES[2]) / (STAGES[3] + 2.0 - STAGES[2]))
    energy = sh.scale(0.2 + 0.25 * glow) if glow > 0.02 else hidden()
    caption = ("Methane (natural gas) and oxygen: CH4 + 2O2. In each molecule bonds hold the atoms together.",
               "A spark gives the energy to break the bonds: breaking bonds takes energy in.",
               "The atoms rearrange: the same 1 carbon, 4 hydrogen and 4 oxygen atoms, none made and none lost.",
               "New bonds form, giving out more energy than breaking took in: burning is exothermic (heat and "
               "light).",
               "CH4 + 2O2 → CO2 + 2H2O: carbon dioxide and water. The products weigh exactly as much as the "
               "reactants.")[stage]
    return Scene(geometry={"carbon": _element_mesh(pos, "C"), "hydrogen": _element_mesh(pos, "H"),
                           "oxygen": _element_mesh(pos, "O"), "bonds": _bonds(pos, bonds)},
                 poses={"energy": energy}, caption=caption, emissive=frozenset({"energy"}))


BURNING = LabModel(
    id="methane_burning", name="Methane Burning (a reaction)", subject="chemistry",
    blurb="CH4 + 2O2 → CO2 + 2H2O: bonds break, atoms rearrange, new bonds form, energy is released",
    make=_burning_parts, animation=_burning_scene, view=(0.0, 0.1, 1.15),
    structures=(
        Structure("carbon", "Carbon", CPK["C"], "1 atom", "From the methane, it ends up in carbon dioxide, joined "
                  "to two oxygen atoms by double bonds."),
        Structure("hydrogen", "Hydrogen", CPK["H"], "4 atoms",
                  "The four hydrogens of methane end up two by two in two water molecules."),
        Structure("oxygen", "Oxygen", CPK["O"], "4 atoms",
                  "From two oxygen molecules (O2): two go into the carbon dioxide, one into each water molecule."),
        Structure("bonds", "Bonds", (150, 156, 170), "Shared electrons",
                  "A bond is a pair of shared electrons (a double bond, two pairs). Breaking bonds takes energy; "
                  "forming them gives energy out."),
        Structure("energy", "Energy released", (255, 170, 60), "Heat and light",
                  "About 890 kJ for every mole (16 g) of methane burned: why natural gas is used for cooking and "
                  "heating."),
    ),
)

MODELS = (STATES, BURNING)
