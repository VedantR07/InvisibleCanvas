"""Site logos for Astraa's start page (brain.md D102; the user: "the recent searches whatever we do it should show the
logo of their"; the choice "Fetch once from the site").

- A logo is the icon the site itself offers. When a page of a site is opened, the icon Chromium found for it is kept
  (`IconStore.keep`; Chromium's touch icons are on, so a site's large icon for phones is used when it has one).
- A tile whose site has no logo yet asks that site once per run (`Fetcher.fetch`): its home page's icon links (the
  largest first), else `/favicon.ico`. Only that site (and the icon address it names) is asked: nothing is sent to
  Google or any other service, no cookie is sent or kept, HTTPS certificates are checked (Python's defaults, never
  switched off), an https site is never followed to http, at most `PAGE_MAX` bytes of page and `ICON_MAX` of picture,
  `TIMEOUT` s each. A site that refuses keeps its letter until it is opened in Astraa (live 2026-11-19: NCERT's
  certificate chain is incomplete for anything but a browser; Khan Academy answers a robot check, but its
  /favicon.ico comes).
- Personal keeps the logos as PNG files in its folder (`icons/<site>.png`); Guest in memory only (gone when it closes).
- Pictures are decoded by the caller (`decode(bytes) -> (png, px) | None`; Qt in the browser: ICO, PNG, JPEG, GIF,
  WebP, SVG), at most `SIZE` px.
"""

from __future__ import annotations

import http.client
import os
import queue
import re
import ssl
import threading
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote_to_bytes, urljoin, urlsplit

PAGE_MAX = 600_000                 # bytes of a site's home page read for its icon links
ICON_MAX = 400_000                 # bytes of one icon
TIMEOUT = 6.0                      # s per request
SIZE = 128                         # px: a kept logo's largest side
TRIES = 4                          # icon addresses tried per site
WORKERS = 3
_KEY = re.compile(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*(?::\d{1,5})?")


def site_key(url: str) -> str | None:
    """The site a page belongs to, as the start page groups tiles: the host without `www.` (and a port when one is
    written); None for anything but http(s). Safe as a file name (letters, digits, dots, dashes)."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    host = parts.hostname.lower()
    host = host[4:] if host.startswith("www.") else host
    key = f"{host}:{port}" if port else host
    return key if len(key) <= 253 and _KEY.fullmatch(key) else None


def png_size(data: bytes) -> int | None:
    """The larger side of a PNG, or None when `data` is not one."""
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return None
    w, h = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    return max(w, h) if w and h else None


class IconStore:
    """The logos of one profile: Personal's in `folder` (PNG files), Guest's (`folder` None) in memory only."""

    def __init__(self, folder: Path | None):
        self.folder = folder
        self._mem: dict[str, tuple[bytes, int]] = {}
        self._lock = threading.Lock()

    def _file(self, key: str) -> Path:
        return self.folder / (key.replace(":", "_") + ".png")

    def get(self, key: str | None) -> tuple[bytes, int] | None:
        """(PNG, its larger side in px), or None."""
        if not key:
            return None
        with self._lock:
            if key in self._mem:
                return self._mem[key]
        if self.folder is None:
            return None
        try:
            data = self._file(key).read_bytes()
        except OSError:
            return None
        size = png_size(data)
        if size is None:
            return None
        with self._lock:
            self._mem[key] = (data, size)
        return data, size

    def has(self, key: str | None) -> bool:
        return self.get(key) is not None

    def keep(self, key: str | None, png: bytes, size: int | None = None) -> bool:
        """Kept, unless it is not a PNG or a larger logo of the site is kept already (a page's small favicon never
        replaces the large icon fetched before)."""
        real = png_size(png)
        if not key or real is None:
            return False
        old = self.get(key)
        if old is not None and (old[1] > real or old[0] == png):
            return False
        with self._lock:
            self._mem[key] = (png, real)
        if self.folder is not None:
            try:
                self.folder.mkdir(parents=True, exist_ok=True)
                f = self._file(key)
                tmp = f.with_suffix(".tmp")
                tmp.write_bytes(png)
                os.replace(tmp, f)
            except OSError:
                pass
        return True


# -- a site's icon links --------------------------------------------------------------------------------------------

class _Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.found: list[tuple[str, str, str, list[str]]] = []

    def handle_starttag(self, tag, attrs):
        if tag != "link":
            return
        a = {k.lower(): (v or "") for k, v in attrs}
        rel = a.get("rel", "").lower().split()
        if {"icon", "apple-touch-icon", "apple-touch-icon-precomposed"} & set(rel):
            self.found.append((a.get("href", "").strip(), a.get("sizes", "").lower(), a.get("type", "").lower(), rel))

    handle_startendtag = handle_starttag


def _declared(sizes: str, kind: str, href: str, rel: list[str]) -> int:
    if sizes.strip() == "any" or "svg" in kind or urlsplit(href).path.lower().endswith(".svg"):
        return 256
    best = 0
    for token in sizes.split():
        w, _, h = token.partition("x")
        if w.isdigit() and h.isdigit():
            best = max(best, min(int(w), int(h)))
    if best:
        return min(best, 512)
    return 180 if any(r.startswith("apple-touch-icon") for r in rel) else 32


def icon_links(page: bytes, base_url: str) -> list[str]:
    """The icons a page names, best first: the largest declared size (an SVG: 256; a touch icon without sizes: 180;
    any other without sizes: 32); http(s) or data: only."""
    p = _Links()
    try:
        p.feed(page.decode("utf-8", "replace"))
    except Exception:                                    # a broken page: whatever was read before
        pass
    scored = []
    for i, (href, sizes, kind, rel) in enumerate(p.found):
        if not href:
            continue
        url = urljoin(base_url, href)
        if urlsplit(url).scheme not in ("http", "https", "data"):
            continue
        scored.append((-_declared(sizes, kind, href, rel), i, url))
    return [u for _, _, u in sorted(scored)]


# -- fetching -------------------------------------------------------------------------------------------------------

def default_opener():
    """No cookies (urllib keeps none), certificates checked against Windows' own authorities."""
    return urllib.request.build_opener(urllib.request.HTTPSHandler(context=ssl.create_default_context())).open


def _data_url(url: str, limit: int) -> bytes | None:
    head, _, body = url.partition(",")
    if not head.lower().startswith("data:image/"):
        return None
    import base64
    import binascii
    try:
        data = base64.b64decode(body, validate=False) if head.lower().endswith(";base64") else unquote_to_bytes(body)
    except (binascii.Error, ValueError):
        return None
    return data if len(data) <= limit else None


def _get(url: str, opener, user_agent: str, limit: int, accept: str, cut: bool = False) -> tuple[bytes, str] | None:
    """(body, final address), or None: an error, an https address followed to http, or larger than `limit` (`cut`:
    its first `limit` bytes instead: a home page's icon links are in its head; live, YouTube's is over 600 KB)."""
    if url.startswith("data:"):
        data = _data_url(url, limit)
        return (data, url) if data is not None else None
    req = urllib.request.Request(url, headers={"User-Agent": user_agent or "Mozilla/5.0", "Accept": accept})
    try:
        with opener(req, timeout=TIMEOUT) as r:
            final = r.geturl()
            body = r.read(limit + 1)
    except (OSError, ValueError, http.client.HTTPException):
        return None
    scheme = urlsplit(final).scheme
    if scheme not in ("http", "https") or (urlsplit(url).scheme == "https" and scheme != "https"):
        return None
    if len(body) > limit:
        return (body[:limit], final) if cut else None
    return body, final


def fetch_logo(site: str, decode, opener=None, user_agent: str = "") -> tuple[bytes, int] | None:
    """A site's logo, asked of the site itself: the icons its home page names, best first, then /favicon.ico."""
    opener = opener or default_opener()
    parts = urlsplit(site)
    origin = f"{parts.scheme}://{parts.netloc}/"
    page = _get(origin, opener, user_agent, PAGE_MAX, "text/html,application/xhtml+xml", cut=True)
    tried, candidates = set(), (icon_links(*page) if page else []) + [urljoin(origin, "/favicon.ico")]
    for url in candidates:
        if url in tried:
            continue
        tried.add(url)
        if len(tried) > TRIES:
            break
        pic = _get(url, opener, user_agent, ICON_MAX, "image/avif,image/webp,image/svg+xml,image/*,*/*;q=0.8")
        if pic is None:
            continue
        try:
            got = decode(pic[0])
        except Exception:
            got = None
        if got is not None:
            return got
    return None


class Fetcher:
    """Asks each site for its logo at most once per run, `WORKERS` at a time, on background threads (daemon threads:
    a request under way never holds the browser open). `allow(url)`: which sites may be asked (the tests: only this
    laptop's)."""

    def __init__(self, store: IconStore, decode, user_agent: str = "", allow=lambda url: True, opener=None):
        self.store, self.decode, self.user_agent, self.allow = store, decode, user_agent, allow
        self.opener = opener or default_opener()
        self._tried: set[str] = set()
        self._lock = threading.Lock()
        self._jobs: queue.Queue = queue.Queue()
        self._threads: list[threading.Thread] = []
        self.closed = False

    def tried(self, key: str | None) -> bool:
        with self._lock:
            return key in self._tried

    def fetch(self, url: str, done=None) -> bool:
        """Started (True), unless the site has a logo, was asked already in this run, or may not be asked. `done(key,
        ok)` is called on the worker thread when it ends."""
        key = site_key(url)
        if self.closed or key is None or self.store.has(key) or not self.allow(url):
            return False
        with self._lock:
            if key in self._tried:
                return False
            self._tried.add(key)
            if len(self._threads) < WORKERS:
                t = threading.Thread(target=self._work, name=f"icons-{len(self._threads)}", daemon=True)
                self._threads.append(t)
                t.start()
        self._jobs.put((key, url, done))
        return True

    def _work(self) -> None:
        while not self.closed:
            key, url, done = self._jobs.get()
            if key is None:
                return
            ok = False
            try:
                got = fetch_logo(url, self.decode, self.opener, self.user_agent)
                ok = got is not None and (self.store.keep(key, got[0], got[1]) or self.store.has(key))
            except Exception:
                ok = False
            if done is not None:
                try:
                    done(key, ok)
                except Exception:
                    pass

    def close(self) -> None:
        self.closed = True
        for _ in self._threads:
            self._jobs.put((None, None, None))
