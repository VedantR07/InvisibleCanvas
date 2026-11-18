"""D98: Chrome beside Invisible Canvas on the laptop (the user: Chrome on its own, or the laptop split, the board on
the left and Chrome on the right; Chrome used with the laptop's mouse and keyboard). Finding the browser, the laptop's
display (never the projector's), the halves, an open window reused, a started one placed when it appears, the
projector never touched, the laptop window's board mirror, the home screen's tiles and keys, W in the apps. No real
window is moved here: stand-ins for Windows (the live test moves real ones)."""

from datetime import datetime
from types import SimpleNamespace

import numpy as np
from test_home import run_home

from invisible_canvas.canvas.home import CHROME_NAME, SETTINGS_NAME, SPLIT_NAME, HomeScreen
from invisible_canvas.display import split
from invisible_canvas.display.operator import OperatorWindow
from invisible_canvas.tools import home as home_tool

LAPTOP = SimpleNamespace(x=0, y=0, width=2560, height=1600, primary=True)
PROJECTOR = SimpleNamespace(x=2560, y=0, width=1280, height=720, primary=False)
WORK = (0, 0, 2560, 1552)                                # the taskbar's 48 px left out
CHROME_PATH = "C:\\Chrome\\chrome.exe"
EDGE_PATH = "C:\\Edge\\msedge.exe"


def test_chrome_is_found_from_app_paths_then_its_folders_then_edge():
    assert split.find_browser(app_path=lambda exe: CHROME_PATH if exe == "chrome.exe" else None,
                              folders=lambda: [], exists=lambda p: False).name == "Chrome"
    found = split.find_browser(app_path=lambda exe: None, folders=lambda: ["C:\\Program Files"],
                               exists=lambda p: p.endswith("chrome.exe"))
    assert found.name == "Chrome" and found.path.endswith("Google\\Chrome\\Application\\chrome.exe")
    edge = split.find_browser(app_path=lambda exe: EDGE_PATH if exe == "msedge.exe" else None,
                              folders=lambda: [], exists=lambda p: False)
    assert edge.name == "Edge" and edge.exe == "msedge.exe"
    assert split.find_browser(app_path=lambda exe: None, folders=lambda: [], exists=lambda p: False) is None


def test_the_laptop_display_is_never_the_projector_s():
    assert split.laptop_display([LAPTOP, PROJECTOR], PROJECTOR) is LAPTOP
    assert split.laptop_display([PROJECTOR], PROJECTOR) is None                   # duplicated or alone: no split
    assert split.laptop_display([LAPTOP], None) is LAPTOP                         # windowed: the laptop only


def test_the_halves_fill_the_work_area_at_any_resolution():
    for area in [WORK, (0, 0, 1920, 1040), (0, 0, 1366, 728), (-1920, 0, 1921, 1080)]:
        left, right = split.halves(area)
        assert left[0] == area[0] and left[2] + right[2] == area[2] and right[0] == left[0] + left[2]
        assert left[1] == right[1] == area[1] and left[3] == right[3] == area[3] and abs(left[2] - right[2]) <= 1


def test_the_invisible_borders_are_added_back():
    outer, visible = (100, 100, 816, 639), (107, 100, 802, 632)                # Windows 11: 7 px each side and below
    assert split.outer_for(visible, (0, 0, 1280, 1552), outer) == (-7, 0, 1294, 1559)


class Fakes:
    def __init__(self, windows=(), browser=split.Browser("Chrome", "chrome.exe", "chrome.exe"), area=WORK):
        self.windows, self.browser, self.area = list(windows), browser, area
        self.launched, self.placed, self.forward, self.default, self.layouts = [], [], [], [], []
        self.t = 0.0

    def screen(self, displays=(LAPTOP, PROJECTOR), projector=PROJECTOR):
        operator = SimpleNamespace(set_layout=self.layouts.append)
        return split.SplitScreen(operator, projector, lambda: list(displays), finder=lambda: self.browser,
                                 launcher=self.launched.append, lister=lambda exe: list(self.windows),
                                 placer=lambda h, r, f=None: self.placed.append((h, r, f)) or True,
                                 area_of=lambda d: self.area, forward=self.forward.append,
                                 default_browser=lambda: self.default.append(1), clock=lambda: self.t,
                                 rect_of=lambda h: (100, 100, 800, 600))


def test_split_puts_the_board_left_and_an_open_chrome_right_without_starting_another():
    f = Fakes(windows=[42])
    s = f.screen()
    text = s.start()
    left, right = split.halves(WORK)
    assert f.layouts == [left] and f.placed == [(42, right, (2560, 0, 1280, 720))]   # never onto the projector
    assert f.launched == [] and "board on the left, Chrome on the right" in text and s.on
    assert "Chrome stays open" in s.toggle() and f.layouts[-1] is None and not s.on   # off: Chrome not closed
    assert f.launched == [] and len(f.placed) == 1


def test_a_chrome_started_now_is_placed_when_its_window_appears_and_not_after_the_wait():
    f = Fakes()
    s = f.screen()
    assert "opens on the right" in s.start() and len(f.launched) == 1
    s.tick()
    assert f.placed == []                                                         # no window yet
    f.windows = [77]
    f.t = 2.0
    s.tick()
    assert f.placed[0][:2] == (77, split.halves(WORK)[1])
    g = Fakes()
    late = g.screen()
    late.start()
    g.t = split.LAUNCH_WAIT_S + 1
    g.windows = [5]
    late.tick()
    assert g.placed == [] and "no window" in late.log[-1]                         # given up: nothing moved


def test_chrome_on_its_own_is_brought_forward_or_started_and_the_default_browser_otherwise():
    f = Fakes(windows=[9])
    assert f.screen().open_browser() == "Chrome is on the laptop." and f.forward == [9] and f.launched == []
    g = Fakes()
    s = g.screen()
    assert s.open_browser() == "Chrome is opening on the laptop." and len(g.launched) == 1
    g.windows = [3]
    s.tick()
    assert g.forward == [3] and g.layouts == []                                   # alone: no split
    none = Fakes(browser=None)
    assert "default browser" in none.screen().open_browser() and none.default == [1]


def test_chrome_left_on_the_projector_is_brought_back_onto_the_laptop():
    f = Fakes(windows=[9])
    s = f.screen()
    s._rect_of = lambda h: (2700, 100, 800, 600)                                  # on the projector's display
    s.open_browser()
    assert f.placed == [(9, WORK, (2560, 0, 1280, 720))] and f.forward == [9]


def test_with_one_display_the_split_is_refused_and_nothing_is_moved():
    f = Fakes(windows=[42])
    s = f.screen(displays=(PROJECTOR,))
    assert "Extend" in s.start() and not s.on and f.layouts == [] and f.placed == []


def test_the_laptop_window_mirrors_the_board_above_the_camera():
    op = OperatorWindow((1920, 1080), None)
    op.layout, op.split_size = (0, 0, 1280, 1552), (1264, 1512)
    op.board_source = SimpleNamespace(last=np.full((720, 1280, 3), (10, 200, 30), np.uint8))
    img = op.split_frame(np.full((1080, 1920, 3), 90, np.uint8), lines=["HOME", "status"])
    assert img.shape == (1512, 1264, 3)
    assert tuple(img[300, 632]) == (10, 200, 30)                                  # the board on top
    assert (img[760:1000, 20:200] == 90).all()                                    # the camera below it
    op.board_source = SimpleNamespace(last=None)
    assert op.split_frame(np.zeros((1080, 1920, 3), np.uint8)).shape == (1512, 1264, 3)   # no board yet


def test_the_home_screen_has_chrome_and_split_screen_and_keys_in_their_order():
    home = HomeScreen((1280, 720), "Raipur")
    assert home.apps == ("Invisible Canvas", "AI Learning", CHROME_NAME, SPLIT_NAME, SETTINGS_NAME)
    assert [home_tool.APP_KEYS[ord(str(k))] for k in range(1, 6)] == [0, 1, 2, 3, 4]
    img = home.frame(datetime(2026, 11, 18, 10, 24), None, {})
    for i in (2, 3):                                                              # their white icons on the tile
        cx, cy = home.centre_of(i)
        assert (img[cy - 30:cy + 30, cx - 30:cx + 30].min(axis=2) > 230).sum() > 150


class SplitStub:
    def __init__(self):
        self.calls = []

    def open_browser(self):
        self.calls.append("browser")
        return "Chrome is on the laptop."

    def toggle(self):
        self.calls.append("toggle")
        return "Split screen on: the board on the left, Chrome on the right."

    def tick(self):
        self.calls.append("tick")


def test_the_home_loop_opens_chrome_and_the_split_with_keys_and_needs_no_setup(monkeypatch):
    stub = SplitStub()
    code, log = run_home(monkeypatch, [], [ord("3"), ord("4"), ord("w")], check=False, split=stub)
    assert code == 0 and log["launched"] == [] and log["checks"] == 1             # no app, no check again
    assert [c for c in stub.calls if c != "tick"] == ["browser", "toggle", "toggle"] and "tick" in stub.calls


def test_w_toggles_the_split_in_invisible_canvas_and_not_while_typing():
    from invisible_canvas.canvas.model import Canvas
    from invisible_canvas.canvas.toolbar import Toolbar
    from invisible_canvas.interaction.drawing import DrawingController
    from invisible_canvas.tools.draw import handle_keys
    ctl = DrawingController(Canvas((1280, 720)), Toolbar((1280, 720), ai=True))
    toggled = []
    handle_keys([ord("w")], ctl, 0.0, {"until": 0.0}, [], lambda: None, toggle_split=lambda: toggled.append(1))
    assert toggled == [1]
    ctl.panel = {"state": "asking", "question": "", "since": 0.0, "action": "ask"}   # an ASK question typed
    assert ctl.typing
    handle_keys([ord("w")], ctl, 0.0, {"until": 0.0}, [], lambda: None, toggle_split=lambda: toggled.append(1))
    assert toggled == [1]                                                         # w was a letter of the question


def test_a_window_that_will_not_go_left_of_the_screen_is_narrowed_to_end_at_the_middle():
    """Live 2026-11-18: OpenCV's window kept its visible edge at x = 9 (it will not go left of 0)."""
    assert split.shrink_to((9, 0, 1280, 1528), (0, 0, 1280, 1528)) == (9, 0, 1271, 1528)   # ends at 1280
    assert split.shrink_to((1280, 0, 1280, 1528), (1280, 0, 1280, 1528)) == (1280, 0, 1280, 1528)
