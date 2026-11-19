"""`home` (brain.md D82, the user's smart-board picture): the Invisible Canvas home screen on the projector: a wallpaper,
the clock, the temperature, and the one app. Point at the app and hold (as a toolbar button, `DWELL_S`), press Enter
(or the space bar) on the laptop, or click it: the app (`draw`, unchanged) runs; Esc in the app comes back here. Esc
here closes everything.

- D83: the camera, the windows and the hand tracker are opened ONCE, and the setup check (markers; the validated
  recovery if the setup moved) runs before the home screen appears. The app gets all of it (`draw.Prepared`), so
  it opens at once, with no markers. C on the laptop checks the setup again from the home screen; a move during
  the app is still caught by the app's own setup watch (D58).
- Background threads: the weather (`weather.WeatherFeed`, if `[home] weather`) and the status of the AI (Ollama) and
  the microphone, every few seconds; the loop only reads them.
- §9.20: a second app, AI Learning (`learn`), beside Invisible Canvas, opened the same way on the same session.
  Enter (or the space bar) still opens Invisible Canvas; 1 and 2 on the laptop open the first or the second app.
- D96: a third, Settings (3), run inside this loop (`tools/settings_app.py`; it needs no checked setup); the theme
  and the wallpaper chosen there (`data/settings.json`) make the home screen (`home_screen`), again on the way back.
"""

from __future__ import annotations

import argparse
import threading
import time
import urllib.request
from datetime import datetime

import cv2

from ..calibration.store import CalibrationError, check_compatible, load_calibration
from ..canvas import wallpapers
from ..canvas.home import (BROWSER_NAME, LEARN_NAME, SETTINGS_NAME, STUDIO_NAME, VLAB_NAME, HomeScreen,
                           image_wallpaper)
from ..studio.app import DocumentStudio
from ..vlab.lab import VirtualLab
from ..canvas import toolbar
from ..config import Config
from ..display.browser_wall import set_click_hold
from ..display.handlight import HandLight, LightParams
from ..settings import store
from ..settings.screen import SettingsScreen
from ..vision.hands import HandTracker, HandTrackingError
from ..weather import WeatherFeed, geocode
from . import draw as draw_tool
from . import learn as learn_tool
from . import vlab as vlab_tool
from . import studio as studio_tool
from . import settings_app
from .common import add_device_args, open_session
from .tracking_session import (TRACKER_OPTIONS, HandPoints, checked_mapper, draw_skeleton,
                               projector_landmarks)

ENTER_KEYS = (13, 10, 32)          # Enter (and the space bar) open Invisible Canvas from the laptop
APP_KEYS = {ord(str(k + 1)): k for k in range(6)}   # in the tiles' order: Canvas, AI Learning, Astraa, Settings,
                                                    # D104 Virtual Lab, D107 Document Studio
BROWSER_KEYS = (ord("w"), ord("W"))        # D99, D100: the browser on the whole board / back to it, from any screen
SPLIT_KEYS = (ord("b"), ord("B"))          # D100: the laptop's split screen (the browser left, this app right)
STATUS_EVERY_S = 8.0               # how often the AI and the microphone are checked


CHECK_TITLE = "SETUP CHECK before the home screen"


def add_parser(subparsers) -> None:
    p = subparsers.add_parser("home", help="the Invisible Canvas home screen: point at the app and hold (or Enter) "
                                           "to open it (D82)")
    add_device_args(p)
    p.add_argument("--mic", help="the app's microphone: a part of its name (default: [voice] device)")
    p.add_argument("--no-ai", action="store_true", help="the app without the AI")
    p.add_argument("--no-voice", action="store_true", help="the app without voice writing")
    p.add_argument("--no-light", action="store_true", help="no light on the hand (here and in the app)")
    p.add_argument("--resume", action="store_true", help="the app continues the newest saved board")
    p.add_argument("--seconds", type=float, default=0.0, help="close the home screen after N seconds (tests)")
    p.set_defaults(func=run)


def draw_args(args) -> argparse.Namespace:
    """The app's arguments: `draw` as from its own command line, with the home screen's choices passed on."""
    parser = argparse.ArgumentParser()
    draw_tool.add_parser(parser.add_subparsers(dest="command"))
    argv = ["draw"]
    for flag in ("windowed", "no_ai", "no_voice", "no_light", "resume"):
        if getattr(args, flag, False):
            argv.append("--" + flag.replace("_", "-"))
    if getattr(args, "mic", None):
        argv += ["--mic", args.mic]
    return parser.parse_args(argv)


def learn_args(args) -> argparse.Namespace:
    """AI Learning's arguments (§9.20), as from its own command line."""
    parser = argparse.ArgumentParser()
    learn_tool.add_parser(parser.add_subparsers(dest="command"))
    argv = ["learn"] + [("--" + flag.replace("_", "-")) for flag in ("windowed", "no_light", "no_ai")
                        if getattr(args, flag, False)]
    return parser.parse_args(argv)


def home_place(config: Config, settings: store.Settings) -> tuple[bool, str, float, float]:
    """D96: (weather on, the place's name, latitude, longitude): chosen in Settings, else `[home]`."""
    on = config.home.weather if settings.weather is None else settings.weather
    if settings.place:
        p = settings.place
        return on, p["name"], float(p["latitude"]), float(p["longitude"])
    return on, config.home.place, config.home.latitude, config.home.longitude


def effective_settings(config: Config) -> dict:
    """D96: what a setting left unchosen in Settings means now (`.env` and the config), and whether each key is set
    (never the key itself)."""
    from ..ai.env import EnvSettings
    env = EnvSettings(config.root)
    mode = (env.get("AI_PROVIDER", config.ai.provider) or "auto").strip().lower()
    documents = (env.get("GEMINI_DOCUMENTS", "") or "").strip().lower()
    return {"ai_provider": mode if mode in store.AI_MODES else "auto",
            "ai_documents": documents in ("1", "true", "yes", "on") if documents else bool(config.ai.gemini_documents),
            "weather": config.home.weather, "place": config.home.place,
            "keys": {"Gemini": bool(env.get("GEMINI_API_KEY", "").strip()),
                     "Groq": bool(env.get("GROQ_API_KEY", "").strip())}}


def weather_feed(config: Config, settings: store.Settings, feed=None):
    """D96: the weather feed for the place and choice in Settings; the old one kept if nothing changed."""
    on, _, lat, lon = home_place(config, settings)
    wanted = (lat, lon) if on else None
    if feed is not None and getattr(feed, "where", None) == wanted:
        return feed
    if feed is not None:
        feed.stop()
    if wanted is None:
        return None
    feed = WeatherFeed(lat, lon, config.home.weather_every_min * 60.0)
    feed.where = wanted
    feed.start()
    return feed


def home_screen(config: Config, size, settings: store.Settings) -> HomeScreen:
    """D96: the home screen in the theme and with the wallpaper chosen in Settings; with none chosen ("plain"),
    `[home] wallpaper` (D82) if it is set and can be read, else the theme's plain screen."""
    wallpaper = None
    if settings.wallpaper != "plain":
        wallpaper = wallpapers.make(settings.wallpaper, size, config.root, settings.theme)
    elif config.home.wallpaper:
        wallpaper = image_wallpaper(config.root / config.home.wallpaper, size)
        if wallpaper is None:
            print(f"[home] wallpaper {config.home.wallpaper} could not be read: the plain screen is used")
    _, place, _, _ = home_place(config, settings)
    return HomeScreen(size, place, wallpaper, theme=settings.theme, clock_24h=settings.clock_24h)


class HandCursor:
    """The fingertip as a cursor on the home screen: the session's camera, the tracker and the checked mapper."""

    def __init__(self, session, tracker, mapper, light: bool = True):
        self.s, self.tracker, self.mapper = session, tracker, mapper
        self.points = HandPoints(mapper)
        self.light = HandLight(LightParams()) if light else None
        self.seq = 0
        self.frame = None                                # the last camera frame (the laptop's view)
        self.landmarks = None
        self.shape = None                                # D101: the hand's shape (a V scrolls the browser)
        self.input = None                                # D107 phase 4: the hand for the interaction engine (writing)

    def read(self):
        frame = self.s.camera.wait_frame(self.seq, 0.1)
        if frame is None:
            self.input = None
            return None, None
        self.seq, self.frame = frame.seq, frame
        obs = self.tracker.process(frame.image, frame.timestamp)
        self.landmarks = None if obs is None else obs.landmarks
        self.shape, hand = self.points(frame.timestamp, obs)
        self.input = hand
        light = None if self.light is None else self.light.update(frame.timestamp,
                                                                  projector_landmarks(self.mapper, obs))
        return (None if hand is None else hand.pointer), light


def prepare(config: Config, s, tracker, previous=None):
    """D83: the setup check (and the validated recovery if the setup moved) BEFORE the home screen, so the app opens
    at once. Returns (Prepared | None, message for the wall)."""
    try:
        calibration = previous.calibration if previous is not None else load_calibration(config.calibration_dir)
        check_compatible(calibration, s.camera_info.size, s.canvas_size)
    except CalibrationError as e:
        print(f"home: {e}")
        return None, "No usable calibration: run calibrate on the laptop"
    checked = checked_mapper(config, s, calibration, no_recalibrate=False, title=CHECK_TITLE)
    if checked is None:
        return None, "Setup check failed: keep the projection clear, then press C on the laptop"
    mapper, calibration, info = checked
    return draw_tool.Prepared(s, tracker, mapper, calibration, info), ""


class StatusWatch:
    """The AI (Ollama answers and has the model) and the microphone (one named `device` is there), every few seconds
    in a background thread; `states` maps a name to "ready", "checking" or "missing"."""

    def __init__(self, config: Config, mic: str, ai: bool, voice: bool, opener=urllib.request.urlopen):
        self.config, self.mic, self._open = config, mic, opener
        self.states: dict[str, str] = {"Camera": "checking"}
        if ai:
            self.states["AI"] = "checking"
        if voice:
            self.states["Mic"] = "checking"
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def check_ai(self) -> str:
        import json
        try:
            with self._open(self.config.ai.local_url.rstrip("/") + "/api/tags", timeout=2.0) as r:
                names = [m.get("name", "") for m in json.loads(r.read().decode("utf-8")).get("models", [])]
        except Exception:
            return "missing"
        return "ready" if self.config.ai.local_model in names else "missing"

    def check_mic(self) -> str:
        try:
            import sounddevice as sd
            apis = sd.query_hostapis()
            names = [d["name"] for d in sd.query_devices() if d["max_input_channels"] > 0
                     and apis[d["hostapi"]]["name"] == "MME"]
        except Exception:
            return "missing"
        return "ready" if any(self.mic.lower() in n.lower() for n in names) else "missing"

    def check(self) -> None:
        if "AI" in self.states:
            self.states["AI"] = self.check_ai()
        if "Mic" in self.states:
            self.states["Mic"] = self.check_mic()

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="home-status", daemon=True)
            self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            self.check()
            self._stop.wait(STATUS_EVERY_S)

    def stop(self) -> None:
        self._stop.set()


def run(config: Config, args) -> int:
    try:
        tracker = HandTracker(**TRACKER_OPTIONS)
    except HandTrackingError as e:
        print(f"cannot start hand tracking: {e}")
        return 2
    settings_file = store.path_for(config.root)             # D96: the choices made in Settings
    chosen = store.load(settings_file)
    toolbar.set_dwell(chosen.dwell_s)
    set_click_hold(chosen.browser_click_s)                  # D103: Astraa on the wall
    feed = weather_feed(config, chosen)
    ai_on = config.ai.enabled and not getattr(args, "no_ai", False)
    voice_on = config.voice.enabled and not getattr(args, "no_voice", False)
    status = StatusWatch(config, getattr(args, "mic", None) or config.voice.device, ai_on, voice_on)
    status.start()
    clicks: list = []
    opened = 0
    lit = not getattr(args, "no_light", False)
    with tracker, open_session(config, args) as s:      # D83: one session for the home screen and the app
        size = s.canvas_size
        home = home_screen(config, size, chosen)
        cv2.setMouseCallback(s.projector.NAME, lambda event, x, y, *_: clicks.append((x, y))
                             if event == cv2.EVENT_LBUTTONDOWN else None)
        prepared, message = prepare(config, s, tracker)  # the markers now, never after the app is chosen
        status.states["Camera"] = "ready" if prepared is not None else "missing"
        hand = None if prepared is None else HandCursor(s, tracker, prepared.mapper, lit)
        print("home: point at an app and hold, or press Enter / 1 for Invisible Canvas, 2 for AI Learning, 3 for the "
              "Browser, 4 for Settings; W: the browser on the board; B: the laptop's split screen; C checks the setup "
              "again; Esc closes")
        start, held_since, message_until, last_operator = time.perf_counter(), None, float("inf"), 0.0
        held_app = None                                  # §9.20: which app the cursor is held on
        while True:
            cursor, light = hand.read() if hand is not None else (None, None)
            if hand is None:
                time.sleep(1 / 30)
            now = time.perf_counter()
            board = getattr(s, "browser", None)
            showing = board is not None and board.on     # D99, D100: the browser on the board: no app held under it
            at = None if showing else home.app_at(cursor)
            if at is not None and at == held_app:
                held_since = now if held_since is None else held_since
            else:
                held_app, held_since = at, (now if at is not None else None)
            progress = 0.0 if held_since is None else (now - held_since) / toolbar.DWELL_S
            weather = None if feed is None else feed.latest
            if showing:
                s.projector.show(board.frame(now, cursor, light, shape=None if hand is None else hand.shape))
            else:
                s.projector.show(home.frame(datetime.now(), weather, status.states, cursor, progress, light,
                                            message if now < message_until else "", app=held_app or 0))
            key = cv2.pollKey()
            # the laptop's view: the live camera, also when the setup check failed (D85: it was left on the check's
            # last, mostly black frame, and the camera looked dead)
            seen = hand.frame if hand is not None else s.camera.latest()
            if seen is not None and now - last_operator >= 0.2:
                last_operator = now
                view = seen.image.copy()
                if hand is not None and hand.landmarks is not None:
                    draw_skeleton(view, hand.landmarks)
                ready = "   ".join(f"{name}: {state}" for name, state in status.states.items())   # D84: here only
                todo = ("point at an app and hold, or Enter / 1: Invisible Canvas, 2: AI Learning, 3: Astraa, "
                        "4: Settings, 5: Virtual Lab, 6: Document Studio; W: Astraa on the board / back; B: split screen"
                        if hand is not None
                        else "SETUP CHECK FAILED: keep the projection clear, then c (details in the terminal)")
                s.operator.show(view, lines=["HOME", ready, todo, "c: check the setup again   ESC: close"])
            clicked = None if showing else next((home.app_at(c) for c in clicks if home.app_at(c) is not None), None)
            choice = (held_app if progress >= 1.0 else 0 if key in ENTER_KEYS else APP_KEYS.get(key, clicked))
            launch = choice is not None and choice < len(home.apps)
            settings_chosen = launch and home.apps[choice] == SETTINGS_NAME          # D96: no checked setup needed
            browser_chosen = launch and home.apps[choice] == BROWSER_NAME    # D99, D100: neither does the browser
            vlab_chosen = launch and home.apps[choice] == VLAB_NAME          # D104: in this loop, checked setup
            studio_chosen = launch and home.apps[choice] == STUDIO_NAME      # D107: the same way
            clicks.clear()
            if key == 27:
                break
            if args.seconds and now - start >= args.seconds:
                break
            split = getattr(s, "split", None)            # D100: the laptop's split screen: B, or the browser's SPLIT
            said = (split.toggle() if key in SPLIT_KEYS else split.poll()) if split is not None else None
            if said:
                print("home: " + said)
                message, message_until = said, now + 8.0
            if key in BROWSER_KEYS or browser_chosen:    # D99, D100: the browser on the whole board, or back home
                text = ("Astraa is not available here." if board is None else
                        board.show() if browser_chosen else board.toggle())
                print("home: " + text)
                if board is None or not board.on:
                    message, message_until = text, now + 8.0
                held_app, held_since = None, None
                continue
            if launch and showing:                       # an app opened from the laptop: the board first
                board.hide()
            if key in (ord("c"), ord("C")) or (launch and prepared is None and not settings_chosen):   # the check again
                prepared, message = prepare(config, s, tracker, prepared)
                message_until = float("inf")
                status.states["Camera"] = "ready" if prepared is not None else "missing"
                hand = None if prepared is None else HandCursor(s, tracker, prepared.mapper, lit)
                held_since = None
                if prepared is None:
                    continue
            if settings_chosen:                          # D96: Settings, in this loop; then the home screen anew
                opened += 1
                print(f"home: opening {SETTINGS_NAME} ({'held' if progress >= 1.0 else 'key / click'})")
                result = settings_app.run(s, hand, clicks, SettingsScreen(
                    size, config.root, settings_file, store.load(settings_file), effective_settings(config),
                    status.states, geocode))
                chosen = store.load(settings_file)
                toolbar.set_dwell(chosen.dwell_s)
                set_click_hold(chosen.browser_click_s)
                feed = weather_feed(config, chosen, feed)
                home = home_screen(config, size, chosen)
                held_app, held_since, message = None, None, ""
                print("home: back on the home screen")
                if result == "check":                    # System: CHECK THE SETUP AGAIN, as C does
                    prepared, message = prepare(config, s, tracker, prepared)
                    message_until = float("inf")
                    status.states["Camera"] = "ready" if prepared is not None else "missing"
                    hand = None if prepared is None else HandCursor(s, tracker, prepared.mapper, lit)
                continue
            if vlab_chosen:                              # D104: Virtual Lab, its own app, in this loop and session
                opened += 1
                print(f"home: opening {VLAB_NAME} ({'held' if progress >= 1.0 else 'key / click'})")
                vlab_tool.run_in_home(s, hand, clicks, VirtualLab(size, config.root))
                held_app, held_since, message = None, None, ""
                print("home: back on the home screen")
                continue
            if studio_chosen:                            # D107: Document Studio, its own app, in this loop and session
                opened += 1
                print(f"home: opening {STUDIO_NAME} ({'held' if progress >= 1.0 else 'key / click'})")
                studio_tool.run_in_home(s, hand, clicks, DocumentStudio(size, config.root,
                                                                        ai=studio_tool.make_ai(config),
                                                                        voice=studio_tool.make_voice(config),
                                                                        session=studio_tool.make_session(config)))
                held_app, held_since, message = None, None, ""
                print("home: back on the home screen")
                continue
            if launch:
                opened += 1
                print(f"home: opening {home.apps[choice]} ({'held' if progress >= 1.0 else 'key / click'})")
                if home.apps[choice] == LEARN_NAME:     # §9.20
                    code = learn_tool.run(config, learn_args(args), prepared)
                else:
                    code = draw_tool.run(config, draw_args(args), prepared)
                hand = HandCursor(s, tracker, prepared.mapper, lit)
                held_since, message = None, ""
                if code:
                    message, message_until = "The app could not start: see the laptop", time.perf_counter() + 15.0
                print("home: back on the home screen" + (f" (the app ended with code {code})" if code else ""))
    status.stop()
    if feed is not None:
        feed.stop()
    print(f"home: closed (the app opened {opened} time{'s' if opened != 1 else ''})")
    return 0
