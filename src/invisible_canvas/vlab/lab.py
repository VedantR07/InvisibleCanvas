"""Virtual Lab's screens and what the hand does there (brain.md D104, D105). Pure: no camera, no window;
`tools/vlab.py` runs it inside the home screen's loop (or alone), with the home screen's hand cursor and light.

- Its home: the title, the user's line ("Explore 3D models, perform virtual experiments, and learn with AI."), the
  subjects as tabs, their models as cards, six to a page (a picture of the model rendered here; ANIMATED on the
  animated ones). A model built from a download that is not there yet is a grey card saying how to install it (the
  user: nothing that does not work shown as working); a missing OpenGL is said on the card.
- A model: the 3D view at the left (the animation's caption over it), the parts panel at the right (the selected
  part's card, then every part by name), the view's tools under it: zoom out, zoom in, reset, SEE INSIDE (the models
  with an inside), PLAY / PAUSE and SPEED (0.5x, 1x, 2x: the animated ones). HOME (back to the home screen) and
  SUBJECTS (back to Virtual Lab's home) at the top right.
- The hand: hold the cursor on a button, a tab, a card or a part's name (`toolbar.DWELL_S`, as every Invisible Canvas
  button): pressed once, then the cursor leaves it before it can be pressed again. On the model: two fingers apart (a
  V, D90) drag it round (left / right turns it, up / down tips it); hold one finger still on a part (`SELECT_HOLD_S`
  within `SELECT_RADIUS`) to select it, on the background to clear the selection; the part under a still finger is
  named. Animations play from the start and go on while a part is selected.
- Drawn in the light palette whatever the theme (the projection is the hand's light, D34). The bars and panels are
  drawn once per state; the model is rendered only when the view or the animation changes (`renderer`)."""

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
MAX_PARTS = 18                                       # ... or 9 rows, each 4 px shorter (D105: the beating heart's 17)
TABS_Y = 178
GRID = (48, 244, 384, 212, 16, 14)                   # x0, y0, card w, card h, gap x, gap y: three by two
PER_PAGE = 6
SELECT_HOLD_S = 0.8                                  # one finger still on the model: select what is under it
SELECT_RADIUS = 16.0
REARM_PX = 40.0
TURN_RAD_PER_PX = 0.008
DEAD_PX = 6.0
HOVER_EVERY_S = 0.15
ZOOM_STEP = 1.25
SPEEDS = (0.5, 1.0, 2.0)
CURSOR_RADIUS = 38
GLYPH = {"home": "", "back": "", "zoom_in": "", "zoom_out": "", "reset": "",
         "inside": "", "play": "", "pause": "", "speed": "", "prev": "",
         "next": ""}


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
    """`renderer_for(model)` -> a renderer (`renderer.Renderer` over the model's parts; the tests give a stand-in);
    an exception: OpenGL or the model is missing (said on the screen)."""

    def __init__(self, size, root, renderer_for=None, models=None):
        self.size = (int(size[0]), int(size[1]))
        self.root = root
        self.renderer_for = renderer_for or default_renderer(root)
        everything = list(models) if models is not None else catalog.all_models()
        self.models = [m for m in everything if m.installed(root)]
        self.missing = [m for m in everything if not m.installed(root)]
        self.subject = catalog.SUBJECTS[0].id
        self.page = 0
        self.screen = "home"
        self.model: catalog.LabModel | None = None
        self.renderer = None
        self.problem = ""                                # why a model cannot be shown (on the home screen)
        self.selected: str | None = None
        self.hovered: str | None = None
        self.inside = False                              # see inside: the model's walls see-through
        self.playing, self.speed, self.anim_t, self._last_t = True, 1.0, 0.0, None
        self.scene = catalog.Scene()
        self.hand = ViewHand()
        self.held, self.held_since, self.done = None, None, None
        self.progress, self.view_progress = 0.0, 0.0
        self.log: list[str] = []
        self._hover_t = -1e9
        self._static: tuple | None = None
        self._thumbs: dict = {}
        self.redraws = 0

    # -- what is where -----------------------------------------------------------------------------------------

    def home_rect(self) -> Rect:
        return Rect(self.size[0] - 16 - 128, 8, 128, 48)

    def subjects_rect(self) -> Rect:
        return Rect(self.size[0] - 16 - 128 - 12 - 150, 8, 150, 48)

    def subject_models(self) -> list[catalog.LabModel]:
        return catalog.of_subject(self.models, self.subject)

    def subject_missing(self) -> list[catalog.LabModel]:
        return catalog.of_subject(self.missing, self.subject)

    def pages(self) -> int:
        n = len(self.subject_models()) + len(self.subject_missing())
        return max(1, -(-n // PER_PAGE))

    def card_rect(self, k: int) -> Rect:
        x0, y0, w, h, gx, gy = GRID
        col, row = k % 3, k // 3
        return Rect(x0 + col * (w + gx), y0 + row * (h + gy), w, h)

    def tab_rects(self) -> list[Target]:
        out, x = [], 48
        f = typeset.font(SEMI, 17)
        for s in catalog.SUBJECTS:
            w = int(typeset.width(s.name, f)) + 40
            out.append(Target(f"subject:{s.id}", Rect(x, TABS_Y, w, 46), s.name))
            x += w + 10
        return out

    def page_rects(self) -> tuple[Rect, Rect]:
        right = self.size[0] - 48
        return Rect(right - 52 - 12 - 52, TABS_Y, 52, 46), Rect(right - 52, TABS_Y, 52, 46)

    def on_page(self) -> list[tuple[catalog.LabModel, bool]]:
        """(model, installed) of the cards on this page."""
        cards = [(m, True) for m in self.subject_models()] + [(m, False) for m in self.subject_missing()]
        return cards[self.page * PER_PAGE:(self.page + 1) * PER_PAGE]

    def tool_rects(self) -> list[Target]:
        m = self.model
        names = [("zoom_out", "", 60), ("zoom_in", "", 60), ("reset", "Reset view", 160)]
        if m is not None and m.see_inside:
            names.append(("inside", "See inside", 160))
        if m is not None and m.animation is not None:
            names += [("play", "Pause" if self.playing else "Play", 140), ("speed", f"Speed {self.speed:g}x", 150)]
        out, x = [], VIEW.x
        for n, label, w in names:
            glyph = GLYPH["pause"] if n == "play" and self.playing else GLYPH[n]
            out.append(Target(n, Rect(x, TOOLS_Y, w, 52), label, glyph))
            x += w + 12
        return out

    def part_rects(self) -> list[Target]:
        out = []
        if self.model is None:
            return out
        x0, y0 = PANEL.x + 12, PANEL.y + CARD_H + 44
        w = (PANEL.w - 24 - 8) // 2
        have = getattr(self.renderer, "parts", None)            # D105: only the parts the loaded model has
        listed = [s for s in self.model.structures if have is None or s.id in have][:MAX_PARTS]
        rows = max(1, (len(listed) + 1) // 2)                   # more than 8 rows: a little shorter, all inside
        pitch = min(ROW_H + ROW_GAP, (PANEL.bottom - 10 - y0 + ROW_GAP) // rows)
        for k, s in enumerate(listed):
            col, row = k % 2, k // 2
            out.append(Target(f"part:{s.id}", Rect(x0 + col * (w + 8), y0 + row * pitch, w, pitch - ROW_GAP),
                              s.name))
        return out

    def targets(self) -> list[Target]:
        out = [Target("home", self.home_rect(), "Home", GLYPH["home"])]
        if self.screen == "home":
            out += self.tab_rects()
            out += [Target(f"open:{m.id}", self.card_rect(k), m.name) for k, (m, ok) in enumerate(self.on_page())
                    if ok]
            if self.pages() > 1:
                prev, nxt = self.page_rects()
                if self.page > 0:
                    out.append(Target("page:prev", prev, "", GLYPH["prev"]))
                if self.page < self.pages() - 1:
                    out.append(Target("page:next", nxt, "", GLYPH["next"]))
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
                renderer = self.renderer_for(model)
            except Exception as e:                       # OpenGL or the file: said on the home screen, nothing opens
                self.problem = f"{model.name} could not be shown: {e}"[:160]
                return False
            if self.renderer is not None and hasattr(self.renderer, "release"):
                self.renderer.release()
            self.renderer = renderer
        self.model, self.screen = model, "model"
        self.selected, self.hovered, self.inside = None, None, bool(model.inside_at_start and model.see_inside)
        self.playing, self.speed, self.anim_t, self._last_t = True, 1.0, 0.0, None
        self.renderer.home = model.view
        self.renderer.reset()
        self._apply_scene()
        return True

    def see_through(self) -> frozenset:
        if self.model is None:
            return frozenset()
        parts = set(self.model.see_inside) if self.inside else set()
        parts |= set(getattr(self.scene, "glass", ()) or ())     # D105: what the animation shows inside now
        return frozenset(p for p in parts if p != self.selected)

    def _apply_scene(self) -> None:
        if self.model is None or self.renderer is None:
            return
        self.scene = self.model.scene(self.anim_t)
        for pid, mesh in self.scene.geometry.items():
            self.renderer.set_geometry(pid, *mesh)
        if hasattr(self.renderer, "set_scene"):
            self.renderer.set_scene(self.scene.poses, self.scene.emissive, self.scene.light)

    def colours(self) -> dict:
        out = {s.id: s.colour for s in self.model.structures}
        out.update(self.scene.colours)
        return out

    def press(self, name: str) -> str | None:
        """Do what `name` does; "home" when Virtual Lab should close."""
        self.log.append(name)
        if name == "home":
            return "home"
        kind, _, value = name.partition(":")
        if kind == "open":
            self.open(value)
        elif kind == "subject" and any(s.id == value for s in catalog.SUBJECTS):
            self.subject, self.page = value, 0
        elif kind == "page":
            self.page = min(max(self.page + (1 if value == "next" else -1), 0), self.pages() - 1)
        elif name == "subjects":
            self.screen, self.selected, self.hovered = "home", None, None
        elif self.renderer is not None and name == "zoom_in":
            self.renderer.zoom_by(ZOOM_STEP)
        elif self.renderer is not None and name == "zoom_out":
            self.renderer.zoom_by(1 / ZOOM_STEP)
        elif self.renderer is not None and name == "reset":
            self.renderer.reset()
        elif name == "inside" and self.model is not None and self.model.see_inside:
            self.inside = not self.inside
        elif name == "play" and self.model is not None and self.model.animation is not None:
            self.playing = not self.playing
        elif name == "speed":
            self.speed = SPEEDS[(SPEEDS.index(self.speed) + 1) % len(SPEEDS)] if self.speed in SPEEDS else 1.0
        elif kind == "part" and self.model is not None and self.model.structure(value) is not None:
            self.selected = None if self.selected == value else value
        return None

    def key(self, code: int) -> str | None:
        """The laptop's keys: Esc home (from a model: its subjects first), arrows turn, +/- zoom, r reset,
        i see inside, space play / pause; on its home, Tab the next subject."""
        if code == 27:
            if self.screen == "model":
                return self.press("subjects")
            return "home"
        if self.screen == "home":
            if code == 9:
                ids = [s.id for s in catalog.SUBJECTS]
                self.press(f"subject:{ids[(ids.index(self.subject) + 1) % len(ids)]}")
            return None
        if self.renderer is None:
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
        elif code == 32:
            self.press("play")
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
        """Every frame: the hand, and the animation. "home" when HOME was pressed."""
        dt = 0.0 if self._last_t is None else min(max(t - self._last_t, 0.0), 0.1)
        self._last_t = t
        if self.screen == "model" and self.playing and self.model is not None and self.model.animation is not None:
            self.anim_t += dt * self.speed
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
        if self.screen == "model":
            self._apply_scene()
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
        r = None
        try:
            r = self.renderer_for(model)
            yaw, pitch, zoom = model.view
            r.yaw, r.pitch, r.zoom = yaw - 0.3, pitch + 0.08, zoom * 1.05
            scene = model.scene(0.6 if model.animation is not None else 0.0)
            for pid, mesh in scene.geometry.items():
                r.set_geometry(pid, *mesh)
            if hasattr(r, "set_scene"):
                r.set_scene(scene.poses, scene.emissive, scene.light)
            colours = {s.id: s.colour for s in model.structures}
            colours.update(scene.colours)
            pic = r.render(colours)
            ph, pw = pic.shape[:2]
            scale = min(w / pw, h / ph) * 1.3
            big = cv2.resize(pic, (max(1, int(pw * scale)), max(1, int(ph * scale))), interpolation=cv2.INTER_AREA)
            from .renderer import BACKGROUND
            big[(big == np.array(BACKGROUND[::-1], np.uint8)).all(axis=2)] = P.surface    # on the card's white
            y0, x0 = max(0, (big.shape[0] - h) // 2), max(0, (big.shape[1] - w) // 2)
            pic = np.full((h, w, 3), P.surface, np.uint8)
            crop = big[y0:y0 + h, x0:x0 + w]
            pic[:crop.shape[0], :crop.shape[1]] = crop
        except Exception as e:
            self.problem = f"{model.name} could not be shown: {e}"[:160]
            pic = None
        finally:
            if r is not None and r is not self.renderer and hasattr(r, "release"):
                r.release()
        self._thumbs[model.id] = pic
        return pic

    def _home_static(self, img: np.ndarray, ops: list) -> None:
        from ..learning.sheet import wrap
        f = typeset.font
        w = self.size[0]
        ops += [("text", (48, 108), "Explore, experiment, learn", f(BOLD, 32), P.text, "lm"),
                ("text", (48, 146), TAGLINE, f(UI, 19), P.muted, "lm")]
        for t in self.tab_rects():
            r, on = t.rect, t.name == f"subject:{self.subject}"
            ops += [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), r.h // 2, P.accent if on else P.surface,
                     None if on else P.edge),
                    ("text", (r.x + r.w // 2, r.y + r.h // 2), t.label, f(SEMI, 17), P.on_accent if on else P.text,
                     "mm")]
        if self.pages() > 1:
            prev, nxt = self.page_rects()
            for r, glyph, enabled in ((prev, GLYPH["prev"], self.page > 0),
                                      (nxt, GLYPH["next"], self.page < self.pages() - 1)):
                ops += [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), r.h // 2, P.surface, P.edge),
                        ("text", (r.x + r.w // 2, r.y + r.h // 2), glyph, f(ICON, 18), P.text if enabled else P.off,
                         "mm")]
            ops.append(("text", (prev.x - 14, prev.y + prev.h // 2), f"Page {self.page + 1} of {self.pages()}",
                        f(UI, 16), P.muted, "rm"))
        typeset.draw(img, ops)
        ops.clear()
        for k, (model, ok) in enumerate(self.on_page()):
            r = self.card_rect(k)
            typeset.draw(img, [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 16, P.surface if ok else P.surface_2,
                                P.edge)])
            card = [("text", (r.x + 18, r.y + 158), model.name, f(BOLD, 20), P.text if ok else P.muted, "lm")]
            if ok:
                thumb = self._thumb(model, r.w - 24, 124)
                if thumb is not None:
                    img[r.y + 12:r.y + 136, r.x + 12:r.right - 12] = thumb
                card.append(("text", (r.x + 18, r.y + 186), typeset.fit(model.blurb, f(UI, 15), r.w - 36), f(UI, 15),
                             P.muted, "lm"))
                if model.animation is not None:
                    card += [("rrect", (r.right - 104, r.y + 18, r.right - 20, r.y + 44), 13, P.accent_tint, None),
                             ("text", (r.right - 62, r.y + 31), "Animated", f(SEMI, 13), P.accent, "mm")]
            else:
                lines = wrap("Not installed yet: on the laptop run python -m invisible_canvas virtual-lab "
                             "--build-models", f(UI, 15), r.w - 36)
                card += [("text", (r.x + 18, r.y + 186 + 20 * i), line, f(UI, 15), P.muted, "lm")
                         for i, line in enumerate(lines[:2])]
            typeset.draw(img, card)
        if self.problem:
            lines = wrap(self.problem, f(UI, 16), w - 96)[:2]
            typeset.draw(img, [("rrect", (48, 690 - 22 * len(lines), w - 49, 712), 10, P.surface_2, P.edge)]
                         + [("text", (64, 701 - 22 * (len(lines) - i)), line, f(UI, 16), P.text, "lm")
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
            tips = ["Hold one finger still on a part of the model, or hold its name below.",
                    "Two fingers apart (a V): drag to turn the model."]
            y = cy + 36
            for tip in tips:
                for line in wrap(tip, f(UI, 17), PANEL.w - 40):
                    ops.append(("text", (cx, y), line, f(UI, 17), P.muted, "lm"))
                    y += 24
                y += 8
        else:
            ops += [("rrect", (cx, cy - 9, cx + 18, cy + 9), 9, s.colour[::-1], P.edge),
                    ("text", (cx + 30, cy), typeset.fit(s.name, f(BOLD, 22), PANEL.w - 70), f(BOLD, 22), P.text, "lm"),
                    ("text", (cx, cy + 32), s.kind, f(SEMI, 15), P.accent, "lm")]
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
            on = (t.name == "inside" and self.inside) or (t.name == "play" and not self.playing)
            ops += [("rrect", (r.x, r.y, r.right - 1, r.bottom - 1), 10, P.accent_tint if on else P.surface,
                     P.accent if on else P.edge, 2 if on else 1)]
            if t.label:
                ops += [("text", (r.x + 30, r.y + r.h // 2), t.glyph, f(ICON, 20), P.accent if on else P.text, "mm"),
                        ("text", (r.x + 54, r.y + r.h // 2), t.label, f(SEMI, 17), P.accent if on else P.text, "lm")]
            else:
                ops.append(("text", (r.x + r.w // 2, r.y + r.h // 2), t.glyph, f(ICON, 20), P.text, "mm"))
        if m.credit:
            credit = "Model: BodyParts3D, © DBCLS, CC BY 4.0" if "BodyParts3D" in m.credit else m.credit
            ops.append(("text", (VIEW.right - 10, VIEW.bottom - 14), credit, f(UI, 13), P.muted, "rm"))

    def static(self) -> np.ndarray:
        key = (self.screen, None if self.model is None else self.model.id, self.selected, self.inside, self.problem,
               self.subject, self.page, self.playing, self.speed, tuple(m.id for m in self.models))
        if self._static is not None and self._static[0] == key:
            return self._static[1]
        w, h = self.size
        img = np.full((h, w, 3), P.bg, np.uint8)
        ops: list = []
        if self.screen == "home":
            crumbs = ""
        else:
            subject = next((s.name for s in catalog.SUBJECTS if s.id == self.model.subject), "")
            crumbs = f"›  {subject}  ›  {self.model.name}"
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

    def _caption(self, img: np.ndarray) -> None:
        from ..learning.sheet import wrap
        text = self.scene.caption
        if not text:
            return
        f = typeset.font(UI, 16)
        lines = wrap(text, f, VIEW.w - 64)[:2]
        width = max(int(typeset.width(line, f)) for line in lines) + 28
        x0, y0 = VIEW.x + 12, VIEW.y + 12
        typeset.draw(img, [("rrect", (x0, y0, x0 + width, y0 + 14 + 22 * len(lines)), 12, P.surface, P.edge)]
                     + [("text", (x0 + 14, y0 + 18 + 22 * i), line, f, P.text, "lm") for i, line in enumerate(lines)])

    def frame(self, cursor=None, light=None) -> np.ndarray:
        img = self.static().copy()
        f = typeset.font
        if self.screen == "model" and self.renderer is not None:
            pic = self.renderer.render(self.colours(), self.selected, self.see_through())
            img[VIEW.y:VIEW.bottom, VIEW.x:VIEW.right] = pic
            labels = []
            for pid, strong in ((self.selected, True), (self.hovered, False)):
                if pid is None or (not strong and pid == self.selected):
                    continue
                at = self.renderer.centre_of(pid, self.see_through())
                if at is None or self.model.structure(pid) is None:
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
            self._caption(img)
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
    """The real renderer (OpenGL, `renderer.Renderer`) over a model's parts; one OpenGL context for the app."""
    shared = {}

    def make(model: catalog.LabModel):
        from .renderer import Renderer
        if "ctx" not in shared:
            import moderngl
            shared["ctx"] = moderngl.create_standalone_context()
        parts = model.parts(root)
        order = [s.id for s in model.structures if s.id in parts] + [p for p in parts if
                                                                       model.structure(p) is None]
        r = Renderer({pid: parts[pid] for pid in order}, (VIEW.w, VIEW.h), ctx=shared["ctx"])
        r.home = model.view
        r.reset()
        return r

    return make
