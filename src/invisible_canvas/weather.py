"""The temperature for the home screen (brain.md D82): Open-Meteo's current weather (api.open-meteo.com: free, no
account, no key). Only the configured latitude and longitude are sent. A background thread asks every
`[home] weather_every_min` minutes; the home loop only reads `latest`. Every failure (no internet, a timeout, an
unreadable answer) keeps the last reading, or none: the home screen then shows no temperature. Standard library only.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass

URL = "https://api.open-meteo.com/v1/forecast"
TIMEOUT_S = 6.0


@dataclass(frozen=True)
class Weather:
    temperature_c: float
    code: int                      # WMO weather code
    at: float                      # time.time() of the reading


def weather_url(latitude: float, longitude: float) -> str:
    query = urllib.parse.urlencode({"latitude": f"{latitude:.4f}", "longitude": f"{longitude:.4f}",
                                    "current": "temperature_2m,weather_code", "timezone": "auto"})
    return f"{URL}?{query}"


def parse_weather(data: dict, at: float) -> Weather | None:
    """Open-Meteo's answer -> Weather, or None when it holds no current temperature. Pure."""
    current = (data or {}).get("current") or {}
    t, code = current.get("temperature_2m"), current.get("weather_code", 0)
    if not isinstance(t, (int, float)) or isinstance(t, bool):
        return None
    return Weather(float(t), int(code or 0), at)


def weather_kind(code: int) -> str:
    """The WMO weather code as one of the home screen's icons. Pure."""
    if code == 0:
        return "clear"
    if code in (1, 2):
        return "partly"
    if code == 3:
        return "cloudy"
    if code in (45, 48):
        return "fog"
    if 71 <= code <= 77 or code in (85, 86):
        return "snow"
    if code >= 95:
        return "storm"
    if 51 <= code <= 82:
        return "rain"
    return "cloudy"


GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"   # D96: Open-Meteo's free place search, no key


def geocode(name: str, opener=urllib.request.urlopen) -> dict | None:
    """D96 (Settings: the place typed on the laptop): {"name", "label", "latitude", "longitude"} of the best match,
    or None (not found, no internet). Only the typed name is sent."""
    query = urllib.parse.urlencode({"name": name.strip(), "count": 1, "language": "en", "format": "json"})
    try:
        with opener(urllib.request.Request(f"{GEOCODE_URL}?{query}", headers={"User-Agent": "InvisibleCanvas"}),
                    timeout=TIMEOUT_S) as response:
            data = json.loads(response.read().decode("utf-8"))
        r = (data.get("results") or [None])[0]
        if not r:
            return None
        label = ", ".join(str(x) for x in (r.get("name"), r.get("admin1"), r.get("country")) if x)
        return {"name": str(r["name"]), "label": label, "latitude": float(r["latitude"]),
                "longitude": float(r["longitude"])}
    except Exception:
        return None


class WeatherFeed:
    """Asks in a background thread; `latest` is the newest Weather or None."""

    def __init__(self, latitude: float, longitude: float, every_s: float, opener=urllib.request.urlopen):
        self.url, self.every_s, self._open = weather_url(latitude, longitude), every_s, opener
        self.latest: Weather | None = None
        self.requests = self.failures = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def fetch(self) -> Weather | None:
        """One request now (in the caller's thread); the last reading is kept on any failure."""
        self.requests += 1
        try:
            with self._open(urllib.request.Request(self.url, headers={"User-Agent": "InvisibleCanvas"}),
                            timeout=TIMEOUT_S) as response:
                reading = parse_weather(json.loads(response.read().decode("utf-8")), time.time())
        except Exception:
            reading = None
        if reading is None:
            self.failures += 1
        else:
            self.latest = reading
        return reading

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="weather", daemon=True)
            self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            self.fetch()
            self._stop.wait(self.every_s if self.latest is not None else min(self.every_s, 60.0))

    def stop(self) -> None:
        self._stop.set()
