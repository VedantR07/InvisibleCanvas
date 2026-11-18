"""The browser's start page (brain.md D101, the user's choice "Familiar, refined": a new tab with a large search box
and big tiles of one's sites). Built here as plain HTML (no Qt), served by the window at `START_URL` (`ic://start`,
Invisible Canvas's own scheme); the search box goes to `GO_URL` (`ic://go?q=...`), which the window turns into an
address or a search (`urls.to_url`, HTTPS by default) and opens.

- The tiles: the bookmarks first, then the sites visited most (Personal's history; Guest's own, this session's
  only), then a few for a classroom (Wikipedia, YouTube, Khan Academy, NCERT, Google) until there are `TILES`.
  Each is a coloured letter (no picture is fetched from anywhere) and its name.
- Everything shown comes from pages (titles) and is escaped; a tile only ever links to an http(s) address.
- On the wall the search box is not focused by itself (the wall keyboard would open with every new tab).
"""

from __future__ import annotations

import html
from collections import Counter
from urllib.parse import urlsplit

from .. import style
from . import paths

START_URL = "ic://start"
GO_URL = "ic://go"
TILES = 8
CLASSROOM = (("Wikipedia", "https://www.wikipedia.org/"), ("YouTube", "https://www.youtube.com/"),
             ("Khan Academy", "https://www.khanacademy.org/"), ("NCERT", "https://ncert.nic.in/"),
             ("Google", "https://www.google.com/"))
COLUMNS = {1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 3, 7: 4, 8: 4}      # tiles -> columns: never one left alone
MARKS = ("#1E4FA3", "#0F6B63", "#7A3E78", "#A4462B", "#56682A", "#3F5168", "#8E6413", "#2F6B3F")


def _hex(bgr) -> str:
    b, g, r = bgr
    return f"#{r:02x}{g:02x}{b:02x}"


def _host(url: str) -> str:
    host = urlsplit(url).hostname or ""
    return host[4:] if host.startswith("www.") else host


def _web(url: str) -> bool:
    return urlsplit(url).scheme in ("http", "https") and bool(urlsplit(url).hostname)


def tiles(bookmarks: list[dict], history: list[dict], limit: int = TILES) -> list[tuple[str, str]]:
    """(name, address) of the start page's tiles, at most `limit`, one per site."""
    out: list[tuple[str, str]] = []
    seen: set[str] = set()

    def add(name: str, url: str) -> None:
        host = _host(url)
        if len(out) < limit and _web(url) and host not in seen:
            seen.add(host)
            out.append((name.strip() or host, url))

    for b in bookmarks:
        add(b.get("title", ""), b.get("url", ""))
    visits = Counter(_host(h["url"]) for h in history if _web(h.get("url", "")))
    for host, _ in visits.most_common():
        latest = next(h for h in history if _host(h["url"]) == host)
        parts = urlsplit(latest["url"])
        add(host.split(".")[0].capitalize() if host.count(".") else host, f"{parts.scheme}://{parts.netloc}/")
    for name, url in CLASSROOM:
        add(name, url)
    return out


def mark_colour(name: str) -> str:
    return MARKS[sum(ord(c) for c in name.lower()) % len(MARKS)]


def page(tile_list: list[tuple[str, str]], profile: str, theme: str = "light", focus: bool = True) -> str:
    p = style.palette(theme)
    css = {k: _hex(getattr(p, k)) for k in ("bg", "surface", "surface_2", "edge", "text", "muted", "accent",
                                            "accent_tint", "on_accent")}
    cards = []
    for name, url in tile_list:
        letter = html.escape((name.strip()[:1] or "?").upper())
        cards.append(f'<a class="tile" href="{html.escape(url, quote=True)}" title="{html.escape(url, quote=True)}">'
                     f'<span class="mark" style="background:{mark_colour(name)}">{letter}</span>'
                     f'<span class="name">{html.escape(name)}</span></a>')
    note = ("Guest: what you do here is erased when Guest closes." if profile == paths.GUEST else
            "Personal: your sites, sign-ins and history stay on this laptop.")
    autofocus = " autofocus" if focus else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>New tab</title>
<style>
:root {{ --bg:{css['bg']}; --surface:{css['surface']}; --surface2:{css['surface_2']}; --edge:{css['edge']};
  --text:{css['text']}; --muted:{css['muted']}; --accent:{css['accent']}; --tint:{css['accent_tint']}; }}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; min-height: 100%; background: var(--bg); color: var(--text);
  font-family: "Segoe UI", system-ui, sans-serif; }}
main {{ max-width: 880px; margin: 0 auto; padding: 13vh 28px 48px; }}
.brand {{ font: 600 13px "Segoe UI", sans-serif; letter-spacing: .14em; text-transform: uppercase;
  color: var(--muted); margin: 0 0 16px 26px; }}
form {{ display: flex; align-items: center; height: 64px; padding: 0 8px 0 24px; background: var(--surface);
  border: 1px solid var(--edge); border-radius: 32px; }}
form:focus-within {{ border-color: var(--accent); box-shadow: 0 0 0 4px var(--tint); }}
form svg {{ flex: none; width: 22px; height: 22px; stroke: var(--muted); }}
input {{ flex: 1; min-width: 0; height: 100%; margin: 0 14px; border: 0; outline: 0; background: transparent;
  color: var(--text); font: 21px "Segoe UI", sans-serif; }}
input::placeholder {{ color: var(--muted); }}
button {{ flex: none; height: 48px; padding: 0 26px; border: 0; border-radius: 24px; background: var(--accent);
  color: {css['on_accent']}; font: 600 16px "Segoe UI", sans-serif; cursor: pointer; }}
.grid {{ display: grid; grid-template-columns: repeat({COLUMNS.get(len(tile_list), 4)}, 156px); gap: 16px;
  justify-content: center; margin-top: 44px; }}
.tile {{ display: flex; flex-direction: column; align-items: center; gap: 12px; padding: 24px 12px 18px;
  background: var(--surface); border: 1px solid var(--surface2); border-radius: 18px; color: var(--text);
  text-decoration: none; min-width: 0; }}
.tile:hover {{ border-color: var(--edge); }}
.tile:focus-visible {{ outline: 3px solid var(--tint); border-color: var(--accent); }}
.mark {{ display: grid; place-items: center; width: 56px; height: 56px; border-radius: 16px; color: #fff;
  font: 600 24px "Segoe UI", sans-serif; }}
.name {{ max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 15px; }}
.note {{ margin-top: 40px; text-align: center; color: var(--muted); font-size: 14px; }}
@media (max-width: 860px) {{ .grid {{ grid-template-columns: repeat(3, 156px); }} main {{ padding-top: 8vh; }} }}
@media (max-width: 560px) {{ .grid {{ grid-template-columns: repeat(2, 156px); }} }}
</style></head>
<body><main>
<div class="brand">Invisible Canvas</div>
<form action="{GO_URL}" method="get" role="search">
<svg viewBox="0 0 24 24" fill="none" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7"/>
<path d="m20 20-3.5-3.5"/></svg>
<input name="q" placeholder="Search or type an address" autocomplete="off" spellcheck="false"{autofocus}>
<button type="submit">Search</button>
</form>
<div class="grid">{''.join(cards)}</div>
<p class="note">{html.escape(note)}</p>
</main></body></html>"""
