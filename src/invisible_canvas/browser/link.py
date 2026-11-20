"""What Invisible Canvas and its browser send each other on this laptop (D100's split screen; D101: the hand on the
page), as UDP datagrams on 127.0.0.1 only (never the network): each side acts on its own window and page.

Invisible Canvas listens on `ic_port()` (47830), the browser on `browser_port()` (the next one); `IC_LINK_PORT`
moves both (the tests use their own, never a running copy's). A message is a word and, for some, an argument:
"word arg"; a word that steers the page goes with the browser's token first: "TOKEN word arg".

- To the browser (D100): `split`, `full`, `front`: where its window goes.
- To the browser, with the token (D101, `STEER`): `wall W H` (the page alone, W x H px, for the wall; `unwall`
  back), `hover FX FY` / `click FX FY` (a point of the page, 0..1 of its width and height), `scroll FX FY DY`
  (the content under that point moved by DY px), `text T` (typed, URL-quoted), `key NAME` (enter, backspace, ...),
  `nav back|forward|reload|stop|home`, `go T` (an address or a search), `tab new|next|select N|close N`,
  `zoom in|out|reset`.
- To Invisible Canvas: `split`, `unsplit` (D100); `state JSON` (D101: the page's address, title, tabs, whether a
  text box is being typed in, for the wall's dock and keyboard).

The token (`new_token`, in the browser's own folder, readable by this Windows user only) is made afresh by each
browser program; without it no message clicks, types or opens anything: another program on this laptop cannot
steer the page. A word not in `WORDS` is ignored; nothing is ever run from a message. A side that cannot listen (its
port taken, e.g. a second copy running) tries again every `RETRY_S` and meanwhile hears nothing. Sending never waits
and never fails loudly.
"""

from __future__ import annotations

import hmac
import os
import secrets
import socket
import time
from dataclasses import dataclass
from urllib.parse import quote, unquote

from . import paths

HOST = "127.0.0.1"
IC_PORT, BROWSER_PORT = 47830, 47831
LAYOUT_WORDS = {"split", "full", "front", "unsplit"}
STEER = {"wall", "unwall", "hover", "click", "scroll", "text", "key", "nav", "go", "tab", "zoom", "paste",
         "listen"}                                       # D103: the wall's mic
WORDS = LAYOUT_WORDS | STEER | {"state"}
MAX_BYTES = 8192
RETRY_S = 1.0
PORT_ENV = "IC_LINK_PORT"
TOKEN_FILE = "link.token"


def ic_port() -> int:
    try:
        return int(os.environ.get(PORT_ENV, IC_PORT))
    except ValueError:
        return IC_PORT


def browser_port() -> int:
    return ic_port() + 1


@dataclass(frozen=True)
class Message:
    word: str
    arg: str = ""
    authed: bool = False              # came with the right token


def encode(word: str, arg: str = "", token: str | None = None) -> bytes:
    if word not in WORDS:
        raise ValueError(f"not a link word: {word!r}")
    data = " ".join([*([token] if token else []), word, *([arg] if arg else [])]).encode("utf-8")
    if len(data) > MAX_BYTES:
        raise ValueError(f"link message too long: {len(data)} bytes")
    return data


def decode(data: bytes, token: str | None = None) -> Message | None:
    text = data.decode("utf-8", "replace").strip()
    head, _, rest = text.partition(" ")
    authed = False
    if head not in WORDS:
        if not token or not hmac.compare_digest(head.encode(), token.encode()):
            return None
        authed = True
        head, _, rest = rest.partition(" ")
        if head not in WORDS:
            return None
    return Message(head, rest, authed)


def send(port: int, word: str, arg: str = "", token: str | None = None) -> bool:
    data = encode(word, arg, token)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.sendto(data, (HOST, port))
        return True
    except OSError:
        return False


def quoted(text: str) -> str:
    return quote(text, safe="")


def unquoted(text: str) -> str:
    return unquote(text)


# -- the token ---------------------------------------------------------------------------------------------------

def token_path():
    return paths.home() / TOKEN_FILE


def new_token() -> str:
    """The browser's: made afresh by each browser program, kept in its own folder."""
    token = secrets.token_hex(16)
    path = token_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(token, encoding="ascii")
    os.replace(tmp, path)
    return token


def read_token() -> str | None:
    try:
        token = token_path().read_text(encoding="ascii").strip()
    except OSError:
        return None
    return token if len(token) == 32 and all(c in "0123456789abcdef" for c in token) else None


class Remote:
    """Invisible Canvas's side: sends to the browser, the steering words with its token (read again when the file
    changes: a new browser program, a profile switched)."""

    def __init__(self, port=browser_port, sender=send):
        self._port, self._send = port, sender
        self._token: str | None = None
        self._stamp = None

    def token(self) -> str | None:
        try:
            st = token_path().stat()
            stamp = (st.st_mtime_ns, st.st_size)
        except OSError:
            self._token, self._stamp = None, None
            return None
        if stamp != self._stamp:
            self._token, self._stamp = read_token(), stamp
        return self._token

    def send(self, word: str, arg: str = "") -> bool:
        if word in STEER:
            token = self.token()
            if token is None:
                return False
            return self._send(self._port(), word, arg, token)
        return self._send(self._port(), word, arg)


# -- listening ---------------------------------------------------------------------------------------------------

class Listener:
    def __init__(self, port: int, clock=time.monotonic, token: str | None = None):
        self.port, self._clock, self.token = port, clock, token
        self._sock: socket.socket | None = None
        self._next_try = 0.0
        self._bind()

    @property
    def listening(self) -> bool:
        return self._sock is not None

    def _bind(self) -> None:
        self._next_try = self._clock() + RETRY_S
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.bind((HOST, self.port))
        except OSError:
            sock.close()
            return
        sock.setblocking(False)
        self._sock = sock

    def poll(self) -> list[Message]:
        """The messages received since the last call (never waits)."""
        if self._sock is None:
            if self._clock() >= self._next_try:
                self._bind()
            if self._sock is None:
                return []
        got = []
        for _ in range(256):                             # at most this many a call
            try:
                data, (host, _port) = self._sock.recvfrom(MAX_BYTES)
            except (BlockingIOError, InterruptedError):
                break
            except OSError:                              # e.g. Windows' "connection reset" after a send failed
                continue
            message = decode(data, self.token) if host == HOST else None
            if message is not None:
                got.append(message)
        return got

    def close(self) -> None:
        if self._sock is not None:
            self._sock.close()
            self._sock = None


class Mailbox:
    """One listener read by several parts of Invisible Canvas (the split screen, the browser on the board): each
    takes its own words, the rest wait for theirs (the oldest dropped past `KEEP`)."""

    KEEP = 200

    def __init__(self, listener: Listener):
        self.listener = listener
        self._queue: list[Message] = []

    def take(self, words) -> list[Message]:
        self._queue += self.listener.poll()
        mine = [m for m in self._queue if m.word in words]
        self._queue = [m for m in self._queue if m.word not in words][-self.KEEP:]
        return mine

    def close(self) -> None:
        self.listener.close()
