"""D100: the built-in browser's parts that need no Qt: the address bar's rules (HTTPS by default), the lists
(Personal on disk, Guest in memory only), the link between the two programs, and the launcher (never Chrome)."""

import json
import socket
import subprocess
import sys

import pytest

from invisible_canvas.browser import launcher, link, paths, store, urls
from invisible_canvas.display import windows


# -- the address bar ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("typed, expected", [
    ("example.com", "https://example.com"),
    ("en.wikipedia.org/wiki/Photosynthesis", "https://en.wikipedia.org/wiki/Photosynthesis"),
    ("www.youtube.com/watch?v=abc", "https://www.youtube.com/watch?v=abc"),
    ("example.com:8443/x", "https://example.com:8443/x"),
    ("  example.com  ", "https://example.com"),
    ("http://example.com", "http://example.com"),                      # typed in full: kept (marked not secure)
    ("https://example.com/a b", "https://example.com/a b"),
    ("localhost:8000", "http://localhost:8000"),                       # this laptop: http
    ("127.0.0.1:5000/page", "http://127.0.0.1:5000/page"),
    ("192.168.1.20", "http://192.168.1.20"),                           # the local network: http
    ("8.8.8.8", "https://8.8.8.8"),
    ("about:blank", "about:blank"),
])
def test_an_address_opens_with_https_unless_typed_or_local(typed, expected):
    assert urls.to_url(typed) == expected


@pytest.mark.parametrize("typed", ["photosynthesis", "what is photosynthesis", "javascript:alert(1)",
                                   "file:///C:/Windows/win.ini", "chrome://settings", "data:text/html,hi",
                                   "999.1.1.1", "http://", "a.b"])
def test_anything_else_is_searched_never_run_or_opened(typed):
    url = urls.to_url(typed)
    assert url.startswith("https://www.google.com/search?q=")
    assert urls.to_url(typed, "DuckDuckGo").startswith("https://duckduckgo.com/?q=")


def test_nothing_typed_goes_nowhere_and_security_is_read_from_the_scheme():
    assert urls.to_url("   ") == ""
    assert urls.security("https://a.org") == "secure"
    assert urls.security("http://a.org") == "insecure"
    assert urls.security("about:blank") == "other"
    assert urls.host_of("https://en.wikipedia.org/wiki/X") == "en.wikipedia.org"


# -- where the data lives -----------------------------------------------------------------------------------------

def test_personal_has_its_own_folder_and_guest_none(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.HOME_ENV, str(tmp_path / "b"))
    assert paths.home() == tmp_path / "b"
    assert paths.profile_dir(paths.PERSONAL) == tmp_path / "b" / "Personal"
    assert (tmp_path / "b" / "Personal").is_dir()
    assert paths.profile_dir(paths.GUEST) is None
    assert not (tmp_path / "b" / "Guest").exists()


def test_the_default_folder_is_invisible_canvas_own_never_chrome(monkeypatch):
    monkeypatch.delenv(paths.HOME_ENV, raising=False)
    monkeypatch.setenv("LOCALAPPDATA", r"C:\Users\x\AppData\Local")
    home = str(paths.home())
    assert home.endswith(r"InvisibleCanvas\Browser")
    assert "Google" not in home and "Chrome" not in home and "Edge" not in home


# -- the lists ----------------------------------------------------------------------------------------------------

def test_personal_lists_survive_a_restart(tmp_path):
    folder = tmp_path / "Personal"
    b = store.Bookmarks(folder / "bookmarks.json")
    assert b.add("https://en.wikipedia.org/wiki/Photosynthesis", "Photosynthesis")
    assert not b.add("https://en.wikipedia.org/wiki/Photosynthesis", "again")          # no duplicates
    assert not b.add("about:blank")                                                    # nothing that is not a page
    h = store.History(folder / "history.json", clock=lambda: 100.0)
    h.add("https://a.org", "A")
    h.add("https://a.org", "A again")                                                  # a reload: one entry
    h.add("https://b.org", "B")
    store.Session(folder / "session.json").save(["https://a.org", "about:blank", "https://b.org"], 2)
    b2, h2 = store.Bookmarks(folder / "bookmarks.json"), store.History(folder / "history.json")
    assert [x["url"] for x in b2.items()] == ["https://en.wikipedia.org/wiki/Photosynthesis"]
    assert [(x["url"], x["title"]) for x in h2.items()] == [("https://b.org", "B"), ("https://a.org", "A again")]
    assert store.Session(folder / "session.json").load() == (["https://a.org", "https://b.org"], 1)
    assert b2.toggle("https://en.wikipedia.org/wiki/Photosynthesis") is False
    assert store.Bookmarks(folder / "bookmarks.json").items() == []
    h2.clear()
    assert store.History(folder / "history.json").items() == []


def test_guest_lists_live_in_memory_only(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.HOME_ENV, str(tmp_path / "home"))
    bookmarks, history, session = store.for_profile(paths.GUEST)
    bookmarks.add("https://a.org", "A")
    history.add("https://a.org", "A")
    session.save(["https://a.org"], 0)
    assert history.items()[0]["url"] == "https://a.org" and bookmarks.has("https://a.org")
    written = [p for p in (tmp_path / "home").rglob("*")] if (tmp_path / "home").exists() else []
    assert written == []                                                               # nothing on disk
    again = store.for_profile(paths.GUEST)
    assert again[0].items() == [] and again[1].items() == [] and again[2].load() == ([], 0)


def test_a_damaged_list_is_set_aside_not_a_crash(tmp_path):
    f = tmp_path / "history.json"
    f.write_text("{not json", encoding="utf-8")
    assert store.History(f).items() == []
    assert (tmp_path / "history.json.bad").is_file()


def test_the_history_keeps_the_newest_within_its_limit(tmp_path):
    h = store.History(tmp_path / "h.json", limit=3)
    for i in range(5):
        h.add(f"https://p{i}.org", str(i))
    assert [x["title"] for x in store.History(tmp_path / "h.json").items()] == ["4", "3", "2"]


def test_settings_keep_only_valid_values(tmp_path):
    f = tmp_path / "browser.json"
    s = store.BrowserSettings(home_page="https://en.wikipedia.org", search_engine="Bing", zoom=150,
                              start_profile=paths.GUEST)
    s.save(f)
    assert store.BrowserSettings.load(f) == s
    f.write_text(json.dumps({"home_page": "javascript:alert(1)", "search_engine": "Evil", "zoom": 7,
                             "start_profile": "chrome"}), encoding="utf-8")
    assert store.BrowserSettings.load(f) == store.BrowserSettings()


# -- the link between the two programs -----------------------------------------------------------------------------

def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_words_go_between_the_programs_on_this_laptop_only():
    port = _free_port()
    listener = link.Listener(port)
    try:
        assert listener.listening
        assert link.send(port, "split") and link.send(port, "full")
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.sendto(b"rm -rf", ("127.0.0.1", port))                    # not a word: ignored
        got = []
        for _ in range(50):
            got += listener.poll()
            if len(got) >= 2:
                break
        assert [m.word for m in got] == ["split", "full"] and not any(m.authed for m in got)
        assert listener.poll() == []
    finally:
        listener.close()
    with pytest.raises(ValueError):
        link.send(port, "run")


def test_only_the_browser_s_own_token_steers_the_page():
    token = link.new_token()
    assert link.read_token() == token and len(token) == 32
    port = _free_port()
    listener = link.Listener(port, token=token)
    try:
        link.send(port, "click", "0.5 0.25", token=token)               # Invisible Canvas, with the token
        link.send(port, "click", "0.1 0.1")                             # no token: still a message, not authed
        link.send(port, "click", "0.2 0.2", token="0" * 32)             # a wrong token: dropped
        got = []
        for _ in range(50):
            got += listener.poll()
            if len(got) >= 2:
                break
        assert [(m.word, m.arg, m.authed) for m in got] == [("click", "0.5 0.25", True), ("click", "0.1 0.1", False)]
    finally:
        listener.close()
    assert link.decode(b"state {\"url\": \"a b\"}") == link.Message("state", '{"url": "a b"}', False)
    assert link.decode(b"format c:") is None
    with pytest.raises(ValueError):
        link.encode("text", "x" * (link.MAX_BYTES + 1))
    assert link.unquoted(link.quoted("photo synthesis & co/é")) == "photo synthesis & co/é"


def test_invisible_canvas_sends_steering_with_the_token_it_reads_again_when_it_changes():
    sent = []
    remote = link.Remote(port=lambda: 1, sender=lambda port, word, arg="", token=None: sent.append((word, arg, token))
                         or True)
    assert remote.send("click", "0.5 0.5") is False and sent == []           # no browser yet: no token, nothing sent
    first = link.new_token()
    assert remote.send("click", "0.5 0.5") and sent[-1] == ("click", "0.5 0.5", first)
    assert remote.send("split") and sent[-1] == ("split", "", None)          # layout words need none
    import os
    import time as _t
    second = link.new_token()                                                # a new browser program
    os.utime(link.token_path(), ns=(_t.time_ns() + 10**9, _t.time_ns() + 10**9))
    remote.send("nav", "back")
    assert sent[-1] == ("nav", "back", second) and second != first


def test_the_mailbox_gives_each_part_its_own_words():
    class Fake:
        def __init__(self):
            self.batches = [[link.Message("state", "{}"), link.Message("split")], [link.Message("unsplit")]]

        def poll(self):
            return self.batches.pop(0) if self.batches else []

        def close(self):
            pass

    box = link.Mailbox(Fake())
    assert [m.word for m in box.take({"split", "unsplit"})] == ["split"]
    assert [m.word for m in box.take({"state"})] == ["state"]                 # kept for the board meanwhile
    assert [m.word for m in box.take({"split", "unsplit"})] == ["unsplit"]


def test_a_taken_port_is_tried_again_later_and_never_raises():
    port = _free_port()
    first = link.Listener(port)
    t = [0.0]
    second = link.Listener(port, clock=lambda: t[0])
    try:
        assert first.listening and not second.listening
        assert second.poll() == []
        first.close()
        t[0] = 0.5
        second.poll()
        assert not second.listening                                     # not before RETRY_S
        t[0] = 1.5
        second.poll()
        assert second.listening
    finally:
        first.close()
        second.close()


# -- the launcher: Invisible Canvas's own browser, never Chrome ------------------------------------------------------

def test_the_launcher_starts_this_python_with_the_browser_module(tmp_path):
    cmd = launcher.command("split", paths.GUEST)
    assert cmd[:4] == [sys.executable, "-m", "invisible_canvas", "browser"]
    assert cmd[4:] == ["--layout", "split", "--profile", "guest"]
    assert launcher.command("full") == [sys.executable, "-m", "invisible_canvas", "browser", "--layout", "full"]
    joined = " ".join(cmd).lower()
    assert "chrome.exe" not in joined and "msedge.exe" not in joined
    with pytest.raises(ValueError):
        launcher.command("full", python=r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    with pytest.raises(ValueError):
        launcher.command("sideways")
    started = []
    launcher.start("full", popen=lambda cmd, **kw: started.append((cmd, kw)))
    assert started[0][0][3] == "browser"
    assert started[0][1]["stdin"] == subprocess.DEVNULL
    assert paths.log_file().is_file()                                    # its output kept in its own folder


def test_the_browser_windows_are_found_by_title_among_python_windows():
    seen = {}

    def lister(exe, title_has=None):
        seen["exe"], seen["title"] = exe, title_has
        return [42]

    assert launcher.browser_windows(lister) == [42]
    assert seen == {"exe": ("python.exe", "pythonw.exe"), "title": launcher.APP_TITLE}


def test_the_laptop_is_cut_in_two_halves_with_no_gap():
    left, right = windows.halves((0, 0, 2560, 1528))
    assert left == (0, 0, 1280, 1528) and right == (1280, 0, 1280, 1528)
    left, right = windows.halves((10, 0, 1365, 700))
    assert left[0] + left[2] == right[0] and left[2] + right[2] == 1365


# -- D101: the start page --------------------------------------------------------------------------------------------

def test_the_start_page_tiles_are_bookmarks_then_frequent_sites_then_classroom_ones():
    from invisible_canvas.browser import start_page
    bookmarks = [{"title": "Cells - Khan Academy", "url": "https://www.khanacademy.org/science/biology/cells"}]
    history = [{"title": "x", "url": "https://en.wikipedia.org/wiki/Cell"}, {"title": "x", "url": "https://en.wikipedia.org/wiki/Leaf"},
               {"title": "y", "url": "https://www.bbc.co.uk/news"}, {"title": "z", "url": "about:blank"}]
    tiles = start_page.tiles(bookmarks, history)
    assert tiles[0] == ("Cells - Khan Academy", "https://www.khanacademy.org/science/biology/cells")
    assert tiles[1] == ("Wikipedia", "https://en.wikipedia.org/") and tiles[2][1] == "https://www.bbc.co.uk/"
    hosts = [t[1] for t in tiles]
    assert "https://www.khanacademy.org/" not in hosts                  # one tile per site: the bookmark kept
    assert len(tiles) <= start_page.TILES and all(u.startswith("https://") for u in hosts)
    assert [n for n, _ in start_page.tiles([], [])] == ["Wikipedia", "YouTube", "Khan Academy", "NCERT", "Google"]


def test_the_start_page_escapes_what_pages_gave_and_links_only_to_web_addresses():
    from invisible_canvas.browser import start_page
    evil = [{"title": '<img src=x onerror="alert(1)">', "url": "https://a.org/?q=\"><script>"},
            {"title": "js", "url": "javascript:alert(1)"}, {"title": "file", "url": "file:///C:/x"}]
    html = start_page.page(start_page.tiles(evil, []), paths.PERSONAL)
    assert "<img src=x" not in html and "&lt;img" in html and "&lt;script&gt;" in html
    assert html.count("<script>") == 1 and html.index("<script>") > html.index("</main>")    # only its own (D102)
    assert "javascript:" not in html and "file:" not in html
    assert 'action="ic://go"' in html and "autofocus" in html
    assert "autofocus" not in start_page.page([], paths.PERSONAL, focus=False)      # on the wall: no keyboard at once
    assert "erased when Guest closes" in start_page.page([], paths.GUEST)
    assert "repeat(3, 148px)" in html                    # 6 tiles (one site of a.org + 5): 3 + 3, none alone
    assert "repeat(5, 148px)" in start_page.page(start_page.tiles([], []), paths.PERSONAL)   # 5: one row


def test_the_home_page_is_the_start_page_unless_a_web_page_is_chosen(tmp_path):
    from invisible_canvas.browser import start_page
    assert store.BrowserSettings().home_page == start_page.START_URL
    f = tmp_path / "b.json"
    store.BrowserSettings(home_page=start_page.START_URL).save(f)
    assert store.BrowserSettings.load(f).home_page == start_page.START_URL
    f.write_text(json.dumps({"home_page": "ic://elsewhere"}), encoding="utf-8")
    assert store.BrowserSettings.load(f).home_page == start_page.START_URL      # anything else of ours: the default


# -- D102: Astraa's start page: the name, the logos, the order, the wallpaper ----------------------------------------

def test_the_browser_is_called_astraa_and_its_windows_are_found_by_that_name():
    from invisible_canvas.browser import NAME, start_page
    from invisible_canvas.canvas.home import BROWSER_NAME
    assert NAME == "Astraa" == launcher.APP_TITLE == BROWSER_NAME
    html = start_page.page([], paths.PERSONAL)
    assert '<span class="word">Astraa</span>' in html and "<svg" in html


def test_recent_sites_come_before_sites_visited_often_long_ago_and_get_readable_names():
    from invisible_canvas.browser import start_page
    day = 86400.0
    now = 100 * day
    old = [{"title": "o", "url": f"https://old.example.org/{k}", "t": now - 60 * day} for k in range(6)]
    recent = [{"title": "r", "url": "https://www.bbc.co.uk/news", "t": now - 0.5 * day}]
    tiles = start_page.tiles([], recent + old, now=now)                         # newest first
    assert [n for n, _ in tiles[:2]] == ["BBC", "Example"]                       # 1 visit today > 6 two months ago
    assert start_page.site_name("en.wikipedia.org") == "Wikipedia"
    assert start_page.site_name("ncert.nic.in") == "NCERT" and start_page.site_name("bbc.co.uk") == "BBC"
    assert start_page.site_name("youtube.com") == "YouTube" and start_page.site_name("docs.python.org") == "Python"
    assert start_page.site_name("127.0.0.1") == "127.0.0.1"


def test_the_start_page_shows_logos_over_the_letters_and_the_wallpaper_look():
    from invisible_canvas.browser import start_page
    tiles = [("YouTube", "https://www.youtube.com/"), ("Notes", "https://notes.example/"),
             ("Old", "https://old.example/")]
    logos = {"https://www.youtube.com/": ('data:image/png;base64,AAA"><b>', 128),
             "https://notes.example/": ("data:image/png;base64,BBB", 16),
             "https://old.example/": ("https://tracker.example/x.png", 64)}            # never an outside address
    html = start_page.page(tiles, paths.PERSONAL, look=start_page.Look("#000", dark=True, picture=True), logos=logos)
    assert html.count('class="logo has"') == 2 and 'width="44"' in html          # a large logo, shown at once
    assert 'width="32"' in html                                                  # a small icon stays small
    assert html.count("<b>Y</b>") == 1 and "<b>N</b>" in html and "<b>O</b>" in html    # the letters stay under
    assert "AAA&quot;&gt;&lt;b&gt;" in html and "tracker.example/x.png\"" not in html   # escaped; no outside picture
    assert 'data-site="youtube.com"' in html and "function setLogo" in html      # a later logo goes in here
    assert '<html lang="en" class="dark picture">' in html and "background: #000;" in html
    plain = start_page.page(tiles, paths.PERSONAL)
    assert 'class=""' in plain and "<img" not in plain                         # no logos: letters only
    assert start_page.logo_px(16) == 32 and start_page.logo_px(144) == 44


def test_a_logo_link_is_found_best_first_and_only_http_or_data():
    from invisible_canvas.browser import site_icons
    page = (b"<html><head><link rel='shortcut icon' href='/favicon.ico'>"
            b"<link rel=icon href='/i32.png' sizes='32x32'><link rel=icon href='/i144.png' sizes='144x144'>"
            b"<link rel='apple-touch-icon' href='//cdn.example/touch.png'><link rel=icon href='javascript:alert(1)'>"
            b"<link rel='mask-icon' href='/mask.svg'><link rel=stylesheet href='/s.css'></head>")
    links = site_icons.icon_links(page, "https://www.example.org/")
    assert links == ["https://cdn.example/touch.png", "https://www.example.org/i144.png",
                     "https://www.example.org/favicon.ico", "https://www.example.org/i32.png"]
    assert site_icons.icon_links(b"<link rel=icon href=/logo.svg>", "https://a.org/") == ["https://a.org/logo.svg"]
    assert site_icons.site_key("https://www.YouTube.com/watch?v=1") == "youtube.com"
    assert site_icons.site_key("http://127.0.0.1:8000/x") == "127.0.0.1:8000"
    assert site_icons.site_key("javascript:alert(1)") is None and site_icons.site_key("file:///C:/x") is None


class _Reply:
    def __init__(self, url, body):
        self.url, self.body = url, body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def geturl(self):
        return self.url

    def read(self, n=-1):
        return self.body if n < 0 else self.body[:n]


def _png(px=4):
    import cv2
    import numpy as np
    return cv2.imencode(".png", np.full((px, px, 3), 200, np.uint8))[1].tobytes()


def _decode(data):
    from invisible_canvas.browser import site_icons
    size = site_icons.png_size(data)
    return (data, size) if size else None


def test_a_logo_is_asked_of_the_site_itself_largest_first_then_its_favicon():
    from invisible_canvas.browser import site_icons
    asked = []
    big = _png(144)
    pages = {"https://www.example.org/": b"<link rel=icon href=/gone.png sizes=192x192>"
                                         b"<link rel=icon href=/i144.png sizes=144x144>",
             "https://www.example.org/i144.png": big}

    def opener(req, timeout):
        asked.append((req.full_url, req.get_header("Cookie"), timeout))
        if req.full_url not in pages:
            raise OSError("404")
        return _Reply(req.full_url, pages[req.full_url])

    got = site_icons.fetch_logo("https://www.example.org/some/page", _decode, opener, "UA")
    assert got == (big, 144)
    assert [a[0] for a in asked] == ["https://www.example.org/", "https://www.example.org/gone.png",
                                     "https://www.example.org/i144.png"]
    assert all(cookie is None and t == site_icons.TIMEOUT for _, cookie, t in asked)   # no cookie, a time limit
    asked.clear()
    pages = {"https://b.org/": b"<title>robot check</title>", "https://b.org/favicon.ico": _png(32)}
    assert site_icons.fetch_logo("https://b.org/", _decode, opener)[1] == 32           # no links: /favicon.ico
    pages = {"https://c.org/": b"<link rel=icon href=/huge.png>",
             "https://c.org/huge.png": b"x" * (site_icons.ICON_MAX + 1)}
    assert site_icons.fetch_logo("https://c.org/", _decode, opener) is None            # too large: refused


def test_https_is_never_followed_to_http_and_nothing_but_the_site_answers():
    from invisible_canvas.browser import site_icons

    def opener(req, timeout):
        return _Reply(req.full_url.replace("https://", "http://"), _png(64))           # a downgrading redirect
    assert site_icons.fetch_logo("https://d.org/", _decode, opener) is None

    def refused(req, timeout):
        raise OSError("certificate verify failed")                                     # e.g. an incomplete chain
    assert site_icons.fetch_logo("https://ncert.example/", _decode, refused) is None


def test_personal_keeps_logos_on_disk_guest_only_in_memory_and_a_small_icon_never_replaces_a_large(tmp_path):
    from invisible_canvas.browser import site_icons
    personal = site_icons.IconStore(tmp_path / "icons")
    assert personal.keep("youtube.com", _png(128)) and personal.get("youtube.com")[1] == 128
    assert not personal.keep("youtube.com", _png(16))                                  # a page's small favicon later
    assert site_icons.IconStore(tmp_path / "icons").get("youtube.com")[1] == 128       # a restart: still there
    assert (tmp_path / "icons" / "youtube.com.png").is_file()
    assert personal.keep("127.0.0.1:8000", _png(32)) and (tmp_path / "icons" / "127.0.0.1_8000.png").is_file()
    assert not personal.keep("x.org", b"not a png")
    guest = site_icons.IconStore(None)
    assert guest.keep("youtube.com", _png(64)) and guest.has("youtube.com")
    assert sorted(p.name for p in tmp_path.rglob("*")) == ["127.0.0.1_8000.png", "icons", "youtube.com.png"]


def test_each_site_is_asked_once_per_run_in_the_background_and_only_where_allowed():
    import threading
    from invisible_canvas.browser import site_icons
    asked, ended = [], []
    finished = threading.Event()

    def opener(req, timeout):
        asked.append(req.full_url)
        if req.full_url.endswith("favicon.ico"):
            return _Reply(req.full_url, _png(32))
        return _Reply(req.full_url, b"<title>home</title>")

    store = site_icons.IconStore(None)
    f = site_icons.Fetcher(store, _decode, "UA", allow=lambda url: "example" in url, opener=opener)
    done = lambda key, ok: (ended.append((key, ok)), finished.set())                   # noqa: E731
    assert f.fetch("https://www.example.org/a", done)
    assert not f.fetch("https://example.org/b", done)                                 # the same site: once
    assert not f.fetch("https://www.youtube.com/", done)                              # not allowed: not asked
    assert finished.wait(5) and ended == [("example.org", True)] and store.get("example.org")[1] == 32
    assert not f.fetch("https://www.example.org/", done)                              # has its logo now
    assert asked == ["https://www.example.org/", "https://www.example.org/favicon.ico"]
    f.close()
    assert not f.fetch("https://other.example/", done)


def test_the_browser_wallpapers_are_soft_colours_plain_landscapes_then_pictures(tmp_path):
    import cv2
    import numpy as np
    from invisible_canvas.canvas import wallpapers
    ids = [w for w, _ in wallpapers.browser_choices(tmp_path)]
    assert ids[:7] == ["mint", "sky", "peach", "lavender", "sand", "midnight", "plain"]
    assert ids[7:] == [s.id for s in wallpapers.SCENES] and wallpapers.BROWSER_DEFAULT == "mint"
    (tmp_path / "data" / "wallpapers").mkdir(parents=True)
    cv2.imwrite(str(tmp_path / "data" / "wallpapers" / "Lake.png"), np.zeros((20, 30, 3), np.uint8))
    assert wallpapers.browser_choices(tmp_path)[-1] == ("file:Lake.png", "Lake")
    for soft in wallpapers.SOFT:
        img = wallpapers.make(soft.id, (320, 200), tmp_path)
        grey = float(wallpapers.luma(img).mean())
        assert img.shape == (200, 320, 3) and (grey < 80 if soft.dark else grey > 200), soft.id
    assert not set(wallpapers.SOFT_BY_ID) & set(wallpapers.BY_ID)                     # no id taken twice


def test_the_start_page_wallpaper_is_kept_with_the_other_settings(tmp_path):
    from invisible_canvas.settings import store as ic_store
    assert ic_store.Settings().browser_wallpaper == "mint"
    path = tmp_path / "settings.json"
    ic_store.save(path, ic_store.Settings(browser_wallpaper="alpine"))
    assert ic_store.load(path).browser_wallpaper == "alpine" and ic_store.load(path).wallpaper == "plain"
    path.write_text(json.dumps({"browser_wallpaper": 5}), encoding="utf-8")
    assert ic_store.load(path).browser_wallpaper == "mint"                            # a bad value: the default


# -- D103: Astraa's mic ---------------------------------------------------------------------------------------------

class _Listener:
    """voice.listener.VoiceListener's stand-in: what it would report, poll by poll."""

    def __init__(self, script, devices=("USBAudio",)):
        from types import SimpleNamespace
        self.script, self.devices, self.started, self.stopped = list(script), set(devices), [], 0
        self.status = SimpleNamespace(level=-30.0)
        self.queue = []

    def start(self, device=""):
        self.started.append(device)
        if device and device not in self.devices:
            return False
        self.queue = list(self.script)
        return True

    def stop(self):
        self.stopped += 1
        self.queue = []

    def poll(self):
        return [self.queue.pop(0)] if self.queue else []


@pytest.mark.parametrize("heard, query", [
    ("Photosynthesis.", "Photosynthesis"), ("Search for the water cycle.", "the water cycle"),
    ("  google   Newton's laws?", "Newton's laws"), ("YouTube dot com.", "youtube.com"),
    ("Wikipedia dot org", "wikipedia.org"), ("What is a dot product?", "What is a dot product"),
])
def test_what_was_said_becomes_what_is_searched(heard, query):
    from invisible_canvas.browser import voice_search
    assert voice_search.query(heard) == query


def test_the_mic_listens_once_and_stops_by_itself_after_the_words():
    from invisible_canvas.browser import voice_search
    lst = _Listener([("status", "loading", ""), ("status", "listening", ""), ("status", "hearing", ""),
                     ("status", "writing", ""), ("text", 1, "Search for photosynthesis.", 600.0)])
    v = voice_search.VoiceSearch(lst, "USBAudio")
    assert v.start() and v.active and lst.started == ["USBAudio"]
    seen = []
    for _ in range(6):
        seen += v.poll()
    assert [e[1] for e in seen if e[0] == "state"] == ["listening", "hearing", "writing"]
    assert ("heard", "photosynthesis") in seen and not v.active and lst.stopped == 1


def test_the_mic_falls_back_to_the_default_one_and_says_why_it_cannot_listen():
    from invisible_canvas.browser import voice_search
    lst = _Listener([("status", "listening", "")], devices=())
    real_start = lst.start

    def start(device=""):                                               # as the real one: a status for the miss
        ok = real_start(device)
        if not ok:
            lst.queue = [("status", "unavailable", f'no microphone named "{device}"')]
        return ok
    lst.start = start
    v = voice_search.VoiceSearch(lst, "USBAudio")                       # the wireless mic not plugged in
    assert v.start() and lst.started == ["USBAudio", ""]               # Windows' default instead
    assert v.poll() == [("state", "listening", "")] and v.active        # live: the miss had stopped the default
    nothing = _Listener([], devices=())
    nothing.start = lambda device="": False                              # no microphone at all
    v2 = voice_search.VoiceSearch(nothing, "USBAudio")
    assert not v2.start() and v2.poll()[0][0] == "failed"
    gone = _Listener([("status", "error", "the speech model could not be loaded: missing")])
    v3 = voice_search.VoiceSearch(gone)
    v3.start()
    assert v3.poll() == [("failed", "The speech model is missing: voice search is not available.")]


def test_the_mic_stops_when_nothing_is_said():
    from invisible_canvas.browser import voice_search
    now = [0.0]
    v = voice_search.VoiceSearch(_Listener([("status", "listening", "")]), clock=lambda: now[0])
    v.start()
    v.poll()
    now[0] = voice_search.LISTEN_S + 0.5
    assert v.poll() == [("failed", "Nothing heard: press the mic and speak.")] and not v.active


def test_the_start_page_has_a_mic_only_when_astraa_has_one():
    from invisible_canvas.browser import start_page
    html = start_page.page([], paths.PERSONAL, mic=True)
    assert 'class="mic"' in html and "location.href='ic://listen'" in html and "function setListening" in html
    assert 'class="mic"' not in start_page.page([], paths.PERSONAL)
    assert "listen" in link.STEER                                       # the wall's mic: a word with the token
