"""Virtual Lab's 3D view (brain.md D104; the user's choice "OpenGL, new library": moderngl, MIT, free). Drawn
offscreen into a picture that the app lays into the projector's image, as every Invisible Canvas screen is drawn; the
projector's window, the calibration and the camera are not touched.

- A model is named parts, each its points (in a unit box, the view's axes), normals and triangles (`build`).
- The view: turned (`yaw`, `pitch`, radians), zoomed (`zoom`), a gentle perspective; two lights and a soft shine.
- `render(colours, selected, see_through)`: the parts in their colours; with one selected, it stays as it is and
  the others fade towards the background; `see_through` parts (the chambers' walls) drawn faint and transparent,
  after the others, so the valves inside show. Anti-aliased (`SAMPLES`).
- `pick(x, y)`: the part under a point of the picture: every part drawn once in its own colour (no light, no
  smoothing) and that pixel read.
- `centre_of(part)`: where a part's middle is in the picture (its name's place).
- The picture is made again only when something changed (`render` caches its last one)."""

from __future__ import annotations

import numpy as np

SAMPLES = 4
FOV_DEG = 28.0
BACKGROUND = (246, 247, 249)       # RGB: Invisible Canvas's light screen (style.LIGHT.bg)
FADE = 0.62                        # a part not selected: this much towards the background (0.72 vanished on the
                                   # wall, live 2026-11-19)
GLASS = 0.22                       # a see-through wall's opacity
ZOOMS = (0.7, 3.0)

VERTEX = """#version 330
uniform mat4 mvp; uniform mat4 model; in vec3 pos; in vec3 nrm; out vec3 n;
void main(){ n = mat3(model) * nrm; gl_Position = mvp * vec4(pos, 1.0); }"""
FRAGMENT = """#version 330
uniform vec3 colour; uniform vec3 back; uniform float fade; uniform float alpha; uniform float flat_;
in vec3 n; out vec4 f;
void main(){
  if (flat_ > 0.5) { f = vec4(colour, 1.0); return; }
  vec3 N = normalize(n); if (!gl_FrontFacing) N = -N;
  vec3 L = normalize(vec3(-0.4, 0.6, 0.7)); vec3 L2 = normalize(vec3(0.6, -0.2, 0.5));
  vec3 H = normalize(L + vec3(0.0, 0.0, 1.0));
  float d = max(dot(N, L), 0.0); float d2 = max(dot(N, L2), 0.0); float s = pow(max(dot(N, H), 0.0), 32.0);
  vec3 c = colour * (0.42 + 0.55 * d + 0.25 * d2) + vec3(0.28) * s;
  f = vec4(mix(c, back, fade), alpha);
}"""


def perspective(fov_deg: float, aspect: float, near: float, far: float) -> np.ndarray:
    t = 1.0 / np.tan(np.deg2rad(fov_deg) / 2)
    return np.array([[t / aspect, 0, 0, 0], [0, t, 0, 0],
                     [0, 0, (far + near) / (near - far), 2 * far * near / (near - far)], [0, 0, -1, 0]], np.float32)


def rotation(yaw: float, pitch: float) -> np.ndarray:
    cy, sy, cp, sp = np.cos(yaw), np.sin(yaw), np.cos(pitch), np.sin(pitch)
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], np.float32)
    rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]], np.float32)
    return rx @ ry


class Renderer:
    def __init__(self, parts: dict, size: tuple[int, int], ctx=None):
        """`parts`: {id: (points (n, 3), normals (n, 3), triangles (m, 3))}; `size`: the picture (w, h) px."""
        import moderngl
        self.moderngl = moderngl
        self.ctx = ctx or moderngl.create_standalone_context()
        self.size = (int(size[0]), int(size[1]))
        w, h = self.size
        self.prog = self.ctx.program(vertex_shader=VERTEX, fragment_shader=FRAGMENT)
        samples = min(SAMPLES, self.ctx.max_samples)
        self.fbo = self.ctx.framebuffer(color_attachments=[self.ctx.renderbuffer((w, h), samples=samples)],
                                        depth_attachment=self.ctx.depth_renderbuffer((w, h), samples=samples))
        self.out = self.ctx.framebuffer(color_attachments=[self.ctx.renderbuffer((w, h))])
        self.ids = self.ctx.framebuffer(color_attachments=[self.ctx.renderbuffer((w, h))],
                                        depth_attachment=self.ctx.depth_renderbuffer((w, h)))
        self.parts, self.vaos, self.centres = list(parts), {}, {}
        for pid, (v, n, f) in parts.items():
            data = np.hstack([np.asarray(v, np.float32), np.asarray(n, np.float32)]).astype("f4")
            vbo = self.ctx.buffer(data.tobytes())
            ibo = self.ctx.buffer(np.asarray(f, np.int32).astype("i4").tobytes())
            self.vaos[pid] = self.ctx.vertex_array(self.prog, [(vbo, "3f 3f", "pos", "nrm")], ibo)
            used = np.asarray(v, np.float32)[np.unique(np.asarray(f))]
            self.centres[pid] = used.mean(axis=0)
        self.yaw, self.pitch, self.zoom = 0.0, 0.0, 1.0
        self._key, self._picture = None, None
        self.renders = 0

    # -- the view ----------------------------------------------------------------------------------------------

    def turn(self, dyaw: float, dpitch: float) -> None:
        self.yaw = (self.yaw + dyaw) % (2 * np.pi)
        self.pitch = float(np.clip(self.pitch + dpitch, -1.35, 1.35))

    def zoom_by(self, factor: float) -> None:
        self.zoom = float(np.clip(self.zoom * factor, *ZOOMS))

    def reset(self) -> None:
        self.yaw, self.pitch, self.zoom = 0.0, 0.0, 1.0

    def matrices(self) -> tuple[np.ndarray, np.ndarray]:
        w, h = self.size
        model = np.eye(4, dtype=np.float32)
        model[:3, :3] = rotation(self.yaw, self.pitch) * self.zoom
        view = np.eye(4, dtype=np.float32)
        view[2, 3] = -2.4                                  # the camera 2.4 units in front of the model
        return perspective(FOV_DEG, w / h, 0.1, 10.0) @ view @ model, model

    def _use(self, mvp: np.ndarray, model: np.ndarray) -> None:
        self.prog["mvp"].write(mvp.T.copy().tobytes())
        self.prog["model"].write(model.T.copy().tobytes())
        self.prog["back"].value = tuple(c / 255 for c in BACKGROUND)

    # -- drawing -----------------------------------------------------------------------------------------------

    def render(self, colours: dict, selected: str | None = None, see_through: frozenset = frozenset()) -> np.ndarray:
        """The picture (BGR, size); the same one again while nothing changed."""
        key = (round(self.yaw, 5), round(self.pitch, 5), round(self.zoom, 5), selected, frozenset(see_through),
               tuple(sorted(colours.items())))
        if key == self._key and self._picture is not None:
            return self._picture
        mgl = self.moderngl
        mvp, model = self.matrices()
        self.fbo.use()
        self.ctx.enable(mgl.DEPTH_TEST)
        self.ctx.disable(mgl.BLEND)
        self.ctx.clear(*(c / 255 for c in BACKGROUND), 1.0)
        self._use(mvp, model)
        self.prog["flat_"].value = 0.0
        solid = [p for p in self.parts if p not in see_through]
        glass = [p for p in self.parts if p in see_through]
        for pid in solid:
            self.prog["colour"].value = tuple(c / 255 for c in colours.get(pid, (180, 180, 180)))
            self.prog["fade"].value = FADE if selected is not None and pid != selected else 0.0
            self.prog["alpha"].value = 1.0
            self.vaos[pid].render()
        if glass:                                          # the walls last, faint, not hiding what is inside
            self.ctx.enable(mgl.BLEND)
            self.ctx.blend_func = mgl.SRC_ALPHA, mgl.ONE_MINUS_SRC_ALPHA
            self.ctx.depth_mask = False
            for pid in glass:
                self.prog["colour"].value = tuple(c / 255 for c in colours.get(pid, (180, 180, 180)))
                self.prog["fade"].value = 0.35 if selected is not None and pid != selected else 0.0
                self.prog["alpha"].value = 0.85 if pid == selected else GLASS
                self.vaos[pid].render()
            self.ctx.depth_mask = True
            self.ctx.disable(mgl.BLEND)
        self.ctx.copy_framebuffer(self.out, self.fbo)
        w, h = self.size
        img = np.frombuffer(self.out.read(components=3), np.uint8).reshape(h, w, 3)[::-1, :, ::-1]
        self._key, self._picture = key, np.ascontiguousarray(img)
        self.renders += 1
        return self._picture

    def id_image(self, see_through: frozenset = frozenset()) -> np.ndarray:
        """Which part each pixel shows (0: the background, k + 1: the k-th part); drawn once per view and kept.
        See-through walls are left out, so what is inside them is found."""
        key = (round(self.yaw, 5), round(self.pitch, 5), round(self.zoom, 5), frozenset(see_through))
        if getattr(self, "_ids_key", None) == key:
            return self._ids
        mgl = self.moderngl
        mvp, model = self.matrices()
        self.ids.use()
        self.ctx.enable(mgl.DEPTH_TEST)
        self.ctx.disable(mgl.BLEND)
        self.ctx.clear(0.0, 0.0, 0.0, 1.0)
        self._use(mvp, model)
        self.prog["flat_"].value = 1.0
        self.prog["fade"].value, self.prog["alpha"].value = 0.0, 1.0
        for k, pid in enumerate(self.parts):
            if pid in see_through:
                continue
            n = k + 1
            self.prog["colour"].value = ((n & 255) / 255, ((n >> 8) & 255) / 255, 0.0)
            self.vaos[pid].render()
        self.prog["flat_"].value = 0.0
        w, h = self.size
        raw = np.frombuffer(self.ids.read(components=3), np.uint8).reshape(h, w, 3)[::-1]
        self._ids = raw[:, :, 0].astype(np.int32) + (raw[:, :, 1].astype(np.int32) << 8)
        self._ids_key = key
        return self._ids

    def pick(self, x: float, y: float, see_through: frozenset = frozenset()) -> str | None:
        """The part under (x, y) of the picture, or None (the background)."""
        w, h = self.size
        xi, yi = int(round(x)), int(round(y))
        if not (0 <= xi < w and 0 <= yi < h):
            return None
        n = int(self.id_image(see_through)[yi, xi])
        return self.parts[n - 1] if 0 < n <= len(self.parts) else None

    def centre_of(self, pid: str, see_through: frozenset = frozenset()) -> tuple[float, float] | None:
        """Where to point at a part: its visible pixel nearest the middle of what shows of it (a curved part's
        middle can be in the air: live, the aortic arch's lay over the vena cava); None when none of it shows."""
        if pid not in self.parts:
            return None
        ids = self.id_image(see_through - {pid})
        ys, xs = np.nonzero(ids == self.parts.index(pid) + 1)
        if not len(xs):
            return None
        mx, my = xs.mean(), ys.mean()
        k = int(np.argmin((xs - mx) ** 2 + (ys - my) ** 2))
        return float(xs[k]), float(ys[k])

    def release(self) -> None:
        for vao in self.vaos.values():
            vao.release()
        for fb in (self.fbo, self.out, self.ids):
            fb.release()
        self.prog.release()


def load_parts(path) -> dict:
    """A built model file (`build`): {id: (points, normals, triangles)}, in the file's order."""
    data = np.load(path)
    ids = [k[:-2] for k in data.files if k.endswith("_v")]
    return {pid: (data[f"{pid}_v"], data[f"{pid}_n"].astype(np.float32), data[f"{pid}_f"]) for pid in ids}
