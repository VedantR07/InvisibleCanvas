"""The home screen (brain.md D82): the wallpaper bright enough for hand tracking, the clock, the date and the
temperature, the one app opened by holding on it (or Enter, or a click), the app (`draw`) run and the home screen back
after it; the weather from Open-Meteo with every failure as no temperature."""

import io
import json
from datetime import datetime
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from invisible_canvas.canvas.home import (TILE_REACH, HomeScreen, gradient_wallpaper, image_wallpaper, plain_wallpaper,
                                          temperature_text)
from invisible_canvas.config import ConfigError, load_config
from invisible_canvas.tools import home as home_tool
from invisible_canvas.weather import Weather, WeatherFeed, parse_weather, weather_kind, weather_url

SIZE = (1280, 720)
NOW = datetime(2026, 11, 17, 8, 8)
READY = {"Camera": "ready", "AI": "ready", "Mic": "missing"}


def test_the_wallpaper_is_bright_enough_for_the_hand_tracker():
    # D34: the projection is the hand's only light; grey 40 stopped hand detection, 80 and more found it every time
    grey = cv2.cvtColor(gradient_wallpaper(SIZE), cv2.COLOR_BGR2GRAY)
    assert grey.shape == (720, 1280) and grey.mean() > 140 and grey.min() > 110
    plain = cv2.cvtColor(HomeScreen(SIZE).wallpaper, cv2.COLOR_BGR2GRAY)      # D95: the default, off-white
    assert plain.min() > 240 and np.array_equal(HomeScreen(SIZE).wallpaper, plain_wallpaper(SIZE))


def test_each_app_has_its_own_drawn_icon_and_colour_with_a_soft_shadow():
    """D103 (the user: the icons "looks dull"; the choice "A colour per app"): a board on blue, a graduation cap on
    amber, Astraa's A and ring on navy, a gear on graphite (the cap and the A: the user's choices after "looks like
    ai generated"); drawn, not a font glyph; a soft shadow under each tile."""
    from invisible_canvas.canvas import app_icons
    img = HomeScreen(SIZE).frame(NOW, None, READY)
    home = HomeScreen(SIZE)

    def corner(i):                                      # the tile's top-left area, inside its rounded corner
        x0, y0, _, _ = home.tiles[i]
        return img[y0 + 30:y0 + 36, x0 + 6:x0 + 12].reshape(-1, 3).mean(axis=0)   # BGR

    blue, amber, navy, graphite = (corner(i) for i in range(4))
    assert blue[0] > blue[2] + 80 and amber[2] > amber[0] + 120                  # blue; amber
    assert navy[0] > navy[2] + 30 and navy.max() < 130                          # deep navy
    assert graphite.max() < 140 and np.ptp(graphite) < 40                        # a neutral grey
    cx, cy = home.centre_of(0)                                                   # a white board
    assert (np.abs(img[cy - 20:cy + 20, cx - 30:cx + 30].astype(int) - 255).sum(axis=2) < 60).sum() > 200
    cx, cy = home.centre_of(1)                                                   # the cap: dark navy on amber
    cap = img[cy - 30:cy + 20, cx - 30:cx + 30].astype(int)
    assert ((cap[..., 0] > cap[..., 2]) & (cap.sum(axis=2) < 300)).sum() > 300
    cx, cy = home.centre_of(2)                                                   # Astraa: a white A, an amber ring
    mark = img[cy - 40:cy + 40, cx - 40:cx + 40].astype(int)
    assert (mark.min(axis=2) > 235).sum() > 300
    assert ((mark[..., 2] > 220) & (mark[..., 1] > 140) & (mark[..., 0] < 110)).sum() > 60
    x0, y0, x1, y1 = home.tiles[3]
    below, above = img[y1 + 6, (x0 + x1) // 2], img[y0 - 14, (x0 + x1) // 2]
    assert int(below.mean()) < int(above.mean()) - 2                             # the shadow falls under the tile
    pic = app_icons.icon("settings", 112)
    m = app_icons.margin(112)
    assert pic.shape == (112 + 2 * m, 112 + 2 * m, 4) and pic[m + 4, m + 56, 3] == pytest.approx(1.0)
    assert pic[m + 56, m + 56, :3].mean() < 110 < pic[m + 56, m + 56 + 24, :3].mean()     # the gear's hole; the gear
    assert pic[2, 2, 3] < 0.02                                                   # the margin: (almost) nothing
    edge = np.full((60, 60, 3), 200, np.uint8)
    app_icons.paste(edge, "canvas", (-50, -50, 62, 62))                          # clipped at an edge: no error
    assert edge[50, 50].tolist() != [200, 200, 200]


def test_a_wallpaper_image_covers_the_screen_and_a_bad_one_is_none(tmp_path):
    path = tmp_path / "wall.png"
    cv2.imencode(".png", np.full((300, 900, 3), 120, np.uint8))[1].tofile(str(path))
    img = image_wallpaper(path, SIZE)
    assert img.shape == (720, 1280, 3) and (img == 120).all()
    (tmp_path / "bad.png").write_bytes(b"not an image")
    assert image_wallpaper(tmp_path / "bad.png", SIZE) is None and image_wallpaper(tmp_path / "none.png", SIZE) is None


def test_the_app_is_opened_on_its_icon_its_name_and_a_little_around_them():
    home = HomeScreen(SIZE, "Raipur")
    x0, y0, x1, y1 = home.tile
    assert home.on_app(home.tile_centre) and home.on_app((x0 - TILE_REACH + 2, y0))
    assert home.on_app(((x0 + x1) / 2, home.label_y + 10))                     # on its name
    assert not home.on_app((x0 - TILE_REACH - 10, y0)) and not home.on_app((640, 200)) and not home.on_app(None)


def test_the_clock_date_and_temperature_and_the_drawing_once_a_minute():
    home = HomeScreen(SIZE, "Raipur")
    first = home.frame(NOW, Weather(20.5, 0, 0.0), READY)
    again = home.frame(NOW.replace(second=40), Weather(20.4, 0, 0.0), READY, cursor=(640, 500), progress=0.5)
    assert home.redraws == 1                                                   # same minute, same rounded weather
    home.frame(NOW.replace(minute=9), Weather(20.5, 0, 0.0), READY)
    assert home.redraws == 2
    clock = first[150:290, 470:810]
    assert (clock.max(axis=2) < 90).sum() > 3000                               # D95: the big dark clock
    assert (again != first).any()                                             # the cursor and the ring drawn
    assert temperature_text("Raipur", Weather(20.5, 0, 0.0)) == "Raipur   20°C" and temperature_text("Raipur", None) == ""
    with_message = home.frame(NOW.replace(minute=9), None, READY, message="The app could not start: see the laptop")
    assert (with_message[620:650, 500:780] != home.frame(NOW.replace(minute=9), None, READY)[620:650, 500:780]).any()


def test_the_weather_is_read_from_open_meteo_and_a_failure_keeps_the_last_reading():
    url = weather_url(21.2514, 81.6296)
    assert url.startswith("https://api.open-meteo.com/v1/forecast?") and "latitude=21.2514" in url
    assert "current=temperature_2m%2Cweather_code" in url
    assert parse_weather({"current": {"temperature_2m": 28.4, "weather_code": 61}}, 5.0) == Weather(28.4, 61, 5.0)
    assert parse_weather({"current": {}}, 0.0) is None and parse_weather({}, 0.0) is None
    assert [weather_kind(c) for c in (0, 2, 3, 45, 63, 75, 96)] == ["clear", "partly", "cloudy", "fog", "rain", "snow",
                                                                    "storm"]
    answers = [json.dumps({"current": {"temperature_2m": 21.0, "weather_code": 1}}).encode(), OSError("offline")]

    def opener(request, timeout):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(answer)

    feed = WeatherFeed(21.25, 81.63, 900, opener=opener)
    assert feed.fetch().temperature_c == 21.0
    assert feed.fetch() is None and feed.latest.temperature_c == 21.0 and feed.failures == 1


def test_the_home_screen_needs_sensible_coordinates(tmp_path):
    import tomllib
    from invisible_canvas.config import DEFAULT_CONFIG_PATH, config_from_dict
    with open(DEFAULT_CONFIG_PATH, "rb") as f:
        data = tomllib.load(f)
    assert load_config().home.place == "Raipur"
    data["home"]["latitude"] = 120.0
    with pytest.raises(ConfigError, match="latitude"):
        config_from_dict(data)


def test_the_apps_choices_are_passed_on():
    args = home_tool.draw_args(SimpleNamespace(windowed=True, no_ai=False, no_voice=True, no_light=False, resume=True,
                                               mic="USBAudio"))
    assert args.command == "draw" and args.windowed and args.no_voice and args.resume and args.mic == "USBAudio"
    assert not args.no_ai and not args.no_recalibrate and args.seconds == 0.0      # the app recalibrates by itself


# -- the loop, with a stand-in session, hand and app ---------------------------------------------------------------

def run_home(monkeypatch, cursors, keys, check=True, browser=None, split=None):
    """`home` with every frame's cursor from `cursors`, every frame's key from `keys` (then Esc). `check`: whether
    the setup check before the home screen succeeds (a list: one result per check)."""
    import contextlib
    cfg = load_config()
    log = {"launched": [], "shown": [], "checks": 0, "events": [], "laptop": []}
    results = list(check) if isinstance(check, list) else None

    class FakeTracker:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            log["events"].append("tracker closed")

    @contextlib.contextmanager
    def session(config, args):
        log["events"].append("session opened")
        window = SimpleNamespace(NAME="Invisible Canvas - Projector", show=log["shown"].append)
        live = SimpleNamespace(image=np.full((8, 8, 3), 90, np.uint8))
        yield SimpleNamespace(canvas_size=SIZE, projector=window, camera=SimpleNamespace(latest=lambda: live),
                              operator=SimpleNamespace(show=lambda view, lines: log["laptop"].append(lines)),
                              browser=browser, split=split)   # D99, D100
        log["events"].append("session closed")

    def prepare(config, s, tracker, previous=None):
        log["checks"] += 1
        log["events"].append("check")
        ok = results.pop(0) if results else check is True
        return (SimpleNamespace(mapper="mapper", calibration="calibration"), "") if ok else (None, "Setup check failed")

    class FakeHand:
        frame = landmarks = None

        def __init__(self, s, tracker, mapper, light=True):
            assert mapper == "mapper"

        def read(self):
            return (cursors.pop(0) if cursors else None), None

    def app(config, args, prepared):
        log["events"].append("app")
        log["launched"].append((args, prepared))
        return 0

    def learn(config, args, prepared):                  # §9.20: the second app
        log["events"].append("learn")
        log["launched"].append((args, prepared))
        return 0

    monkeypatch.setattr(home_tool, "HandTracker", lambda **options: FakeTracker())
    monkeypatch.setattr(home_tool, "open_session", session)
    monkeypatch.setattr(home_tool, "prepare", prepare)
    monkeypatch.setattr(home_tool, "HandCursor", FakeHand)
    monkeypatch.setattr(home_tool, "WeatherFeed", lambda *a, **k: SimpleNamespace(latest=Weather(20.5, 0, 0.0),
                                                                                 start=lambda: None, stop=lambda: None))
    monkeypatch.setattr(home_tool.StatusWatch, "start", lambda self: None)
    monkeypatch.setattr(home_tool.cv2, "setMouseCallback", lambda *a: None)
    monkeypatch.setattr(home_tool.cv2, "pollKey", lambda: keys.pop(0) if keys else 27)
    monkeypatch.setattr(home_tool.time, "sleep", lambda s: None)
    monkeypatch.setattr(home_tool.draw_tool, "run", app)
    monkeypatch.setattr(home_tool.learn_tool, "run", learn)
    args = SimpleNamespace(windowed=False, mic=None, no_ai=False, no_voice=False, no_light=False, resume=False,
                           seconds=0.0)
    return home_tool.run(cfg, args), log


def test_the_setup_is_checked_before_the_home_screen_and_holding_opens_the_app_at_once(monkeypatch):
    # D83 (user: after holding the icon "it is taking time and then its recalibrating"): the camera opened and the
    # setup checked once, before the home screen; the app gets them and opens with no check of its own
    centre = HomeScreen(SIZE).tile_centre
    clock = iter(np.arange(0, 100, 0.1))                            # 0.1 s a frame
    monkeypatch.setattr(home_tool.time, "perf_counter", lambda: next(clock))
    cursors = [(200.0, 200.0)] * 3 + [centre] * 12                     # away, then held on the app for 1.2 s
    code, log = run_home(monkeypatch, cursors, [-1] * 14)
    assert code == 0 and len(log["launched"]) == 1 and log["checks"] == 1
    args, prepared = log["launched"][0]
    assert args.command == "draw" and prepared.mapper == "mapper"       # the checked setup handed to the app
    assert log["events"] == ["session opened", "check", "app", "session closed", "tracker closed"]


def test_two_apps_side_by_side_each_opened_on_its_own_icon():
    # §9.20: AI Learning beside Invisible Canvas
    home = HomeScreen(SIZE, "Raipur")
    assert home.apps[:2] == ("Invisible Canvas", "AI Learning") and len(home.tiles) == 6    # D96-D107: more
    (a, ay), (b, by) = home.centre_of(0), home.centre_of(1)
    assert ay == by and b - a >= 200 and abs((home.centre_of(0)[0] + home.centre_of(5)[0]) / 2 - 640) <= 1   # centred
    assert home.app_at((a, ay)) == 0 and home.app_at((b, by)) == 1 and home.app_at(((a + b) / 2, ay)) is None
    assert home.app_at((b, home.label_y + 10)) == 1 and home.app_at((640, 200)) is None
    img = home.frame(NOW, None, READY, progress=0.5, app=1)
    plain = home.frame(NOW, None, READY)
    ring = (img != plain).any(axis=2)
    ys, xs = np.nonzero(ring)
    assert xs.min() > a + 60                                                  # the ring round the held app only


def test_holding_on_ai_learning_opens_it_with_the_checked_setup(monkeypatch):
    centre = HomeScreen(SIZE).centre_of(1)
    clock = iter(np.arange(0, 100, 0.1))
    monkeypatch.setattr(home_tool.time, "perf_counter", lambda: next(clock))
    code, log = run_home(monkeypatch, [centre] * 13, [-1] * 14)
    assert code == 0 and log["events"] == ["session opened", "check", "learn", "session closed", "tracker closed"]
    args, prepared = log["launched"][0]
    assert args.command == "learn" and prepared.mapper == "mapper"


def test_keys_1_and_2_open_either_app_and_enter_still_opens_invisible_canvas(monkeypatch):
    code, log = run_home(monkeypatch, [], [-1, ord("2"), -1, 13, -1, ord("1"), -1])
    assert code == 0 and [e for e in log["events"] if e in ("app", "learn")] == ["learn", "app", "app"]


def test_moving_from_one_app_to_the_other_starts_the_hold_again(monkeypatch):
    home = HomeScreen(SIZE)
    clock = iter(np.arange(0, 100, 0.1))
    monkeypatch.setattr(home_tool.time, "perf_counter", lambda: next(clock))
    cursors = [home.centre_of(0)] * 8 + [home.centre_of(1)] * 8               # 0.8 s on each: neither opens
    code, log = run_home(monkeypatch, cursors, [-1] * 17)
    assert code == 0 and not log["launched"]


def test_enter_opens_the_app_and_c_checks_the_setup_again(monkeypatch):
    code, log = run_home(monkeypatch, [], [-1, ord("c"), -1, 13, -1])
    assert code == 0 and log["checks"] == 2 and len(log["launched"]) == 1 and log["shown"]
    assert log["events"][:4] == ["session opened", "check", "check", "app"]


def test_a_failed_check_is_said_on_the_wall_and_tried_again_when_the_app_is_chosen(monkeypatch):
    code, log = run_home(monkeypatch, [], [-1, 13, -1, 13, -1], check=[False, False, True])
    assert code == 0 and log["checks"] == 3 and len(log["launched"]) == 1   # Enter: check failed; Enter: ok, opened
    plain = HomeScreen(SIZE, "Raipur").frame(NOW, None, {})
    assert log["shown"][0][620:650, 400:880].std() > plain[620:650, 400:880].std()   # the message's dark pill


def test_after_a_failed_check_the_laptop_still_shows_the_live_camera(monkeypatch):
    # D85 (user: "when the camera opened it was looking so dark, I don't see that the camera is working"): the
    # laptop's view was left on the check's last frame; now the live camera, and what to do
    clock = iter(np.arange(0, 100, 0.3))
    monkeypatch.setattr(home_tool.time, "perf_counter", lambda: next(clock))
    code, log = run_home(monkeypatch, [], [-1, -1, -1], check=False)
    assert code == 0 and log["laptop"] and all("SETUP CHECK FAILED" in lines[2] for lines in log["laptop"])


def test_draw_with_a_prepared_setup_opens_nothing_and_checks_nothing(monkeypatch):
    from invisible_canvas.tools import draw as draw_tool

    def never(*a, **k):
        raise AssertionError("the app must not open or check anything of its own")

    class Stop(Exception):
        pass

    def reached(*a, **k):
        raise Stop

    monkeypatch.setattr(draw_tool, "open_session", never)
    monkeypatch.setattr(draw_tool, "checked_mapper", never)
    monkeypatch.setattr(draw_tool, "load_calibration", never)
    monkeypatch.setattr(draw_tool, "HandTracker", never)
    monkeypatch.setattr(draw_tool, "check_compatible", lambda *a: None)
    monkeypatch.setattr(draw_tool, "load_board", reached)              # the first step after the setup
    session = SimpleNamespace(canvas_size=SIZE, camera_info=SimpleNamespace(size=(1920, 1080)))
    prepared = draw_tool.Prepared(session, object(), "mapper", "calibration", {})
    args = home_tool.draw_args(SimpleNamespace(windowed=False, no_ai=True, no_voice=True, no_light=False,
                                               resume=False, mic=None))
    with pytest.raises(Stop):
        draw_tool.run(load_config(), args, prepared)


def test_the_ai_and_the_microphone_status():
    cfg = load_config()
    tags = json.dumps({"models": [{"name": cfg.ai.local_model}]}).encode()
    watch = home_tool.StatusWatch(cfg, "USBAudio", ai=True, voice=False, opener=lambda url, timeout: io.BytesIO(tags))
    assert watch.check_ai() == "ready" and "Mic" not in watch.states

    def down(url, timeout):
        raise OSError("refused")
    assert home_tool.StatusWatch(cfg, "x", True, True, opener=down).check_ai() == "missing"
