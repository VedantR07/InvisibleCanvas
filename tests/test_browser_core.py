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
    assert tiles[1] == ("En", "https://en.wikipedia.org/") and tiles[2][1] == "https://www.bbc.co.uk/"
    hosts = [t[1] for t in tiles]
    assert "https://www.khanacademy.org/" not in hosts                  # one tile per site: the bookmark kept
    assert len(tiles) <= start_page.TILES and all(u.startswith("https://") for u in hosts)
    assert [n for n, _ in start_page.tiles([], [])] == ["Wikipedia", "YouTube", "Khan Academy", "NCERT", "Google"]


def test_the_start_page_escapes_what_pages_gave_and_links_only_to_web_addresses():
    from invisible_canvas.browser import start_page
    evil = [{"title": '<img src=x onerror="alert(1)">', "url": "https://a.org/?q=\"><script>"},
            {"title": "js", "url": "javascript:alert(1)"}, {"title": "file", "url": "file:///C:/x"}]
    html = start_page.page(start_page.tiles(evil, []), paths.PERSONAL)
    assert "<img src=x" not in html and "&lt;img" in html and "<script>" not in html
    assert "javascript:" not in html and "file:" not in html
    assert 'action="ic://go"' in html and "autofocus" in html
    assert "autofocus" not in start_page.page([], paths.PERSONAL, focus=False)      # on the wall: no keyboard at once
    assert "erased when Guest closes" in start_page.page([], paths.GUEST)
    assert "repeat(3, 156px)" in html                    # 6 tiles (one site of a.org + 5): 3 + 3, none alone
    assert "repeat(5, 156px)" in start_page.page(start_page.tiles([], []), paths.PERSONAL)   # 5: one row


def test_the_home_page_is_the_start_page_unless_a_web_page_is_chosen(tmp_path):
    from invisible_canvas.browser import start_page
    assert store.BrowserSettings().home_page == start_page.START_URL
    f = tmp_path / "b.json"
    store.BrowserSettings(home_page=start_page.START_URL).save(f)
    assert store.BrowserSettings.load(f).home_page == start_page.START_URL
    f.write_text(json.dumps({"home_page": "ic://elsewhere"}), encoding="utf-8")
    assert store.BrowserSettings.load(f).home_page == start_page.START_URL      # anything else of ours: the default
