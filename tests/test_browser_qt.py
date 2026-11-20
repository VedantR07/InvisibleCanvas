"""D100: the built-in browser itself (Chromium through Qt WebEngine). Every run is a program of its own, as the real
browser is (a restart is a new program), offscreen (no window on the laptop) unless it tests where the window goes,
against a small web server on this laptop (127.0.0.1: nothing on the internet is opened).

- Personal keeps its cookies (session cookies too), bookmarks, history and open tabs across a restart.
- Guest starts clean, never sees Personal's cookies, keeps nothing after it closes, writes nothing; Personal never
  sees Guest's.
- Tabs, back, forward, reload, a link to a new tab, the address bar; a popup without a click is refused.
- Safety: a download asked for and saved in Downloads, a program refused; the camera and the location refused; an
  invalid certificate never accepted; the page's text for later AI features.
- The program: `python -m invisible_canvas browser` starts no Chrome or Edge (its processes are listed).
- Where the window goes (full screen, a window, the left half, the words to and from Invisible Canvas): live on the
  laptop's real screen only with IC_LIVE_WINDOWS=1 (a window appears for a few seconds).

Run by hand: `python tests/test_browser_qt.py <scenario> <port> <out.json>` (as the tests do)."""

from __future__ import annotations

import datetime
import http.server
import ipaddress
import json
import os
import re
import ssl
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path

import pytest

if __name__ != "__main__":
    pytest.importorskip("PySide6.QtWebEngineWidgets")

HERE = Path(__file__).resolve()
PAGES = {
    "/a": "<title>A</title><p id=p>Photosynthesis is how green plants make food from light.</p>"
          "<a id=b href=/b>to B</a> <a id=c href=/c target=_blank style='font-size:40px'>C in a new tab</a>",
    "/b": "<title>B</title><p>page B</p>",
    "/form": "<title>F</title><body style='margin:0'>"
             "<input id=q style='position:absolute;left:100px;top:100px;width:300px;height:40px'>"
             "<input id=pw type=password style='position:absolute;left:100px;top:200px;width:300px;height:40px'>"
             "<a id=l href=/b style='position:absolute;left:600px;top:100px;font-size:30px'>LINK</a>"
             "<div id=box style='position:absolute;left:600px;top:300px;width:300px;height:200px;overflow:auto'>"
             "<div style='height:2000px'>box</div></div><div style='height:6000px'></div>"
             "<script>document.getElementById('q').addEventListener('keydown', e => { if (e.key === 'Enter') "
             "document.title = 'enter:' + e.target.value })</script></body>",
    "/c": "<title>C</title><p>page C</p>",
    "/": "<title>Home</title><link rel=icon href=/icon16.png sizes=16x16><link rel=icon href=/icon64.png sizes=64x64>",
    "/fav": "<title>Fav</title><link rel=icon href=/fav48.png>",
    "/geo": "<title>geo</title><script>navigator.geolocation.getCurrentPosition("
            "() => document.title = 'geo:ok', e => document.title = 'geo:' + e.code)</script>",
    "/cam": "<title>cam</title><script>navigator.mediaDevices.getUserMedia({video: true}).then(s => {"
            "document.title = 'cam:ok'; s.getTracks().forEach(t => t.stop())}).catch(e => "
            "document.title = 'cam:' + e.name)</script>",
}


# -- the web server on this laptop -------------------------------------------------------------------------------------

class Handler(http.server.BaseHTTPRequestHandler):
    hits: dict = {}

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        Handler.hits[url.path] = Handler.hits.get(url.path, 0) + 1
        headers, body = {"Content-Type": "text/html; charset=utf-8"}, b""
        if url.path in PAGES:
            body = PAGES[url.path].encode()
        elif url.path == "/set":
            cookies = []
            for name, value in urllib.parse.parse_qsl(url.query):
                cookies += [f"{name}={value}; Max-Age=86400; Path=/", f"s{name}={value}; Path=/"]   # + a session one
            body = b"<title>set</title>set"
            self.send_response(200)
            for c in cookies:
                self.send_header("Set-Cookie", c)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)
            return
        elif url.path == "/echo":
            got = sorted(c.strip() for c in (self.headers.get("Cookie") or "").split(";") if c.strip())
            body = f"<title>echo</title>cookies: {' '.join(got) or '-'}".encode()
        elif url.path == "/notes.txt":
            headers = {"Content-Type": "text/plain", "Content-Disposition": 'attachment; filename="notes.txt"'}
            body = b"photosynthesis notes"
        elif url.path == "/tool.exe":
            headers = {"Content-Type": "application/octet-stream",
                       "Content-Disposition": 'attachment; filename="tool.exe"'}
            body = b"MZ" + b"\0" * 64
        elif url.path == "/hits":
            headers, body = {"Content-Type": "application/json"}, json.dumps(Handler.hits).encode()
        elif re.fullmatch(r"/(icon|fav)\d{1,3}\.png", url.path):
            import cv2                                                          # D102: an icon of that size
            import numpy as np
            px = int(re.search(r"\d+", url.path).group())
            headers = {"Content-Type": "image/png"}
            body = cv2.imencode(".png", np.full((px, px, 3), (40, 140, 60), np.uint8))[1].tobytes()
        else:
            self.send_error(404)
            return
        self.send_response(200)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def _serve(server):
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _tls_server(tmp_path):
    """HTTPS with a self-signed certificate (no authority vouches for it): the browser must refuse it."""
    crypto = pytest.importorskip("cryptography")  # noqa: F841
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=30))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
            .sign(key, hashes.SHA256()))
    (tmp_path / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (tmp_path / "key.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                                         serialization.PrivateFormat.PKCS8,
                                                         serialization.NoEncryption()))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(tmp_path / "cert.pem", tmp_path / "key.pem")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
    return _serve(server)


# -- the tests (pytest) ------------------------------------------------------------------------------------------------

@pytest.fixture
def server():
    Handler.hits = {}
    s = _serve(http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler))
    yield s
    s.shutdown()


def drive(scenario: str, port: int, tmp_path: Path, *, live=False, env=None, timeout=90, code=0) -> dict:
    run_env = dict(os.environ, **(env or {}))
    if not live:
        run_env["QT_QPA_PLATFORM"] = "offscreen"
    out = tmp_path / f"{scenario}.json"
    r = subprocess.run([sys.executable, str(HERE), scenario, str(port), str(out)], env=run_env, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=timeout)
    assert r.returncode == code and out.is_file(), f"{scenario}: exit {r.returncode}\n{r.stdout[-3000:]}\n{r.stderr[-3000:]}"
    return json.loads(out.read_text(encoding="utf-8"))


def test_personal_persists_across_restarts_and_guest_is_clean_isolated_and_erased(server, tmp_path):
    port = server.server_address[1]
    home = Path(os.environ["IC_BROWSER_HOME"])
    first = drive("personal1", port, tmp_path)
    assert first["echo"] == "cookies: n=abc sn=abc"
    assert first["tabs"] == [f"http://127.0.0.1:{port}/echo", f"http://127.0.0.1:{port}/b"]
    assert (home / "Personal" / "Storage").is_dir()                                # its own folder, never Chrome's
    again = drive("personal2", port, tmp_path)                                     # a restart
    assert again["restored"] == first["tabs"] and again["active"] == 1             # the open tabs back
    assert again["bookmarks"] == [f"http://127.0.0.1:{port}/echo"]
    assert f"http://127.0.0.1:{port}/set?n=abc" in again["history"]
    assert again["echo"] == "cookies: n=abc sn=abc"                                # still signed in (cookies kept)

    files_before = sorted(str(p) for p in home.rglob("*"))
    guest = drive("guest1", port, tmp_path)
    assert guest["start_tabs"] == [f"http://127.0.0.1:{port}/a"]                   # no Personal tabs
    assert guest["echo_start"] == "cookies: -"                                     # clean: no Personal cookie
    assert guest["echo_after"] == "cookies: g=1 sg=1"                              # it works while open
    assert guest["off_the_record"] is True and guest["history_count"] >= 3
    for folder in (guest["storage"], guest["cache"]):                            # nothing written for it
        assert not folder or not Path(folder).exists()
    assert not (home / "Guest").exists()
    assert guest["personal_files_touched"] == []
    after = drive("guest2", port, tmp_path)                                         # Guest again: nothing kept
    assert after["echo"] == "cookies: -" and after["bookmarks"] == []
    assert not any("/set" in u for u in after["history"])                         # guest1's visits gone
    files_after = sorted(str(p) for p in home.rglob("*"))
    assert [f for f in files_after if f not in files_before and "Guest" in f] == []
    third = drive("personal3", port, tmp_path)                                     # Personal never sees Guest's
    assert third["echo"] == "cookies: n=abc sn=abc"


def test_personal_is_saved_even_when_the_program_is_ended_at_once_after_closing(server, tmp_path):
    """D100: Qt's own shutdown sometimes never ends (after Google's sign-in page); `app.end_watch` then ends the
    program. Worst case here: ended at once, right after `close_down` (the pages and the profile deleted, then its
    settle time: without it the cookies set just before were lost, live 2026-11-18)."""
    first = drive("hardexit", server.server_address[1], tmp_path, code=3)
    assert first["echo"] == "cookies: h=1 sh=1"
    again = drive("personal3", server.server_address[1], tmp_path)
    assert again["echo"] == "cookies: h=1 sh=1"                                    # kept, session cookie too


def test_the_watchdog_ends_a_program_whose_shutdown_never_ends():
    code = ("import time; from invisible_canvas.browser import app; app.end_watch(0.5); "
            "time.sleep(30); print('still running')")
    t0 = time.monotonic()
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert r.returncode == 1 and "still running" not in r.stdout and time.monotonic() - t0 < 15


def test_the_hand_on_the_wall_clicks_types_scrolls_and_navigates_with_the_token_only(server, tmp_path):
    """D101: what Invisible Canvas sends while the browser is on the wall, as the browser acts on it."""
    r = drive("steer", server.server_address[1], tmp_path)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    assert r["wall"] == {"size": [1280, 632], "bar": False, "tabs": False, "state": True}   # the page alone, 1:1
    assert r["editing_text"] == "text" and r["editing_password"] == "password"          # the keyboard is told
    assert r["typed"] == "Hi \u00e9" and r["entered"] == "enter:Hi"
    assert r["box"] == [150, 0] and r["page_scrolled"] == 300                         # what is under the hand
    assert r["unauthed_url"] == f"{base}/form"                                        # no token: no click
    assert r["clicked"] == f"{base}/b" and r["back"] == f"{base}/form" and r["go"] == f"{base}/c"
    assert r["tabs_state"] == [2, 0] and r["tabs_after_close"] == 1 and r["zoom"] == 110
    assert r["unwall"] == {"bar": True, "state": False}


def test_copied_texts_reach_the_wall_keyboard_a_password_managers_never_and_one_is_pasted(server, tmp_path):
    """The user: the wall keyboard's Copied row: what is copied on the laptop, the latest first, pasted on request."""
    r = drive("clips", server.server_address[1], tmp_path)
    assert r["clips"] == ["Second copy", "Copied on the laptop"] and r["secret_kept"] is False
    assert r["pasted"] == "Copied on the laptop" and r["after_bad"] == "Copied on the laptop"


def test_a_new_tab_is_the_start_page_its_search_opens_and_web_pages_cannot_open_it(server, tmp_path):
    """D101: the start page (ic://start): a large search box and the tiles; typed there, an address opens."""
    r = drive("start", server.server_address[1], tmp_path)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    assert r["start"]["url"].startswith("ic://start") and r["start"]["title"] == "New tab" and r["start"]["address"] == ""
    assert r["start"]["tabs"] == 2 and r["start"]["tile"].split("|")[0] == "Calvin cycle"   # the bookmark first
    assert r["searched"] == f"{base}/b"                                            # through ic://go: http (local)
    assert r["from_web"] == f"{base}/a"                                            # a web page stays where it is


def test_the_mic_searches_what_is_said_from_the_bar_the_start_page_and_the_wall(server, tmp_path):
    """D103: Astraa's mic (a stand-in listener: no microphone in the tests): the bar's mic, the start page's (it
    pulses while listening), the wall's word; what was said searched or opened in the tab; a web page cannot start
    it."""
    r = drive("voice", server.server_address[1], tmp_path)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    assert r["shown"] is True and r["checked_while"] is True
    assert r["bar"] == [f"{base}/b", False, ""]                                 # "Search for 127.0.0.1:port/b."
    assert r["page_mic"] is True and r["page_listening"] is True and r["page"] == f"{base}/b"
    assert r["web_started"] == 2                                                # not started by a web page
    assert r["wall_state"] == {"voice": "loading", "mic": True}
    assert r["wall_stopped"] == ["", True, False]
    assert r["devices"] == ["USBAudio"] * 3                                     # [voice] device


def _icon_files(home: Path) -> list[str]:
    return sorted(p.name for p in home.rglob("*.png"))


@pytest.mark.parametrize("scenario", ["icons", "guesticons"])
def test_tiles_show_logos_from_pages_or_asked_once_of_the_site_and_the_wallpaper_from_settings(server, tmp_path,
                                                                                               scenario):
    """D102: Astraa's start page: a page's icon kept as its site's logo; a tile with none asks its site once (here
    only this laptop's server may be asked: the classroom sites keep their letters, nothing goes on the internet);
    the wallpaper chosen in Settings, read for each new tab; Personal keeps the logos, Guest nothing on disk."""
    port = server.server_address[1]
    home = Path(os.environ["IC_BROWSER_HOME"])
    r = drive(scenario, port, tmp_path, env={"IC_TEST_ROOT": str(tmp_path / "ic"),
                                             "IC_SETTINGS_FILE": str(tmp_path / "ic_settings.json")})
    assert r["kept"] == 48                                                      # /fav's icon (Chromium's)
    assert r["tile_logo_px"] == 64                                              # the site's largest, fetched
    assert r["asked"] == [1, 1, 0]                                              # its home page, then that icon
    assert r["asked_again"] == 1 and r["ready_at_once"] >= 2                    # never asked twice
    assert r["classroom_tried"] is False
    assert r["letters_only"] == ["Wikipedia", "YouTube", "Khan Academy", "NCERT", "Google"][:len(r["letters_only"])]
    assert r["midnight"] == "dark"                                              # Settings: Midnight
    assert r["alpine"].startswith('picture|url("data:image/jpeg;base64,')      # then a landscape, in the page
    assert r["bg"] == "bg:1920"
    who = "Guest" if scenario == "guesticons" else "Personal"
    assert r["title"].endswith(f"Astraa ({who})") and r["icon"] is True
    if scenario == "icons":
        assert _icon_files(home / "Personal" / "icons") == [f"127.0.0.1_{port}.png", f"localhost_{port}.png"]
    else:
        assert not [p for p in home.rglob("*") if "icons" in p.parts]           # Guest: nothing on disk


def test_tabs_back_forward_reload_new_tab_links_and_the_address_bar(server, tmp_path):
    r = drive("nav", server.server_address[1], tmp_path)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    assert r["clicked"] == f"{base}/b" and r["back"] == f"{base}/a" and r["forward"] == f"{base}/b"
    assert r["back_enabled_at_start"] is False and r["back_enabled_after"] is True
    assert r["reload_hits"] == [1, 2]                                              # reloaded from the server
    assert r["new_tab"] == [2, f"{base}/c"]                                        # a target=_blank link: a tab
    assert r["popup_without_click"] == 2                                           # window.open without a click
    assert r["switched_address"] == f"{base}/c"
    assert r["after_close"] == 1 and r["last_closed"] == [1, f"{base}/a"]          # never an empty window
    assert r["typed"] == f"{base}/b"                                               # 127.0.0.1:port/b -> http (local)
    assert r["title"].startswith("B - Astraa (Personal)")                         # D102: its name


def test_downloads_are_asked_for_programs_refused_and_the_camera_and_location_refused(server, tmp_path):
    tls = _tls_server(tmp_path)
    try:
        r = drive("safety", server.server_address[1], tmp_path,
                  env={"IC_TEST_TLS_PORT": str(tls.server_address[1])})
    finally:
        tls.shutdown()
    downloads = Path(os.environ["IC_BROWSER_DOWNLOADS"])
    assert ["notes.txt", "saved"] in r["downloads"] and (downloads / "notes.txt").read_bytes() == b"photosynthesis notes"
    assert ["tool.exe", "refused"] in r["downloads"] and not (downloads / "tool.exe").exists()
    assert len(r["asked"]) == 1 and "notes.txt" in r["asked"][0]                   # asked once; the program never
    assert r["geo"] == "geo:1"                                                     # PERMISSION_DENIED
    assert ["127.0.0.1", "Geolocation"] in r["blocked"]
    assert ["127.0.0.1", "MediaVideoCapture"] in r["blocked"]                     # the camera refused here
    assert r["cam"] != "cam:ok" and r["cam"].endswith("Error")                    # (Qt WebEngine says AbortError)
    assert r["tls_loaded"] is False and ["127.0.0.1", "certificate"] in r["blocked"]
    assert r["snapshot"]["selected"].startswith("Photosynthesis is how")
    assert "Photosynthesis" in r["snapshot"]["text"] and r["snapshot"]["title"] == "A"


def test_switching_profile_opens_the_other_one_where_this_one_was_and_keeps_the_split(server, tmp_path):
    r = drive("switch", server.server_address[1], tmp_path)
    assert r["started"] == [["split", "guest"]]                                    # launcher.start(layout, profile)
    assert r["closed"] is True                                                     # this one closed
    assert r["heard"] == []                                                        # no "unsplit": the split stays


def _descendants(pid: int) -> list[str]:
    ps = ("$all = Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name; "
          f"$q = @({pid}); $out = @(); while ($q.Count) {{ $p = $q[0]; $q = @($q | Select-Object -Skip 1); "
          "foreach ($c in $all | Where-Object { $_.ParentProcessId -eq $p }) { $out += $c.Name; $q += $c.ProcessId } }; "
          "$out -join ','")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=60)
    return [n for n in r.stdout.strip().split(",") if n]


def test_the_browser_program_starts_no_chrome_or_edge(server, tmp_path):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    url = f"http://127.0.0.1:{server.server_address[1]}/a"
    home = Path(os.environ["IC_BROWSER_HOME"])
    home.mkdir(parents=True, exist_ok=True)
    (home / "browser.json").write_text(json.dumps({"home_page": url.replace("/a", "/b")}), encoding="utf-8")
    p = subprocess.Popen([sys.executable, "-m", "invisible_canvas", "browser", "--seconds", "8", "--url", url],
                         env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    names: set = set()
    t0 = time.monotonic()
    while p.poll() is None and time.monotonic() - t0 < 7:
        names.update(n.lower() for n in _descendants(p.pid))
        if "qtwebengineprocess.exe" in names and Handler.hits.get("/a"):
            break
        time.sleep(0.5)
    out = p.communicate(timeout=60)[0].decode("utf-8", "replace")
    assert p.returncode == 0, out
    assert "qtwebengineprocess.exe" in names                                       # Chromium: Qt WebEngine's own
    assert not {"chrome.exe", "msedge.exe"} & names
    assert Handler.hits.get("/a") == 1                                             # it browsed
    assert "browser: Personal profile" in out


@pytest.mark.skipif(os.environ.get("IC_LIVE_WINDOWS") != "1",
                    reason="shows a window on the laptop for a few seconds: IC_LIVE_WINDOWS=1")
def test_full_screen_window_and_the_left_half_on_the_laptop_never_the_projector(server, tmp_path):
    r = drive("layout", server.server_address[1], tmp_path, live=True)
    laptop, work, projector = r["laptop"], r["work"], r["projector"]
    assert r["full"]["full_screen"] and r["full"]["rect"] == laptop               # the laptop's whole screen
    assert r["window"]["maximized"] and r["window"]["rect"] == work               # its work area
    left = [work[0], work[1], work[2] // 2, work[3]]
    assert all(abs(a - b) <= 12 for a, b in zip(r["split"]["rect"], left))      # the left half
    assert r["split"]["told_ic"] == ["split"] and r["unsplit"]["told_ic"] == ["unsplit"]
    assert r["from_ic"]["layout"] == "split" and r["from_ic_full"]["layout"] == "full"
    if projector:
        px, py, pw, ph = projector
        for step in ("full", "window", "split", "from_ic"):
            x, y, w, h = r[step]["rect"]
            assert not (x < px + pw and px < x + w and y < py + ph and py < y + h)   # never on the projector


class FakeListener:
    """D103: voice.listener.VoiceListener's stand-in (no microphone in the tests): ready, listening for a few polls,
    then the words."""

    def __init__(self, words: str, wait_polls: int = 8):
        from types import SimpleNamespace
        self.words, self.wait_polls = words, wait_polls
        self.started, self.stopped = [], 0
        self.status = SimpleNamespace(level=-30.0)
        self.queue: list = []

    def start(self, device=""):
        self.started.append(device)
        self.queue = [("status", "loading", ""), ("status", "listening", "")] + [None] * self.wait_polls + [
            ("text", 1, self.words, 500.0)]
        return True

    def stop(self):
        self.stopped += 1
        self.queue = []

    def poll(self):
        if not self.queue:
            return []
        event = self.queue.pop(0)
        return [] if event is None else [event]


# -- the driver: one program, one scenario -------------------------------------------------------------------------

def main(scenario: str, port: int, out: str) -> int:
    from PySide6 import QtCore, QtGui, QtTest, QtWidgets
    from PySide6.QtCore import QPoint, Qt, QUrl

    from invisible_canvas.browser import app as browser_app
    from invisible_canvas.browser import link, paths, store
    from invisible_canvas.browser import window as bw
    from invisible_canvas.display import windows

    QtCore.QCoreApplication.setOrganizationName("InvisibleCanvas")
    QtCore.QCoreApplication.setApplicationName("Browser")
    bw.register_schemes()
    qapp = QtWidgets.QApplication([sys.argv[0]])
    base = f"http://127.0.0.1:{port}"
    result: dict = {}
    profile_name = paths.GUEST if scenario.startswith("guest") else paths.PERSONAL
    live = scenario == "layout"
    placement = bw.Placement()
    if live:
        from invisible_canvas.config import load_config
        placement = browser_app.placement_for(load_config())
    asked: list = []
    profile = bw.make_profile(profile_name, qapp)
    finished: dict = {}

    def wait(cond, timeout=20.0) -> bool:
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            qapp.processEvents()
            if cond():
                return True
            time.sleep(0.01)
        return False

    def track(tab):
        if id(tab) not in finished:
            finished[id(tab)] = []
            tab.loadFinished.connect(lambda ok, k=id(tab): finished[k].append(ok))
        return tab

    original_new_tab = bw.BrowserWindow.new_tab

    def new_tab(self, url=None, *, background=False):
        return track(original_new_tab(self, url, background=background))

    bw.BrowserWindow.new_tab = new_tab
    icons = scenario in ("icons", "guesticons")                                 # D102: only this laptop asked
    heard = FakeListener(f"Search for 127.0.0.1:{port}/b.") if scenario == "voice" else None    # D103
    from invisible_canvas.browser.voice_search import VoiceSearch
    win = bw.BrowserWindow(profile_name, profile, store.BrowserSettings(home_page=f"{base}/a"), placement=placement,
                           voice=VoiceSearch(heard, "USBAudio") if heard is not None else None,
                           listen=live or scenario in ("steer", "clips"),
                           ask=lambda title, text: asked.append(text) or True,
                           starter=lambda *a: result.setdefault("started", []).append(list(a)),
                           fetch_icons=(lambda url: "127.0.0.1" in url) if icons else None,
                           ic_root=Path(os.environ["IC_TEST_ROOT"]) if icons else None)
    if not live:
        win.resize(1280, 800)
        win.show()

    def load(url=None, tab=None, *, action=None) -> bool:
        tab = tab or win.current()
        done = finished[id(tab)]
        n = len(done)
        if action is not None:
            action()
        else:
            tab.setUrl(QUrl(url))
        wait(lambda: len(done) > n)
        wait(lambda: not tab.property("loading"), 3)
        return bool(done[-1]) if len(done) > n else False

    def call(fn) -> object:
        box = []
        fn(lambda v: box.append(v))
        wait(lambda: box)
        return box[0] if box else None

    def text(tab=None) -> str:
        return (call((tab or win.current()).page().toPlainText) or "").strip()

    def js(code, tab=None):
        return call(lambda cb: (tab or win.current()).page().runJavaScript(code, 0, cb))

    def hits() -> dict:
        import urllib.request
        with urllib.request.urlopen(f"{base}/hits") as r:
            return json.loads(r.read())

    first = win.current()
    wait(lambda: finished[id(first)] or (scenario == "personal2"), 20)

    if scenario == "personal1":
        load(f"{base}/set?n=abc")
        load(f"{base}/echo")
        result["echo"] = text()
        win.toggle_bookmark()
        b = win.new_tab(f"{base}/b")
        wait(lambda: finished[id(b)])
        result["tabs"] = [t.url().toString() for t in win.views()]
    elif scenario == "personal2":
        wait(lambda: all(finished[id(t)] for t in win.views()))
        result["restored"] = [t.url().toString() for t in win.views()]
        result["active"] = win.tabs.currentIndex()
        result["bookmarks"] = [b["url"] for b in win.bookmarks.items()]
        result["history"] = [h["url"] for h in win.history.items()]
        load(f"{base}/echo")
        result["echo"] = text()
    elif scenario == "guest1":
        personal = paths.home() / "Personal"
        stamps = {str(p): p.stat().st_mtime for p in personal.rglob("*") if p.is_file()} if personal.exists() else {}
        result["start_tabs"] = [t.url().toString() for t in win.views()]
        load(f"{base}/echo")
        result["echo_start"] = text()
        load(f"{base}/set?g=1")
        load(f"{base}/echo")
        result["echo_after"] = text()
        result["off_the_record"] = profile.isOffTheRecord()
        result["storage"], result["cache"] = profile.persistentStoragePath(), profile.cachePath()
        result["history_count"] = len(win.history.items())
        win.toggle_bookmark()
        now = {str(p): p.stat().st_mtime for p in personal.rglob("*") if p.is_file()} if personal.exists() else {}
        result["personal_files_touched"] = sorted(k for k in now if stamps.get(k) != now[k])
    elif scenario == "guest2":
        load(f"{base}/echo")
        result["echo"] = text()
        result["history"] = [h["url"] for h in win.history.items()]
        result["bookmarks"] = win.bookmarks.items()
    elif scenario == "hardexit":
        load(f"{base}/set?h=1")
        load(f"{base}/echo")
        result["echo"] = text()
    elif scenario == "personal3":
        load(f"{base}/echo")
        result["echo"] = text()
    elif scenario == "nav":
        result["back_enabled_at_start"] = win.back_btn.isEnabled()
        load(action=lambda: js("document.getElementById('b').click()"))
        result["clicked"] = win.current().url().toString()
        result["back_enabled_after"] = win.back_btn.isEnabled()
        load(action=win.back_btn.click)
        result["back"] = win.current().url().toString()
        load(action=win.forward_btn.click)
        result["forward"] = win.current().url().toString()
        before = hits().get("/b", 0)
        load(action=win.reload_btn.click)
        result["reload_hits"] = [before, hits().get("/b", 0)]
        load(action=win.back_btn.click)                                         # /a again: its new-tab link
        wait(lambda: js("document.readyState === 'complete' && !!document.getElementById('c')") is True, 10)
        rect = json.loads(js("JSON.stringify(document.getElementById('c').getBoundingClientRect())"))
        view = win.current()
        target = view.focusProxy() or view
        zoom = view.page().zoomFactor()
        point = QPoint(int((rect["x"] + rect["width"] / 2) * zoom), int((rect["y"] + rect["height"] / 2) * zoom))
        QtTest.QTest.mouseMove(target, point)
        QtTest.QTest.mouseClick(target, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
        wait(lambda: win.tabs.count() == 2 and win.views()[-1].url().toString().endswith("/c"))
        result["new_tab"] = [win.tabs.count(), win.views()[-1].url().toString()]
        win.tabs.setCurrentIndex(0)
        js("window.open('/c'); 1")                                              # no click: refused
        wait(lambda: False, 1.0)
        result["popup_without_click"] = win.tabs.count()
        win.tabs.setCurrentIndex(1)
        wait(lambda: False, 0.3)
        result["switched_address"] = win.address.text()
        win.close_tab(1)
        result["after_close"] = win.tabs.count()
        win.close_tab(0)
        nt = win.current()
        wait(lambda: finished[id(nt)])
        result["last_closed"] = [win.tabs.count(), nt.url().toString()]
        win.address.setFocus()
        win.address.setText(f"127.0.0.1:{port}/b")
        load(action=win.address.returnPressed.emit)
        result["typed"] = win.current().url().toString()
        wait(lambda: False, 0.3)
        result["title"] = win.windowTitle()
    elif scenario == "safety":
        win.current().setUrl(QUrl(f"{base}/notes.txt"))
        wait(lambda: any(d == ("notes.txt", "saved") for d in win.downloads), 15)
        win.current().setUrl(QUrl(f"{base}/tool.exe"))
        wait(lambda: any(d[0] == "tool.exe" for d in win.downloads), 15)
        result["downloads"] = [list(d) for d in win.downloads]
        result["asked"] = list(asked)
        load(f"{base}/geo")
        wait(lambda: win.current().title().startswith("geo:"), 10)
        result["geo"] = win.current().title()
        load(f"{base}/cam")
        wait(lambda: win.current().title().startswith("cam:"), 10)
        result["cam"] = win.current().title()
        result["tls_loaded"] = load(f"https://127.0.0.1:{os.environ['IC_TEST_TLS_PORT']}/a")
        load(f"{base}/a")
        js("window.getSelection().selectAllChildren(document.getElementById('p')); 1")
        wait(lambda: win.current().page().selectedText() != "", 5)
        snap = call(win.page_snapshot)
        result["snapshot"] = {"selected": snap.selected, "text": snap.text, "title": snap.title, "url": snap.url}
        result["blocked"] = [list(b) for b in win.blocked]
    elif scenario == "steer":                                                   # D101: the hand on the wall
        ic = link.Listener(link.ic_port())
        token = link.read_token()
        states: list = []

        def heard():
            states.extend(json.loads(m.arg) for m in ic.poll() if m.word == "state")
            return states[-1] if states else {}

        def say(word, arg=""):
            link.send(link.browser_port(), word, arg, token)

        def at(x, y):                                                           # a page px -> 0..1
            return f"{x / 1280:.5f} {y / 632:.5f}"

        load(f"{base}/form")
        say("wall", "1280 632")
        wait(lambda: win.wall == (1280, 632) and heard().get("wall") is True, 5)
        page = win.current().focusProxy()
        wait(lambda: (page.width(), page.height()) == (1280, 632), 3)
        result["wall"] = {"size": [page.width(), page.height()], "bar": win.bar.isVisible(),
                          "tabs": win.tabs.tabBar().isVisible(), "state": heard().get("wall")}
        say("click", at(250, 120))
        wait(lambda: heard().get("editing") == "text", 5)
        result["editing_text"] = heard().get("editing")
        say("text", link.quoted("Hi é"))
        wait(lambda: js("document.getElementById('q').value") == "Hi é", 5)
        result["typed"] = js("document.getElementById('q').value")
        say("key", "backspace")
        wait(lambda: js("document.getElementById('q').value") == "Hi ", 5)
        say("key", "enter")
        wait(lambda: win.current().title() == "enter:Hi", 5)          # a title drops its last space
        result["entered"] = win.current().title()
        say("click", at(250, 220))
        wait(lambda: heard().get("editing") == "password", 5)
        result["editing_password"] = heard().get("editing")
        say("scroll", at(750, 400) + " 150")                                   # over the box: the box scrolls
        wait(lambda: js("document.getElementById('box').scrollTop") == 150, 5)
        result["box"] = [js("document.getElementById('box').scrollTop"), js("window.scrollY")]
        say("scroll", at(300, 500) + " 300")                                   # elsewhere: the page
        wait(lambda: js("window.scrollY") == 300, 5)
        result["page_scrolled"] = js("window.scrollY")
        say("scroll", at(300, 500) + " -300")
        wait(lambda: js("window.scrollY") == 0, 5)
        link.send(link.browser_port(), "click", at(640, 115))                  # no token: nothing
        wait(lambda: False, 0.8)
        result["unauthed_url"] = win.current().url().toString()
        load(action=lambda: say("click", at(640, 115)))                        # the link, with the token
        result["clicked"] = win.current().url().toString()
        load(action=lambda: say("nav", "back"))
        result["back"] = win.current().url().toString()
        load(action=lambda: say("go", link.quoted(f"127.0.0.1:{port}/c")))
        result["go"] = win.current().url().toString()
        say("tab", "new")
        wait(lambda: win.tabs.count() == 2, 5)
        say("tab", "select 0")
        wait(lambda: win.tabs.currentIndex() == 0, 5)
        wait(lambda: len(heard().get("tabs", [])) == 2 and heard().get("active") == 0, 5)
        result["tabs_state"] = [len(heard().get("tabs", [])), heard().get("active")]
        say("tab", "close 1")
        wait(lambda: win.tabs.count() == 1, 5)
        result["tabs_after_close"] = win.tabs.count()
        say("zoom", "in")
        wait(lambda: heard().get("zoom") == 110, 5)
        result["zoom"] = heard().get("zoom")
        say("unwall")
        wait(lambda: win.wall is None and heard().get("wall") is False, 5)
        result["unwall"] = {"bar": win.bar.isVisible(), "state": heard().get("wall")}
        ic.close()
    elif scenario == "clips":                                                   # the wall keyboard's Copied row
        ic = link.Listener(link.ic_port())
        token = link.read_token()
        states: list = []

        def heard():
            states.extend(json.loads(m.arg) for m in ic.poll() if m.word == "state")
            return states[-1] if states else {}

        def say(word, arg=""):
            link.send(link.browser_port(), word, arg, token)
        load(f"{base}/form")
        say("wall", "1280 632")
        wait(lambda: win.wall == (1280, 632) and heard().get("wall") is True, 5)
        board = QtGui.QGuiApplication.clipboard()
        board.setText("Copied on the laptop")
        wait(lambda: (heard().get("clips") or [None])[0] == "Copied on the laptop", 5)
        secret = QtCore.QMimeData()                                             # a password manager's copy
        secret.setText("s3cret-pass")
        secret.setData('application/x-qt-windows-mime;value="ExcludeClipboardContentFromMonitorProcessing"',
                       QtCore.QByteArray(b"\x00\x00\x00\x00"))
        board.setMimeData(secret)
        wait(lambda: False, 0.6)
        board.setText("Second copy")
        wait(lambda: (heard().get("clips") or [None])[0] == "Second copy", 5)
        result["clips"] = list(heard().get("clips") or [])
        result["secret_kept"] = any("s3cret" in c for c in win.clips)
        say("click", f"{250 / 1280:.5f} {120 / 632:.5f}")                        # the text box
        wait(lambda: heard().get("editing") == "text", 5)
        say("paste", "1")                                                       # the older one
        wait(lambda: js("document.getElementById('q').value") == "Copied on the laptop", 5)
        result["pasted"] = js("document.getElementById('q').value")
        say("paste", "9")                                                       # none there: nothing
        wait(lambda: False, 0.4)
        result["after_bad"] = js("document.getElementById('q').value")
        ic.close()
    elif scenario == "start":                                                   # D101: the start page
        win.bookmarks.add(f"{base}/c", "Calvin cycle")
        tab = win.new_start_tab()
        wait(lambda: finished[id(tab)])
        result["start"] = {"url": tab.url().toString(), "title": tab.title(), "address": win.address.text(),
                           "tabs": win.tabs.count(), "tile": js("[...document.querySelectorAll('.tile .name')]"
                                                                ".map(e => e.textContent).join('|')")}
        load(action=lambda: js(f"document.querySelector('input[name=q]').value = '127.0.0.1:{port}/b'; "
                               "document.querySelector('form').submit(); 1"))
        wait(lambda: tab.url().toString().endswith("/b"), 5)
        result["searched"] = tab.url().toString()
        load(f"{base}/a")
        js("location.href = 'ic://start'; 1")                                   # a web page may not open it
        wait(lambda: False, 1.0)
        result["from_web"] = tab.url().toString()
    elif icons:                                                                 # D102: logos, wallpaper, the name
        def poll(code, timeout=10.0):
            t0 = time.monotonic()
            while time.monotonic() - t0 < timeout:
                v = js(code)
                if v:
                    return v
                wait(lambda: False, 0.2)
            return js(code)

        site_settings = Path(os.environ["IC_SETTINGS_FILE"])
        load(f"http://localhost:{port}/fav")                                    # 1. a page's icon: its logo
        key = f"localhost:{port}"
        wait(lambda: win.icons.has(key), 8)
        result["kept"] = (win.icons.get(key) or (b"", 0))[1]
        win.bookmarks.add(f"{base}/a", "Local notes")                           # 2. a tile with no logo yet
        site_settings.write_text(json.dumps({"browser_wallpaper": "midnight"}), encoding="utf-8")
        tab = win.new_start_tab()
        wait(lambda: finished[id(tab)])
        result["tile_logo_px"] = poll("(document.querySelector('a.tile[href^=\"http://127.0.0.1\"] .logo.has img')"
                                      " || {naturalWidth: 0}).naturalWidth")
        result["letters_only"] = js("[...document.querySelectorAll('.tile')].filter(t => !t.querySelector('img'))"
                                    ".map(t => t.querySelector('.name').textContent).join('|')").split("|")
        result["midnight"] = js("document.documentElement.className")
        result["classroom_tried"] = win.fetcher.tried("wikipedia.org")
        h = hits()
        result["asked"] = [h.get("/", 0), h.get("/icon64.png", 0), h.get("/icon16.png", 0)]
        site_settings.write_text(json.dumps({"browser_wallpaper": "alpine"}), encoding="utf-8")
        again = win.new_start_tab()                                             # 3. again: the logos at once
        wait(lambda: finished[id(again)])
        result["ready_at_once"] = js("document.querySelectorAll('.logo.has').length")
        result["asked_again"] = hits().get("/", 0)
        result["alpine"] = js("document.documentElement.className + '|' + "
                              "getComputedStyle(document.documentElement).backgroundImage")
        js("(() => { const u = getComputedStyle(document.documentElement).backgroundImage.slice(5, -2); "
           "const i = new Image(); i.onload = () => document.title = 'bg:' + i.naturalWidth; "
           "i.onerror = () => document.title = 'bg:error'; i.src = u; return 1 })()")
        wait(lambda: again.title().startswith("bg:"), 8)
        result["bg"] = again.title()
        result["title"] = win.windowTitle()
        result["icon"] = not win.windowIcon().isNull()
    elif scenario == "voice":                                                   # D103: the mic
        result["shown"] = win.mic_btn.isVisible()
        win.voice_toggle()                                                      # 1. the bar's mic
        result["checked_while"] = wait(lambda: win.mic_btn.isChecked(), 3)
        wait(lambda: win.current().url().toString().endswith("/b"), 8)
        result["bar"] = [win.current().url().toString(), win.mic_btn.isChecked(), win.voice_state]
        tab = win.new_start_tab()                                               # 2. the start page's mic
        wait(lambda: finished[id(tab)])
        result["page_mic"] = js("!!document.querySelector('button.mic')")
        js("document.querySelector('button.mic').click(); 1")
        wait(lambda: len(heard.started) == 2, 5)
        listening = False
        t0 = time.monotonic()
        while time.monotonic() - t0 < 3 and not listening and tab.url().toString().startswith("ic://"):
            listening = bool(js("document.documentElement.classList.contains('listening') ? 1 : 0"))
            wait(lambda: False, 0.05)
        result["page_listening"] = listening
        wait(lambda: tab.url().toString().endswith("/b"), 8)
        result["page"] = tab.url().toString()
        load(f"{base}/a")                                                       # 3. a web page may not start it
        js("location.href = 'ic://listen'; 1")
        wait(lambda: False, 1.0)
        result["web_started"] = len(heard.started)
        win.steer("listen", "")                                                 # 4. the wall's word: listen
        result["wall_state"] = {k: win.wall_state()[k] for k in ("voice", "mic")}
        win.steer("listen", "")                                                 # ... again: stop
        result["wall_stopped"] = [win.voice_state, heard.stopped >= 3, win.voice.active]
        result["devices"] = heard.started
    elif scenario == "switch":
        ic = link.Listener(link.ic_port())
        win.layout_name = "split"                                               # as if on the left half
        win.switch_profile(paths.GUEST)
        wait(lambda: not win.isVisible(), 5)
        heard = []
        wait(lambda: bool(heard.extend(m.word for m in ic.poll() if m.word != "state") or heard), 1.0)
        result["started"] = result.get("started", [])
        result["closed"] = not win.isVisible()
        result["heard"] = heard
        ic.close()
    elif scenario == "layout":
        ic = link.Listener(link.ic_port())
        hwnd = int(win.winId())
        laptop, proj = placement.laptop, placement.projector
        result["laptop"] = [laptop.x, laptop.y, laptop.width, laptop.height]
        result["work"] = list(placement.area())
        result["projector"] = None if proj is None else [proj.x, proj.y, proj.width, proj.height]

        def settle():
            wait(lambda: False, 0.8)

        def heard():
            words = []
            wait(lambda: bool(words.extend(m.word for m in ic.poll() if m.word != "state") or words), 2.0)
            return words

        win.set_layout("full")
        settle()
        result["full"] = {"full_screen": win.isFullScreen(), "rect": list(windows.window_rect(hwnd))}
        win.set_layout("window")
        settle()
        result["window"] = {"maximized": win.isMaximized(), "rect": list(windows.window_rect(hwnd))}
        win.set_layout("split")
        settle()
        result["split"] = {"rect": list(windows.window_rect(hwnd)), "told_ic": heard()}
        win.set_layout("full")
        settle()
        result["unsplit"] = {"told_ic": heard()}
        link.send(link.browser_port(), "split")
        wait(lambda: win.layout_name == "split", 3)
        settle()
        result["from_ic"] = {"layout": win.layout_name, "rect": list(windows.window_rect(hwnd))}
        link.send(link.browser_port(), "full")
        wait(lambda: win.layout_name == "full", 3)
        result["from_ic_full"] = {"layout": win.layout_name}
        ic.close()
    else:
        raise SystemExit(f"unknown scenario {scenario}")

    win.close()
    if scenario == "hardexit":                                                  # as the watchdog would, at once
        Path(out).write_text(json.dumps(result, indent=1), encoding="utf-8")
        browser_app.close_down(win, profile)
        t_end = time.monotonic() + float(os.environ.get("IC_TEST_GRACE_S", "0"))
        while time.monotonic() < t_end:
            qapp.processEvents()
            time.sleep(0.01)
        os._exit(3)
    browser_app.close_down(win, profile)
    Path(out).write_text(json.dumps(result, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], int(sys.argv[2]), sys.argv[3]))
