"""Chemistry (brain.md D105): molecules from PubChem (their 3D records; public domain, free; downloaded by
`virtual-lab --build-models` into models/vlab/molecules/), crystals and DNA made in code.

- A molecule: ball and stick in the usual (CPK) colours, one part per element and one for the bonds, so a whole
  element is selected at once. Its animation: the bonds stretch and relax (each atom with one bond moves along it),
  slowed down and exaggerated, the picture made again each frame (`atoms_mesh`, `bonds_mesh`: vectorised, a few ms).
- Salt (NaCl): a 3 x 3 x 3 lattice of ions opening apart and closing (each ion has six neighbours of the other kind).
- Diamond: a cluster of its tetrahedral network, turning. Graphite: three hexagonal sheets, the top one sliding.
- DNA: a double helix of 20 base pairs (two backbones, A-T and G-C pairs), turning.
Fact cards written here (school and college level)."""

from __future__ import annotations

import json
import math
import time
import urllib.request
from pathlib import Path

import numpy as np

from .. import shapes as sh
from ..catalog import LabModel, Scene, Structure

TAU = 2 * math.pi
PUBCHEM = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/{cid}/SDF?record_type=3d"
CPK = {"H": (236, 236, 240), "C": (70, 72, 80), "N": (60, 96, 236), "O": (226, 52, 48), "Na": (156, 96, 230),
       "Cl": (64, 200, 72)}
RADIUS = {"H": 0.034, "C": 0.052, "N": 0.05, "O": 0.05, "Na": 0.045, "Cl": 0.075}
ELEMENT_NAME = {"H": "Hydrogen", "C": "Carbon", "N": "Nitrogen", "O": "Oxygen"}
BOND_R = 0.013
VIBRATE = 0.12                       # how far a terminal atom moves along its bond (fraction of the bond)
VIBRATE_S = 1.6                      # one stretch and back, slowed right down
FIT = 0.85                           # the molecule's longest side in the view (model units)

# -- reading PubChem's records ------------------------------------------------------------------------------------------


def parse_sdf(text: str) -> tuple[list[tuple[str, tuple]], list[tuple[int, int, int]]]:
    """A V2000 molfile -> atoms (element, (x, y, z) in angstroms) and bonds (i, j, order), 0-based."""
    lines = text.splitlines()
    na, nb = int(lines[3][0:3]), int(lines[3][3:6])
    atoms = [(ln[31:34].strip(), (float(ln[0:10]), float(ln[10:20]), float(ln[20:30]))) for ln in lines[4:4 + na]]
    bonds = [(int(ln[0:3]) - 1, int(ln[3:6]) - 1, int(ln[6:9])) for ln in lines[4 + na:4 + na + nb]]
    return atoms, bonds


def fetch_molecules(folder: Path, opener=urllib.request.urlopen, pause_s: float = 0.25) -> list[str]:
    """Each molecule's 3D record from PubChem into `folder` as JSON (atoms, bonds); returns the ones made."""
    folder.mkdir(parents=True, exist_ok=True)
    made = []
    for mol in MOLECULES:
        req = urllib.request.Request(PUBCHEM.format(cid=mol["cid"]), headers={"User-Agent": "InvisibleCanvas/1.0"})
        with opener(req, timeout=30) as r:
            atoms, bonds = parse_sdf(r.read().decode("utf-8"))
        (folder / f"{mol['id']}.json").write_text(json.dumps({"cid": mol["cid"], "atoms": atoms, "bonds": bonds}),
                                                  encoding="utf-8")
        made.append(mol["id"])
        time.sleep(pause_s)                              # PubChem asks for at most five requests a second
    return made


# -- drawing atoms and bonds (vectorised: remade every frame while the bonds stretch) ------------------------------------

_UNIT_SPHERE = sh.sphere((0, 0, 0), 1.0, 14, 22)
_UNIT_TUBE = sh.cylinder((0, 0, 0), (0, 0, 1), 1.0, 14, caps=False)


def atoms_mesh(positions, radii):
    v0, n0, f0 = _UNIT_SPHERE
    pos = np.asarray(positions, np.float32).reshape(-1, 3)
    r = np.asarray(radii, np.float32).reshape(-1, 1, 1)
    v = (v0[None] * r + pos[:, None, :]).reshape(-1, 3)
    n = np.tile(n0, (len(pos), 1))
    f = (f0[None] + (np.arange(len(pos)) * len(v0))[:, None, None]).reshape(-1, 3)
    return v.astype(np.float32), n.astype(np.float32), f.astype(np.int32)


def _align(d):
    """A rotation taking +z to the direction `d`."""
    d = d / max(np.linalg.norm(d), 1e-12)
    z = np.array([0.0, 0.0, 1.0])
    c = float(np.dot(z, d))
    if c > 0.999999:
        return np.eye(3)
    if c < -0.999999:
        return np.diag([1.0, -1.0, -1.0])
    axis = np.cross(z, d)
    return sh.rotate(axis, math.acos(c))[:3, :3]


def bonds_mesh(segments, radius: float = BOND_R):
    """Tubes between point pairs: [(a, b, radius)]."""
    v0, n0, f0 = _UNIT_TUBE
    vs, ns, fs = [], [], []
    for k, (a, b, r) in enumerate(segments):
        a, b = np.asarray(a, np.float64), np.asarray(b, np.float64)
        d = b - a
        rot = _align(d)
        scale = np.array([r, r, np.linalg.norm(d)])
        vs.append((v0 * scale) @ rot.T + a)
        nn = (n0 / np.array([r, r, 1.0])) @ rot.T
        ns.append(nn / np.maximum(np.linalg.norm(nn, axis=1, keepdims=True), 1e-9))
        fs.append(f0 + k * len(v0))
    if not vs:
        return np.zeros((0, 3), np.float32), np.zeros((0, 3), np.float32), np.zeros((0, 3), np.int32)
    return np.vstack(vs).astype(np.float32), np.vstack(ns).astype(np.float32), np.vstack(fs).astype(np.int32)


def bond_segments(pos, bonds, radius: float = BOND_R):
    """A single bond one tube, a double two side by side, a triple three."""
    out = []
    for i, j, order in bonds:
        a, b = np.asarray(pos[i]), np.asarray(pos[j])
        if order <= 1:
            out.append((a, b, radius))
            continue
        d = b - a
        side = np.cross(d, (0.0, 0.0, 1.0))
        if np.linalg.norm(side) < 1e-6:
            side = np.cross(d, (0.0, 1.0, 0.0))
        side = side / np.linalg.norm(side) * radius * 1.6
        offsets = (-1, 1) if order == 2 else (-1.6, 0, 1.6)
        out += [(a + side * o, b + side * o, radius * 0.75) for o in offsets]
    return out


# -- the molecules -----------------------------------------------------------------------------------------------------

MOLECULES = (
    {"id": "water", "name": "Water", "cid": 962, "formula": "H2O",
     "blurb": "H2O: a bent molecule, 104.5°, which makes water polar",
     "facts": {"O": "One oxygen shares a pair of electrons with each hydrogen and keeps two lone pairs, which push "
                    "the bonds into a bent shape (104.5°). It pulls the shared electrons towards itself, so it "
                    "is slightly negative.",
               "H": "Two hydrogens, each sharing one pair with the oxygen. Slightly positive, they attract the "
                    "oxygen of other water molecules (hydrogen bonds): why water boils as high as 100 °C.",
               "bonds": "Two single covalent O-H bonds, each a shared pair of electrons, about 0.096 nm long."}},
    {"id": "carbon_dioxide", "name": "Carbon Dioxide", "cid": 280, "formula": "CO2",
     "blurb": "CO2: a straight molecule with two double bonds",
     "facts": {"C": "The central carbon uses its four valence electrons in two double bonds, one with each oxygen.",
               "O": "Two oxygens, each double-bonded to the carbon. The molecule is straight (180°), so the two "
                    "polar bonds pull equally both ways: CO2 is non-polar.",
               "bonds": "Two C=O double bonds (two shared pairs each). Plants take in CO2 for photosynthesis; "
                        "breathing and burning give it out."}},
    {"id": "methane", "name": "Methane", "cid": 297, "formula": "CH4",
     "blurb": "CH4: the simplest hydrocarbon, a tetrahedron",
     "facts": {"C": "Carbon shares one pair with each of four hydrogens; its four bonds point to the corners of a "
                    "tetrahedron, 109.5° apart.",
               "H": "Four hydrogens. Methane is most of natural gas (CNG, biogas), and a strong greenhouse gas.",
               "bonds": "Four C-H single bonds, all alike: methane is the first alkane."}},
    {"id": "ammonia", "name": "Ammonia", "cid": 222, "formula": "NH3",
     "blurb": "NH3: a pyramid, its lone pair at the top",
     "facts": {"N": "Nitrogen bonds to three hydrogens and keeps one lone pair, which pushes the bonds down into a "
                    "pyramid (about 107°).",
               "H": "Three hydrogens. Ammonia is made from nitrogen and hydrogen in the Haber process, mostly for "
                    "fertilisers.",
               "bonds": "Three N-H single bonds; the lone pair can take a proton (H+), so ammonia is a base."}},
    {"id": "ethanol", "name": "Ethanol", "cid": 702, "formula": "C2H5OH",
     "blurb": "C2H5OH: an alcohol, made by yeast from sugar",
     "facts": {"C": "Two carbons in a chain. Ethanol is the alcohol made when yeast ferments sugar.",
               "O": "Its oxygen is part of the -OH (hydroxyl) group, which makes it an alcohol and lets it mix with "
                    "water.",
               "H": "Six hydrogens: five on the carbons, one on the oxygen.",
               "bonds": "All single bonds: C-C, C-H, C-O and O-H."}},
    {"id": "benzene", "name": "Benzene", "cid": 241, "formula": "C6H6",
     "blurb": "C6H6: a flat ring of six carbons",
     "facts": {"C": "Six carbons in a flat ring, each bonded to two carbons and one hydrogen; six electrons are "
                    "shared all round the ring (delocalised).",
               "H": "Six hydrogens, one on each carbon, all in the ring's plane.",
               "bonds": "The ring's bonds are all the same length, between a single and a double bond; drawn here "
                        "the classic way, alternating (Kekulé)."}},
    {"id": "glucose", "name": "Glucose", "cid": 5793, "formula": "C6H12O6",
     "blurb": "C6H12O6: the sugar of photosynthesis and respiration, as a ring",
     "facts": {"C": "Six carbons. Five of them and one oxygen form a six-membered ring: the form glucose mostly has "
                    "in water.",
               "O": "Six oxygens: one in the ring, five in -OH groups, which make glucose dissolve well in water.",
               "H": "Twelve hydrogens.",
               "bonds": "Plants make glucose in photosynthesis (6CO2 + 6H2O -> C6H12O6 + 6O2); respiration breaks "
                        "it down again to release energy."}},
)
_CACHE: dict = {}


def _load(mol: dict, path: Path):
    """Atoms (element, position fitted to the view) and bonds of a molecule's file."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    els = [a[0] for a in data["atoms"]]
    pos = np.array([a[1] for a in data["atoms"]], np.float64)
    pos -= pos.mean(axis=0)
    if len(pos) >= 2:                                  # its broadest side to the viewer: longest along x, flattest
        _, _, axes = np.linalg.svd(pos, full_matrices=False)   # along z (live: water's bend hidden end-on)
        if len(axes) < 3:
            axes = np.vstack([axes, np.cross(axes[0], axes[1] if len(axes) > 1 else (0, 0, 1))])
        if np.linalg.det(axes) < 0:
            axes[2] = -axes[2]
        pos = pos @ axes.T
    pos -= (pos.min(axis=0) + pos.max(axis=0)) / 2
    span = float(np.max(pos.max(axis=0) - pos.min(axis=0))) or 1.0
    pos *= min(FIT / span, 0.34)                       # at most 0.34 units an angstrom (water stays small)
    bonds = [tuple(b) for b in data["bonds"]]
    _CACHE[mol["id"]] = (els, pos, bonds)
    return els, pos, bonds


def _moved(mol_id: str, t: float):
    els, pos, bonds = _CACHE[mol_id]
    degree = np.zeros(len(els), int)
    for i, j, _ in bonds:
        degree[i] += 1
        degree[j] += 1
    out = pos.copy()
    s = math.sin(TAU * t / VIBRATE_S)
    for i, j, _ in bonds:
        for end, other in ((i, j), (j, i)):
            if degree[end] == 1:                       # an end atom stretches its bond
                out[end] += (pos[end] - pos[other]) * VIBRATE * s
    return els, out, bonds


def _molecule_parts(mol: dict, els, pos, bonds) -> dict:
    parts = {}
    for el in dict.fromkeys(els):
        idx = [k for k, e in enumerate(els) if e == el]
        parts[ELEMENT_NAME[el].lower()] = atoms_mesh(pos[idx], [RADIUS[el]] * len(idx))
    parts["bonds"] = bonds_mesh(bond_segments(pos, bonds))
    return parts


def _molecule_model(mol: dict) -> LabModel:
    elements = [e for e in ("C", "N", "O", "H") if e in mol["facts"]]

    def make(path=None):
        els, pos, bonds = _load(mol, path)
        return _molecule_parts(mol, els, pos, bonds)

    def animation(t: float) -> Scene:
        if mol["id"] not in _CACHE:
            return Scene()
        els, pos, bonds = _moved(mol["id"], t)
        return Scene(geometry=_molecule_parts(mol, els, pos, bonds),
                     caption="Molecules are never still: their bonds stretch and relax all the time (shown slowed "
                             "down and exaggerated).")

    structures = []
    for e in elements:
        structures.append(Structure(ELEMENT_NAME[e].lower(), f"{ELEMENT_NAME[e]} atoms", CPK[e],
                                    f"Element {e} in {mol['formula']}", mol["facts"][e]))
    structures.append(Structure("bonds", "Bonds", (170, 172, 180), "Shared electron pairs", mol["facts"]["bonds"]))
    return LabModel(id=mol["id"], name=f"{mol['name']} ({mol['formula']})", subject="chemistry", blurb=mol["blurb"],
                    structures=tuple(structures), file=f"molecules/{mol['id']}.json", make=make, animation=animation,
                    view=(0.3, 0.2, 1.0), credit="Structure: PubChem (NCBI), public domain")


# -- crystals --------------------------------------------------------------------------------------------------------

def _salt_layout(spread: float):
    na, cl = [], []
    step = 0.16 * spread
    for i in range(3):
        for j in range(3):
            for k in range(3):
                p = ((i - 1) * step, (j - 1) * step, (k - 1) * step)
                (na if (i + j + k) % 2 == 0 else cl).append(p)
    lines = []
    for i in range(3):
        for j in range(3):
            for axis in range(3):
                a = [0.0, 0.0, 0.0]
                b = [0.0, 0.0, 0.0]
                other = [x for x in range(3) if x != axis]
                a[other[0]] = b[other[0]] = (i - 1) * step
                a[other[1]] = b[other[1]] = (j - 1) * step
                a[axis], b[axis] = -step, step
                lines.append((a, b, 0.004))
    return na, cl, lines


def _salt_parts(spread: float = 1.0) -> dict:
    na, cl, lines = _salt_layout(spread)
    return {"sodium": atoms_mesh(na, [RADIUS["Na"]] * len(na)), "chloride": atoms_mesh(cl, [RADIUS["Cl"]] * len(cl)),
            "lattice": bonds_mesh(lines)}


def _salt_scene(t: float) -> Scene:
    spread = 1.0 + 0.45 * (0.5 - 0.5 * math.cos(TAU * t / 8.0))
    return Scene(geometry=_salt_parts(spread),
                 caption="Opening the lattice: each sodium ion has six chloride neighbours, each chloride six sodium.")


SALT = LabModel(
    id="salt", name="Salt Crystal (NaCl)", subject="chemistry",
    blurb="A giant ionic lattice of sodium and chloride ions",
    make=_salt_parts, animation=_salt_scene, view=(0.55, 0.45, 1.0),
    structures=(
        Structure("sodium", "Sodium ions (Na+)", CPK["Na"], "Positive ions",
                  "Sodium atoms that have each lost one electron: small positive ions, each surrounded by six "
                  "chloride ions."),
        Structure("chloride", "Chloride ions (Cl-)", CPK["Cl"], "Negative ions",
                  "Chlorine atoms that have each gained one electron: larger negative ions, each surrounded by six "
                  "sodium ions."),
        Structure("lattice", "Ionic bonds", (150, 154, 164), "Electrostatic attraction",
                  "Opposite charges attract in every direction, holding the ions in a cube-shaped lattice: why salt "
                  "is hard, melts only at 801 °C and forms cubic crystals."),
    ),
)


def _diamond_points():
    a = 0.27
    basis = [(0, 0, 0), (0, .5, .5), (.5, 0, .5), (.5, .5, 0), (.25, .25, .25), (.25, .75, .75), (.75, .25, .75),
             (.75, .75, .25)]
    pts = []
    for i in range(-1, 2):
        for j in range(-1, 2):
            for k in range(-1, 2):
                for b in basis:
                    p = np.array([i + b[0], j + b[1], k + b[2]]) * a
                    if np.all(np.abs(p - a * 0.375) <= a * 0.95):
                        pts.append(p - a * 0.375)
    pts = np.array(pts)
    bond = a * math.sqrt(3) / 4
    pairs = [(i, j) for i in range(len(pts)) for j in range(i + 1, len(pts))
             if abs(np.linalg.norm(pts[i] - pts[j]) - bond) < 1e-6]
    return pts, pairs


def _diamond_parts() -> dict:
    pts, pairs = _diamond_points()
    return {"carbon": atoms_mesh(pts, [0.034] * len(pts)),
            "bonds": bonds_mesh([(pts[i], pts[j], 0.011) for i, j in pairs])}


DIAMOND = LabModel(
    id="diamond", name="Diamond", subject="chemistry",
    blurb="Carbon atoms each bonded to four others: a rigid giant network",
    make=_diamond_parts, animation=lambda t: Scene(poses={p: sh.rotate((0, 1, 0), TAU * t / 16.0)
                                                          for p in ("carbon", "bonds")}),
    view=(0.4, 0.35, 1.05),
    structures=(
        Structure("carbon", "Carbon atoms", CPK["C"], "Element C",
                  "Every carbon atom uses all four of its outer electrons in bonds to four other carbons."),
        Structure("bonds", "Covalent bonds", (170, 172, 180), "A tetrahedral network",
                  "Strong covalent bonds in all directions, 109.5° apart: diamond is the hardest natural "
                  "material and conducts no electricity (no free electrons)."),
    ),
)


def _graphite_sheet(y: float, shift: float):
    """A honeycomb: lattice vectors a(3/2, +-sqrt(3)/2), two atoms a cell, in the x-z plane at height y."""
    a = 0.075                                            # the C-C bond, model units
    a1, a2 = np.array([1.5 * a, math.sqrt(3) / 2 * a]), np.array([1.5 * a, -math.sqrt(3) / 2 * a])
    pts = []
    for i in range(-8, 9):
        for j in range(-8, 9):
            for b in (np.zeros(2), np.array([a, 0.0])):
                p = i * a1 + j * a2 + b
                pts.append((p[0] + shift, y, p[1]))
    pts = np.array(pts)
    keep = (np.abs(pts[:, 0] - shift) <= 0.42) & (np.abs(pts[:, 2]) <= 0.3)
    pts = pts[keep]
    pairs = [(i, j) for i in range(len(pts)) for j in range(i + 1, len(pts))
             if abs(np.linalg.norm(pts[i] - pts[j]) - a) < 0.012]
    return pts, pairs


def _graphite_layer(y: float, shift: float = 0.0):
    pts, pairs = _graphite_sheet(y, shift)
    return sh.merge(atoms_mesh(pts, [0.02] * len(pts)), bonds_mesh([(pts[i], pts[j], 0.008) for i, j in pairs]))


def _graphite_parts() -> dict:
    return {"top_layer": _graphite_layer(0.2), "middle_layer": _graphite_layer(0.0, 0.0375),
            "bottom_layer": _graphite_layer(-0.2)}


GRAPHITE = LabModel(
    id="graphite", name="Graphite", subject="chemistry",
    blurb="Sheets of hexagons that slide over each other",
    make=_graphite_parts,
    animation=lambda t: Scene(poses={"top_layer": sh.translate(0.07 * math.sin(TAU * t / 5.0), 0, 0)},
                              caption="Only weak forces hold the sheets together, so they slide: graphite is soft "
                                      "and slippery (pencil 'lead', lubricants)."),
    view=(0.35, 0.4, 1.0),
    structures=(
        Structure("top_layer", "A sheet sliding", (90, 92, 104), "One layer of carbon",
                  "Each carbon bonds to three others in a flat sheet of hexagons; the fourth electron is free to "
                  "move along the sheet, so graphite conducts electricity."),
        Structure("middle_layer", "Middle sheet", (70, 72, 80), "One layer of carbon",
                  "The sheets are 0.335 nm apart, held only by weak forces between layers, not by bonds."),
        Structure("bottom_layer", "Bottom sheet", (56, 58, 66), "One layer of carbon",
                  "One sheet on its own is graphene: one atom thick and very strong."),
    ),
)

# -- DNA -------------------------------------------------------------------------------------------------------------

SEQUENCE = "ATGCGTACCTAGGCATTCGA"
PAIR = {"A": "T", "T": "A", "G": "C", "C": "G"}
HELIX_R, RISE, PER_TURN, OFFSET = 0.17, 0.05, 10, math.radians(150)


def _dna_parts() -> dict:
    n = len(SEQUENCE)
    ys = (np.arange(n) - (n - 1) / 2) * RISE
    path = lambda off: [(HELIX_R * math.cos(TAU * k / PER_TURN + off), y, HELIX_R * math.sin(TAU * k / PER_TURN + off))
                        for k, y in enumerate(ys)]                                                  # noqa: E731
    fine = lambda off: [(HELIX_R * math.cos(TAU * u / PER_TURN + off), (u - (n - 1) / 2) * RISE,
                         HELIX_R * math.sin(TAU * u / PER_TURN + off)) for u in np.linspace(0, n - 1, n * 8)]  # noqa
    one, two = path(0.0), path(OFFSET)
    at, gc = [], []
    for k, base in enumerate(SEQUENCE):
        a, b = np.array(one[k]), np.array(two[k])
        mid = (a + b) / 2
        (at if base in "AT" else gc).append((a, mid, 0.012))
        (at if base in "AT" else gc).append((mid, b, 0.012))
    return {"backbone_1": sh.merge(sh.tube(fine(0.0), 0.016, 10), atoms_mesh(one, [0.024] * n)),
            "backbone_2": sh.merge(sh.tube(fine(OFFSET), 0.016, 10), atoms_mesh(two, [0.024] * n)),
            "at_pairs": bonds_mesh(at), "gc_pairs": bonds_mesh(gc)}


DNA = LabModel(
    id="dna", name="DNA Double Helix", subject="chemistry",
    blurb="The molecule of heredity: two strands and their base pairs",
    make=_dna_parts,
    animation=lambda t: Scene(poses={p: sh.rotate((0, 1, 0), TAU * t / 10.0)
                                     for p in ("backbone_1", "backbone_2", "at_pairs", "gc_pairs")},
                              caption="A pairs with T, G with C: each strand is the template for the other, which is "
                                      "how DNA is copied."),
    view=(0.0, 0.15, 0.9),
    structures=(
        Structure("backbone_1", "Sugar-phosphate backbone", (232, 150, 60), "Strand 1",
                  "Alternating sugar (deoxyribose) and phosphate groups, joined by strong covalent bonds; the bases "
                  "hang from the sugars."),
        Structure("backbone_2", "Second strand", (70, 150, 220), "Strand 2, the other way",
                  "Runs in the opposite direction to the first (antiparallel). The two twist round each other: a "
                  "full turn every 10 base pairs, 3.4 nm."),
        Structure("at_pairs", "A-T base pairs", (226, 90, 90), "Adenine with thymine",
                  "Adenine always pairs with thymine, joined by two hydrogen bonds."),
        Structure("gc_pairs", "G-C base pairs", (90, 186, 110), "Guanine with cytosine",
                  "Guanine always pairs with cytosine, joined by three hydrogen bonds: G-C pairs hold a little "
                  "tighter."),
    ),
)

MODELS = tuple(_molecule_model(m) for m in MOLECULES) + (SALT, DIAMOND, GRAPHITE, DNA)
