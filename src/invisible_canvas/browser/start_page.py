"""Astraa's start page (brain.md D101 "Familiar, refined"; D102, the user's picture: the name with a logo over a wide
search box, the sites below as their own logos in white rounded squares, on a soft wallpaper chosen in Settings).
Built here as plain HTML (no Qt), served by the window at `START_URL` (`ic://start`, Invisible Canvas's own scheme,
which web pages cannot open); the search box goes to `GO_URL` (`ic://go?q=...`), which the window turns into an
address or a search (`urls.to_url`, HTTPS by default) and opens.

- The tiles: the bookmarks first, then the sites visited, the most and most recently first (a visit a week old counts
  half: `HALF_LIFE_DAYS`; Personal's history, Guest's own of this session only), then a few for a classroom
  (Wikipedia, YouTube, Khan Academy, NCERT, Google) until there are `TILES`.
- Each tile shows the site's logo (`logos`, `site_icons`) over its coloured letter; the letter stays when there is
  none. The pictures are in the page itself (data: addresses): the start page is a local page, and local pages may
  not load other local addresses (`LocalContentCanAccessFileUrls` off, D100). A logo that comes after the page was
  built is put in by the window (`setLogo`, through each tile's `data-site`).
- The look (`Look`): the wallpaper's CSS (a soft colour, `soft_css`; the plain screen; or a picture in the page)
  and whether it is dark (then the text is light).
- Everything shown comes from pages (titles) and is escaped; a tile only ever links to an http(s) address.
- On the wall the search box is not focused by itself (the wall keyboard would open with every new tab).
"""

from __future__ import annotations

import base64
import html
import time
from collections import defaultdict
from dataclasses import dataclass
from urllib.parse import urlsplit

from .. import style
from . import NAME, paths, site_icons

START_URL = "ic://start"
GO_URL = "ic://go"
TILES = 8
HALF_LIFE_DAYS = 7.0
CLASSROOM = (("Wikipedia", "https://www.wikipedia.org/"), ("YouTube", "https://www.youtube.com/"),
             ("Khan Academy", "https://www.khanacademy.org/"), ("NCERT", "https://ncert.nic.in/"),
             ("Google", "https://www.google.com/"))
COLUMNS = {1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 3, 7: 4, 8: 4}      # tiles -> columns: never one left alone
TILE_W = 148                                                     # px: a tile's column
MARKS = ("#1E4FA3", "#0F6B63", "#7A3E78", "#A4462B", "#56682A", "#3F5168", "#8E6413", "#2F6B3F")
GENERIC = {"co", "com", "ac", "gov", "org", "net", "edu", "nic", "res", "gen", "ind", "in"}    # bbc.co.uk -> BBC
# the mark (the user, after D107: the old one, an A with a swoosh and a star, "looks like ai generated"; of three
# designs this one was chosen): a bold A with a planet's ring through it, in a 64-unit box. The home screen's icon
# draws the same numbers (canvas/app_icons.py).
MARK = {"a": [(28.5, 10.9), (35.5, 10.9), (48.6, 51.2), (41.0, 51.2), (32.0, 21.1), (23.0, 51.2), (15.4, 51.2)],
        "bar": [(23.0, 38.4), (41.0, 38.4), 4.8],
        "ring": (32.0, 35.8, 25.0, 8.3, -18.0, 2.9)}           # centre, radii, angle (degrees), thickness


@dataclass(frozen=True)
class Look:
    background: str                # CSS
    dark: bool = False             # a dark wallpaper: light text
    picture: bool = False          # a landscape or the user's picture: the text gets a soft shadow


def mark_svg(dark: bool = False, size: int | None = None) -> str:
    """Astraa's mark as SVG: the A navy (white on a dark wallpaper), the ring amber, behind the A above its middle
    and in front of it below (the page; the window's icon)."""
    ink, ring_ink = ("#FFFFFF", "#FFB034") if dark else ("#1B2D5C", "#F0A020")
    dims = f' width="{size}" height="{size}"' if size else ""
    cx, cy, rx, ry, angle, thick = MARK["ring"]
    a = " ".join(f"{x:g},{y:g}" for x, y in MARK["a"])
    (bx0, by), (bx1, _), bw = MARK["bar"][0], MARK["bar"][1], MARK["bar"][2]
    ring = (f'<ellipse cx="{cx:g}" cy="{cy:g}" rx="{rx:g}" ry="{ry:g}" fill="none" stroke="{ring_ink}" '
            f'stroke-width="{thick:g}" transform="rotate({angle:g} {cx:g} {cy:g})"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"{dims} aria-hidden="true">'
            f'<defs><clipPath id="mk-up"><rect width="64" height="{cy:g}"/></clipPath>'
            f'<clipPath id="mk-down"><rect y="{cy:g}" width="64" height="{64 - cy:g}"/></clipPath></defs>'
            f'<g clip-path="url(#mk-up)">{ring}</g>'
            f'<polygon points="{a}" fill="{ink}"/>'
            f'<line x1="{bx0:g}" y1="{by:g}" x2="{bx1:g}" y2="{by:g}" stroke="{ink}" stroke-width="{bw:g}" '
            'stroke-linecap="round"/>'
            f'<g clip-path="url(#mk-down)">{ring}</g></svg>')


def _rgb(c) -> str:
    return f"rgb({c[0]},{c[1]},{c[2]})"


def soft_css(soft) -> str:
    """A soft colour wallpaper (`canvas.wallpapers.Soft`) as a CSS background."""
    return (f"radial-gradient(86% 62% at 12% -8%, {_rgb(soft.glow)} 0%, transparent 100%), "
            f"radial-gradient(70% 64% at 105% 108%, {_rgb(soft.deep)} 0%, transparent 100%), "
            f"linear-gradient(160deg, {_rgb(soft.start)} 0%, {_rgb(soft.end)} 100%)")


def plain_look(theme: str = "light") -> Look:
    return Look(_hex(style.palette(theme).bg), dark=theme == "dark")


def _hex(bgr) -> str:
    b, g, r = bgr
    return f"#{r:02x}{g:02x}{b:02x}"


def _host(url: str) -> str:
    host = urlsplit(url).hostname or ""
    return host[4:] if host.startswith("www.") else host


def _web(url: str) -> bool:
    return urlsplit(url).scheme in ("http", "https") and bool(urlsplit(url).hostname)


def site_name(host: str) -> str:
    """A visited site's tile name from its host: a classroom site's own name (youtube.com -> YouTube, ncert.nic.in ->
    NCERT), else from the host: en.wikipedia.org -> Wikipedia, bbc.co.uk -> BBC."""
    known = {_host(url): name for name, url in CLASSROOM}
    if host in known:
        return known[host]
    labels = [x for x in host.split(".") if x]
    if len(labels) < 2 or all(x.isdigit() for x in labels):
        return host
    labels = labels[:-1]
    while len(labels) > 1 and labels[-1] in GENERIC:
        labels = labels[:-1]
    name = labels[-1]
    return name.upper() if len(name) <= 3 else name.capitalize()


def tiles(bookmarks: list[dict], history: list[dict], limit: int = TILES, now: float | None = None) \
        -> list[tuple[str, str]]:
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
    now = time.time() if now is None else now
    score: dict[str, float] = defaultdict(float)
    latest: dict[str, tuple[int, str]] = {}
    for i, h in enumerate(history):                      # newest first
        url = h.get("url", "")
        if not _web(url):
            continue
        host = _host(url)
        age_days = max(0.0, now - float(h.get("t", 0) or 0)) / 86400
        score[host] += 0.5 ** (age_days / HALF_LIFE_DAYS)
        latest.setdefault(host, (i, url))
    for host in sorted(score, key=lambda k: (-round(score[k], 6), latest[k][0])):
        parts = urlsplit(latest[host][1])
        add(site_name(host), f"{parts.scheme}://{parts.netloc}/")
    for name, url in CLASSROOM:
        add(name, url)
    return out


def mark_colour(name: str) -> str:
    return MARKS[sum(ord(c) for c in name.lower()) % len(MARKS)]


SEARCH_SVG = ('<svg viewBox="0 0 24 24" fill="none" stroke-width="2.2" stroke-linecap="round"><circle cx="11" '
              'cy="11" r="7"/><path d="m20 20-3.6-3.6"/></svg>')
GO_SVG = ('<svg viewBox="0 0 24 24" fill="none" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">'
          '<path d="M5 12h13M13 6l6 6-6 6"/></svg>')
MIC_SVG = ('<svg viewBox="0 0 24 24" fill="none" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">'
           '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/></svg>')
LISTEN_URL = "ic://listen"           # D103: the mic (caught by the window, only from this page)
SET_LISTENING_JS = """function setListening(state) {
  document.documentElement.classList.toggle('listening', !!state);
  const i = document.querySelector('input[name=q]');
  if (i) i.placeholder = state ? 'Listening... say what to search for' : 'Search or type an address';
}"""


def logo_px(size: int) -> int:
    """How large a logo is shown: a small icon stays small (sharp, not blurred)."""
    return 44 if size >= 64 else 32


SET_LOGO_JS = """function setLogo(site, src, px) {
  document.querySelectorAll('.logo[data-site]').forEach(l => {
    if (l.dataset.site !== site || l.querySelector('img')) return;
    const i = new Image(); i.width = i.height = px; i.alt = '';
    i.onload = () => l.classList.add('has'); i.src = src; l.appendChild(i);
  });
}"""


def page(tile_list: list[tuple[str, str]], profile: str, theme: str = "light", focus: bool = True, *,
         look: Look | None = None, logos: dict | None = None, mic: bool = False) -> str:
    """`logos`: {tile address: (picture as a data: address, its size in px)} for the tiles whose logo is there;
    `mic` (D103): the search box's mic."""
    look = look or plain_look(theme)
    logos = logos or {}
    cards = []
    for name, url in tile_list:
        letter = html.escape((name.strip()[:1] or "?").upper())
        logo = logos.get(url)
        img, has = "", ""
        if logo is not None and str(logo[0]).startswith("data:image/"):
            src, size = logo
            px = logo_px(size)
            has = " has"
            img = f'<img src="{html.escape(src, quote=True)}" width="{px}" height="{px}" alt="">'
        site = html.escape(site_icons.site_key(url) or "", quote=True)
        cards.append(f'<a class="tile" href="{html.escape(url, quote=True)}" title="{html.escape(url, quote=True)}">'
                     f'<span class="logo{has}" data-site="{site}" style="--mark:{mark_colour(name)}"><b>{letter}</b>'
                     f'{img}</span><span class="name">{html.escape(name)}</span></a>')
    note = ("Guest: what you do here is erased when Guest closes." if profile == paths.GUEST else
            "Personal: your sites, sign-ins and history stay on this laptop.")
    autofocus = " autofocus" if focus else ""
    kinds = " ".join(k for k, on in (("dark", look.dark), ("picture", look.picture)) if on)
    mic_button = (f'<button type="button" class="mic" title="Search by voice" aria-label="Search by voice" '
                  f'onclick="location.href=\'{LISTEN_URL}\'">{MIC_SVG}</button>' if mic else "")
    columns = COLUMNS.get(len(tile_list), 4)
    return f"""<!doctype html>
<html lang="en" class="{kinds}"><head><meta charset="utf-8"><title>New tab</title>
<link rel="icon" href="data:image/svg+xml;base64,{base64.b64encode(mark_svg().encode()).decode()}">
<style>
:root {{ --text:#14231b; --muted:#4c6055; --accent:#15864a; --accent2:#0f6e3b; --ring:rgba(21,134,74,.24);
  --w1:#127040; --w2:#0a4a29; --shadow:rgba(16,44,30,.10); --note:rgba(255,255,255,0); }}
.dark {{ --text:#f3f8f5; --muted:#c9d8cf; --w1:#ffffff; --w2:#cdeedb; --shadow:rgba(0,0,0,.28); }}
.picture {{ --note:rgba(255,255,255,.62); }}
.picture.dark {{ --note:rgba(10,18,26,.42); }}
* {{ box-sizing: border-box; }}
html {{ min-height: 100%; background: {look.background}; background-attachment: fixed; }}
body {{ margin: 0; min-height: 100vh; color: var(--text); font-family: "Segoe UI Variable Text", "Segoe UI",
  system-ui, sans-serif; }}
main {{ max-width: 900px; min-height: 100vh; margin: 0 auto; padding: 5vh 28px 11vh; display: flex;
  flex-direction: column; align-items: center; justify-content: center; }}
.brand {{ display: flex; align-items: center; gap: 14px; margin: 0 0 30px; }}
.brand svg {{ width: 64px; height: 64px; flex: none; }}
.word {{ font: 700 58px/1 Bahnschrift, "Segoe UI Variable Display", "Segoe UI", sans-serif; letter-spacing: .08em;
  margin-right: -.08em; text-transform: uppercase; background: linear-gradient(180deg, var(--w1), var(--w2));
  -webkit-background-clip: text; background-clip: text; color: transparent; }}
.picture .brand {{ filter: drop-shadow(0 1px 6px var(--note)); }}
form {{ display: flex; align-items: center; width: 100%; max-width: 720px; height: 60px; padding: 0 7px 0 22px;
  background: rgba(255,255,255,.9); border: 1px solid rgba(20,60,40,.12); border-radius: 30px;
  box-shadow: 0 1px 2px var(--shadow), 0 10px 28px var(--shadow); }}
.dark form, .picture form {{ background: rgba(255,255,255,.96); }}
form:focus-within {{ border-color: var(--accent); box-shadow: 0 0 0 4px var(--ring), 0 10px 28px var(--shadow); }}
form > svg {{ flex: none; width: 22px; height: 22px; stroke: var(--accent); }}
input {{ flex: 1; min-width: 0; height: 100%; margin: 0 12px 0 14px; border: 0; outline: 0; background: transparent;
  color: #14231b; font: 20px "Segoe UI Variable Text", "Segoe UI", sans-serif; }}
input::placeholder {{ color: #5f7268; }}
button {{ flex: none; display: grid; place-items: center; width: 46px; height: 46px; border: 0; border-radius: 50%;
  background: var(--accent); cursor: pointer; }}
button:hover {{ background: var(--accent2); }}
button svg {{ width: 22px; height: 22px; stroke: #fff; }}
button.mic {{ margin-right: 6px; background: transparent; }}
button.mic:hover {{ background: rgba(21,134,74,.10); }}
button.mic svg {{ stroke: var(--accent); width: 23px; height: 23px; }}
.listening button.mic {{ background: #d93a2b; animation: pulse 1.2s ease-in-out infinite; }}
.listening button.mic svg {{ stroke: #fff; }}
@keyframes pulse {{ 0%, 100% {{ box-shadow: 0 0 0 0 rgba(217,58,43,.45); }}
  50% {{ box-shadow: 0 0 0 9px rgba(217,58,43,0); }} }}
.grid {{ display: grid; grid-template-columns: repeat({columns}, {TILE_W}px); gap: 22px 18px;
  justify-content: center; margin-top: 40px; }}
.tile {{ display: flex; flex-direction: column; align-items: center; gap: 10px; padding: 8px 4px; border-radius: 18px;
  color: var(--text); text-decoration: none; min-width: 0; outline: none; }}
.logo {{ position: relative; display: grid; place-items: center; width: 80px; height: 80px; border-radius: 22px;
  background: #fff; box-shadow: 0 1px 2px var(--shadow), 0 6px 18px var(--shadow);
  transition: transform .15s ease, box-shadow .15s ease; }}
.tile:hover .logo {{ transform: translateY(-2px); box-shadow: 0 2px 4px var(--shadow), 0 12px 26px var(--shadow); }}
.tile:focus-visible .logo {{ box-shadow: 0 0 0 4px var(--ring), 0 6px 18px var(--shadow); }}
.logo b {{ font: 600 32px "Segoe UI Variable Display", "Segoe UI", sans-serif; color: var(--mark); }}
.logo img {{ position: absolute; opacity: 0; transition: opacity .2s ease; }}
.logo.has img {{ opacity: 1; }}
.logo.has b {{ visibility: hidden; }}
.name {{ max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  font: 600 15px "Segoe UI Variable Text", "Segoe UI", sans-serif; }}
.picture .name {{ text-shadow: 0 0 6px var(--note), 0 1px 2px var(--note); }}
.note {{ margin: 30px 0 0; color: var(--muted); font-size: 13.5px; }}
.note span {{ padding: 6px 14px; border-radius: 16px; background: var(--note); }}
@media (max-width: 860px) {{ .grid {{ grid-template-columns: repeat({min(columns, 3)}, {TILE_W}px); }} }}
@media (max-width: 560px) {{ .grid {{ grid-template-columns: repeat({min(columns, 2)}, {TILE_W}px); }} }}
@media (max-height: 700px) {{ main {{ padding: 3vh 28px 6vh; }} .brand {{ margin-bottom: 24px; }}
  .grid {{ margin-top: 30px; gap: 16px 18px; }} .note {{ margin-top: 20px; }} }}
</style></head>
<body><main>
<div class="brand" role="img" aria-label="{html.escape(NAME)}">{mark_svg(look.dark)}
<span class="word">{html.escape(NAME)}</span></div>
<form action="{GO_URL}" method="get" role="search">
{SEARCH_SVG}
<input name="q" placeholder="Search or type an address" autocomplete="off" spellcheck="false"{autofocus}>
{mic_button}<button type="submit" title="Go" aria-label="Go">{GO_SVG}</button>
</form>
<div class="grid">{''.join(cards)}</div>
<p class="note"><span>{html.escape(note)}</span></p>
</main><script>{SET_LOGO_JS}
{SET_LISTENING_JS}</script></body></html>"""
