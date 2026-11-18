"""D99, D100: the built-in browser on the whole board (the user's choice: switch board / browser, the browser used from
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

class Fakes:
    def __init__(self, found=(), picture=None):
        self.windows = list(found)
        self.picture = picture if picture is not None else np.full((1600, 2560, 3), (40, 120, 200), np.uint8)
        self.started, self.forward = [], []
        self.t = 0.0

    def board(self):
        return BrowserBoard(SIZE, lister=lambda: list(self.windows), starter=self.started.append,
                            grabber=lambda h: None if self.picture is False else self.picture,
                            forward=self.forward.append, clock=lambda: self.t, threaded=False)


def test_an_open_browser_is_brought_forward_and_shown_live_on_the_whole_board_not_moved():
    f = Fakes(found=[42])
    c = f.board()
    assert "on the board" in c.show() and c.on and f.started == []                # no second browser
    assert f.forward == [42]
    img = c.frame(0.0, None)
    assert img.shape == (720, 1280, 3) and tuple(img[400, 640]) == (40, 120, 200) and c.state == "live"
    assert c.captures == 1


def test_a_browser_started_now_is_invisible_canvas_own_full_screen_then_its_picture():
    f = Fakes()
    c = f.board()
    c.show()
    assert f.started == ["full"] and c.state == "waiting"                          # launcher.start("full")
    card = c.frame(0.0, None)
    assert (card[300:420, 300:980] < 100).any() and tuple(card[600, 100]) == (255, 255, 255)   # "Opening..."
    f.windows = [7]
    img = c.frame(0.5, None)
    assert c.state == "live" and f.forward == [7] and tuple(img[400, 640]) == (40, 120, 200)


def test_the_board_starts_the_built_in_browser_never_chrome(monkeypatch):
    from invisible_canvas.browser import launcher
    popened = []
    monkeypatch.setattr(launcher, "browser_windows", lambda lister=None: [])
    c = BrowserBoard(SIZE, lister=lambda: [], starter=lambda layout: launcher.start(
        layout, popen=lambda cmd, **kw: popened.append(cmd)), threaded=False)
    c.show()
    cmd = popened[0]
    assert cmd[1:4] == ["-m", "invisible_canvas", "browser"] and cmd[-2:] == ["--layout", "full"]
    assert not any(part.lower().endswith(("chrome.exe", "msedge.exe")) for part in cmd)


def test_holding_back_to_board_returns_and_w_toggles():
    from invisible_canvas.canvas import toolbar
    f = Fakes(found=[42])
    c = f.board()
    c.show()
    bx, by, bw, bh = c.back_rect
    back = (bx + bw / 2, by + bh / 2)
    c.frame(0.0, back)
    c.frame(toolbar.DWELL_S / 2, back)
    assert c.on                                                                    # not yet
    c.frame(toolbar.DWELL_S + 0.05, back)
    assert not c.on and c.state == "off"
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
    f.windows, f.picture = [43], None                                              # its profile switched: a new one
    f.picture = np.full((1600, 2560, 3), (40, 120, 200), np.uint8)
    c.frame(0.3, None)
    assert c.state == "live" and c.hwnd == 43


# -- the laptop's split screen -------------------------------------------------------------------------------------

class Operator:
    def __init__(self):
        self.layouts = []

    def set_layout(self, rect):
        self.layouts.append(rect)
        return True


class Listener:
    def __init__(self):
        self.words = []

    def poll(self):
        out, self.words = self.words, []
        return out

    def close(self):
        self.words = None


def split_screen(running=True, displays=(LAPTOP, PROJECTOR)):
    sent, started, listener = [], [], Listener()
    op = Operator()
    sp = SplitScreen(op, PROJECTOR, lambda: list(displays), listener=listener,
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
    assert home.apps == ("Invisible Canvas", "AI Learning", BROWSER_NAME, SETTINGS_NAME) == home.apps
    assert BROWSER_NAME == "Browser"
    assert [home_tool.APP_KEYS[ord(str(k))] for k in range(1, 5)] == [0, 1, 2, 3]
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

    def frame(self, t, pointer=None, light=None):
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
