"""The few words Invisible Canvas and its browser send each other on this laptop (D100's split screen), as UDP
datagrams on 127.0.0.1 only (never the network): each side places its own window, so each keeps its own state right.

Invisible Canvas listens on `ic_port()` (47830), the browser on `browser_port()` (the next one); `IC_LINK_PORT`
moves both (the tests use their own, never a running copy's).
- To the browser: `split` (to the laptop's left half), `full` (back to full screen), `front` (shown in front).
- To Invisible Canvas: `split` (its laptop window to the right half, the board shown in it), `unsplit` (back).

A word not in `WORDS` is ignored; nothing is ever run from a message. A side that cannot listen (its port taken,
e.g. a second copy running) tries again every `RETRY_S` and meanwhile hears nothing: the split is then started from
the other side, which still works one way. Sending never waits and never fails loudly.
"""

from __future__ import annotations

import os
import socket
import time

HOST = "127.0.0.1"
IC_PORT, BROWSER_PORT = 47830, 47831
WORDS = {"split", "full", "front", "unsplit"}
RETRY_S = 1.0
PORT_ENV = "IC_LINK_PORT"


def ic_port() -> int:
    try:
        return int(os.environ.get(PORT_ENV, IC_PORT))
    except ValueError:
        return IC_PORT


def browser_port() -> int:
    return ic_port() + 1


def send(port: int, word: str) -> bool:
    if word not in WORDS:
        raise ValueError(f"not a link word: {word!r}")
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.sendto(word.encode("ascii"), (HOST, port))
        return True
    except OSError:
        return False


class Listener:
    def __init__(self, port: int, clock=time.monotonic):
        self.port, self._clock = port, clock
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

    def poll(self) -> list[str]:
        """The words received since the last call (never waits)."""
        if self._sock is None:
            if self._clock() >= self._next_try:
                self._bind()
            if self._sock is None:
                return []
        words = []
        for _ in range(64):                              # at most this many a call
            try:
                data, (host, _port) = self._sock.recvfrom(64)
            except (BlockingIOError, InterruptedError):
                break
            except OSError:                              # e.g. Windows' "connection reset" after a send failed
                continue
            word = data.decode("ascii", "replace").strip()
            if host == HOST and word in WORDS:
                words.append(word)
        return words

    def close(self) -> None:
        if self._sock is not None:
            self._sock.close()
            self._sock = None
