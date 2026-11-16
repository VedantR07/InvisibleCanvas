"""`home` (brain.md D82, the user's smart-board picture): the Invisible Canvas home screen on the projector: a wallpaper,
the clock, the temperature, and the one app. Point at the app and hold (as a toolbar button, `DWELL_S`), press Enter
(or the space bar) on the laptop, or click it: the app (`draw`, unchanged) runs; Esc in the app comes back here. Esc
here closes everything.

- The hand on the home screen uses the saved calibration as it is (no markers: the screen appears at once); the app
  still runs its own setup check (and recovery) when it opens. No camera or no calibration: Enter and a click still
  open the app.
- The home window stays on the projector while the app starts (the camera is handed over first), so the Windows
  desktop is not seen; it is opened again when the app has closed its windows.
- Background threads: the weather (`weather.WeatherFeed`, if `[home] weather`) and the status of the AI (Ollama) and
  the microphone, every few seconds; the loop only reads them.
"""

from __future__ import annotations

import argparse
import threading
import time
import urllib.request
from datetime import datetime

import cv2
import numpy as np

from ..calibration.store import CalibrationError, load_calibration
from ..camera.manager import CameraError, CameraManager
from ..canvas.home import HomeScreen, image_wallpaper
from ..canvas.toolbar import DWELL_S
from ..config import Config
from ..display.handlight import HandLight, LightParams
from ..display.projector import ProjectorWindow
from ..mapping.mapper import CoordinateMapper
from ..vision.hands import HandTracker, HandTrackingError
from ..weather import WeatherFeed
from . import draw as draw_tool
from .common import add_device_args, resolve_projector
from .tracking_session import TRACKER_OPTIONS, HandPoints, projector_landmarks

ENTER_KEYS = (13, 10, 32)          # Enter (and the space bar) open the app from the laptop
STATUS_EVERY_S = 8.0               # how often the AI and the microphone are checked


class HomeWindow(ProjectorWindow):
    NAME = "Invisible Canvas - Home"          # a window of its own: the app's projector window opens over it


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


class HandCursor:
    """The fingertip as a cursor on the home screen, from the saved calibration; `read()` -> (cursor, light)."""

    def __init__(self, config: Config, size: tuple[int, int], light: bool = True):
        self.config, self.size, self.use_light = config, size, light
        self.camera = self.tracker = self.points = self.mapper = self.light = None
        self.seq = 0
        self.reason = ""

    def open(self) -> bool:
        try:
            calibration = load_calibration(self.config.calibration_dir)
            self.mapper = CoordinateMapper.from_calibration(calibration)
            self.tracker = HandTracker(**TRACKER_OPTIONS)
            self.camera = CameraManager(self.config.camera)
            self.camera.open()
        except (CalibrationError, CameraError, HandTrackingError, OSError) as e:
            self.reason = str(e)[:160]
            self.close()
            return False
        self.points = HandPoints(self.mapper)
        self.light = HandLight(LightParams()) if self.use_light else None
        self.seq = 0
        return True

    @property
    def ready(self) -> bool:
        return self.camera is not None

    def read(self):
        if self.camera is None:
            return None, None
        frame = self.camera.wait_frame(self.seq, 0.1)
        if frame is None:
            return None, None
        self.seq = frame.seq
        obs = self.tracker.process(frame.image, frame.timestamp)
        _, hand = self.points(frame.timestamp, obs)
        light = None if self.light is None else self.light.update(frame.timestamp,
                                                                  projector_landmarks(self.mapper, obs))
        return (None if hand is None else hand.pointer), light

    def close(self) -> None:
        for part in (self.camera, self.tracker):
            if part is not None:
                try:
                    part.close()
                except Exception:
                    pass
        self.camera = self.tracker = None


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
    windowed = getattr(args, "windowed", False)
    display, size, description = resolve_projector(config, windowed)
    print(f"projector: {description}")
    wallpaper = None
    if config.home.wallpaper:
        wallpaper = image_wallpaper(config.root / config.home.wallpaper, size)
        if wallpaper is None:
            print(f"[home] wallpaper {config.home.wallpaper} could not be read: the built-in gradient is used")
    home = HomeScreen(size, config.home.place, wallpaper)
    feed = None
    if config.home.weather:
        feed = WeatherFeed(config.home.latitude, config.home.longitude, config.home.weather_every_min * 60.0)
        feed.start()
    ai_on = config.ai.enabled and not getattr(args, "no_ai", False)
    voice_on = config.voice.enabled and not getattr(args, "no_voice", False)
    status = StatusWatch(config, getattr(args, "mic", None) or config.voice.device, ai_on, voice_on)
    status.start()
    window = HomeWindow(display, size, windowed=windowed)
    clicks: list = []

    def open_window() -> None:
        window.open()
        cv2.setMouseCallback(HomeWindow.NAME, lambda event, x, y, *_: clicks.append((x, y))
                             if event == cv2.EVENT_LBUTTONDOWN else None)

    open_window()
    hand = HandCursor(config, size, light=not getattr(args, "no_light", False))
    status.states["Camera"] = "ready" if hand.open() else "missing"
    if not hand.ready:
        print(f"home: no hand cursor ({hand.reason}); Enter or a click opens the app")
    print("home: point at the app and hold, or press Enter, to open Invisible Canvas; Esc closes the home screen")
    start, held_since, opened, message, message_until = time.perf_counter(), None, 0, "", 0.0
    try:
        while True:
            cursor, light = hand.read()
            if not hand.ready:
                time.sleep(1 / 30)                       # no camera: about 30 frames a second
            now = time.perf_counter()
            if cursor is not None and home.on_app(cursor):
                held_since = now if held_since is None else held_since
            else:
                held_since = None
            progress = 0.0 if held_since is None else (now - held_since) / DWELL_S
            weather = None if feed is None else feed.latest
            window.show(home.frame(datetime.now(), weather, status.states, cursor, progress, light,
                                   message if now < message_until else ""))
            key = cv2.pollKey()
            launch = progress >= 1.0 or key in ENTER_KEYS or any(home.on_app(c) for c in clicks)
            clicks.clear()
            if key == 27:
                break
            if args.seconds and now - start >= args.seconds:
                break
            if launch:
                opened += 1
                print(f"home: opening Invisible Canvas ({'held' if progress >= 1.0 else 'Enter / click'})")
                hand.close()                             # the app opens the camera itself
                window.show(home.frame(datetime.now(), weather, status.states, None, 1.0))
                cv2.pollKey()
                code = draw_tool.run(config, draw_args(args))
                open_window()                            # the app closed every window
                status.states["Camera"] = "ready" if hand.open() else "missing"
                held_since = None
                if code:                                 # e.g. its setup check refused: the reason is on the laptop
                    message, message_until = "The app could not start: see the laptop", time.perf_counter() + 15.0
                print("home: back on the home screen" + (f" (the app ended with code {code})" if code else ""))
    finally:
        hand.close()
        status.stop()
        if feed is not None:
            feed.stop()
        window.close()
    print(f"home: closed (the app opened {opened} time{'s' if opened != 1 else ''})")
    return 0
