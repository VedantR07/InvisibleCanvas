"""Virtual Lab's screens and what the hand does there (brain.md D104). Pure: no camera, no window; `tools/vlab.py`
runs it inside the home screen's loop (or alone), with the home screen's hand cursor and light.

- Its home: the title, the user's line ("Explore 3D models, perform virtual experiments, and learn with AI."), the
  subjects and their models as cards (a picture of the model rendered here). Only installed models are offered; a
  missing one says how to install it, a missing OpenGL says so: nothing that does not work is shown as working.
- A model (the Human Heart): the 3D view at the left, the parts panel at the right (the selected part's card, then
  every part by name), the view's tools under it (zoom out, zoom in, reset, see inside). HOME (back to the home
  screen) and SUBJECTS (back to Virtual Lab's home) at the top right.
- The hand: hold the cursor on a button or a part's name (`toolbar.DWELL_S`, as every Invisible Canvas button): pressed
  once, then the cursor leaves it before it can be pressed again. On the model: two fingers apart (a V, D90) drag it
  round (left / right turns it, up / down tips it); hold one finger still on a part (`SELECT_HOLD_S` within
  `SELECT_RADIUS`) to select it, on the background to clear the selection; the part under a still finger is named.
- Drawn in the light palette whatever the theme (the projection is the hand's light, D34). The bars and panels are
  drawn once per state; the model is rendered only when the view changes (`renderer`)."""

from __future__ import annotations

import math

import cv2
import numpy as np

from .. import style
from ..canvas import app_icons, toolbar
from ..canvas import text as typeset
from ..learning.layout import Rect
from . import catalog

UI, SEMI, BOLD, ICON = "segoeui.ttf", "seguisb.ttf", "segoeuib.ttf", "SegoeIcons.ttf"
P = style.LIGHT
TITLE = "Virtual Lab"
TAGLINE = "Explore 3D models, perform virtual experiments, and learn with AI."
TOP = 64
VIEW = Rect(16, TOP + 12, 864, 568)                 # the 3D view (projector px)
TOOLS_Y = VIEW.bottom + 10
PANEL = Rect(896, TOP + 12, 368, 632)
CARD_H = 220                                         # the selected part's card in the panel
ROW_H, ROW_GAP = 36, 6                               # the parts' names: 8 rows of 2 inside the panel
SELECT_HOLD_S = 0.8                                  # one finger still on the model: select what is under it
SELECT_RADIUS = 16.0
REARM_PX = 40.0
TURN_RAD_PER_PX = 0.008
DEAD_PX = 6.0
HOVER_EVERY_S = 0.15
ZOOM_STEP = 1.25
CURSOR_RADIUS = 38
GLYPH = {"home": "", "back": "", "zoom_in": "", "zoom_out": "", "reset": "",
         "inside": "", "open": ""}
KIND = {"chamber": "Chamber", "vessel": "Great vessel", "valve": "Valve", "coronary": "The heart's own vessels"}


class Target:
    def __init__(self, name: str, rect: Rect, label: str = "", glyph: str = ""):
        self.name, self.rect, self.label, self.glyph = name, rect, label, glyph

    def contains(self, p) -> bool:
        return p is not None and self.rect.contains(p)


class ViewHand:
    """The hand on the model: a V drags it round; one finger held still selects."""

    def __init__(self):
        self.anchor, self.since, self.fired_at, self.v = None, 0.0, None, None

    def update(self, t: float, p, two: bool) -> tuple[list[tuple], float]:
        """(what to do: ("turn", dx, dy) | ("select", x, y), the hold's progress 0..1)."""
        if p is None:
            self.anchor, self.v, self.fired_at = None, None, None
            return [], 0.0
        x, y = float(p[0]), float(p[1])
        if two:
            self.anchor = None
            if self.v is None:
                self.v = {"x": x, "y": y, "moving": False}
                return [], 0.0
            dx, dy = x - self.v["x"], y - self.v["y"]
            if not self.v["moving"] and math.hypot(dx, dy) < DEAD_PX:
                return [], 0.0
            self.v.update(moving=True, x=x, y=y)
            return ([("turn", dx, dy)] if dx or dy else []), 0.0
        self.v = None
        if self.fired_at is not None:
            if math.dist((x, y), self.fired_at) <= REARM_PX:
                return [], 0.0
            self.fired_at = None
        if self.anchor is None or math.dist((x, y), self.anchor) > SELECT_RADIUS:
            self.anchor, self.since = (x, y), t
        progress = (t - self.since) / SELECT_HOLD_S
        if progress >= 1.0:
            self.fired_at, self.anchor = (x, y), None
            return [("select", x, y)], 0.0
        return [], max(progress, 0.0)


class VirtualLab:
    """`renderer_for(model)` -> a renderer (`renderer.Renderer` over the model's file; the tests give a stand-in);
    None or an exception: OpenGL or the model is missing (said on the screen)."""

    def __init__(self, size, root, renderer_for=None):
        self.size = (int(size[0]), int(size[1]))
        self.root = root
        self.renderer_for = renderer_for or default_renderer(root)
        self.models = catalog.available(root)
        self.screen = "home"
        self.model: catalog.LabModel | None = None
        self.renderer = None
        self.problem = ""                                # why a model cannot be shown (on its card)
        self.selected: str | None = None
        self.hovered: str | None = None
        self.inside = False                              # see inside: the chambers' walls see-through
        self.hand = ViewHand()
        self.held, self.held_since, self.done = None, None, None
        self.progress, self.view_progress = 0.0, 0.0
        self.log: list[str] = []
        self._hover_t = -1e9
        self._static: tuple | None = None
        self._thumbs: dict = {}
        self.redraws = 0
        if not self.models:
            missing = catalog.MODELS[0]
            self.problem = (f"The {missing.name} is not installed: on the laptop run "
                            "python -m invisible_canvas virtual-lab --build-heart")

    # -- what is where -----------------------------------------------------------------------------------------

    def home_rect(self) -> Rect:
        return Rect(self.size[0] - 16 - 128, 8, 128, 48)

    def subjects_rect(self) -> Rect:
        return Rect(self.size[0] - 16 - 128 - 12 - 150, 8, 150, 48)

    def card_rect(self, k: int) -> Rect:
        return Rect(48 + k * 392, 232, 368, 340)

    def tool_rects(self) -> list[Target]:
        names = (("zoom_out", "Zoom out"), ("zoom_in", "Zoom in"), ("reset", "Reset view"), ("inside", "See inside"))
        w, gap = 204, 16
        return [Target(n, Rect(VIEW.x + k * (w + gap), TOOLS_Y, w, 52), label, GLYPH[n])
                for k, (n, label) in enumerate(names)]

    def part_rects(self) -> list[Target]:
        out = []
        if self.model is None:
            return out
        x0, y0 = PANEL.x + 12, PANEL.y + CARD_H + 44
        w = (PANEL.w - 24 - 8) // 2
        for k, s in enumerate(self.model.structures):
            col, row = k % 2, k // 2
            out.append(Target(f"part:{s.id}", Rect(x0 + col * (w + 8), y0 + row * (ROW_H + ROW_GAP), w, ROW_H),
                              s.name))
        return out

    def targets(self) -> list[Target]:
        out = [Target("home", self.home_rect(), "Home", GLYPH["home"])]
        if self.screen == "home":
            out += [Target(f"open:{m.id}", self.card_rect(k), m.name) for k, m in enumerate(self.models)]
        else:
            out.append(Target("subjects", self.subjects_rect(), "Subjects", GLYPH["back"]))
            out += self.tool_rects() + self.part_rects()
        return out

    def target_at(self, p) -> Target | None:
        return next((t for t in self.targets() if t.contains(p)), None)

    # -- doing -------------------------------------------------------------------------------------------------

    def open(self, model_id: str) -> bool:
        model = next((m for m in self.models if m.id == model_id), None)
        if model is None:
            return False
        if self.renderer is None or self.model is not model:
            try:
                self.renderer = self.renderer_for(model)
            except Exception as e:                       # OpenGL or the file: said on the card, nothing opens
                self.renderer, self.problem = None, f"The {model.name} could not be shown: {e}"[:160]
                return False
        self.model, self.screen = model, "model"
        self.selected, self.hovered, self.inside = None, None, False
        self.renderer.reset()
        return True

    def see_through(self) -> frozenset:
        if not self.inside or self.model is None:
            return frozenset()
        return frozenset(s.id for s in self.model.structures if s.kind == "chamber" and s.id != self.selected)

    def press(self, name: str) -> str | None:
        """Do what `name` does; "home" when Virtual Lab should close."""
        self.log.append(name)
        if name == "home":
            return "home"
        kind, _, value = name.partition(":")
        if kind == "open":
            self.open(value)
        elif name == "subjects":
            self.screen, self.selected, self.hovered = "home", None, None
        elif self.renderer is not None and name == "zoom_in":
            self.renderer.zoom_by(ZOOM_STEP)
        elif self.renderer is not None and name == "zoom_out":
            self.renderer.zoom_by(1 / ZOOM_STEP)
        elif self.renderer is not None and name == "reset":
            self.renderer.reset()
        elif name == "inside":
            self.inside = not self.inside
        elif kind == "part" and self.model is not None and self.model.structure(value) is not None:
            self.selected = None if self.selected == value else value
        return None

    def key(self, code: int) -> str | None:
        """The laptop's keys: Esc home (from a model: its subjects first), arrows turn, +/- zoom, r reset,
        i see inside."""
        if code == 27:
            if self.screen == "model":
                return self.press("subjects")
            return "home"
        if self.screen != "model" or self.renderer is None:
            return None
        step = 0.2
        moves = {0x250000: (-step, 0), 0x270000: (step, 0), 0x260000: (0, -step), 0x280000: (0, step)}
        if code in moves:
            self.renderer.turn(*moves[code])
        elif code in (ord("+"), ord("=")):
            self.press("zoom_in")
        elif code in (ord("-"), ord("_")):
            self.press("zoom_out")
        elif code in (ord("r"), ord("R")):
            self.press("reset")
        elif code in (ord("i"), ord("I")):
            self.press("inside")
        return None

    def click(self, p) -> str | None:
        """A click on the projector's window (the laptop's mouse): a button, or a part of the model."""
        target = self.target_at(p)
        if target is not None:
            return self.press(target.name)
        if self.screen == "model" and self.renderer is not None and VIEW.contains(p):
            self._select_at(p)
        return None

    def _select_at(self, p) -> None:
        part = self.renderer.pick(p[0] - VIEW.x, p[1] - VIEW.y, self.see_through())
        self.selected = part                             # the background clears the selection
        self.log.append(f"select:{part}")

    def update(self, t: float, cursor, two: bool = False) -> str | None:
        """Every frame: the hand. "home" when HOME was pressed."""
        p = None if cursor is None else (float(cursor[0]), float(cursor[1]))
        target = self.target_at(p)
        name = None if target is None else target.name
        if name != self.held:
            self.held, self.held_since = name, (t if name is not None else None)
            if name != self.done:
                self.done = None
        self.progress = 0.0 if self.held_since is None or self.done == self.held else (
            (t - self.held_since) / toolbar.DWELL_S)
        result = None
        if self.held is not None and self.progress >= 1.0:
            self.done, self.progress = self.held, 0.0
            result = self.press(self.held)
            self.hand.fired_at = p                       # what was pressed may go: nothing selected under it next
        on_view = self.screen == "model" and self.renderer is not None and target is None and VIEW.contains(p)
        actions, self.view_progress = self.hand.update(t, p if on_view else None, two and on_view)
        for action in actions:
            if action[0] == "turn":
                self.renderer.turn(action[1] * TURN_RAD_PER_PX, action[2] * TURN_RAD_PER_PX)
            elif action[0] == "select":
                self._select_at((action[1], action[2]))
        if on_view and not two and t - self._hover_t >= HOVER_EVERY_S:
            self._hover_t = t
            self.hovered = self.renderer.pick(p[0] - VIEW.x, p[1] - VIEW.y, self.see_through())
        elif not on_view:
            self.hovered = None
        return result

    # -- drawing -----------------------------------------------------------------------------------------------

    def _bar(self, ops: list, crumbs: str) -> None:
        w = self.size[0]
        f = typeset.font
        ops += [("rrect", (0, 0, w - 1, TOP - 1), 0, P.surface, None),
                ("rrect", (0, TOP - 1, w - 1, TOP - 1), 0, P.edge, None),
                ("text", (76, TOP // 2), TITLE, f(BOLD, 24), P.text, "lm")]
        if crumbs:
            tw = typeset.width(TITLE, f(BOLD, 24))
            ops.append(("text", (int(76 + tw + 16), TOP // 2 + 1), crumbs, f(UI, 19), P.muted, "lm"))
        for t in self.targets():
            if t.name in ("home", "subjects"):
                r = t.rect
                ops += [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 10, P.surface, P.edge),
                        ("text", (r.x + 30, r.y + r.h // 2), t.glyph, f(ICON, 20), P.text, "mm"),
                        ("text", (r.x + 52, r.y + r.h // 2), t.label, f(SEMI, 17), P.text, "lm")]

    def _thumb(self, model: catalog.LabModel, w: int, h: int) -> np.ndarray | None:
        if model.id in self._thumbs:
            return self._thumbs[model.id]
        pic = None
        try:
            r = self.renderer if self.model is model and self.renderer is not None else self.renderer_for(model)
            if self.renderer is None:
                self.renderer, self.model = r, model
            keep = (r.yaw, r.pitch, r.zoom)
            r.yaw, r.pitch, r.zoom = -0.35, 0.12, 1.05
            pic = r.render({s.id: s.colour for s in model.structures})
            r.yaw, r.pitch, r.zoom = keep
            ph, pw = pic.shape[:2]
            scale = min(w / pw, h / ph) * 1.25
            big = cv2.resize(pic, (int(pw * scale), int(ph * scale)), interpolation=cv2.INTER_AREA)
            y0, x0 = max(0, (big.shape[0] - h) // 2), max(0, (big.shape[1] - w) // 2)
            from .renderer import BACKGROUND
            big[(big == np.array(BACKGROUND[::-1], np.uint8)).all(axis=2)] = P.surface    # on the card's white
            pic = np.full((h, w, 3), P.surface, np.uint8)
            crop = big[y0:y0 + h, x0:x0 + w]
            pic[:crop.shape[0], :crop.shape[1]] = crop
        except Exception as e:
            self.problem = f"The {model.name} could not be shown: {e}"[:160]
            pic = None
        self._thumbs[model.id] = pic
        return pic

    def _home_static(self, img: np.ndarray, ops: list) -> None:
        from ..learning.sheet import wrap
        f = typeset.font
        w = self.size[0]
        ops += [("text", (48, 118), "Explore, experiment, learn", f(BOLD, 34), P.text, "lm"),
                ("text", (48, 162), TAGLINE, f(UI, 20), P.muted, "lm")]
        subject = catalog.SUBJECTS[0]
        ops += [("text", (48, 208), subject.name, f(BOLD, 22), P.text, "lm"),
                ("text", (48 + int(typeset.width(subject.name, f(BOLD, 22))) + 14, 209), subject.blurb, f(UI, 18),
                 P.muted, "lm")]
        typeset.draw(img, ops)
        ops.clear()
        for k, model in enumerate(self.models):
            r = self.card_rect(k)
            typeset.draw(img, [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 16, P.surface, P.edge)])
            thumb = self._thumb(model, r.w - 24, 200)
            if thumb is not None:
                img[r.y + 12:r.y + 212, r.x + 12:r.right - 12] = thumb
            lines = wrap(model.blurb, f(UI, 16), r.w - 40)[:2]
            card = [("text", (r.x + 20, r.y + 236), model.name, f(BOLD, 22), P.text, "lm")]
            card += [("text", (r.x + 20, r.y + 266 + 22 * i), line, f(UI, 16), P.muted, "lm")
                     for i, line in enumerate(lines)]
            card += [("rrect", (r.right - 110, r.bottom - 50, r.right - 20, r.bottom - 14), 18, P.accent, None),
                     ("text", (r.right - 65, r.bottom - 32), "Open", f(SEMI, 16), P.on_accent, "mm")]
            typeset.draw(img, card)
        if self.problem:
            lines = wrap(self.problem, f(UI, 18), w - 96)
            box = Rect(48, 600, w - 96, 28 + 26 * len(lines))
            typeset.draw(img, [("rrect", (box.x, box.y, box.right - 1, box.bottom - 1), 12, P.surface_2, P.edge)]
                         + [("text", (box.x + 18, box.y + 26 + 26 * i), line, f(UI, 18), P.text, "lm")
                            for i, line in enumerate(lines)])

    def _model_static(self, img: np.ndarray, ops: list) -> None:
        from ..learning.sheet import wrap
        f = typeset.font
        m = self.model
        ops.append(("rrect", (PANEL.x, PANEL.y, PANEL.right - 1, PANEL.bottom - 1), 16, P.surface, P.edge))
        s = m.structure(self.selected)
        cx, cy = PANEL.x + 20, PANEL.y + 34
        if s is None:
            ops += [("text", (cx, cy), "Choose a part", f(BOLD, 22), P.text, "lm")]
            tips = ["Hold one finger still on a part of the heart, or hold its name below.",
                    "Two fingers apart (a V): drag to turn the heart."]
            y = cy + 36
            for tip in tips:
                for line in wrap(tip, f(UI, 17), PANEL.w - 40):
                    ops.append(("text", (cx, y), line, f(UI, 17), P.muted, "lm"))
                    y += 24
                y += 8
        else:
            ops += [("rrect", (cx, cy - 9, cx + 18, cy + 9), 9, s.colour[::-1], P.edge),
                    ("text", (cx + 30, cy), s.name, f(BOLD, 22), P.text, "lm"),
                    ("text", (cx, cy + 32), KIND[s.kind], f(SEMI, 15), P.accent, "lm")]
            for i, line in enumerate(wrap(s.fact, f(UI, 17), PANEL.w - 40)[:6]):
                ops.append(("text", (cx, cy + 62 + 24 * i), line, f(UI, 17), P.text, "lm"))
        ops += [("rrect", (PANEL.x + 12, PANEL.y + CARD_H + 8, PANEL.right - 13, PANEL.y + CARD_H + 8), 0, P.edge,
                 None),
                ("text", (PANEL.x + 20, PANEL.y + CARD_H + 26), "Parts", f(SEMI, 16), P.muted, "lm")]
        for t in self.part_rects():
            r, st = t.rect, m.structure(t.name[5:])
            on = st.id == self.selected
            ops += [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 8, P.accent_tint if on else P.bg,
                     P.accent if on else None),
                    ("rrect", (r.x + 10, r.y + r.h // 2 - 6, r.x + 22, r.y + r.h // 2 + 6), 6, st.colour[::-1], None),
                    ("text", (r.x + 30, r.y + r.h // 2), typeset.fit(st.name, f(SEMI if on else UI, 15), r.w - 36),
                     f(SEMI if on else UI, 15), P.accent if on else P.text, "lm")]
        for t in self.tool_rects():
            r = t.rect
            on = t.name == "inside" and self.inside
            ops += [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 10, P.accent_tint if on else P.surface,
                     P.accent if on else P.edge, 2 if on else 1),
                    ("text", (r.x + 32, r.y + r.h // 2), t.glyph, f(ICON, 20), P.accent if on else P.text, "mm"),
                    ("text", (r.x + 56, r.y + r.h // 2), t.label, f(SEMI, 17), P.accent if on else P.text, "lm")]
        credit = "Model: BodyParts3D, © DBCLS, CC BY 4.0"
        ops.append(("text", (VIEW.right - 10, VIEW.bottom - 14), credit, f(UI, 13), P.muted, "rm"))

    def static(self) -> np.ndarray:
        key = (self.screen, None if self.model is None else self.model.id, self.selected, self.inside, self.problem,
               tuple(m.id for m in self.models))
        if self._static is not None and self._static[0] == key:
            return self._static[1]
        w, h = self.size
        img = np.full((h, w, 3), P.bg, np.uint8)
        ops: list = []
        crumbs = "" if self.screen == "home" else f"›  {self.model.subject.capitalize()}  ›  {self.model.name}"
        self._bar(ops, crumbs)
        if self.screen == "home":
            self._home_static(img, ops)
        else:
            self._model_static(img, ops)
        typeset.draw(img, ops)
        app_icons.paste(img, "vlab", (20, 10, 64, 54))
        self._static = (key, img)
        self.redraws += 1
        return img

    def frame(self, cursor=None, light=None) -> np.ndarray:
        img = self.static().copy()
        f = typeset.font
        if self.screen == "model" and self.renderer is not None:
            colours = {s.id: s.colour for s in self.model.structures}
            pic = self.renderer.render(colours, self.selected, self.see_through())
            img[VIEW.y:VIEW.bottom, VIEW.x:VIEW.right] = pic
            labels = []
            for pid, strong in ((self.selected, True), (self.hovered, False)):
                if pid is None or (not strong and pid == self.selected):
                    continue
                at = self.renderer.centre_of(pid, self.see_through())
                if at is None:
                    continue
                x, y = int(VIEW.x + at[0]), int(VIEW.y + at[1])
                name = self.model.structure(pid).name
                font = f(SEMI, 20 if strong else 17)
                tw = int(typeset.width(name, font))
                lx = min(max(x - tw // 2 - 14, VIEW.x + 8), VIEW.right - tw - 36)
                ly = max(y - 70, VIEW.y + 8)
                fill = P.text if strong else P.surface
                ink = P.surface if strong else P.text
                cv2.line(img, (x, y), (lx + tw // 2 + 14, ly + 34), P.text, 2, cv2.LINE_AA)
                cv2.circle(img, (x, y), 5, P.text, -1, cv2.LINE_AA)
                labels += [("rrect", (lx, ly, lx + tw + 28, ly + 34), 17, fill, None if strong else P.edge),
                           ("text", (lx + 14, ly + 17), name, font, ink, "lm")]
            typeset.draw(img, labels)
        held = next((t for t in self.targets() if t.name == self.held), None)
        if held is not None and self.progress > 0.02:
            r = held.rect
            cv2.line(img, (r.x + 8, r.bottom - 4), (r.x + 8 + int((r.w - 16) * min(self.progress, 1.0)), r.bottom - 4),
                     P.accent, 4, cv2.LINE_AA)
        if light is not None:
            from ..display.handlight import paint
            paint(img, light)
        if cursor is not None:
            c = (int(round(cursor[0])), int(round(cursor[1])))
            cv2.circle(img, c, CURSOR_RADIUS, P.text, 5, cv2.LINE_AA)
            cv2.circle(img, c, CURSOR_RADIUS, (255, 255, 255), 3, cv2.LINE_AA)
            if self.view_progress > 0.02:
                cv2.ellipse(img, c, (CURSOR_RADIUS, CURSOR_RADIUS), -90, 0, 360 * min(self.view_progress, 1.0),
                            P.accent, 6, cv2.LINE_AA)
        return img


def default_renderer(root):
    """The real renderer (OpenGL, `renderer.Renderer`) over a model's file; one OpenGL context for the app."""
    shared = {}

    def make(model: catalog.LabModel):
        from .renderer import Renderer, load_parts
        if "ctx" not in shared:
            import moderngl
            shared["ctx"] = moderngl.create_standalone_context()
        parts = load_parts(model.path(root))
        order = [s.id for s in model.structures if s.id in parts]
        return Renderer({pid: parts[pid] for pid in order}, (VIEW.w, VIEW.h), ctx=shared["ctx"])

    return make
