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

from invisible_canvas.canvas.home import TILE_REACH, HomeScreen, gradient_wallpaper, image_wallpaper, temperature_text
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
    assert (clock.min(axis=2) > 235).sum() > 3000                              # the big white clock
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


# -- the loop, with a stand-in window, hand and app ----------------------------------------------------------------

class FakeWindow:
    NAME = "Invisible Canvas - Home"
    shown, opened = [], 0

    def __init__(self, display, size, windowed=False):
        self.size = size

    def open(self):
        FakeWindow.opened += 1

    def show(self, img):
        FakeWindow.shown.append(img)

    def close(self):
        pass


def run_home(monkeypatch, cursors, keys, camera=True):
    """`home` with every frame's cursor from `cursors`, every frame's key from `keys` (then Esc)."""
    FakeWindow.shown, FakeWindow.opened = [], 0
    cfg = load_config()
    launched = []

    class FakeHand:
        def __init__(self, config, size, light=True):
            self.ready, self.reason = False, "no camera in the test"

        def open(self):
            self.ready = camera
            return camera

        def read(self):
            return (cursors.pop(0) if cursors else None), None

        def close(self):
            self.ready = False

    monkeypatch.setattr(home_tool, "HomeWindow", FakeWindow)
    monkeypatch.setattr(home_tool, "HandCursor", FakeHand)
    monkeypatch.setattr(home_tool, "resolve_projector", lambda config, windowed: (None, SIZE, "test display"))
    monkeypatch.setattr(home_tool, "WeatherFeed", lambda *a, **k: SimpleNamespace(latest=Weather(20.5, 0, 0.0),
                                                                                 start=lambda: None, stop=lambda: None))
    monkeypatch.setattr(home_tool.StatusWatch, "start", lambda self: None)
    monkeypatch.setattr(home_tool.cv2, "setMouseCallback", lambda *a: None)
    monkeypatch.setattr(home_tool.cv2, "pollKey", lambda: keys.pop(0) if keys else 27)
    monkeypatch.setattr(home_tool.time, "sleep", lambda s: None)
    monkeypatch.setattr(home_tool.draw_tool, "run", lambda config, args: launched.append(args) or 0)
    args = SimpleNamespace(windowed=False, mic=None, no_ai=False, no_voice=False, no_light=False, resume=False,
                           seconds=0.0)
    return home_tool.run(cfg, args), launched


def test_holding_on_the_app_opens_it_and_esc_in_it_comes_back_here(monkeypatch):
    centre = HomeScreen(SIZE).tile_centre
    clock = iter(np.arange(0, 100, 0.1))                            # 0.1 s a frame
    monkeypatch.setattr(home_tool.time, "perf_counter", lambda: next(clock))
    cursors = [(200.0, 200.0)] * 3 + [centre] * 12                     # away, then held on the app for 1.2 s
    code, launched = run_home(monkeypatch, cursors, [-1] * 14)
    assert code == 0 and len(launched) == 1 and launched[0].command == "draw"
    assert FakeWindow.opened == 2                                       # opened again after the app closed its windows


def test_enter_opens_the_app_without_a_camera(monkeypatch):
    code, launched = run_home(monkeypatch, [], [-1, -1, 13, -1], camera=False)
    assert code == 0 and len(launched) == 1 and FakeWindow.shown


def test_the_ai_and_the_microphone_status():
    cfg = load_config()
    tags = json.dumps({"models": [{"name": cfg.ai.local_model}]}).encode()
    watch = home_tool.StatusWatch(cfg, "USBAudio", ai=True, voice=False, opener=lambda url, timeout: io.BytesIO(tags))
    assert watch.check_ai() == "ready" and "Mic" not in watch.states

    def down(url, timeout):
        raise OSError("refused")
    assert home_tool.StatusWatch(cfg, "x", True, True, opener=down).check_ai() == "missing"
