"""Web Research in AI Learning (brain.md D97; the user's choices: on demand, the topic typed on the laptop, Wikipedia
first): the sources found for a query, for the AI to explain with numbered citations.

- A source is anything with `name` and `search(query, limit) -> [Found]` that raises `ResearchError` when it cannot
  answer; `WikipediaSource` is the one there is now (Wikipedia's official API: free, no key; the articles' lead
  sections as plain text). Another search API can be added later as one more source.
- `research(query, sources)` asks them in turn, keeps at most `LIMIT` results (no disambiguation pages, nothing
  empty), numbers them 1..n and says how it went: "ok", "none" (asked, nothing found) or "unavailable" (no source
  could be asked: no internet, a timeout, a refusal). It never raises: Web Research failing must never stop a
  lesson.
- Only the typed query is sent; requests time out after `TIMEOUT_S`. Wikimedia asks apps for a descriptive
  User-Agent with a way to reach them: `RESEARCH_CONTACT` in .env is added to it when the user sets one.
- The AI may cite only the numbers given (`clean_citations` removes any other), so no reference is ever invented;
  an excerpt is a short extract of an article, not the whole article."""

from __future__ import annotations

import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass

TIMEOUT_S = 4.0                    # per request: Web Research never holds a lesson up for long
LIMIT = 3                          # sources per query
EXCERPT_CHARS = 900                # of each article's lead (the prompt stays small: Groq's free plan, D94)
USER_AGENT = "InvisibleCanvas/1.0 (classroom smart-board app; educational, non-commercial)"
SEARCH_URL = "https://www.google.com/search?q="     # "Search the web": opened in the laptop's browser by the user
_STOP = {"the", "and", "for", "what", "are", "how", "why", "does", "with", "its", "from", "into", "about", "this",
         "that", "explain", "define", "describe", "tell", "who", "when", "where", "which", "is", "of", "a", "an", "in"}


class ResearchError(Exception):
    def __init__(self, kind: str, detail: str = ""):
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind                 # offline | timeout | rate | unavailable | bad_response


@dataclass
class Found:
    title: str
    url: str
    site: str
    excerpt: str


def excerpt(text: str, limit: int = EXCERPT_CHARS) -> str:
    """The text cut to `limit` characters at its last full sentence (a word boundary if there is none)."""
    t = " ".join(str(text).split())
    if len(t) <= limit:
        return t
    cut = t[:limit]
    end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    return cut[:end + 1] if end >= limit // 3 else cut[:cut.rfind(" ")].rstrip(",;:") + " ..."


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", str(text).lower()) if len(w) >= 2 and w not in _STOP}


def _disambiguation(title: str, text: str) -> bool:
    return title.lower().endswith("(disambiguation)") or "may refer to" in text[:300].lower()


def contact_agent(contact: str = "") -> str:
    contact = " ".join(str(contact).split())[:120]
    return f"{USER_AGENT[:-1]}; {contact})" if contact else USER_AGENT


class WikipediaSource:
    """Wikipedia's API (`action=query`, `generator=search`, the lead sections as plain text, the page URL)."""

    name = "Wikipedia"

    def __init__(self, opener=urllib.request.urlopen, lang: str = "en", timeout_s: float = TIMEOUT_S,
                 contact: str = ""):
        self._open, self.lang, self.timeout_s, self.agent = opener, lang, timeout_s, contact_agent(contact)

    def search(self, query: str, limit: int = LIMIT) -> list[Found]:
        params = {"action": "query", "generator": "search", "gsrsearch": query, "gsrlimit": limit + 3,
                  "prop": "extracts|info", "exintro": 1, "explaintext": 1, "exlimit": limit + 3, "inprop": "url",
                  "format": "json", "formatversion": 2, "maxlag": 5}
        url = f"https://{self.lang}.wikipedia.org/w/api.php?" + urllib.parse.urlencode(params)
        try:
            with self._open(urllib.request.Request(url, headers={"User-Agent": self.agent}),
                            timeout=self.timeout_s) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise ResearchError("rate" if e.code == 429 else "unavailable", f"HTTP {e.code}") from None
        except (TimeoutError, socket.timeout) as e:
            raise ResearchError("timeout", type(e).__name__) from None
        except urllib.error.URLError as e:
            kind = "timeout" if isinstance(e.reason, (TimeoutError, socket.timeout)) else "offline"
            raise ResearchError(kind, str(e.reason)[:80]) from None
        except (OSError, ValueError) as e:
            raise ResearchError("bad_response" if isinstance(e, ValueError) else "offline", type(e).__name__) from None
        if not isinstance(data, dict):
            raise ResearchError("bad_response", "not an object")
        if "error" in data:
            raise ResearchError("unavailable", str(data["error"].get("code", ""))[:40])
        pages = sorted((data.get("query") or {}).get("pages") or [], key=lambda p: p.get("index", 99))
        out = []
        for p in pages:
            title, text = str(p.get("title", "")), str(p.get("extract", "")).strip()
            if not title or not text or _disambiguation(title, text) or not p.get("fullurl"):
                continue
            out.append(Found(title, str(p["fullurl"]), f"{self.lang}.wikipedia.org", excerpt(text)))
        return out


def relevant(found: list[Found], query: str, limit: int = LIMIT) -> list[Found]:
    """The best match always; the others only when their title or their excerpt has a word of the query or of the
    best match's title (a search also returns pages only loosely related: "Chlorophyll" for "Photosynthesis" has
    neither; "Calvin cycle" says "photosynthesis" in its lead)."""
    if not found:
        return []
    keep = [found[0]]
    anchor = words(query) | words(found[0].title)
    keep += [f for f in found[1:] if (words(f.title) | words(f.excerpt)) & anchor]
    return keep[:limit]


def research(query: str, sources) -> dict:
    """{"query", "status": ok | none | unavailable, "sources": [{"n", "title", "url", "site", "excerpt"}], "error"}."""
    query = " ".join(str(query).split())[:120]
    found, errors, asked = [], [], 0
    for source in sources:
        try:
            found += source.search(query)
            asked += 1
        except ResearchError as e:
            errors.append(e.kind)
        if len(found) >= LIMIT:
            break
    kept = relevant(found, query)
    status = "ok" if kept else ("none" if asked else "unavailable")
    return {"query": query, "status": status, "error": "" if asked else (errors[0] if errors else "unavailable"),
            "sources": [{"n": k + 1, **asdict(f)} for k, f in enumerate(kept)]}


def sources_text(sources: list[dict]) -> str:
    """The sources for the prompt: "[n] Title (site)" and the excerpt."""
    return "\n\n".join(f"[{s['n']}] {s['title']} ({s['site']})\n{s['excerpt']}" for s in sources)


def clean_citations(text: str, n: int) -> str:
    """`text` without any [k] that is not a given source's number (1..n): a citation is never invented."""
    def keep(m):
        return m.group(0) if 1 <= int(m.group(1)) <= n else ""
    t = re.sub(r"\[(\d{1,3})\]", keep, str(text))
    t = re.sub(r"[,;]\s*((?:\[\d{1,3}\])+)", r" \1", t)       # live (the local AI): "beneath, [1]." -> "beneath [1]."
    t = re.sub(r"\s+([.,;:!?])", r"\1", re.sub(r"[ \t]{2,}", " ", t))
    return t.strip()


def cited(texts, n: int) -> list[int]:
    """The source numbers the answer actually cites, in order."""
    found = {int(k) for t in texts for k in re.findall(r"\[(\d{1,3})\]", str(t))}
    return sorted(k for k in found if 1 <= k <= n)


def search_url(query: str) -> str:
    return SEARCH_URL + urllib.parse.quote_plus(" ".join(str(query).split()))
