"""D99: Chrome on the whole board (the user's choice: switch board / Chrome, Chrome used from the laptop). Finding the
browser, placing it on the laptop in the board's shape (never on the projector), its live picture fitted on the
board, BACK TO BOARD held, a Chrome minimised or closed said, the home screen's tile and keys, W in the apps, and the
board getting no hand while Chrome is shown (nothing drawn). Stand-ins for Windows: the live test uses real windows."""

import json
from datetime import datetime
from types import SimpleNamespace

import numpy as np
from test_draw_tool import run_tool
from test_home import run_home

from invisible_canvas.canvas.home import CHROME_NAME, SETTINGS_NAME, HomeScreen
from invisible_canvas.display import browser
from invisible_canvas.display.chrome_board import ChromeBoard
from invisible_canvas.tools import draw as draw_tool
from invisible_canvas.tools import home as home_tool
from invisible_canvas.vision.gestures import OTHER, POINT

SIZE = (1280, 720)
LAPTOP = SimpleNamespace(x=0, y=0, width=2560, height=1600, primary=True)
PROJECTOR = SimpleNamespace(x=2560, y=0, width=1280, height=720, primary=False)
WORK = (0, 0, 2560, 1528)
CHROME = browser.Browser("Chrome", "chrome.exe", "chrome.exe")


# -- the browser and where it goes ----------------------------------------------------------------------------------

def test_chrome_is_found_from_app_paths_then_its_folders_then_edge():
    assert browser.find_browser(app_path=lambda exe: "C:\\c\\chrome.exe" if exe == "chrome.exe" else None,
                                folders=lambda: [], exists=lambda p: False).name == "Chrome"
    found = browser.find_browser(app_path=lambda exe: None, folders=lambda: ["C:\\Program Files"],
                                 exists=lambda p: p.endswith("chrome.exe"))
    assert found.path.endswith("Google\\Chrome\\Application\\chrome.exe")
    edge = browser.find_browser(app_path=lambda exe: "C:\\e\\msedge.exe" if exe == "msedge.exe" else None,
                                folders=lambda: [], exists=lambda p: False)
    assert edge.name == "Edge"
    assert browser.find_browser(app_path=lambda exe: None, folders=lambda: [], exists=lambda p: False) is None


def test_chrome_goes_on_the_laptop_in_the_board_s_shape_never_on_the_projector():
    assert browser.laptop_display([LAPTOP, PROJECTOR], PROJECTOR) is LAPTOP
    assert browser.laptop_display([PROJECTOR], PROJECTOR) is None
    assert browser.board_shaped(WORK, SIZE) == (0, 0, 1920, 1080)                 # a 1280 x 720 page at 150 %
    assert browser.board_shaped((0, 0, 1366, 728), SIZE) == (0, 0, 1294, 728)     # a small laptop: as tall as it can
    assert browser.outer_for((107, 100, 802, 632), (0, 0, 1920, 1080), (100, 100, 816, 639)) == (-7, 0, 1934, 1087)
    assert browser.shrink_to((9, 0, 1280, 1528), (0, 0, 1280, 1528)) == (9, 0, 1271, 1528)


def test_a_picture_is_fitted_on_the_board_on_white():
    out = browser.fit(np.full((1080, 1920, 3), (10, 20, 30), np.uint8), SIZE)
    assert out.shape == (720, 1280, 3) and tuple(out[360, 640]) == (10, 20, 30)
    tall = browser.fit(np.full((1528, 1280, 3), 0, np.uint8), SIZE)
    assert tuple(tall[360, 20]) == (255, 255, 255) and tuple(tall[360, 640]) == (0, 0, 0)   # white bars


# -- Chrome on the board --------------------------------------------------------------------------------------------

class Fakes:
    def __init__(self, windows=(), picture=None, browser_found=CHROME):
        self.windows, self.browser = list(windows), browser_found
        self.picture = picture if picture is not None else np.full((1080, 1920, 3), (40, 120, 200), np.uint8)
        self.launched, self.placed, self.forward = [], [], []
        self.t = 0.0

    def board(self, displays=(LAPTOP, PROJECTOR)):
        return ChromeBoard(SIZE, PROJECTOR, lambda: list(displays), finder=lambda: self.browser,
                           launcher=self.launched.append, lister=lambda exe: list(self.windows),
                           placer=lambda h, r, f=None: self.placed.append((h, r, f)) or True,
                           area_of=lambda d: WORK, grabber=lambda h: None if self.picture is False else self.picture,
                           forward=self.forward.append, clock=lambda: self.t, threaded=False)


def test_an_open_chrome_is_put_in_the_board_s_shape_and_shown_live_on_the_whole_board():
    f = Fakes(windows=[42])
    c = f.board()
    assert "on the board" in c.show() and c.on and f.launched == []                # no second Chrome
    assert f.placed == [(42, (0, 0, 1920, 1080), (2560, 0, 1280, 720))] and f.forward == [42]
    img = c.frame(0.0, None)
    assert img.shape == (720, 1280, 3) and tuple(img[400, 640]) == (40, 120, 200) and c.state == "live"
    assert c.captures == 1


def test_a_chrome_started_now_shows_a_card_then_its_picture():
    f = Fakes()
    c = f.board()
    c.show()
    assert len(f.launched) == 1 and c.state == "waiting"
    card = c.frame(0.0, None)
    assert (card[300:420, 300:980] < 100).any() and tuple(card[600, 100]) == (255, 255, 255)   # "Opening Chrome"
    f.windows = [7]
    img = c.frame(0.5, None)
    assert c.state == "live" and f.placed[0][0] == 7 and tuple(img[400, 640]) == (40, 120, 200)


def test_holding_back_to_board_returns_and_w_toggles():
    from invisible_canvas.canvas import toolbar
    f = Fakes(windows=[42])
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


def test_a_minimised_or_closed_chrome_is_said_and_nothing_found_is_said():
    f = Fakes(windows=[42])
    c = f.board()
    c.show()
    c.frame(0.0, None)
    f.picture = False                                                              # minimised: no picture
    c.frame(0.1, None)
    assert c.state == "minimised"
    f.windows = []
    c.frame(0.2, None)
    assert c.state == "closed" and c.on                                            # W still returns
    assert "Neither Chrome nor Edge" in Fakes(browser_found=None).board().show()


# -- the home screen, the keys, the apps ----------------------------------------------------------------------------

def test_the_home_screen_has_chrome_and_keys_in_the_tiles_order():
    home = HomeScreen(SIZE, "Raipur")
    assert home.apps == ("Invisible Canvas", "AI Learning", CHROME_NAME, SETTINGS_NAME)
    assert [home_tool.APP_KEYS[ord(str(k))] for k in range(1, 5)] == [0, 1, 2, 3]
    img = home.frame(datetime(2026, 11, 18, 10, 24), None, {})
    cx, cy = home.centre_of(2)
    assert (img[cy - 30:cy + 30, cx - 30:cx + 30].min(axis=2) > 230).sum() > 150  # the globe


class ChromeStub:
    def __init__(self):
        self.on, self.calls = False, []

    def show(self):
        self.on = True
        self.calls.append("show")
        return "Chrome on the board"

    def hide(self):
        self.on = False
        self.calls.append("hide")
        return "Back to the board."

    def toggle(self):
        return self.hide() if self.on else self.show()

    def frame(self, t, pointer=None, light=None):
        self.calls.append("frame")
        return np.full((720, 1280, 3), 77, np.uint8)


def test_the_home_loop_shows_chrome_on_the_board_with_its_tile_and_w(monkeypatch):
    stub = ChromeStub()
    code, log = run_home(monkeypatch, [], [ord("3"), -1, ord("w"), -1, ord("w")], check=False, chrome=None)
    assert code == 0                                                               # no Chrome in that session
    monkeypatch.undo()
    stub = ChromeStub()
    code, log = run_home(monkeypatch, [], [ord("3"), -1, ord("w"), -1, ord("w")], check=False, chrome=stub)
    assert code == 0 and log["launched"] == [] and log["checks"] == 1
    assert [c for c in stub.calls if c != "frame"] == ["show", "hide", "show"]
    assert any((f == 77).all() for f in log["shown"])                             # Chrome's picture on the board


def test_w_toggles_chrome_in_invisible_canvas_and_not_while_typing():
    from invisible_canvas.canvas.model import Canvas
    from invisible_canvas.canvas.toolbar import Toolbar
    from invisible_canvas.interaction.drawing import DrawingController
    from invisible_canvas.tools.draw import handle_keys
    ctl = DrawingController(Canvas(SIZE), Toolbar(SIZE, ai=True))
    toggled = []
    handle_keys([ord("w")], ctl, 0.0, {"until": 0.0}, [], lambda: None, toggle_chrome=lambda: toggled.append(1))
    assert toggled == [1]
    ctl.panel = {"state": "asking", "question": "", "since": 0.0, "action": "ask"}   # an ASK question typed
    assert ctl.typing
    handle_keys([ord("w")], ctl, 0.0, {"until": 0.0}, [], lambda: None, toggle_chrome=lambda: toggled.append(1))
    assert toggled == [1]


def test_while_chrome_is_on_the_board_the_hand_draws_nothing_and_the_board_is_kept(tmp_path, monkeypatch):
    stub = ChromeStub()
    stub.on = True

    def schedule(s, mapper):
        if s < 0.25:
            return OTHER, (300.0, 300.0)
        if s < 0.75:
            return POINT, (300.0 + 600 * (s - 0.25), 300.0)                     # a line, as when drawing
        return OTHER, (600.0, 300.0)

    code, config, shown = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "1.2"], schedule,
                                   chrome=stub)
    assert code == 0
    report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
    assert report["strokes_on_canvas"] == 0                                        # nothing drawn under Chrome
    assert any((f == 77).all() for f in shown) and "frame" in stub.calls          # Chrome's picture shown
