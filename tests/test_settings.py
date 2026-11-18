"""D96: the Settings app: the settings file, the wallpapers (mountain landscapes drawn here, the user's pictures),
the Settings screen (sections, choices, pages, keys), the home screen's third app, theme and text colours, and the
home loop opening Settings and showing the choices on the way back. No camera, no window."""

import json
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
import pytest
from test_home import run_home

from invisible_canvas.canvas import wallpapers
from invisible_canvas.canvas.home import SETTINGS_NAME, HomeScreen, text_is_dark
from invisible_canvas.settings import store
from invisible_canvas.settings.screen import COLS, ROWS, SettingsScreen
from invisible_canvas.style import DARK, LIGHT
from invisible_canvas.tools import home as home_tool

SIZE = (1280, 720)
NOW = datetime(2026, 11, 18, 10, 24)
READY = {"Camera": "ready"}


def picture(path: Path, colour=(60, 160, 220)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imencode(path.suffix, np.full((300, 500, 3), colour, np.uint8))[1].tofile(str(path))
    return path


# -- the settings file ------------------------------------------------------------------------------------------------

def test_settings_are_saved_and_read_back_and_a_bad_file_or_value_means_the_default(tmp_path):
    path = tmp_path / "data" / "settings.json"
    assert store.load(path) == store.Settings()                                   # no file: the defaults
    store.save(path, store.Settings(theme="dark", wallpaper="alpine"))
    assert store.load(path) == store.Settings(theme="dark", wallpaper="alpine") and not path.with_suffix(".tmp").exists()
    path.write_text("{not json", encoding="utf-8")
    assert store.load(path) == store.Settings()
    path.write_text(json.dumps({"theme": "purple", "wallpaper": "lake", "extra": 1}), encoding="utf-8")
    assert store.load(path) == store.Settings(theme="light", wallpaper="lake")      # the bad theme ignored
    assert store.path_for(tmp_path) != tmp_path / "data" / "settings.json"        # conftest: never the user's file


def test_without_the_override_the_file_is_in_the_project_s_data_folder(monkeypatch, tmp_path):
    monkeypatch.delenv(store.ENV)
    assert store.path_for(tmp_path) == tmp_path / "data" / "settings.json"


# -- the wallpapers ----------------------------------------------------------------------------------------------------

def test_the_choices_are_the_plain_screen_the_landscapes_then_the_user_s_pictures(tmp_path):
    assert [w for w, _ in wallpapers.choices(tmp_path)] == ["plain"] + [s.id for s in wallpapers.SCENES]
    picture(tmp_path / "data" / "wallpapers" / "Himalaya.png")
    (tmp_path / "data" / "wallpapers" / "notes.txt").write_text("not a picture", encoding="utf-8")
    assert wallpapers.choices(tmp_path)[-1] == ("file:Himalaya.png", "Himalaya")
    assert len(wallpapers.choices(tmp_path)) == 1 + len(wallpapers.SCENES) + 1          # not the text file
    img = wallpapers.make("file:Himalaya.png", SIZE, tmp_path)
    assert img.shape == (720, 1280, 3) and tuple(img[360, 640]) == (60, 160, 220)
    assert tuple(wallpapers.make("file:gone.png", SIZE, tmp_path, "dark")[0, 0]) == DARK.bg   # gone: the plain one
    assert tuple(wallpapers.make("plain", SIZE, tmp_path)[0, 0]) == LIGHT.bg


@pytest.mark.parametrize("scene", wallpapers.SCENES, ids=lambda s: s.id)
def test_the_light_landscapes_stay_bright_where_the_apps_are_pointed_at(scene):
    """D34: the projection is the hand's only light in a dark room (grey 80+: the hand found every time)."""
    grey = wallpapers.luma(wallpapers.scene_image(scene, SIZE))
    lower = grey[int(720 * 0.55):]
    if scene.dark:
        assert grey.mean() < 80                                                     # Night peaks: for the dark theme
    else:
        assert lower.min() >= 110 and grey.mean() >= 150, (lower.min(), grey.mean())
    assert np.array_equal(wallpapers.scene_image(scene, SIZE), wallpapers.scene_image(scene, SIZE))   # the same


def test_a_landscape_is_drawn_at_the_projector_s_size_and_its_thumbnail_small():
    assert wallpapers.make("lake", (1024, 600), ".").shape == (600, 1024, 3)
    assert wallpapers.thumbnail("dawn", ".").shape == (wallpapers.THUMB[1], wallpapers.THUMB[0], 3)


# -- the Settings screen ---------------------------------------------------------------------------------------------

def screen(tmp_path, **kw) -> SettingsScreen:
    return SettingsScreen(SIZE, tmp_path, tmp_path / "settings.json", **kw)


def centre(s: SettingsScreen, name: str):
    t = next(t for t in s.targets() if t.name == name)
    return t.rect.x + t.rect.w // 2, t.rect.y + t.rect.h // 2


def test_the_theme_is_chosen_saved_at_once_and_settings_itself_takes_it(tmp_path):
    s = screen(tmp_path)
    assert s.section == "appearance" and s.target_at(centre(s, "theme:dark")) == "theme:dark"
    light = s.frame()
    assert tuple(light[300, 1200]) == LIGHT.bg
    assert s.press("theme:dark") is None
    assert store.load(tmp_path / "settings.json").theme == "dark"
    assert tuple(s.frame()[300, 1200]) == DARK.bg
    assert s.press("home") == "home" and s.target_at((5, 400)) is None


def test_a_wallpaper_is_chosen_from_the_thumbnails_and_pages_appear_with_many_pictures(tmp_path):
    for k in range(12):
        picture(tmp_path / "data" / "wallpapers" / f"photo{k:02d}.jpg", (40 + 10 * k, 120, 200))
    s = screen(tmp_path)
    s.press("nav:wallpaper")
    names = [t.name for t in s.targets()]
    assert "wall:plain" in names and "page:next" in names and "page:prev" not in names
    assert sum(n.startswith("wall:") for n in names) == COLS * ROWS and s.pages == 3     # 19 choices
    s.press("wall:alpine")
    assert store.load(tmp_path / "settings.json").wallpaper == "alpine"
    s.press("page:next")
    s.press("page:next")
    names = [t.name for t in s.targets()]
    assert s.page == 2 and "page:next" not in names and "wall:file:photo11.jpg" in names
    s.press("page:next")                                                          # nothing past the last page
    assert s.page == 2
    s.press("wall:file:photo11.jpg")
    assert store.load(tmp_path / "settings.json").wallpaper == "file:photo11.jpg"
    img = s.frame()
    r = s.wall_rect(len(s.on_page()) - 1)
    assert np.allclose(img[r.y + r.h // 2, r.x + r.w // 2], (150, 120, 200), atol=4)   # its thumbnail (JPEG)


def test_astraa_s_wallpaper_has_its_own_section_and_leaves_the_home_screen_s_alone(tmp_path):
    """D102: Settings' Astraa section: the browser's start-page wallpaper, chosen as the home screen's is."""
    from invisible_canvas.canvas import wallpapers
    s = screen(tmp_path)
    s.press("nav:browser")
    names = [t.name for t in s.targets()]
    assert s.choices[:2] == [("mint", "Mint"), ("sky", "Sky")] and "wall:midnight" in names
    assert s.pages == 2 and "page:next" in names                                  # 7 colours/plain + 6 landscapes
    s.press("wall:midnight")
    saved = store.load(tmp_path / "settings.json")
    assert saved.browser_wallpaper == "midnight" and saved.wallpaper == "plain"
    img = s.frame()
    r = s.wall_rect(5)                                                             # Midnight's thumbnail: dark
    assert img[r.y + r.h // 2, r.x + r.w // 2].mean() < 60
    assert np.allclose(img[r.y + 2, r.x + 2], wallpapers.thumbnail("midnight", tmp_path)[2, 2], atol=3)
    s.press("page:next")
    assert s.page == 1 and "wall:alpine" in [t.name for t in s.targets()]
    s.press("nav:wallpaper")                                                       # the home screen's: page 1
    assert s.page == 0 and "wall:mint" not in [t.name for t in s.targets()]
    s.press("wall:alpine")
    saved = store.load(tmp_path / "settings.json")
    assert saved.wallpaper == "alpine" and saved.browser_wallpaper == "midnight"
    s.press("nav:browser")
    s.press("wall:no-such")                                                        # only what is shown
    assert store.load(tmp_path / "settings.json").browser_wallpaper == "midnight"


def test_astraa_s_hold_to_click_time_is_chosen_under_its_wallpapers(tmp_path):
    """D103: Settings > Astraa: how long the hand holds still to click a page of Astraa on the wall."""
    s = screen(tmp_path)
    assert store.Settings().browser_click_s == 0.8
    s.press("nav:browser")
    names = [t.name for t in s.targets()]
    assert [n for n in names if n.startswith("opt:browser_click_s:")] == [f"opt:browser_click_s:{k}" for k in range(4)]
    first = s.click_rect(0)
    assert first.y > s.page_rects()[0].bottom and s.click_rect(3).right < SIZE[0] and first.bottom < SIZE[1] - 30
    assert s.target_at((first.x + 10, first.y + 10)) == "opt:browser_click_s:0"
    s.press("opt:browser_click_s:2")
    assert store.load(tmp_path / "settings.json").browser_click_s == 1.0
    s.press("nav:drawing")
    s.press("opt:browser_click_s:0")                                              # only where it is shown
    assert store.load(tmp_path / "settings.json").browser_click_s == 1.0
    (tmp_path / "settings.json").write_text(json.dumps({"browser_click_s": 3}), encoding="utf-8")
    assert store.load(tmp_path / "settings.json").browser_click_s == 0.8          # not a choice: the default


def test_the_laptop_keys_and_the_hold_progress(tmp_path):
    s = screen(tmp_path)
    seen = [s.section] + [s.key(9) or s.section for _ in range(7)]
    assert seen == ["appearance", "wallpaper", "browser", "ai", "homescreen", "drawing", "system",
                    "appearance"]                                                  # Tab (D102: Astraa)
    assert s.key(27) == "home"
    still = s.frame(cursor=centre(s, "theme:dark"))
    held = s.frame(cursor=centre(s, "theme:dark"), held="theme:dark", progress=0.5)
    r = next(t.rect for t in s.targets() if t.name == "theme:dark")
    assert (held[r.bottom - 6:r.bottom - 2, r.x + 8:r.x + 60] != still[r.bottom - 6:r.bottom - 2, r.x + 8:r.x + 60]).any()
    assert s.redraws == 1                                                          # drawn once, copied each frame


# -- the home screen -------------------------------------------------------------------------------------------------

def test_settings_is_the_third_app_with_a_gear_and_the_dark_theme_is_charcoal():
    home = HomeScreen(SIZE, "Raipur")
    assert home.apps[3] == SETTINGS_NAME and len(home.tiles) == 5     # D99: Chrome before it; D104: Virtual Lab after
    xs = [home.centre_of(i)[0] for i in range(5)]
    assert (xs[0] + xs[-1]) / 2 == 640 and len({b - a for a, b in zip(xs, xs[1:])}) == 1 and xs[1] - xs[0] >= 200
    assert home.app_at(home.centre_of(3)) == 3
    dark = HomeScreen(SIZE, "Raipur", theme="dark")
    img = dark.frame(NOW, None, READY)
    assert tuple(img[5, 5]) == DARK.bg and not dark.clock_dark                       # white text on charcoal
    clock = img[150:290, 470:810]
    assert (clock.min(axis=2) > 220).sum() > 3000


def test_the_text_is_dark_on_a_light_landscape_and_white_on_the_night():
    day = HomeScreen(SIZE, "Raipur", wallpapers.make("dawn", SIZE, "."))
    night = HomeScreen(SIZE, "Raipur", wallpapers.make("night", SIZE, "."), theme="dark")
    assert day.clock_dark and day.label_dark and not night.clock_dark and not night.label_dark
    assert text_is_dark(np.full((10, 10, 3), 200, np.uint8), (0, 0, 10, 10))
    assert not text_is_dark(np.full((10, 10, 3), 60, np.uint8), (0, 0, 10, 10))


# -- the home loop ---------------------------------------------------------------------------------------------------

def test_key_3_opens_settings_and_the_choice_shows_on_the_home_screen_at_once(monkeypatch):
    clock = iter(np.arange(0, 100, 0.1))
    monkeypatch.setattr(home_tool.time, "perf_counter", lambda: next(clock))
    probe = SettingsScreen(SIZE, ".", Path("unused.json"))
    dark = centre(probe, "theme:dark")
    cursors = [(200.0, 200.0), (100.0, 650.0)] + [dark] * 13                         # in Settings: held on Dark
    code, log = run_home(monkeypatch, cursors, [ord("4")] + [-1] * 14)           # D99: Settings is 4
    assert code == 0 and log["launched"] == [] and log["checks"] == 1             # no app, no second check
    assert store.load(store.path_for(".")).theme == "dark"
    assert tuple(log["shown"][-1][5, 5]) == DARK.bg                                # the home screen, dark now
    settings_frames = [f for f in log["shown"] if tuple(f[30, 640]) in (LIGHT.bg, DARK.bg) and
                       tuple(f[300, 1200]) in (LIGHT.bg, DARK.bg)]
    assert settings_frames


def test_settings_opens_without_a_checked_setup_and_is_left_with_esc(monkeypatch):
    code, log = run_home(monkeypatch, [], [ord("4"), 9, 27], check=False)
    assert code == 0 and log["checks"] == 1 and log["launched"] == []             # not checked again for Settings
    assert store.load(store.path_for(".")) == store.Settings()                      # nothing chosen


# -- stage 2: the dark theme in the apps (the interface dark, the boards white) -----------------------------------------

def test_dark_ai_learning_keeps_the_board_and_panel_white_and_the_watch_finds_them():
    from synthetic_camera import CAMERA, H_REAL, truth, warp

    from invisible_canvas.calibration.watch import canvas_quad, moved_by
    from invisible_canvas.learning import theme
    from invisible_canvas.learning.controller import LearningController
    from invisible_canvas.learning.layout import LearningLayout
    from invisible_canvas.learning.render import LearningRenderer
    from invisible_canvas.tools.learn import board_corners, watched
    theme.use("dark")
    c = LearningController(LearningLayout(SIZE))
    c.ai, c.sheet_open = True, True
    img = LearningRenderer(SIZE).render(c)
    card = c.board_card
    assert tuple(img[5, 640]) == theme.CHROME and sum(theme.CHROME) < 120                # dark bars
    assert tuple(img[card.y + 20, card.x + 20]) == theme.BOARD == (255, 255, 255)        # the board white
    rect = watched(c)
    assert rect == c.layout.card(c.board_rect)                                     # the white area, as D91b
    rng = np.random.default_rng(0)
    frame = np.clip(55 + 0.6 * warp(img, H_REAL) + rng.normal(0, 2, (CAMERA[1], CAMERA[0])), 0, 255).astype(np.uint8)
    expected = truth(H_REAL, np.array([[rect.x, rect.y], [rect.right - 1, rect.y], [rect.right - 1, rect.bottom - 1],
                                       [rect.x, rect.bottom - 1]], float))
    corners = canvas_quad(frame)
    assert corners is not None and np.abs(corners - expected).max() < 4.5 and moved_by(expected, corners) is None
    theme.use("light")
    assert watched(c).w == SIZE[0] and board_corners is not None                  # light: the whole projection


def test_dark_invisible_canvas_has_a_dark_toolbar_a_white_board_and_watches_the_board_above_it():
    from synthetic_camera import CAMERA, H_REAL, truth, warp

    from invisible_canvas.calibration.watch import canvas_quad, moved_by
    from invisible_canvas.canvas import render as cr
    from invisible_canvas.canvas.model import Canvas
    from invisible_canvas.canvas.toolbar import Toolbar
    from invisible_canvas.interaction.drawing import DrawingController
    from invisible_canvas.interaction.engine import HOVER
    from invisible_canvas.tools.draw import watch_corners
    cr.use_theme("dark")
    tb = Toolbar(SIZE, ai=True)
    ctl = DrawingController(Canvas(SIZE), tb)
    img = cr.CanvasRenderer(SIZE).render(ctl.canvas, ctl, tb, mode=HOVER, cursor=None)
    assert tuple(img[tb.top + 3, 5]) == cr.TOOLBAR_BG and sum(cr.TOOLBAR_BG) < 120      # the band dark
    assert tuple(img[300, 300]) == (255, 255, 255)                                     # the board white

    class Mapper:
        def projector_to_camera(self, pts):
            return truth(H_REAL, np.asarray(pts, float))

    expected = watch_corners(Mapper(), SIZE, tb.top, "dark")
    rng = np.random.default_rng(1)
    frame = np.clip(55 + 0.6 * warp(img, H_REAL) + rng.normal(0, 2, (CAMERA[1], CAMERA[0])), 0, 255).astype(np.uint8)
    corners = canvas_quad(frame)
    assert corners is not None and np.abs(corners - expected).max() < 4.5 and moved_by(expected, corners) is None
    assert not np.allclose(watch_corners(Mapper(), SIZE, tb.top, "light"), expected)   # light: the whole canvas


def test_the_apps_take_the_theme_chosen_in_settings(tmp_path):
    from invisible_canvas.canvas import render as cr
    from invisible_canvas.learning import theme
    store.save(store.path_for("."), store.Settings(theme="dark"))
    assert store.load(store.path_for(".")).theme == "dark"
    theme.use(store.load(store.path_for(".")).theme)
    cr.use_theme(store.load(store.path_for(".")).theme)
    assert theme.CURRENT == "dark" and cr.THEME == "dark"



# -- stage 3: AI, home screen, drawing, system ------------------------------------------------------------------------

def test_the_new_settings_are_checked_when_read(tmp_path):
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"ai_provider": "groq", "ai_documents": True, "weather": False, "clock_24h": False,
                                "place": {"name": "Bhopal", "latitude": 23.25, "longitude": 77.41},
                                "pen_colour": "red", "pen_width": "thick", "dwell_s": 0.8}), encoding="utf-8")
    s = store.load(path)
    assert (s.ai_provider, s.ai_documents, s.weather, s.clock_24h, s.place["name"], s.pen_colour, s.pen_width,
            s.dwell_s) == ("groq", True, False, False, "Bhopal", "red", "thick", 0.8)
    path.write_text(json.dumps({"ai_provider": "claude", "ai_documents": "yes", "place": {"name": "X", "latitude": 400,
                                "longitude": 0}, "pen_colour": "pink", "dwell_s": 0.1, "clock_24h": 1}), encoding="utf-8")
    assert store.load(path) == store.Settings()                                    # every bad value ignored


def test_the_ai_choices_win_over_env_and_an_unchosen_one_shows_what_env_decides(tmp_path):
    from invisible_canvas.ai.env import EnvSettings
    from invisible_canvas.ai.provider import AIProvider, shared_provider
    from invisible_canvas.config import load_config
    s = screen(tmp_path, effective={"ai_provider": "auto", "ai_documents": False, "keys": {"Gemini": True,
                                                                                          "Groq": False}})
    s.press("nav:ai")
    assert s.value("ai_provider") == "auto" and s.settings.ai_provider == ""          # as .env says, not chosen
    s.press("opt:ai_provider:2")
    s.press("opt:ai_documents:1")
    chosen = store.load(tmp_path / "settings.json")
    assert chosen.ai_provider == "groq" and chosen.ai_documents is True
    cfg = load_config().ai
    env = EnvSettings(tmp_path, environ={"AI_PROVIDER": "ollama", "GEMINI_DOCUMENTS": "false"})
    p = AIProvider(cfg, env=env, settings=chosen)
    assert p.mode == "groq" and p.send_documents is True                           # Settings over .env
    assert AIProvider(cfg, env=env).mode == "ollama"                               # without Settings: .env
    store.save(store.path_for("."), store.Settings(ai_provider="gemini"))
    first = shared_provider(cfg, ".")
    assert first.mode == "gemini" and shared_provider(cfg, ".") is first
    store.save(store.path_for("."), store.Settings(ai_provider="ollama"))
    assert shared_provider(cfg, ".").mode == "ollama"                              # a new choice: a new provider
    assert s.frame().shape == (720, 1280, 3)


def test_the_place_is_typed_on_the_laptop_and_looked_up(tmp_path):
    asked = []

    def geocode(name):
        asked.append(name)
        if name.lower() != "bhopal":
            return None
        return {"name": "Bhopal", "label": "Bhopal, Madhya Pradesh, India", "latitude": 23.2599, "longitude": 77.4126}

    s = screen(tmp_path, effective={"place": "Raipur", "weather": True}, geocode=geocode)
    s.press("nav:homescreen")
    assert "place:edit" in [t.name for t in s.targets()]
    s.press("place:edit")
    for ch in "Bhopaa":
        s.key(ord(ch))
    s.key(8)
    s.key(ord("l"))
    assert s.typing and s.typed == "Bhopal" and s.key(27) is None and not s.typing   # Esc only cancels the typing
    s.press("place:edit")
    for ch in "Bhopal":
        s.key(ord(ch))
    s.key(13)
    assert asked == ["Bhopal"] and s.message.startswith("Found: Bhopal, Madhya Pradesh")
    assert store.load(tmp_path / "settings.json").place == {"name": "Bhopal", "latitude": 23.2599, "longitude": 77.4126}
    s.press("place:edit")
    for ch in "Nowhereville":
        s.key(ord(ch))
    s.key(13)
    assert "was not found" in s.message and store.load(tmp_path / "settings.json").place["name"] == "Bhopal"
    s.press("opt:weather:1")
    s.press("opt:clock_24h:1")
    chosen = store.load(tmp_path / "settings.json")
    assert chosen.weather is False and chosen.clock_24h is False
    from invisible_canvas.config import load_config
    cfg = load_config()
    assert home_tool.home_place(cfg, chosen) == (False, "Bhopal", 23.2599, 77.4126)
    assert home_tool.home_place(cfg, store.Settings())[1] == cfg.home.place          # unchosen: [home]'s


def test_the_12_hour_clock_says_am_or_pm():
    from invisible_canvas.canvas import text as typeset
    texts, real = [], typeset.draw
    try:
        typeset.draw = lambda img, ops: (texts.extend(op[2] for op in ops if op[0] == "text"), real(img, ops))[1]
        HomeScreen(SIZE, "Raipur", clock_24h=False).frame(datetime(2026, 11, 18, 15, 5), None, READY)
    finally:
        typeset.draw = real
    assert "3:05" in texts and "PM" in texts


def test_the_pen_and_the_hold_time_are_chosen_and_taken_by_the_apps(tmp_path):
    from invisible_canvas.canvas import toolbar
    from invisible_canvas.learning.layout import LearningLayout
    s = screen(tmp_path)
    s.press("nav:drawing")
    s.press("opt:pen_colour:2")
    s.press("opt:pen_width:2")
    s.press("opt:dwell_s:1")
    chosen = store.load(tmp_path / "settings.json")
    assert (chosen.pen_colour, chosen.pen_width, chosen.dwell_s) == ("blue", "thick", 0.8)
    toolbar.set_dwell(chosen.dwell_s)
    tb = toolbar.Toolbar(SIZE, ai=True)
    assert tb.dwell_s(tb.button("pen")) == 0.8 and tb.dwell_s(tb.button("clear")) == toolbar.CLEAR_DWELL_S
    layout = LearningLayout(SIZE)
    assert next(b for b in layout.tools if b.name == "pen").dwell_s == 0.8              # laid out after: 0.8 s
    assert next(b for b in layout.tools if b.name == "clear").dwell_s == toolbar.CLEAR_DWELL_S


def test_system_shows_the_status_and_the_keys_and_check_asks_the_home_loop(tmp_path):
    from invisible_canvas.canvas import text as typeset
    s = screen(tmp_path, status={"Camera": "ready", "AI": "missing", "Mic": "ready"},
               effective={"keys": {"Gemini": True, "Groq": False}})
    s.press("nav:system")
    texts, real = [], typeset.draw
    try:
        typeset.draw = lambda img, ops: (texts.extend(op[2] for op in ops if op[0] == "text"), real(img, ops))[1]
        s.frame()
    finally:
        typeset.draw = real
    assert {"Camera and setup", "Local AI (Ollama)", "Gemini key", "Groq key", "missing", "not set"} <= set(texts)
    assert s.press("system:check") == "check"


def test_check_the_setup_again_from_settings_runs_the_check_in_the_home_loop(monkeypatch):
    clock = iter(np.arange(0, 100, 0.1))
    monkeypatch.setattr(home_tool.time, "perf_counter", lambda: next(clock))
    probe = SettingsScreen(SIZE, ".", Path("unused.json"))
    probe.press("nav:system")
    nav = centre(probe, "nav:system")
    check = centre(probe, "system:check")
    cursors = [(200.0, 200.0), (100.0, 690.0)] + [nav] * 13 + [check] * 13
    code, log = run_home(monkeypatch, cursors, [ord("4")] + [-1] * 30)
    assert code == 0 and log["checks"] == 2 and log["launched"] == []              # checked again, no app


def test_the_effective_settings_say_which_keys_are_set_and_never_the_keys(tmp_path, monkeypatch):
    import dataclasses
    from invisible_canvas.config import load_config
    (tmp_path / ".env").write_text("GEMINI_API_KEY=AIzaSECRET\nGROQ_API_KEY=\nAI_PROVIDER=groq\n", encoding="utf-8")
    monkeypatch.delenv("AI_PROVIDER")
    cfg = dataclasses.replace(load_config(), root=tmp_path)
    e = home_tool.effective_settings(cfg)
    assert e["keys"] == {"Gemini": True, "Groq": False} and e["ai_provider"] == "groq"
    assert "AIzaSECRET" not in repr(e)
