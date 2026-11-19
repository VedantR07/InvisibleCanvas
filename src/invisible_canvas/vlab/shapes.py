"""Meshes for Virtual Lab's models made in code (brain.md D105): points, normals and triangles (the renderer's part
format), each shape centred where it is asked, in the model's unit-box space (x right, y up, z towards the viewer).

`sphere`, `cylinder` (a tube with caps, between two points), `cone`, `arrow` (D106), `torus`, `box`, `tube` (round,
along a path),
`ring` (a flat annulus, for orbits), `gear` (a spur gear: its teeth extruded), `polygon` (a flat face, both sides),
`merge` (one part of several meshes), `transform` (a 4x4 matrix on a mesh). Smooth normals where a surface is smooth,
flat ones on caps and faces."""

from __future__ import annotations

import numpy as np

Mesh = tuple  # (points (n, 3) float32, normals (n, 3) float32, triangles (m, 3) int32)


def _mesh(v, n, f) -> Mesh:
    """Every triangle wound to face the way its normals point (OpenGL's front, anticlockwise): the renderer turns a
    back face's normal round, so a triangle wound the other way was lit on the wrong side (live: the sphere's
    inside-out triangles lit Earth on the side away from the Sun; a test caught it)."""
    v, n = np.asarray(v, np.float32), np.asarray(n, np.float32)
    f = np.array(f, np.int32).reshape(-1, 3)
    if len(f):
        tri = v[f]
        facing = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        flip = (facing * n[f].sum(axis=1)).sum(axis=1) < 0
        f[flip] = f[flip][:, ::-1]
    return v, n, f


def merge(*meshes: Mesh) -> Mesh:
    vs, ns, fs, off = [], [], [], 0
    for v, n, f in meshes:
        vs.append(v)
        ns.append(n)
        fs.append(np.asarray(f) + off)
        off += len(v)
    return _mesh(np.vstack(vs), np.vstack(ns), np.vstack(fs))


def transform(mesh: Mesh, m: np.ndarray) -> Mesh:
    v, n, f = mesh
    m = np.asarray(m, np.float32)
    v2 = v @ m[:3, :3].T + m[:3, 3]
    nm = np.linalg.inv(m[:3, :3]).T
    n2 = n @ nm.T
    n2 /= np.maximum(np.linalg.norm(n2, axis=1, keepdims=True), 1e-9)
    if np.linalg.det(m[:3, :3]) < 0:                      # a mirror: keep the triangles facing out
        f = f[:, ::-1]
    return _mesh(v2, n2, f)


def translate(x: float, y: float, z: float) -> np.ndarray:
    m = np.eye(4, dtype=np.float32)
    m[:3, 3] = (x, y, z)
    return m


def rotate(axis, angle: float) -> np.ndarray:
    """Rodrigues: a turn of `angle` (radians) about `axis` (through the origin)."""
    a = np.asarray(axis, np.float64)
    a = a / max(np.linalg.norm(a), 1e-12)
    c, s = np.cos(angle), np.sin(angle)
    x, y, z = a
    r = np.array([[c + x * x * (1 - c), x * y * (1 - c) - z * s, x * z * (1 - c) + y * s],
                  [y * x * (1 - c) + z * s, c + y * y * (1 - c), y * z * (1 - c) - x * s],
                  [z * x * (1 - c) - y * s, z * y * (1 - c) + x * s, c + z * z * (1 - c)]])
    m = np.eye(4, dtype=np.float32)
    m[:3, :3] = r
    return m


def scale(sx: float, sy: float | None = None, sz: float | None = None) -> np.ndarray:
    m = np.eye(4, dtype=np.float32)
    m[0, 0], m[1, 1], m[2, 2] = sx, sx if sy is None else sy, sx if sz is None else sz
    return m


def about(m: np.ndarray, point) -> np.ndarray:
    """`m` applied about `point` instead of the origin."""
    p = np.asarray(point, np.float32)
    return translate(*p) @ m @ translate(*(-p))


def sphere(centre=(0, 0, 0), r: float = 0.1, rings: int = 24, segments: int = 36) -> Mesh:
    th = np.linspace(0, np.pi, rings + 1)
    ph = np.linspace(0, 2 * np.pi, segments + 1)
    t, p = np.meshgrid(th, ph, indexing="ij")
    n = np.stack([np.sin(t) * np.cos(p), np.cos(t), np.sin(t) * np.sin(p)], axis=-1).reshape(-1, 3)
    v = n * r + np.asarray(centre, np.float32)
    rows = np.arange(rings)
    return _mesh(v, n, _grid(rows, rows + 1, segments, segments + 1))


def _grid(rows, next_rows, cols: int, width: int) -> np.ndarray:
    """Two triangles per grid cell, cell by cell (row by row), as the loops before it made them (D106: numpy, the
    same order: Earth's layers cut the sphere by its triangles' order)."""
    i, i2 = np.asarray(rows)[:, None], np.asarray(next_rows)[:, None]
    j = np.arange(cols)[None, :]
    a, c = i * width + j, i2 * width + j
    b, e = a + 1, c + 1
    return np.stack([np.stack([a, c, b], -1), np.stack([b, c, e], -1)], axis=2).reshape(-1, 3)


def _frame(direction):
    d = np.asarray(direction, np.float64)
    d = d / max(np.linalg.norm(d), 1e-12)
    helper = np.array([0, 1, 0]) if abs(d[1]) < 0.9 else np.array([1, 0, 0])
    u = np.cross(d, helper)
    u /= np.linalg.norm(u)
    return d, u, np.cross(d, u)


def _disc(centre, normal, r, segments, u, w) -> Mesh:
    ang = np.linspace(0, 2 * np.pi, segments, endpoint=False)
    rim = np.asarray(centre) + r * (np.cos(ang)[:, None] * u + np.sin(ang)[:, None] * w)
    v = np.vstack([centre, rim])
    n = np.tile(normal, (segments + 1, 1))
    f = [(0, 1 + k, 1 + (k + 1) % segments) for k in range(segments)]
    mesh = _mesh(v, n, f)
    tri = mesh[0][mesh[2]]                                 # the winding facing the normal
    if np.dot(np.cross(tri[0, 1] - tri[0, 0], tri[0, 2] - tri[0, 0]), normal) < 0:
        mesh = (mesh[0], mesh[1], mesh[2][:, ::-1])
    return mesh


def cylinder(a, b, r: float, segments: int = 32, caps: bool = True, r2: float | None = None) -> Mesh:
    """A round tube from point `a` to point `b` (radius `r`, `r2` at `b`: a cone's frustum), with flat caps."""
    a, b = np.asarray(a, np.float64), np.asarray(b, np.float64)
    r2 = r if r2 is None else r2
    d, u, w = _frame(b - a)
    ang = np.linspace(0, 2 * np.pi, segments + 1)
    ring = np.cos(ang)[:, None] * u + np.sin(ang)[:, None] * w
    slope = (r - r2) / max(np.linalg.norm(b - a), 1e-9)
    normal = ring + slope * d
    normal /= np.linalg.norm(normal, axis=1, keepdims=True)
    v = np.vstack([a + r * ring, b + r2 * ring])
    n = np.vstack([normal, normal])
    s1 = segments + 1
    f = []
    for k in range(segments):
        f += [(k, k + 1, s1 + k), (k + 1, s1 + k + 1, s1 + k)]
    side = _mesh(v, n, f)
    if np.dot(np.cross(v[f[0][1]] - v[f[0][0]], v[f[0][2]] - v[f[0][0]]), normal[0]) < 0:
        side = (side[0], side[1], side[2][:, ::-1])
    if not caps:
        return side
    parts = [side, _disc(a, -d, r, segments, u, w)]
    if r2 > 1e-6:
        parts.append(_disc(b, d, r2, segments, u, w))
    return merge(*parts)


def cone(base, tip, r: float, segments: int = 36) -> Mesh:
    return cylinder(base, tip, r, segments, caps=True, r2=0.0)


def arrow(start, end, r: float = 0.007, head: float | None = None, segments: int = 16) -> Mesh:
    """A shaft and a cone head from `start` to `end` (D106: forces and velocities); the head at most 40 % of a short
    arrow; nothing to see (a speck at `start`) for a zero-length one."""
    a, b = np.asarray(start, np.float64), np.asarray(end, np.float64)
    length = float(np.linalg.norm(b - a))
    if length < 1e-6:
        return sphere(a, r * 0.5, 6, 8)
    head = min(head if head is not None else r * 5.5, 0.4 * length)
    d = (b - a) / length
    neck = b - d * head
    shaft = cylinder(a, neck, r, segments) if length - head > 1e-6 else sphere(a, r * 0.5, 6, 8)
    return merge(shaft, cone(neck, b, r * 2.6, segments))


def torus(centre=(0, 0, 0), axis=(0, 1, 0), r_big: float = 0.3, r_small: float = 0.02, segments: int = 72,
          sides: int = 12) -> Mesh:
    d, u, w = _frame(axis)
    t = np.linspace(0, 2 * np.pi, segments + 1)
    p = np.linspace(0, 2 * np.pi, sides + 1)
    T, Pp = np.meshgrid(t, p, indexing="ij")
    radial = np.cos(T)[..., None] * u + np.sin(T)[..., None] * w
    n = np.cos(Pp)[..., None] * radial + np.sin(Pp)[..., None] * d
    v = np.asarray(centre) + r_big * radial + r_small * n
    rows = np.arange(segments)
    f = _grid(rows, rows + 1, sides, sides + 1)[:, ::-1]      # (a, b, c), (b, e, c), as the loops made them
    mesh = _mesh(v.reshape(-1, 3), n.reshape(-1, 3), f)
    tri = mesh[0][mesh[2][0]]
    if np.dot(np.cross(tri[1] - tri[0], tri[2] - tri[0]), mesh[1][mesh[2][0][0]]) < 0:
        mesh = (mesh[0], mesh[1], mesh[2][:, ::-1])
    return mesh


def box(centre=(0, 0, 0), size=(0.1, 0.1, 0.1)) -> Mesh:
    c, s = np.asarray(centre, np.float32), np.asarray(size, np.float32) / 2
    faces = []
    for axis in range(3):
        for sign in (-1, 1):
            n = np.zeros(3)
            n[axis] = sign
            o1, o2 = [k for k in range(3) if k != axis]
            corners = []
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p = np.zeros(3)
                p[axis], p[o1], p[o2] = sign * s[axis], a * s[o1], b * s[o2]
                corners.append(c + p)
            corners = np.array(corners)
            f = [(0, 1, 2), (0, 2, 3)]
            if np.dot(np.cross(corners[1] - corners[0], corners[2] - corners[0]), n) < 0:
                f = [(0, 2, 1), (0, 3, 2)]
            faces.append(_mesh(corners, np.tile(n, (4, 1)), f))
    return merge(*faces)


def tube(path, r: float, sides: int = 12, closed: bool = False) -> Mesh:
    """A round tube along the points of `path` (a helix, an orbit)."""
    p = np.asarray(path, np.float64)
    m = len(p)
    tang = np.gradient(p, axis=0)
    if closed:
        tang = np.roll(p, -1, axis=0) - np.roll(p, 1, axis=0)
    tang /= np.maximum(np.linalg.norm(tang, axis=1, keepdims=True), 1e-12)
    _, u0, _ = _frame(tang[0])
    ux, uy, uz = (float(c) for c in u0)
    us = []
    for tx, ty, tz in tang.tolist():                      # parallel transport: no twisting (plain floats: D106,
        dot = ux * tx + uy * ty + uz * tz                 # a numpy call per point was most of a frame)
        ux, uy, uz = ux - dot * tx, uy - dot * ty, uz - dot * tz
        size = max((ux * ux + uy * uy + uz * uz) ** 0.5, 1e-12)
        ux, uy, uz = ux / size, uy / size, uz / size
        us.append((ux, uy, uz))
    us = np.array(us)
    ws = np.cross(tang, us)
    ang = np.linspace(0, 2 * np.pi, sides + 1)
    n = np.cos(ang)[None, :, None] * np.array(us)[:, None, :] + np.sin(ang)[None, :, None] * np.array(ws)[:, None, :]
    v = p[:, None, :] + r * n
    rows = np.arange((m if not closed else m + 1) - 1)
    mesh = _mesh(v.reshape(-1, 3), n.reshape(-1, 3), _grid(rows, (rows + 1) % m, sides, sides + 1))
    tri = mesh[0][mesh[2][0]]
    if np.dot(np.cross(tri[1] - tri[0], tri[2] - tri[0]), mesh[1][mesh[2][0][0]]) < 0:
        mesh = (mesh[0], mesh[1], mesh[2][:, ::-1])
    return mesh


def ring(centre=(0, 0, 0), axis=(0, 1, 0), r_in: float = 0.2, r_out: float = 0.25, segments: int = 96) -> Mesh:
    """A flat annulus, both sides (an orbit's band, Saturn's rings)."""
    d, u, w = _frame(axis)
    t = np.linspace(0, 2 * np.pi, segments + 1)
    radial = np.cos(t)[:, None] * u + np.sin(t)[:, None] * w
    c = np.asarray(centre, np.float64)
    v = np.vstack([c + r_in * radial, c + r_out * radial])
    s1 = segments + 1
    f = []
    for k in range(segments):
        f += [(k, s1 + k, k + 1), (k + 1, s1 + k, s1 + k + 1)]
    top = _mesh(v, np.tile(d, (len(v), 1)), f)
    tri = top[0][top[2][0]]
    if np.dot(np.cross(tri[1] - tri[0], tri[2] - tri[0]), d) < 0:
        top = (top[0], top[1], top[2][:, ::-1])
    bottom = (top[0], -top[1], top[2][:, ::-1])
    return merge(top, bottom)


def polygon(points, normal=None) -> Mesh:
    """A flat convex face through `points` (in order), seen from both sides."""
    p = np.asarray(points, np.float64)
    if normal is None:
        normal = np.cross(p[1] - p[0], p[2] - p[0])
    normal = np.asarray(normal, np.float64)
    normal = normal / max(np.linalg.norm(normal), 1e-12)
    f = [(0, k, k + 1) for k in range(1, len(p) - 1)]
    front = _mesh(p, np.tile(normal, (len(p), 1)), f)
    tri = front[0][front[2][0]]
    if np.dot(np.cross(tri[1] - tri[0], tri[2] - tri[0]), normal) < 0:
        front = (front[0], front[1], front[2][:, ::-1])
    back = (front[0], -front[1], front[2][:, ::-1])
    return merge(front, back)


def extrude(outline, depth: float, centre_z: float = 0.0) -> Mesh:
    """A flat outline (x, y points, counter-clockwise, star-shaped about its centroid) made solid along z."""
    o = np.asarray(outline, np.float64)
    m = len(o)
    z0, z1 = centre_z - depth / 2, centre_z + depth / 2
    c = o.mean(axis=0)
    parts = []
    for z, sign in ((z1, 1), (z0, -1)):                   # the two faces: a fan from the centroid
        v = np.vstack([[c[0], c[1], z]] + [[x, y, z] for x, y in o])
        f = [(0, 1 + k, 1 + (k + 1) % m) for k in range(m)]
        mesh = _mesh(v, np.tile([0, 0, sign], (m + 1, 1)), f)
        if sign < 0:
            mesh = (mesh[0], mesh[1], mesh[2][:, ::-1])
        parts.append(mesh)
    for k in range(m):                                    # the sides
        a, b = o[k], o[(k + 1) % m]
        e = b - a
        n = np.array([e[1], -e[0], 0.0])
        n /= max(np.linalg.norm(n), 1e-12)
        v = [[a[0], a[1], z0], [b[0], b[1], z0], [b[0], b[1], z1], [a[0], a[1], z1]]
        parts.append(_mesh(v, np.tile(n, (4, 1)), [(0, 1, 2), (0, 2, 3)]))
    return merge(*parts)


def gear(teeth: int, r: float, depth: float, centre=(0, 0, 0), tooth: float | None = None) -> Mesh:
    """A spur gear in the x-y plane (its axle along z): `teeth` teeth, pitch radius `r`."""
    tooth = tooth if tooth is not None else 2.2 * r / teeth
    pts = []
    for k in range(teeth):
        a = 2 * np.pi * k / teeth
        step = 2 * np.pi / teeth
        for da, rr in ((0.0, r - tooth / 2), (0.18, r + tooth / 2), (0.38, r + tooth / 2), (0.56, r - tooth / 2)):
            ang = a + da * step
            pts.append((rr * np.cos(ang), rr * np.sin(ang)))
    mesh = extrude(pts, depth)
    return transform(mesh, translate(*centre))
