"""D99, D100, D101: the built-in browser on the whole board, used by hand (hold to click, a V to scroll, the dock,
the wall keyboard, the tab list) (the user's choice: switch board / browser, the browser used from
the laptop), and the laptop's split screen (the browser left, Invisible Canvas right). The browser found among this
laptop's Python windows (never Chrome), started when it is not running, its live picture fitted on the board, BACK
TO BOARD held, a minimised or closed browser said, the home screen's tile and keys, W and B in the apps, the board
getting no hand while the browser is shown (nothing drawn), and the split's halves (the projector never touched).
Stand-ins for Windows: the live tests use real windows."""

import json
from datetime import datetime
from types import SimpleNamespace

import numpy as np
from test_draw_tool import run_tool
from test_home import run_home

from invisible_canvas.browser import link
from invisible_canvas.canvas.home import BROWSER_NAME, SETTINGS_NAME, HomeScreen
from invisible_canvas.display import windows
from invisible_canvas.display.browser_board import BrowserBoard
from invisible_canvas.display.split_screen import SplitScreen
from invisible_canvas.tools import draw as draw_tool
from invisible_canvas.tools import home as home_tool
from invisible_canvas.vision.gestures import OTHER, POINT

SIZE = (1280, 720)
LAPTOP = SimpleNamespace(x=0, y=0, width=2560, height=1600, primary=True)
PROJECTOR = SimpleNamespace(x=2560, y=0, width=1280, height=720, primary=False)
WORK = (0, 0, 2560, 1528)


# -- where windows go -----------------------------------------------------------------------------------------------

def test_the_laptop_display_is_never_the_projector():
    assert windows.laptop_display([LAPTOP, PROJECTOR], PROJECTOR) is LAPTOP
    assert windows.laptop_display([PROJECTOR], PROJECTOR) is None
    assert windows.outer_for((107, 100, 802, 632), (0, 0, 1920, 1080), (100, 100, 816, 639)) == (-7, 0, 1934, 1087)
    assert windows.shrink_to((9, 0, 1280, 1528), (0, 0, 1280, 1528)) == (9, 0, 1271, 1528)


def test_a_picture_is_fitted_on_the_board_on_white():
    out = windows.fit(np.full((1600, 2560, 3), (10, 20, 30), np.uint8), SIZE)
    assert out.shape == (720, 1280, 3) and tuple(out[360, 640]) == (10, 20, 30)
    tall = windows.fit(np.full((1528, 1280, 3), 0, np.uint8), SIZE)
    assert tuple(tall[360, 20]) == (255, 255, 255) and tuple(tall[360, 640]) == (0, 0, 0)   # white bars


# -- the browser on the board -----------------------------------------------------------------------------------------

PAGE = np.full((948, 1920, 3), (40, 120, 200), np.uint8)       # the browser's page (1280 x 632 at 150 %)
V = SimpleNamespace(fold_deg={"index": 10.0, "middle": 12.0, "ring": 95.0}, tip_gap=0.6, phantom_middle=False)


class Remote:
    def __init__(self):
        self.sent = []

    def send(self, word, arg=""):
        self.sent.append((word, arg))


class Inbox:
    def __init__(self):
        self.states = []

    def take(self, words):
        out = [link.Message("state", json.dumps(s)) for s in self.states] if "state" in words else []
        self.states = []
        return out


class Fakes:
    def __init__(self, found=(), picture=None):
        self.windows = list(found)
        self.picture = picture if picture is not None else PAGE
        self.started, self.forward = [], []
        self.remote, self.inbox = Remote(), Inbox()
        self.t = 0.0

    def board(self):
        return BrowserBoard(SIZE, inbox=self.inbox, remote=self.remote, lister=lambda: list(self.windows),
                            starter=self.started.append, grabber=lambda h: None if self.picture is False else self.picture,
                            forward=self.forward.append, clock=lambda: self.t, threaded=False)


def test_an_open_browser_is_brought_forward_told_the_wall_and_its_page_shown_above_the_dock():
    f = Fakes(found=[42])
    c = f.board()
    assert "on the board" in c.show() and c.on and f.started == []                # no second browser
    assert f.forward == [42] and f.remote.sent == [("wall", "1280 632")]          # the page 1:1 on the wall
    img = c.frame(0.0, None)
    assert img.shape == (720, 1280, 3) and tuple(img[300, 640]) == (40, 120, 200) and c.state == "live"
    assert tuple(img[700, 640]) != (40, 120, 200)                                  # the dock below the page
    assert c.captures == 1


def test_a_browser_started_now_is_invisible_canvas_own_then_told_the_wall_and_pictured():
    f = Fakes()
    c = f.board()
    c.show()
    assert f.started == ["full"] and c.state == "waiting" and f.remote.sent == []   # launcher.start("full")
    card = c.frame(0.0, None)
    assert (card[250:380, 300:980] < 100).any()                                    # "Opening the browser..."
    f.windows = [7]
    img = c.frame(0.5, None)
    assert c.state == "live" and f.forward == [7] and ("wall", "1280 632") in f.remote.sent
    assert tuple(img[300, 640]) == (40, 120, 200)


def test_the_wall_is_told_again_until_the_browser_says_it_is_on_the_wall():
    f = Fakes(found=[42])
    c = f.board()
    c.show()
    f.t = 2.0
    c.frame(2.0, None)
    assert f.remote.sent.count(("wall", "1280 632")) == 2                          # no state yet: told again
    f.inbox.states = [{"wall": True, "url": "https://a.org", "title": "A", "tabs": ["A"], "active": 0}]
    f.t = 5.0
    c.frame(5.0, None)
    assert f.remote.sent.count(("wall", "1280 632")) == 2                          # now it is: not again


def test_the_board_starts_the_built_in_browser_never_chrome(monkeypatch):
    from invisible_canvas.browser import launcher
    popened = []
    c = BrowserBoard(SIZE, remote=Remote(), lister=lambda: [], starter=lambda layout: launcher.start(
        layout, popen=lambda cmd, **kw: popened.append(cmd)), threaded=False)
    c.show()
    cmd = popened[0]
    assert cmd[1:4] == ["-m", "invisible_canvas", "browser"] and cmd[-2:] == ["--layout", "full"]
    assert not any(part.lower().endswith(("chrome.exe", "msedge.exe")) for part in cmd)


def _hold(c, point, start, seconds, step=0.05, shape=None):
    t = start
    while t <= start + seconds + 1e-9 and c.on:                                    # as the apps: only while shown
        c.frame(t, point, None, shape=shape)
        t += step
    return t


def test_holding_board_returns_to_the_board_and_w_toggles():
    from invisible_canvas.canvas import toolbar
    f = Fakes(found=[42])
    c = f.board()
    c.show()
    board = next(b for b in c.wall.dock if b.name == "board")
    point = ((board.rect[0] + board.rect[2]) / 2, (board.rect[1] + board.rect[3]) / 2)
    _hold(c, point, 0.0, toolbar.DWELL_S / 2)
    assert c.on                                                                    # not yet
    _hold(c, point, toolbar.DWELL_S / 2 + 0.05, toolbar.DWELL_S)
    assert not c.on and c.state == "off" and f.remote.sent[-1] == ("unwall", "")  # the browser leaves the wall
    assert "on the board" in c.toggle() and c.on and c.toggle() == "Back to the board." and not c.on


def test_a_minimised_or_closed_browser_is_said_and_a_new_window_followed():
    f = Fakes(found=[42])
    c = f.board()
    c.show()
    c.frame(0.0, None)
    f.picture = False                                                              # minimised: no picture
    c.frame(0.1, None)
    assert c.state == "minimised"
    f.windows = []
    c.frame(0.2, None)
    assert c.state == "closed" and c.on                                            # W still returns
    f.windows, f.picture = [43], PAGE                                              # its profile switched: a new one
    c.frame(0.3, None)
    assert c.state == "live" and c.hwnd == 43 and f.remote.sent[-1] == ("wall", "1280 632")


# -- the hand on the page --------------------------------------------------------------------------------------------

def wall_with(state=None):
    from invisible_canvas.display.browser_wall import Wall
    sent = []
    w = Wall(SIZE, lambda word, arg="": sent.append((word, arg)))
    w.set_state(state or {"wall": True, "url": "https://a.org", "title": "A", "back": True, "forward": False,
                          "loading": False, "editing": "", "tabs": ["A", "B"], "active": 0, "zoom": 100})
    return w, sent


def test_holding_still_on_the_page_clicks_there_once():
    from invisible_canvas.display import browser_wall as bw
    w, sent = wall_with()
    t = 0.0
    while t < bw.CLICK_HOLD_S - 0.1:
        w.update(t, (640 + (t * 20) % 6, 316), False)                              # a little wander: still held
        t += 0.05
    assert not [s for s in sent if s[0] == "click"]
    while t < bw.CLICK_HOLD_S + 0.3:
        w.update(t, (640, 316), False)
        t += 0.05
    clicks = [s for s in sent if s[0] == "click"]
    assert len(clicks) == 1
    fx, fy = (float(v) for v in clicks[0][1].split())
    assert abs(fx - 0.5) < 0.01 and abs(fy - 0.5) < 0.01                           # the page's middle
    while t < 3.0:                                                                  # still held: no second click
        w.update(t, (642, 318), False)
        t += 0.05
    assert len([s for s in sent if s[0] == "click"]) == 1
    w.update(t, (800, 316), False)                                                 # moved away: armed again
    t += 0.05
    while t < 3.0 + bw.CLICK_HOLD_S + 0.3:
        w.update(t, (800, 316), False)
        t += 0.05
    assert len([s for s in sent if s[0] == "click"]) == 2


def test_a_moving_hand_never_clicks_and_hovers_at_most_ten_times_a_second():
    w, sent = wall_with()
    for i in range(60):                                                            # 3 s moving across the page
        w.update(i * 0.05, (100 + i * 18, 300), False)
    assert not [s for s in sent if s[0] == "click"]
    assert 10 <= len([s for s in sent if s[0] == "hover"]) <= 31


def test_two_fingers_drag_the_content_as_on_a_touch_screen():
    from invisible_canvas.display import browser_wall as bw
    w, sent = wall_with()
    w.update(0.0, (640, 400), True)
    w.update(0.05, (640, 395), True)                                               # under the dead zone: nothing
    assert not [s for s in sent if s[0] == "scroll"]
    w.update(0.10, (640, 380), True)                                               # the hand up 20 px
    w.update(0.15, (640, 340), True)                                               # and 40 more
    scrolls = [float(s[1].split()[2]) for s in sent if s[0] == "scroll"]
    assert scrolls == [20 * bw.SCROLL_GAIN, 40 * bw.SCROLL_GAIN]                   # the content up: further down
    assert not [s for s in sent if s[0] == "click"]


def test_the_dock_goes_back_reloads_zooms_and_a_disabled_button_does_nothing():
    from invisible_canvas.canvas import toolbar
    w, sent = wall_with()

    def press(name, t0):
        b = next(b for b in w.dock if b.name == name)
        p = ((b.rect[0] + b.rect[2]) / 2, (b.rect[1] + b.rect[3]) / 2)
        t = t0
        while t <= t0 + toolbar.DWELL_S + 0.1:
            w.update(t, p, False)
            t += 0.05
        w.update(t, None, False)
        return t + 0.05

    t = press("back", 0.0)
    t = press("forward", t)                                                        # forward: nothing to go to
    t = press("reload", t)
    t = press("zoom_in", t)
    assert sent == [("nav", "back"), ("nav", "reload"), ("zoom", "in")]
    w.set_state(dict(w.state, loading=True))
    press("reload", t)
    assert sent[-1] == ("nav", "stop")                                             # while loading: STOP


def _press_key(w, value, t0):
    from invisible_canvas.display import browser_wall as bw
    k = next(k for k in w.keys if k.value == value)
    p = ((k.rect[0] + k.rect[2]) / 2, (k.rect[1] + k.rect[3]) / 2)
    t = t0
    while t <= t0 + bw.KEY_DWELL_S + 0.05:
        w.update(t, p, False)
        t += 0.05
    w.update(t, None, False)
    return t + 0.05


def _tap_page(w, point=(300, 200), start=0.0):
    """Hold still on the page until it clicks (as the hand does on a text box)."""
    from invisible_canvas.display import browser_wall as bw
    t = start
    while w.clicked_at < start and t < start + bw.CLICK_HOLD_S + 1.0:
        w.update(t, point, False)
        t += 0.05
    return t


def test_the_wall_keyboard_opens_when_a_text_box_is_tapped_not_when_a_page_focuses_one():
    w, sent = wall_with()
    w.set_state(dict(w.state, editing="text"))                                     # a page focused its search box
    assert w.keyboard is None                                                       # by itself: no keyboard
    t = _tap_page(w)
    w.set_state(dict(w.state, editing="text"))                                     # the hand tapped a text box
    assert w.keyboard == "page"
    sent.clear()
    t = _press_key(w, "h", t + 0.5)
    t = _press_key(w, "shift", t)
    t = _press_key(w, "i", t)
    t = _press_key(w, " ", t)
    t = _press_key(w, "backspace", t)
    _press_key(w, "enter", t)
    assert sent == [("text", "h"), ("text", "I"), ("text", "%20"), ("key", "backspace"), ("key", "enter")]
    w.set_state(dict(w.state, editing=""))                                         # the box left: closed
    assert w.keyboard is None


def _hold_control(w, name, t0):
    """The hand held on a control of the wall (a chip, a key) until it is pressed."""
    from invisible_canvas.canvas import toolbar
    b = next(c for c in w.controls() if c.name == name)
    p = ((b.rect[0] + b.rect[2]) / 2, (b.rect[1] + b.rect[3]) / 2)
    t = t0
    while t <= t0 + toolbar.DWELL_S + 0.1:
        w.update(t, p, False)
        t += 0.05
    w.update(t, None, False)
    return t + 0.05


def test_the_copied_row_pastes_a_copied_text_into_the_page_or_the_address_and_hides_it_for_a_password():
    # the user: "add a clipboard in the keyboard when we type in Astraa so the copied texts would be there"
    w, sent = wall_with()
    assert w.clips() == []                                                          # nothing copied yet
    w.set_state(dict(w.state, clips=["Photosynthesis makes glucose.", "line one\nline two"]))
    t = _tap_page(w)
    w.set_state(dict(w.state, editing="text"))
    chips = w.clips()
    assert [c.name for c in chips] == ["clip:0", "clip:1"] and chips[1].label == "line one line two"
    assert all(c.rect[3] - c.rect[1] >= 42 for c in chips)                         # big enough for a hand
    sent.clear()
    t = _hold_control(w, "clip:0", t + 0.5)
    assert sent == [("paste", "0")] and w.typed == "Photosynthesis makes glucose."  # the browser's own Paste
    w.set_state(dict(w.state, editing="password"))
    assert [c.label for c in w.clips()] == ["Copied 1", "Copied 2"]                 # a password box: never shown
    img = np.full((720, 1280, 3), 250, np.uint8)
    w.draw(img, t, None)
    w.set_state(dict(w.state, editing=""))
    w.open_keyboard("address")
    sent.clear()
    t = _hold_control(w, "clip:1", t + 0.5)
    assert sent == [] and w.typed == "line one line two"                           # into the address, as typed
    _press_key(w, "enter", t)
    assert sent == [("go", link.quoted("line one line two"))]


def test_backspace_repeats_while_held_and_hide_keeps_it_closed_until_a_box_is_tapped_again():
    from invisible_canvas.display import browser_wall as bw
    w, sent = wall_with(None)
    t0 = _tap_page(w)
    w.set_state(dict(w.state, editing="text"))
    sent.clear()
    k = next(k for k in w.keys if k.value == "backspace")
    p = ((k.rect[0] + k.rect[2]) / 2, (k.rect[1] + k.rect[3]) / 2)
    t = t0 + 0.5
    while t < t0 + 0.5 + bw.KEY_DWELL_S + 3 * bw.REPEAT_S + 0.05:
        w.update(t, p, False)
        t += 0.05
    assert sent.count(("key", "backspace")) >= 3
    t = _press_key(w, "hide", t + 0.1)
    assert w.keyboard is None and w.dismissed
    w.set_state(dict(w.state, editing="text"))                                     # still the same box: closed
    assert w.keyboard is None
    w.update(t + 3.0, None, False)
    _tap_page(w, (500, 200), t + 3.1)                                              # tapped again: open again
    w.set_state(dict(w.state, editing="text"))
    assert w.keyboard == "page"


def test_the_address_is_typed_on_the_wall_and_opened_with_enter():
    from invisible_canvas.canvas import toolbar
    w, sent = wall_with()
    field = next(b for b in w.dock if b.name == "address")
    p = ((field.rect[0] + field.rect[2]) / 2, (field.rect[1] + field.rect[3]) / 2)
    t = 0.0
    while t <= toolbar.DWELL_S + 0.1:
        w.update(t, p, False)
        t += 0.05
    w.update(t, None, False)
    assert w.keyboard == "address"
    for ch in "cells":
        t = _press_key(w, ch, t + 0.05)
    assert sent == []                                                              # nothing sent while typing
    _press_key(w, "enter", t)
    assert sent == [("go", "cells")] and w.keyboard is None


def test_the_tab_list_switches_closes_and_opens_tabs():
    from invisible_canvas.canvas import toolbar
    from invisible_canvas.display.browser_wall import tab_rows
    w, sent = wall_with()
    w.press("tabs")
    assert w.tabs_open

    def hold(name, t0):
        b = next(b for b in tab_rows(SIZE, w.state["tabs"]) if b.name == name)
        p = ((b.rect[0] + b.rect[2]) / 2, (b.rect[1] + b.rect[3]) / 2)
        t = t0
        while t <= t0 + toolbar.DWELL_S + 0.1:
            w.update(t, p, False)
            t += 0.05
        w.update(t, None, False)
        return t + 0.05

    t = hold("tabclose:0", 0.0)
    assert sent[-1] == ("tab", "close 0") and w.tabs_open
    row = next(b for b in tab_rows(SIZE, w.state["tabs"]) if b.name == "tab:1")
    p = ((row.rect[0] + row.rect[2]) / 2, (row.rect[1] + row.rect[3]) / 2)
    for i in range(int((toolbar.DWELL_S + 2.0) / 0.05)):                           # held, then still held where the
        w.update(t + i * 0.05, p, False)                                           # row was (the list is gone)
    assert ("tab", "select 1") in sent and not w.tabs_open
    assert not [s for s in sent if s[0] == "click"]                                # the page under it is not clicked
    t += toolbar.DWELL_S + 2.1
    w.update(t, None, False)
    w.press("tabs")
    hold("tabnew", t)
    assert ("tab", "new") in sent and not [s for s in sent if s[0] == "click"]


def test_a_v_on_the_board_frame_scrolls_the_page():
    f = Fakes(found=[42])
    c = f.board()
    c.show()
    for i, y in enumerate((400, 400, 380, 350)):
        c.frame(i * 0.05, (640, y), None, shape=V)
    assert [s for s in f.remote.sent if s[0] == "scroll"]
    assert not [s for s in f.remote.sent if s[0] == "click"]


def test_the_wall_layer_is_drawn_once_and_the_page_shows_around_the_panels():
    w, _ = wall_with()
    w.set_state(dict(w.state, editing="text"))
    img = np.full((720, 1280, 3), (40, 120, 200), np.uint8)
    w.draw(img, 0.0, None)
    layer = w._layer
    w.draw(img.copy(), 0.1, None)
    assert w._layer is layer                                                       # nothing changed: not redrawn
    x0, y0, x1, y1 = __import__("invisible_canvas.display.browser_wall", fromlist=["keyboard_rect"]).keyboard_rect(SIZE)
    assert tuple(img[y0 + 1, x0 + 1]) == (40, 120, 200)                            # a rounded corner: the page
    assert tuple(img[y0 - 10, 640]) == (40, 120, 200)                              # above the keyboard: the page


# -- the laptop's split screen -------------------------------------------------------------------------------------

class Operator:
    def __init__(self):
        self.layouts = []

    def set_layout(self, rect):
        self.layouts.append(rect)
        return True


class Listener:
    """A stand-in for the link's listener: `words` are what the browser said."""

    def __init__(self):
        self.words = []

    def poll(self):
        out, self.words = [link.Message(w) for w in self.words], []
        return out

    def close(self):
        self.words = None


def split_screen(running=True, displays=(LAPTOP, PROJECTOR)):
    sent, started, listener = [], [], Listener()
    op = Operator()
    sp = SplitScreen(op, PROJECTOR, lambda: list(displays), inbox=link.Mailbox(listener),
                     send=lambda port, word: sent.append((port, word)) or True, starter=started.append,
                     lister=lambda: [5] if running else [], area_of=lambda d: WORK)
    return sp, op, sent, started, listener


def test_b_puts_this_app_on_the_right_half_and_tells_the_browser_the_left():
    sp, op, sent, started, _ = split_screen()
    assert "Split screen" in sp.toggle() and sp.on
    assert op.layouts == [(1280, 0, 1280, 1528)]                                   # the right half of the laptop
    assert sent == [(link.browser_port(), "split")] and started == []
    assert sp.toggle() == "Split screen off." and not sp.on
    assert op.layouts[-1] is None and sent[-1] == (link.browser_port(), "full")


def test_the_split_starts_the_browser_on_the_left_when_it_is_not_running():
    sp, op, sent, started, _ = split_screen(running=False)
    sp.open()
    assert started == ["split"] and sent == []


def test_the_browser_s_split_button_moves_this_app_without_an_echo():
    sp, op, sent, started, listener = split_screen()
    listener.words = ["split"]
    assert "Split screen" in sp.poll() and sp.on and op.layouts == [(1280, 0, 1280, 1528)]
    assert sent == [] and started == []                                            # the browser placed itself
    listener.words = ["split"]
    assert sp.poll() is None                                                       # already on: nothing again
    listener.words = ["unsplit"]
    assert sp.poll() == "Split screen off." and op.layouts[-1] is None and sent == []


def test_no_split_without_a_laptop_screen_and_the_projector_is_never_a_half():
    sp, op, sent, started, _ = split_screen(displays=(PROJECTOR,))
    assert "needs the laptop's own screen" in sp.open() and not sp.on and op.layouts == [] and sent == []
    sp, op, *_ = split_screen()
    sp.open()
    left, right = windows.halves(WORK)
    for half in (left, right, op.layouts[0]):
        assert not windows._overlaps(half, (PROJECTOR.x, PROJECTOR.y, PROJECTOR.width, PROJECTOR.height))


def test_the_split_layout_shows_the_wall_and_the_camera_and_ignores_clicks():
    from invisible_canvas.display.operator import OperatorWindow
    op = OperatorWindow((1280, 720), None)
    op.split_size = (1264, 1488)
    op.layout = (1280, 0, 1280, 1528)
    wall = np.full((720, 1280, 3), (200, 100, 50), np.uint8)
    op.board_source = SimpleNamespace(last=wall)
    out = op.split_frame(np.full((720, 1280, 3), 90, np.uint8), ["HOME", "!a warning"])
    assert out.shape == (1488, 1264, 3)
    assert tuple(out[300, 632]) == (200, 100, 50)                                  # the wall, at the top
    assert tuple(out[int(1264 * 720 / 1280) + 60, 100]) == (90, 90, 90)            # the camera, below
    clicked = []
    op.on_mouse = lambda *a: clicked.append(a)
    op._mouse(1, 10, 10, 0, None)
    assert clicked == []                                                           # the mirror is not the camera


# -- the home screen, the keys, the apps ----------------------------------------------------------------------------

def test_the_home_screen_has_the_browser_and_keys_in_the_tiles_order():
    home = HomeScreen(SIZE, "Raipur")
    assert home.apps == ("Invisible Canvas", "AI Learning", BROWSER_NAME, SETTINGS_NAME, "Virtual Lab",
                         "Document Studio")                                  # D104, D107
    assert BROWSER_NAME == "Astraa"                                              # D102
    assert [home_tool.APP_KEYS[ord(str(k))] for k in range(1, 7)] == [0, 1, 2, 3, 4, 5]
    img = home.frame(datetime(2026, 11, 18, 10, 24), None, {})
    cx, cy = home.centre_of(2)
    assert (img[cy - 30:cy + 30, cx - 30:cx + 30].min(axis=2) > 230).sum() > 150  # the globe


class BoardStub:
    def __init__(self):
        self.on, self.calls = False, []

    def show(self):
        self.on = True
        self.calls.append("show")
        return "The browser on the board"

    def hide(self):
        self.on = False
        self.calls.append("hide")
        return "Back to the board."

    def toggle(self):
        return self.hide() if self.on else self.show()

    def frame(self, t, pointer=None, light=None, shape=None):
        self.calls.append("frame")
        return np.full((720, 1280, 3), 77, np.uint8)


class SplitStub:
    def __init__(self, words=()):
        self.on, self.calls, self.words = False, [], list(words)

    def toggle(self):
        self.on = not self.on
        self.calls.append("toggle")
        return "Split screen: ..." if self.on else "Split screen off."

    def poll(self):
        self.calls.append("poll")
        return self.words.pop(0) if self.words else None


def test_the_home_loop_shows_the_browser_on_the_board_with_its_tile_and_w(monkeypatch):
    code, log = run_home(monkeypatch, [], [ord("3"), -1, ord("w"), -1, ord("w")], check=False, browser=None)
    assert code == 0                                                               # no browser in that session
    monkeypatch.undo()
    stub = BoardStub()
    code, log = run_home(monkeypatch, [], [ord("3"), -1, ord("w"), -1, ord("w")], check=False, browser=stub)
    assert code == 0 and log["launched"] == [] and log["checks"] == 1
    assert [c for c in stub.calls if c != "frame"] == ["show", "hide", "show"]
    assert any((f == 77).all() for f in log["shown"])                             # the browser's picture


def test_b_on_the_home_screen_toggles_the_split_and_the_browser_is_heard(monkeypatch):
    split = SplitStub(words=[None, "Split screen: the browser on the left"])
    code, log = run_home(monkeypatch, [], [-1, ord("b"), -1, ord("B")], check=False, split=split)
    assert code == 0 and split.calls.count("toggle") == 2 and "poll" in split.calls and not split.on


def test_w_and_b_in_invisible_canvas_and_not_while_typing():
    from invisible_canvas.canvas.model import Canvas
    from invisible_canvas.canvas.toolbar import Toolbar
    from invisible_canvas.interaction.drawing import DrawingController
    from invisible_canvas.tools.draw import handle_keys
    ctl = DrawingController(Canvas(SIZE), Toolbar(SIZE, ai=True))
    toggled = []
    handle_keys([ord("w"), ord("b")], ctl, 0.0, {"until": 0.0}, [], lambda: None,
                toggle_browser=lambda: toggled.append("w"), toggle_split=lambda: toggled.append("b"))
    assert toggled == ["w", "b"]
    ctl.panel = {"state": "asking", "question": "", "since": 0.0, "action": "ask"}   # an ASK question typed
    assert ctl.typing
    handle_keys([ord("w"), ord("b")], ctl, 0.0, {"until": 0.0}, [], lambda: None,
                toggle_browser=lambda: toggled.append("w"), toggle_split=lambda: toggled.append("b"))
    assert toggled == ["w", "b"]


def test_while_the_browser_is_on_the_board_the_hand_draws_nothing_and_the_board_is_kept(tmp_path, monkeypatch):
    stub = BoardStub()
    stub.on = True

    def schedule(s, mapper):
        if s < 0.25:
            return OTHER, (300.0, 300.0)
        if s < 0.75:
            return POINT, (300.0 + 600 * (s - 0.25), 300.0)                     # a line, as when drawing
        return OTHER, (600.0, 300.0)

    code, config, shown = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "1.2"], schedule,
                                   browser=stub)
    assert code == 0
    report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
    assert report["strokes_on_canvas"] == 0                                        # nothing drawn under it
    assert any((f == 77).all() for f in shown) and "frame" in stub.calls          # the browser's picture shown


def test_drawing_goes_on_in_the_split_screen_and_the_browser_is_heard(tmp_path, monkeypatch):
    split = SplitStub(words=[None, None, "Split screen: the browser on the left"])
    split.on = True

    def schedule(s, mapper):
        if s < 0.25:
            return OTHER, (300.0, 300.0)
        if s < 0.75:
            return POINT, (300.0 + 600 * (s - 0.25), 300.0)
        return OTHER, (600.0, 300.0)

    code, config, shown = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "1.2"], schedule,
                                   split=split)
    assert code == 0
    report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
    assert report["strokes_on_canvas"] == 1                                        # the split never stops drawing
    assert split.calls.count("poll") > 3


# -- D103: Astraa's mic on the wall ---------------------------------------------------------------------------------

def test_the_dock_s_mic_asks_astraa_to_listen_and_shows_it_listening():
    from invisible_canvas.canvas import toolbar
    from invisible_canvas.display import browser_wall as bw
    w, sent = wall_with()                                                           # a browser with no mic
    mic = next(b for b in w.dock if b.name == "mic")
    address = next(b for b in w.dock if b.name == "address")
    keyboard = next(b for b in w.dock if b.name == "keyboard")
    assert address.rect[2] < mic.rect[0] < mic.rect[2] < keyboard.rect[0]           # between the address and keys
    p = ((mic.rect[0] + mic.rect[2]) / 2, (mic.rect[1] + mic.rect[3]) / 2)
    t = 0.0
    while t <= toolbar.DWELL_S + 0.1:
        w.update(t, p, False)
        t += 0.05
    assert ("listen", "") not in sent                                               # no mic there: greyed
    w.set_state(dict(w.state, mic=True))
    w.update(t, None, False)
    w.open_keyboard("page")
    t += 0.1
    start = t
    while t <= start + toolbar.DWELL_S + 0.1:
        w.update(t, p, False)
        t += 0.05
    assert sent.count(("listen", "")) == 1 and w.keyboard is None                   # pressed once; keys out of the way
    page = np.full((720, 1280, 3), 230, np.uint8)
    w.draw(page, t, None)
    idle = page[mic.rect[1] + 6, mic.rect[0] + 6].copy()
    w.set_state(dict(w.state, voice="listening"))
    w.draw(page, t, None)
    red = page[mic.rect[1] + 6, mic.rect[0] + 6]
    assert tuple(red) == bw.LISTENING[::-1] and tuple(idle) != tuple(red)            # red while it listens


def test_the_board_says_listening_while_astraa_listens():
    f = Fakes(found=[42])
    c = f.board()
    c.show()
    f.t = 20.0                                                                       # the first hint gone
    f.inbox.states = [{"wall": True, "url": "https://a.org", "title": "A", "tabs": ["A"], "active": 0, "mic": True,
                       "voice": "listening"}]
    img = c.frame(20.0, None)
    plain = c.frame(20.1, None)                                                      # same state: same toast
    f.inbox.states = [{"wall": True, "url": "https://a.org", "title": "A", "tabs": ["A"], "active": 0, "mic": True,
                       "voice": ""}]
    quiet = c.frame(20.2, None)
    band = (slice(560, 630), slice(400, 880))
    assert (img[band].max(axis=2) < 60).sum() > 2000 and np.array_equal(img[band], plain[band])   # the dark toast
    assert (quiet[band].max(axis=2) < 60).sum() < 50                                              # gone after


def test_settings_hold_to_click_time_is_the_wall_s(monkeypatch):
    """D103: Settings > Astraa's hold time (`set_click_hold`, applied by home / draw / learn) times the click."""
    from invisible_canvas.display import browser_wall as bw
    monkeypatch.setattr(bw, "CLICK_HOLD_S", bw.CLICK_HOLD_S)                        # restored after the test
    for hold in (0.6, 1.2):
        bw.set_click_hold(hold)
        w, sent = wall_with()
        t = 0.0
        while not any(word == "click" for word, _ in sent) and t < 3.0:
            w.update(t, (640, 316), False)
            t += 0.05
        assert hold - 0.01 <= t - 0.05 <= hold + 0.06                                # clicked after that hold
