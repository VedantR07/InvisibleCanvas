"""What is typed in the address bar -> where to go (D100: "Use secure HTTPS navigation by default").

- An address without a scheme gets https:// (`example.com` -> `https://example.com`), except this laptop and the
  local network (`localhost`, 127.x, 10.x, 192.168.x, 172.16-31.x), which rarely have HTTPS: http://.
- http:// and https:// typed in full are kept (an http page is marked "Not secure"); `about:blank` too.
- Anything else (words, a question, `javascript:...`, `file:...`, other schemes) is searched for, with the chosen
  search engine: a typed script or a local file is never opened from the address bar.
"""

from __future__ import annotations

import re
from urllib.parse import quote_plus, urlsplit

SEARCH_ENGINES = {
    "Google": "https://www.google.com/search?q={}",
    "Bing": "https://www.bing.com/search?q={}",
    "DuckDuckGo": "https://duckduckgo.com/?q={}",
}
DEFAULT_ENGINE = "Google"
DEFAULT_HOME = "https://www.google.com"

_HOST = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}\.?$", re.I)
_IPV4 = re.compile(r"^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$")


def search_url(text: str, engine: str = DEFAULT_ENGINE) -> str:
    return SEARCH_ENGINES.get(engine, SEARCH_ENGINES[DEFAULT_ENGINE]).format(quote_plus(text.strip()))


def _split_host(text: str) -> tuple[str, str] | None:
    """`host[:port][/rest]` -> (host, the rest from the port on), or None when it does not look like an address."""
    m = re.match(r"^([^/:?#\s]+)(:\d{1,5})?([/?#].*)?$", text)
    if not m:
        return None
    return m.group(1), (m.group(2) or "") + (m.group(3) or "")


def is_local(host: str) -> bool:
    host = host.lower().strip("[]")
    if host in ("localhost", "::1") or host.endswith(".localhost"):
        return True
    m = _IPV4.match(host)
    if not m:
        return False
    a, b = int(m.group(1)), int(m.group(2))
    return a == 127 or a == 10 or (a == 192 and b == 168) or (a == 172 and 16 <= b <= 31)


def _is_address(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    m = _IPV4.match(host)
    if m:
        return all(0 <= int(g) <= 255 for g in m.groups())
    return bool(_HOST.match(host))


def to_url(text: str, engine: str = DEFAULT_ENGINE) -> str:
    """The address to open for what was typed ('' for nothing)."""
    t = text.strip()
    if not t:
        return ""
    low = t.lower()
    if low.startswith(("https://", "http://")):
        return t if urlsplit(t).netloc else search_url(t, engine)
    if low == "about:blank":
        return "about:blank"
    if " " not in t:
        parts = _split_host(t)
        if parts is not None and _is_address(parts[0]):
            scheme = "http" if is_local(parts[0]) else "https"
            return f"{scheme}://{t}"
    return search_url(t, engine)


def security(url: str) -> str:
    """'secure' (https), 'insecure' (http), or 'other' (about:, data:, a built-in page)."""
    scheme = urlsplit(url).scheme.lower()
    return {"https": "secure", "http": "insecure"}.get(scheme, "other")


def host_of(url: str) -> str:
    return urlsplit(url).hostname or ""
