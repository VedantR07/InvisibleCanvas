"""The Human Heart for Virtual Lab, made from BodyParts3D (brain.md D104; the user's choice: "A real anatomical
model"). BodyParts3D (Database Center for Life Science) is a whole adult male body from scans, each part a mesh
(Wavefront OBJ, 99 % polygon reduction), licensed CC BY 4.0 (its licence page, 2025-02-27; its README still links
CC BY-SA 2.1 Japan: the credit is given either way, `catalog.HEART_CREDIT`).

`build_heart(zip, parts, out)`: the heart's 83 element meshes and the great vessels near it, grouped into the 15
structures of `catalog.HEART` (the most specific group first: a valve before its ventricle); the vessels kept only
inside a box around the heart (the arch of the aorta above it), cut flat where they leave it; centred, scaled to fit
a unit box and turned into the view's axes (x right, y up, z towards the viewer, facing the patient); smooth normals.
Saved as `heart.npz` (per structure `<id>_v`, `<id>_n`, `<id>_f`) with `CREDITS.txt` beside it.

`fetch(name, folder)`: the official files (the mesh archive is 62 MB from Japan: resumed when the connection drops;
live 2026-11-19 a plain download stopped at 50 MB and reported success)."""

from __future__ import annotations

import csv
import io
import urllib.error
import urllib.request
import zipfile
from collections import defaultdict
from pathlib import Path

import numpy as np

BASE = "https://dbarchive.biosciencedbc.jp/data/bodyparts3d/LATEST/"
ARCHIVE, PARTS = "partof_BP3D_4.0_obj_99.zip", "partof_element_parts.txt"
GROUPS = (                                  # (structure, BodyParts3D names), the most specific first
    ("aortic_valve", ("aortic valve",)), ("pulmonary_valve", ("pulmonary valve",)),
    ("mitral_valve", ("mitral valve",)), ("tricuspid_valve", ("tricuspid valve",)),
    ("coronary_arteries", ("right coronary artery", "left coronary artery", "trunk of right coronary artery",
                           "trunk of left coronary artery")),
    ("cardiac_veins", ("coronary sinus tree", "anterior cardiac venous tree", "great cardiac vein",
                       "middle cardiac vein", "small cardiac vein", "coronary sinus")),
    ("aorta", ("ascending aorta", "arch of aorta")),
    ("pulmonary_trunk", ("pulmonary trunk",)),
    ("superior_vena_cava", ("superior vena cava",)), ("inferior_vena_cava", ("inferior vena cava",)),
    ("pulmonary_veins", ("right superior pulmonary vein", "right inferior pulmonary vein",
                         "left superior pulmonary vein", "left inferior pulmonary vein")),
    ("right_atrium", ("right atrium",)), ("left_atrium", ("left atrium",)),
    ("right_ventricle", ("right ventricle",)), ("left_ventricle", ("left ventricle",)),
)
VESSELS = {"aorta", "pulmonary_trunk", "superior_vena_cava", "inferior_vena_cava", "pulmonary_veins"}
PAD = 0.08                                  # the vessels' box: the heart's, this much larger
ABOVE_MM, BELOW_MM = 45.0, 15.0             # ... and this far above (the arch) and below it
# BodyParts3D: x = the body's left (the superior vena cava at x < 0), y = towards the back (the right ventricle, in
# front, at the most negative y), z = up. The view: facing the patient (their left on the viewer's right).
TO_VIEW = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], np.float32)


def fetch(name: str, folder: Path, opener=urllib.request.urlopen, chunk: int = 1 << 20) -> Path:
    """An official file into `folder` (resumed from what is there, until it has the server's full length)."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    total = None
    for _ in range(20):
        have = path.stat().st_size if path.exists() else 0
        if total is not None and have >= total:
            return path
        req = urllib.request.Request(BASE + name, headers={"Range": f"bytes={have}-"} if have else {})
        try:
            with opener(req, timeout=60) as r:
                length = r.headers.get("Content-Range", "").rpartition("/")[2] or r.headers.get("Content-Length")
                total = int(length) if length and length.isdigit() else total
                with open(path, "ab" if have and getattr(r, "status", 206) == 206 else "wb") as out:
                    while True:
                        data = r.read(chunk)
                        if not data:
                            break
                        out.write(data)
        except urllib.error.HTTPError as e:
            if e.code == 416 and have:                   # asked for bytes past the end: it is all there
                return path
            continue
        except OSError:
            continue
        if total is None:
            return path
    if total is not None and path.stat().st_size < total:
        raise OSError(f"{name}: only {path.stat().st_size} of {total} bytes after 20 tries")
    return path


def _parts(parts_file: Path):
    by_name, rows = defaultdict(set), csv.reader(open(parts_file, encoding="utf-8"), delimiter="\t")
    next(rows, None)
    for row in rows:
        if len(row) >= 3:
            by_name[row[1]].add(row[2])
    return by_name


def _load(zf: zipfile.ZipFile, member: str) -> tuple[np.ndarray, np.ndarray]:
    verts, faces = [], []
    for line in io.TextIOWrapper(zf.open(member), encoding="utf-8", errors="replace"):
        if line.startswith("v "):
            verts.append([float(v) for v in line.split()[1:4]])
        elif line.startswith("f "):
            idx = [int(p.split("/")[0]) for p in line.split()[1:]]
            faces += [(idx[0] - 1, idx[k] - 1, idx[k + 1] - 1) for k in range(1, len(idx) - 1)]
    return np.array(verts, np.float32).reshape(-1, 3), np.array(faces, np.int32).reshape(-1, 3)


def clip_plane(v: np.ndarray, f: np.ndarray, axis: int, value: float, keep_above: bool):
    """Triangles cut by the plane (coordinate `axis` = `value`): the part on the kept side, a straight edge on the
    plane (live: pushing the outside points onto the box left a ragged fringe of long triangles)."""
    side = (v[:, axis] >= value) if keep_above else (v[:, axis] <= value)
    inside = side[f]
    keep = f[inside.all(axis=1)]
    cut = f[inside.any(axis=1) & ~inside.all(axis=1)]
    verts = [v]
    extra: list[list[float]] = []
    out = [keep]

    def point(a, b):                                    # where the edge a-b meets the plane (a new point)
        pa, pb = v[a], v[b]
        t = (value - pa[axis]) / (pb[axis] - pa[axis])
        extra.append(list(pa + (pb - pa) * t))
        return len(v) + len(extra) - 1

    new = []
    for tri in cut:
        ins = [k for k in range(3) if side[tri[k]]]
        if len(ins) == 1:                               # one corner in: a smaller triangle
            a = tri[ins[0]]
            b, c = tri[(ins[0] + 1) % 3], tri[(ins[0] + 2) % 3]
            new.append((a, point(a, b), point(a, c)))
        else:                                           # two corners in: a quadrilateral, two triangles
            out_k = next(k for k in range(3) if not side[tri[k]])
            a, b = tri[(out_k + 1) % 3], tri[(out_k + 2) % 3]
            o = tri[out_k]
            pa, pb = point(a, o), point(b, o)
            new += [(a, b, pb), (a, pb, pa)]
    if extra:
        verts.append(np.array(extra, np.float32))
    if new:
        out.append(np.array(new, np.int32))
    return np.vstack(verts).astype(np.float32), np.vstack(out).astype(np.int32)


def normals(v: np.ndarray, f: np.ndarray) -> np.ndarray:
    tri = v[f]
    fn = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    vn = np.zeros_like(v)
    for k in range(3):
        np.add.at(vn, f[:, k], fn)
    return (vn / np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-9)).astype(np.float32)


def assign(by_name) -> dict[str, list[str]]:
    """Structure -> its element files (each file in one structure only)."""
    heart = by_name.get("heart", set())
    out, used = {}, set()
    for sid, names in GROUPS:
        files = set().union(*(by_name.get(n, set()) for n in names))
        if sid not in VESSELS:
            files &= heart
        if sid == "pulmonary_veins":                       # outside the lungs only
            for n in list(by_name):
                if n.startswith("intrapulmonary part of"):
                    files -= by_name[n]
        files -= used
        out[sid] = sorted(files)
        used |= files
    return out


def build_heart(archive: Path, parts_file: Path, out: Path) -> dict:
    """Make `out` (heart.npz) and CREDITS.txt; returns what was made (triangles per structure)."""
    by_name = _parts(parts_file)
    groups = assign(by_name)
    zf = zipfile.ZipFile(archive)
    members = {Path(n).stem: n for n in zf.namelist() if n.lower().endswith(".obj")}
    heart_files = [f for f in sorted(by_name.get("heart", set())) if f in members]
    if not heart_files:
        raise ValueError("no heart meshes in this archive")
    hv = np.vstack([_load(zf, members[f])[0] for f in heart_files])
    lo, hi = hv.min(0), hv.max(0)
    blo, bhi = lo - (hi - lo) * PAD, hi + (hi - lo) * PAD
    blo[2], bhi[2] = lo[2] - BELOW_MM, hi[2] + ABOVE_MM
    raw: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for sid, files in groups.items():
        vs, fs, off = [], [], 0
        for fj in files:
            if fj not in members:
                continue
            v, f = _load(zf, members[fj])
            if sid in VESSELS:                              # cut where the vessel leaves the box, straight
                for axis in range(3):
                    v, f = clip_plane(v, f, axis, float(blo[axis]), True)
                    v, f = clip_plane(v, f, axis, float(bhi[axis]), False)
                if not len(f):
                    continue
            keep, inv = np.unique(f, return_inverse=True)  # only the points used
            vs.append(v[keep])
            fs.append(inv.reshape(-1, 3) + off)
            off += len(keep)
        if vs:
            raw[sid] = (np.vstack(vs), np.vstack(fs))
    _save(out, raw, made_by="the heart's parts grouped into 15 structures; the great vessels kept only near the heart")
    return {sid: int(len(f)) for sid, (_, f) in raw.items()}


def _save(out: Path, raw: dict, made_by: str) -> None:
    """Centred, scaled to a unit box, turned to face the patient, normals; the credit beside it."""
    allv = np.vstack([v for v, _ in raw.values()])
    centre = (allv.min(0) + allv.max(0)) / 2
    scale = 1.0 / float(np.max(allv.max(0) - allv.min(0)))
    arrays = {}
    for sid, (v, f) in raw.items():
        v = ((v - centre) * scale) @ TO_VIEW.T
        arrays[f"{sid}_v"] = v.astype(np.float32)
        arrays[f"{sid}_n"] = normals(v, f).astype(np.float16)
        arrays[f"{sid}_f"] = f.astype(np.int32)
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, **arrays)
    from .catalog import HEART_CREDIT
    credit = HEART_CREDIT.replace("Heart model", "Human body models (the heart, the brain, the lungs, the digestive "
                                                "and urinary systems, the eye, the skeleton)")
    (out.parent / "CREDITS.txt").write_text(
        f"{credit}.\nSource: {BASE}{ARCHIVE} (Release 4.0, PART-OF tree, 99 % polygon reduction).\n"
        "Licence: https://creativecommons.org/licenses/by/4.0/ (the database's licence page, 2025-02-27).\n"
        f"Changes (latest: {out.name}): {made_by}; centred, scaled and turned; normals added.\n", encoding="utf-8")


def _named(by_name, names) -> set:
    """The element files of BodyParts3D names; "re:..." matches every name containing that pattern."""
    import re
    files = set()
    for n in names:
        if n.startswith("re:"):
            pat = re.compile(n[3:])
            for name, fs in by_name.items():
                if pat.search(name):
                    files |= fs
        else:
            files |= by_name.get(n, set())
    return files


def build_organ(archive: Path, parts_file: Path, out: Path, within: tuple, groups: tuple,
                one_side: str | None = None) -> dict:
    """D105: an organ (system) as Virtual Lab's parts: the element files of the `within` names, grouped by `groups`
    ((part, names), the most specific first; names "*" = every element not grouped yet). Returns triangles per part;
    an element in no group is left out (none is, with a "*" group last). `one_side`: a part found on one side of the
    body only; every part is cut at the middle (left to right) and kept on that part's side (live 2026-11-19: the right
    eye's sclera, choroid, cornea and ligament meshes each have 12-54 stray points on the far side of the face, long
    stray triangles that made the model twice as wide)."""
    by_name = _parts(parts_file)
    pool = _named(by_name, within)
    zf = zipfile.ZipFile(archive)
    members = {Path(n).stem: n for n in zf.namelist() if n.lower().endswith(".obj")}
    pool &= set(members)
    if not pool:
        raise ValueError(f"no meshes for {', '.join(within)} in this archive")
    used: set = set()
    raw: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for sid, names in groups:
        files = (pool - used) if names == ("*",) else (_named(by_name, names) & pool) - used
        used |= files
        vs, fs, off = [], [], 0
        for fj in sorted(files):
            v, f = _load(zf, members[fj])
            if not len(f):
                continue
            keep, inv = np.unique(f, return_inverse=True)
            vs.append(v[keep])
            fs.append(inv.reshape(-1, 3) + off)
            off += len(keep)
        if vs and sid in raw:                               # the same part named twice: one part
            v0, f0 = raw[sid]
            vs, fs = [v0] + vs, [f0] + [f + len(v0) for f in fs]
        if vs:
            raw[sid] = (np.vstack(vs), np.vstack(fs))
    if one_side is not None and one_side in raw:
        allv = np.vstack([v for v, _ in raw.values()])
        middle = float(allv[:, 0].min() + allv[:, 0].max()) / 2
        above = float(raw[one_side][0][:, 0].mean()) > middle
        for sid in list(raw):
            v, f = clip_plane(*raw[sid], 0, middle, above)
            keep, inv = np.unique(f, return_inverse=True)
            if len(f):
                raw[sid] = (v[keep], inv.reshape(-1, 3).astype(np.int32))
            else:
                del raw[sid]
    _save(out, raw, made_by=f"{len(raw)} parts grouped from {len(used)} BodyParts3D meshes"
                            + (" (one side only)" if one_side else ""))
    return {sid: int(len(f)) for sid, (_, f) in raw.items()}
