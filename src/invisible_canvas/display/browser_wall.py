"""The browser on the wall, by hand (brain.md D101; the user: "scroll click control everything from our hands on the
wall", a wall keyboard, the page with a dock, a familiar and refined look). Invisible Canvas's side: what the hand
does on the browser's picture, and the dock, keyboard and tab list drawn around it. Nothing here touches the
browser's window or the laptop's mouse: everything goes to the browser as words (`browser.link`, with its token).

- The page (`page_rect`, the board above the dock, one page px to one wall px): hold the ring still for
  `CLICK_HOLD_S` (within `CLICK_RADIUS`): a click there, once (the hand moves `REARM_PX` away before the next);
  two fingers apart (a V, D90) drag the content under them, as on a touch screen; the ring's moves are sent as the
  mouse moving (menus that open on hover open).
- The dock (`DOCK_H`, the bottom of the wall): BACK, FORWARD, RELOAD (STOP while loading), HOME, the address (held:
  the keyboard, to type an address or a search), MIC (D103: Astraa listens and searches what is said; red while
  it listens), KEYBOARD, TABS (the open tabs: switch, close, new), ZOOM - / +, BOARD (back to the board). Held as
  every Invisible Canvas button (`toolbar.DWELL_S`).
- The keyboard: opens by itself when a text box of the page is tapped (held) by the hand (the browser says a text
  box has the focus within `OPEN_AFTER_CLICK_S` of the click: live 2026-11-18, a page whose search box had the
  focus when it loaded opened the keyboard uninvited; sites like Google do that), closes when the box is left;
  KEYBOARD opens and closes it. Keys held `KEY_DWELL_S` (shorter than a button: typing); BACKSPACE repeats
  while held. What is typed shows above the keys (a password as dots).
- The Copied row (the user: "add a clipboard in the keyboard when we type in Astraa so the copied texts would be
  there"): under what is typed, the last texts copied on the laptop (Astraa keeps them, in memory only); one held is
  pasted into the text box (the page's own Paste) or typed into the address. Typing a password, they show as
  "Copied 1, 2..." only: a copied text is never shown on the wall then.
- Drawn in the light palette (style.LIGHT) whatever the theme: the wall's light lets the camera find the hand (D34).
  The dock, keyboard and tab list are drawn once into a layer when they change (`_layer`); each frame only the
  layer is laid on the page's picture and the held control is marked.
"""

from __future__ import annotations

import math

import cv2
import numpy as np

from .. import style
from ..browser import link
from ..canvas import text as typeset
from ..canvas import toolbar

DOCK_H = 88
KEY_DWELL_S = 0.55                 # a key of the wall keyboard (a toolbar button: toolbar.DWELL_S)
REPEAT_S = 0.35                    # BACKSPACE again while held
CLICK_HOLD_S = 0.8                 # the ring held still on the page: a click (D103: Settings > Astraa, `set_click_hold`)
CLICK_RADIUS = 16.0                # wall px the ring may wander while held
REARM_PX = 40.0                    # after a click, the ring moves this far before another
HOVER_EVERY_S = 0.1
HOVER_MOVE_PX = 4.0
SCROLL_DEAD_PX = 10.0              # the V moves this far before the content follows (D90's)
SCROLL_GAIN = 1.5                  # content px per hand px
OPEN_AFTER_CLICK_S = 2.5           # a text box focused this soon after the hand's click opens the keyboard
UI, SEMI, ICON = "segoeui.ttf", "seguisb.ttf", "SegoeIcons.ttf"
P = style.LIGHT
GLYPH = {
    "back": "", "forward": "", "reload": "", "stop": "", "home": "",
    "keyboard": "", "tabs": "", "zoom_out": "", "zoom_in": "", "board": "",
    "lock": "", "warning": "", "search": "", "backspace": "", "enter": "",
    "shift": "", "hide": "", "left": "", "right": "", "close": "", "add": "",
}
GLYPH["mic"] = ""            # D103: Astraa's mic (Segoe's microphone)


def set_click_hold(seconds: float) -> None:
    """D103 (Settings > Astraa: "Hold still to click on the wall"): from now on, read each time a hold is timed."""
    global CLICK_HOLD_S
    CLICK_HOLD_S = float(seconds)



VOICE_SAYS = {"loading": "Getting the mic ready...", "listening": "Listening... say what to search for",
              "hearing": "Listening...", "writing": "Got it..."}
LISTENING = (217, 58, 43)          # RGB: the mic while it listens
# The keys, row by row: (label, value, width in key units). A value of one character (or ".com", " ") is typed;
# the others are keys or actions.
ROWS = (
    [(c, c, 1.0) for c in "1234567890"] + [("backspace", "backspace", 1.6)],
    [(c, c, 1.0) for c in "qwertyuiop"] + [("-", "-", 1.0)],
    [(c, c, 1.0) for c in "asdfghjkl"] + [("enter", "enter", 2.0)],
    [("shift", "shift", 1.5)] + [(c, c, 1.0) for c in "zxcvbnm"] + [(",", ",", 1.0), (".", ".", 1.0), ("?", "?", 1.0)],
    [("@", "@", 1.0), ("/", "/", 1.0), (".com", ".com", 1.5), ("space", " ", 4.5), ("left", "left", 1.0),
     ("right", "right", 1.0), ("hide", "hide", 1.5)],
)
KEY_H, KEY_GAP, KB_PAD, PREVIEW_H = 56, 8, 12, 52
CLIP_H, CLIPS_SHOWN, CLIP_LABEL_W = 46, 4, 96             # the Copied row: its height, chips, its label
UNITS = 11.5


def rounded_mask(mask: np.ndarray, rect, radius: int) -> None:
    """Mark a rounded rectangle (x0, y0, x1, y1) on `mask` (the panels' corners stay the page's)."""
    x0, y0, x1, y1 = (int(v) for v in rect)
    r = int(radius)
    cv2.rectangle(mask, (x0 + r, y0), (x1 - r, y1), 1, -1)
    cv2.rectangle(mask, (x0, y0 + r), (x1, y1 - r), 1, -1)
    for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r), (x0 + r, y1 - r), (x1 - r, y1 - r)):
        cv2.circle(mask, (cx, cy), r, 1, -1)


class Button:
    __slots__ = ("name", "rect", "glyph", "label", "kind", "value", "enabled")

    def __init__(self, name, rect, glyph="", label="", kind="icon", value="", enabled=True):
        self.name, self.rect, self.glyph, self.label = name, tuple(int(v) for v in rect), glyph, label
        self.kind, self.value, self.enabled = kind, value, enabled

    def contains(self, p) -> bool:
        x0, y0, x1, y1 = self.rect
        return p is not None and x0 <= p[0] < x1 and y0 <= p[1] < y1


def dock_buttons(size) -> list[Button]:
    w, h = size
    top = h - DOCK_H + (DOCK_H - 60) // 2
    bottom = top + 60
    out, x = [], 16
    for name in ("back", "forward", "reload", "home"):
        out.append(Button(name, (x, top, x + 64, bottom), GLYPH[name]))
        x += 70
    right = w - 16
    out.append(Button("board", (right - 176, top, right, bottom), GLYPH["board"], "Board", kind="pill"))
    right -= 176 + 18
    for name in ("zoom_in", "zoom_out"):
        out.append(Button(name, (right - 60, top, right, bottom), GLYPH[name]))
        right -= 66
    right -= 12
    out.append(Button("tabs", (right - 72, top, right, bottom), GLYPH["tabs"]))
    right -= 78
    out.append(Button("keyboard", (right - 64, top, right, bottom), GLYPH["keyboard"]))
    right -= 70
    out.append(Button("mic", (right - 64, top, right, bottom), GLYPH["mic"]))      # D103: search by voice
    right -= 64 + 16
    out.append(Button("address", (x + 10, top, right, bottom), kind="field"))
    return out


def keyboard_rect(size) -> tuple[int, int, int, int]:
    w, h = size
    height = KB_PAD + PREVIEW_H + 8 + CLIP_H + 10 + len(ROWS) * KEY_H + (len(ROWS) - 1) * KEY_GAP + KB_PAD
    y1 = h - DOCK_H - 6
    return 16, y1 - height, w - 16, y1


def keyboard_keys(size) -> list[Button]:
    x0, y0, x1, _ = keyboard_rect(size)
    inner = (x1 - x0) - 2 * KB_PAD
    unit = (inner - (UNITS - 1) * KEY_GAP) / UNITS
    keys, y = [], y0 + KB_PAD + PREVIEW_H + 8 + CLIP_H + 10
    for row in ROWS:
        widths = [units * unit + (units - 1) * KEY_GAP for _, _, units in row]
        total = sum(widths) + KEY_GAP * (len(row) - 1)
        x = x0 + KB_PAD + (inner - total) / 2
        for (label, value, _), kw in zip(row, widths):
            kind = "char" if len(value) == 1 or value == ".com" else "special"
            keys.append(Button("key:" + value, (round(x), y, round(x + kw), y + KEY_H), GLYPH.get(label, ""),
                               label, kind=kind, value=value))
            x += kw + KEY_GAP
        y += KEY_H + KEY_GAP
    return keys


def clip_buttons(size, clips, private: bool = False) -> list[Button]:
    """The Copied row's chips (the latest first); `private` (a password box): numbered, the texts never shown."""
    x0, y0, x1, _ = keyboard_rect(size)
    top = y0 + KB_PAD + PREVIEW_H + 8
    left, right = x0 + KB_PAD + CLIP_LABEL_W, x1 - KB_PAD
    shown = list(clips)[:CLIPS_SHOWN]
    if not shown:
        return []
    width = (right - left - (len(shown) - 1) * KEY_GAP) / len(shown)
    out = []
    for k, text in enumerate(shown):
        label = f"Copied {k + 1}" if private else " ".join(str(text).split())
        a = left + k * (width + KEY_GAP)
        out.append(Button(f"clip:{k}", (round(a), top, round(a + width), top + CLIP_H), label=label, kind="clip",
                          value=str(k)))
    return out


def tab_rows(size, titles) -> list[Button]:
    w, h = size
    rows = list(titles)[:8]
    height = 64 * (len(rows) + 1) + 16
    x1, y1 = w - 16, h - DOCK_H - 6
    x0, y0 = x1 - 480, y1 - height
    out, y = [], y0 + 8
    for i, title in enumerate(rows):
        out.append(Button(f"tab:{i}", (x0 + 8, y, x1 - 76, y + 60), label=title, kind="row"))
        out.append(Button(f"tabclose:{i}", (x1 - 68, y + 2, x1 - 12, y + 58), GLYPH["close"]))
        y += 64
    out.append(Button("tabnew", (x0 + 8, y, x1 - 8, y + 60), GLYPH["add"], "New tab", kind="row"))
    return out


class PageHand:
    """The ring on the page: hold still to click, a V to drag the content, the moves as hover."""

    def __init__(self):
        self.anchor = None
        self.since = 0.0
        self.fired_at = None
        self.v = None
        self.hovered = None
        self.hovered_t = -1e9

    def reset(self) -> None:
        self.anchor, self.v = None, None

    def update(self, t: float, p, two: bool, present: bool = True) -> tuple[list[tuple[str, tuple]], float]:
        """(what to send: ('hover' | 'click', (x, y)) or ('scroll', (x, y, dy)), the hold's progress 0..1). `p`
        None: the ring is not on the page (`present`: over a control; else no hand: the next click is armed)."""
        if p is None:
            self.reset()
            if not present:
                self.fired_at = None
            return [], 0.0
        x, y = float(p[0]), float(p[1])
        if two:
            self.anchor = None
            if self.v is None:
                self.v = {"y": y, "moving": False}
                return [], 0.0
            dy = y - self.v["y"]
            if not self.v["moving"] and abs(dy) < SCROLL_DEAD_PX:
                return [], 0.0
            self.v.update(moving=True, y=y)
            return ([("scroll", (x, y, -dy * SCROLL_GAIN))] if dy else []), 0.0
        self.v = None
        out = []
        if (self.hovered is None or math.dist((x, y), self.hovered) >= HOVER_MOVE_PX) and \
                t - self.hovered_t >= HOVER_EVERY_S:
            out.append(("hover", (x, y)))
            self.hovered, self.hovered_t = (x, y), t
        if self.fired_at is not None:
            if math.dist((x, y), self.fired_at) <= REARM_PX:
                return out, 0.0
            self.fired_at = None
        if self.anchor is None or math.dist((x, y), self.anchor) > CLICK_RADIUS:
            self.anchor, self.since = (x, y), t
        progress = (t - self.since) / CLICK_HOLD_S
        if progress >= 1.0:
            out.append(("click", self.anchor))
            self.fired_at, self.anchor = self.anchor, None
            return out, 0.0
        return out, max(progress, 0.0)


class Hold:
    """A control held: pressed once after its dwell; BACKSPACE again every REPEAT_S while held."""

    def __init__(self):
        self.name = None
        self.since = 0.0
        self.fired = False
        self.last = 0.0

    def update(self, t: float, button: Button | None) -> tuple[str | None, float]:
        if button is None or not button.enabled:
            self.name = None
            return None, 0.0
        if button.name != self.name:
            self.name, self.since, self.fired = button.name, t, False
        dwell = KEY_DWELL_S if button.name.startswith("key:") else toolbar.DWELL_S
        progress = (t - self.since) / dwell
        if not self.fired and progress >= 1.0:
            self.fired, self.last = True, t
            return button.name, 1.0
        if self.fired and button.name == "key:backspace" and t - self.last >= REPEAT_S:
            self.last = t
            return button.name, 1.0
        return None, (1.0 if self.fired else min(progress, 1.0))


class Wall:
    """The dock, the keyboard, the tab list and the hand on the page; `send(word, arg)` reaches the browser."""

    def __init__(self, size, send):
        self.size = (int(size[0]), int(size[1]))
        self.send = send
        w, h = self.size
        self.page_rect = (0, 0, w, h - DOCK_H)
        self.picture_rect = self.page_rect             # where the page's picture lies (set by the board)
        self.dock = dock_buttons(self.size)
        self.keys = keyboard_keys(self.size)
        self.state: dict = {}
        self.keyboard = None                           # None | "page" | "address"
        self.dismissed = False                         # HIDE pressed (kept for the log; a new tap opens it again)
        self.now = 0.0
        self.clicked_at = -1e9                         # the hand's last click on the page
        self.opened_for = None                         # ... the click the keyboard last opened for
        self.shift = False
        self.typed = ""                                # what was typed since the keyboard opened (shown)
        self.tabs_open = False
        self.hand = PageHand()
        self.hold = Hold()
        self.held: Button | None = None
        self.progress = 0.0
        self.page_progress = 0.0
        self.log: list[str] = []
        self._layer_key = None
        self._layer = None
        self._mask = None
        self._top = 0

    # -- what the browser says -----------------------------------------------------------------------------------

    def set_state(self, state: dict) -> None:
        before = self.state.get("editing", "")
        self.state = state
        editing = state.get("editing", "")
        if (editing and self.keyboard is None and self.opened_for != self.clicked_at
                and self.now - self.clicked_at <= OPEN_AFTER_CLICK_S):
            self.opened_for = self.clicked_at              # a text box tapped: the keyboard (once for that tap)
            self.open_keyboard("page")
        elif not editing and before:
            self.dismissed = False
            if self.keyboard == "page":
                self.keyboard = None

    def open_keyboard(self, mode: str) -> None:
        self.keyboard, self.typed, self.shift, self.tabs_open = mode, "", False, False

    # -- the hand ------------------------------------------------------------------------------------------------

    def controls(self) -> list[Button]:
        """What can be pressed now, the topmost first."""
        out = []
        if self.keyboard is not None:
            out += self.keys + self.clips()
        if self.tabs_open:
            out += tab_rows(self.size, self.state.get("tabs", []))
        st = self.state
        for b in self.dock:
            b.enabled = {"back": st.get("back", False), "forward": st.get("forward", False),
                         "mic": st.get("mic", False)}.get(b.name, True)
        return out + self.dock

    def clips(self) -> list[Button]:
        private = self.state.get("editing") == "password" and self.keyboard == "page"
        return clip_buttons(self.size, self.state.get("clips") or [], private)

    def covered(self, p) -> bool:
        """Over the keyboard's or the tab list's panel (not the page)."""
        if self.keyboard is not None:
            x0, y0, x1, y1 = keyboard_rect(self.size)
            if x0 <= p[0] < x1 and y0 <= p[1] < y1:
                return True
        if self.tabs_open:
            rows = tab_rows(self.size, self.state.get("tabs", []))
            x0, y0 = min(r.rect[0] for r in rows) - 8, min(r.rect[1] for r in rows) - 8
            if p[0] >= x0 and p[1] >= y0:
                return True
        return False

    def update(self, t: float, pointer, two: bool) -> str | None:
        """Every frame. Returns 'board' when BOARD was pressed (the board comes back)."""
        self.now = t
        p = None if pointer is None else (float(pointer[0]), float(pointer[1]))
        button = next((b for b in self.controls() if b.contains(p)), None) if p is not None else None
        on_page = (p is not None and button is None and not self.covered(p)
                   and self.page_rect[0] <= p[0] < self.page_rect[2] and self.page_rect[1] <= p[1] < self.page_rect[3])
        self.held = button
        pressed, self.progress = self.hold.update(t, button)
        result = self.press(pressed) if pressed else None
        if pressed:                                     # what was pressed may go (a tab row, ENTER): the hand
            self.hand.fired_at, self.hand.anchor = p, None   # moves away before the page under it can be clicked
        sends, self.page_progress = self.hand.update(t, p if on_page else None, two and on_page, p is not None)
        for word, args in sends:
            fx, fy = self.fraction(args[0], args[1])
            if fx is None:
                continue
            self.send(word, f"{fx:.5f} {fy:.5f}" + (f" {args[2]:.1f}" if word == "scroll" else ""))
            if word == "click":
                self.clicked_at = t
        return result

    def fraction(self, x: float, y: float):
        """A wall point -> 0..1 of the page's picture (None outside it)."""
        x0, y0, x1, y1 = self.picture_rect
        if not (x0 <= x < x1 and y0 <= y < y1):
            return None, None
        return (x - x0) / (x1 - x0), (y - y0) / (y1 - y0)

    def press(self, name: str) -> str | None:
        self.log.append(name)
        nav = {"back": "back", "forward": "forward", "home": "home"}
        if name in nav:
            self.send("nav", nav[name])
        elif name == "reload":
            self.send("nav", "stop" if self.state.get("loading") else "reload")
        elif name in ("zoom_in", "zoom_out"):
            self.send("zoom", "in" if name == "zoom_in" else "out")
        elif name == "board":
            return "board"
        elif name == "mic":                              # D103: Astraa listens (pressed again: stops)
            self.keyboard, self.tabs_open = None, False
            self.send("listen", "")
        elif name == "address":
            self.open_keyboard("address")
        elif name == "keyboard":
            if self.keyboard is None:
                self.open_keyboard("page")
            else:
                self.keyboard, self.dismissed = None, True
        elif name == "tabs":
            self.tabs_open = not self.tabs_open
            if self.tabs_open:
                self.keyboard = None
        elif name.startswith("tab:"):
            self.send("tab", f"select {int(name[4:])}")
            self.tabs_open = False
        elif name.startswith("tabclose:"):
            self.send("tab", f"close {int(name[9:])}")
        elif name == "tabnew":
            self.send("tab", "new")
            self.tabs_open = False
        elif name.startswith("key:"):
            self.key(name[4:])
        elif name.startswith("clip:"):
            self.paste(int(name[5:]))
        return None

    def paste(self, k: int) -> None:
        """A Copied chip held: into the address as typed, or into the page's text box by the browser's Paste."""
        clips = self.state.get("clips") or []
        if not 0 <= k < len(clips) or self.keyboard is None:
            return
        text = str(clips[k])
        if self.keyboard == "address":
            self.typed += " ".join(text.split())
        else:
            self.send("paste", str(k))
            self.typed += " ".join(text.split())

    def key(self, value: str) -> None:
        address = self.keyboard == "address"
        if value == "hide":
            self.keyboard, self.dismissed = None, not address
        elif value == "shift":
            self.shift = not self.shift
        elif value == "backspace":
            self.typed = self.typed[:-1]
            if not address:
                self.send("key", "backspace")
        elif value == "enter":
            if address:
                if self.typed.strip():
                    self.send("go", link.quoted(self.typed.strip()))
                self.keyboard = None
            else:
                self.send("key", "enter")
                self.typed = ""
        elif value in ("left", "right"):
            if not address:
                self.send("key", value)
        else:
            text = value.upper() if self.shift and len(value) == 1 else value
            self.shift = False
            self.typed += text
            if not address:
                self.send("text", link.quoted(text))

    # -- drawing -------------------------------------------------------------------------------------------------

    def _layer_state(self):
        st = self.state
        shown = "•" * len(self.typed) if st.get("editing") == "password" and self.keyboard == "page" else self.typed
        return (st.get("title"), st.get("url"), st.get("loading"), st.get("back"), st.get("forward"),
                st.get("zoom"), tuple(st.get("tabs", [])), st.get("active"), self.keyboard, self.shift, shown,
                self.tabs_open, st.get("voice"), st.get("mic"), tuple(st.get("clips") or ()))

    def _draw_button(self, ops: list, b: Button) -> None:
        x0, y0, x1, y1 = b.rect
        f = typeset.font
        ink = P.text if b.enabled else P.off
        if b.kind == "field":
            ops.append(("rrect", (x0, y0, x1 - 1, y1 - 1), (y1 - y0) // 2, P.surface_2, None))
            url, title = self.state.get("url", ""), self.state.get("title", "")
            secure = url.startswith("https://")
            glyph = GLYPH["lock"] if secure else GLYPH["warning"] if url.startswith("http://") else GLYPH["search"]
            ops.append(("text", (x0 + 30, (y0 + y1) // 2), glyph, f(ICON, 20),
                        P.muted if secure or not url.startswith("http://") else (30, 38, 179), "mm"))
            words = title or url or "Search or type an address"
            ops.append(("text", (x0 + 54, (y0 + y1) // 2 - 9), typeset.fit(words, f(SEMI, 19), x1 - x0 - 76),
                        f(SEMI, 19), P.text if (title or url) else P.muted, "lm"))
            host = url.split("//", 1)[-1].split("/", 1)[0] if url.startswith("http") else ""
            ops.append(("text", (x0 + 54, (y0 + y1) // 2 + 13), typeset.fit(host or "Hold here to type", f(UI, 15),
                                                                            x1 - x0 - 76), f(UI, 15), P.muted, "lm"))
        elif b.kind == "pill":
            ops.append(("rrect", (x0, y0, x1 - 1, y1 - 1), (y1 - y0) // 2, P.accent, None))
            ops.append(("text", (x0 + 40, (y0 + y1) // 2), b.glyph, f(ICON, 22), P.on_accent, "mm"))
            ops.append(("text", (x0 + 68, (y0 + y1) // 2), b.label, f(SEMI, 20), P.on_accent, "lm"))
        elif b.kind == "row":
            active = b.name == f"tab:{self.state.get('active')}"
            ops.append(("rrect", (x0, y0, x1 - 1, y1 - 1), 12, P.accent_tint if active else P.surface, None))
            if b.glyph:
                ops.append(("text", (x0 + 30, (y0 + y1) // 2), b.glyph, f(ICON, 20), P.accent, "mm"))
            ops.append(("text", (x0 + (56 if b.glyph else 20), (y0 + y1) // 2),
                        typeset.fit(b.label, f(SEMI if active else UI, 19), x1 - x0 - 70), f(SEMI if active else UI, 19),
                        P.accent if b.glyph else P.text, "lm"))
        elif b.kind == "clip":
            ops.append(("rrect", (x0, y0, x1 - 1, y1 - 1), 10, P.surface, P.edge))
            ops.append(("text", (x0 + 14, (y0 + y1) // 2), typeset.fit(b.label, f(UI, 17), x1 - x0 - 26), f(UI, 17),
                        P.text, "lm"))
        elif b.name.startswith("key:"):
            special = b.kind == "special"
            enter = b.value == "enter"
            fill = P.accent if enter else (P.accent_tint if b.value == "shift" and self.shift else
                                           (226, 221, 216) if special else P.surface)
            ops.append(("rrect", (x0, y0, x1 - 1, y1 - 1), 10, fill, None if special else P.edge))
            colour = P.on_accent if enter else P.text
            if b.glyph:
                ops.append(("text", ((x0 + x1) // 2, (y0 + y1) // 2), b.glyph, f(ICON, 22), colour, "mm"))
            else:
                label = b.label.upper() if self.shift and len(b.label) == 1 else b.label
                label = "" if b.value == " " else label
                ops.append(("text", ((x0 + x1) // 2, (y0 + y1) // 2 - 1), label, f(SEMI, 24 if len(label) == 1 else 19),
                            colour, "mm"))
        else:
            if b.name == "reload" and self.state.get("loading"):
                glyph = GLYPH["stop"]
            elif b.name == "keyboard" and self.keyboard is not None:
                glyph = GLYPH["hide"]
            else:
                glyph = b.glyph
            on = (b.name == "tabs" and self.tabs_open) or (b.name == "keyboard" and self.keyboard is not None)
            if b.name == "mic" and self.state.get("voice"):                    # D103: listening: red
                ops.append(("rrect", (x0, y0, x1 - 1, y1 - 1), 16, LISTENING[::-1], None))
                ops.append(("text", ((x0 + x1) // 2, (y0 + y1) // 2), glyph, f(ICON, 26), (255, 255, 255), "mm"))
                return
            if on:
                ops.append(("rrect", (x0, y0, x1 - 1, y1 - 1), 16, P.accent_tint, None))
            ops.append(("text", ((x0 + x1) // 2, (y0 + y1) // 2), glyph, f(ICON, 26), P.accent if on else ink, "mm"))
            if b.name == "tabs":
                n = len(self.state.get("tabs", [])) or 1
                ops.append(("rrect", (x1 - 26, y0 + 4, x1 - 4, y0 + 26), 11, P.text, None))
                ops.append(("text", (x1 - 15, y0 + 15), str(n), f(SEMI, 14), P.surface, "mm"))

    def _build_layer(self) -> None:
        w, h = self.size
        layer = np.zeros((h, w, 3), np.uint8)
        mask = np.zeros((h, w), np.uint8)
        ops: list = []
        dy0 = h - DOCK_H
        layer[dy0:, :] = P.surface
        mask[dy0:, :] = 1
        cv2.line(layer, (0, dy0), (w - 1, dy0), P.edge, 1)
        for b in self.dock:
            b.enabled = {"back": self.state.get("back", False), "forward": self.state.get("forward", False),
                         "mic": self.state.get("mic", False)}.get(b.name, True)
            self._draw_button(ops, b)
        zoom = self.state.get("zoom")
        if zoom:
            zo = next(b for b in self.dock if b.name == "zoom_out")
            zi = next(b for b in self.dock if b.name == "zoom_in")
            ops.append(("text", ((zo.rect[2] + zi.rect[0]) // 2, (zo.rect[1] + zo.rect[3]) // 2), f"{zoom}",
                        typeset.font(UI, 12), P.muted, "mm"))
        if self.tabs_open:
            rows = tab_rows(self.size, self.state.get("tabs", []))
            x0, y0 = min(r.rect[0] for r in rows) - 8, min(r.rect[1] for r in rows) - 8
            x1, y1 = w - 16, h - DOCK_H - 6
            rounded_mask(mask, (x0, y0, x1, y1), 18)
            ops.append(("rrect", (x0, y0, x1, y1), 18, P.surface, P.edge, 2))
            for r in rows:
                self._draw_button(ops, r)
        if self.keyboard is not None:
            x0, y0, x1, y1 = keyboard_rect(self.size)
            rounded_mask(mask, (x0, y0, x1, y1), 20)
            ops.append(("rrect", (x0, y0, x1, y1), 20, P.surface_2, P.edge, 2))
            px0, py0 = x0 + KB_PAD, y0 + KB_PAD
            px1, py1 = x1 - KB_PAD, py0 + PREVIEW_H
            ops.append(("rrect", (px0, py0, px1, py1), 14, P.surface, P.edge))
            address = self.keyboard == "address"
            label = "Address or search" if address else ("Password" if self.state.get("editing") == "password"
                                                          else "Typing in the page")
            f = typeset.font
            ops.append(("text", (px0 + 18, (py0 + py1) // 2), label, f(SEMI, 15), P.accent, "lm"))
            shown = self._layer_state()[10]
            text_x = px0 + 40 + int(typeset.width(label, f(SEMI, 15)))
            ops.append(("text", (text_x, (py0 + py1) // 2), typeset.fit_end(shown + "|", f(UI, 22), px1 - text_x - 20),
                        f(UI, 22), P.text, "lm"))
            ctop = py1 + 8                                       # the Copied row
            ops.append(("text", (px0 + 6, ctop + CLIP_H // 2), "Copied", f(SEMI, 15), P.muted, "lm"))
            chips = self.clips()
            if chips:
                for c in chips:
                    self._draw_button(ops, c)
            else:
                ops.append(("text", (px0 + CLIP_LABEL_W, ctop + CLIP_H // 2),
                            "Texts you copy on the laptop (Ctrl+C) appear here to paste.", f(UI, 15), P.muted, "lm"))
            for k in self.keys:
                self._draw_button(ops, k)
        typeset.draw(layer, ops)
        rows = np.flatnonzero(mask.any(axis=1))
        self._top = int(rows[0]) if rows.size else h               # only the rows the layer covers are laid
        self._layer, self._mask = layer, mask.astype(bool)[:, :, None]

    def draw(self, img: np.ndarray, t: float, pointer) -> None:
        """The dock, the keyboard and the tab list on the page's picture; the held control's progress."""
        key = self._layer_state()
        if key != self._layer_key or self._layer is None:
            self._build_layer()
            self._layer_key = key
        top = self._top
        np.copyto(img[top:], self._layer[top:], where=self._mask[top:])
        b = self.held
        if b is not None and b.enabled:
            x0, y0, x1, y1 = b.rect
            radius = (y1 - y0) // 2 if b.kind in ("field", "pill") else 10 if b.name.startswith("key:") else 14
            typeset.draw(img, [("rrect", (x0 - 2, y0 - 2, x1 + 1, y1 + 1), radius + 2, None, P.accent, 3)])
            if self.progress > 0:
                cv2.line(img, (x0 + 8, y1 - 5), (x0 + 8 + int((x1 - x0 - 16) * min(self.progress, 1.0)), y1 - 5),
                         P.accent, 4, cv2.LINE_AA)
        if pointer is not None and self.page_progress > 0.05:
            centre = (int(round(pointer[0])), int(round(pointer[1])))
            cv2.ellipse(img, centre, (46, 46), -90, 0, int(360 * min(self.page_progress, 1.0)), P.accent, 6,
                        cv2.LINE_AA)
