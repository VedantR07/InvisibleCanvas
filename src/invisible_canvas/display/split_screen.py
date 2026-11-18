"""The laptop's split screen (brain.md D100, the user's prompt: "LEFT HALF: Built-in Browser. RIGHT HALF: Invisible
Canvas or AI Learning. Both should remain usable simultaneously."). Invisible Canvas's side.

- `open()`: the laptop's display (the one that is not the projector) has its work area cut in two (`halves`); the
  laptop window (`OperatorWindow`) goes to the right half and shows the board as the wall shows it, the camera and
  the status under it; the built-in browser is told to take the left half (`link`), or started there
  (`launcher.start("split")`) when it is not running. B on the laptop, or SPLIT in the browser (it tells us: `poll`).
- `close()`: the laptop window back as it was; the browser told to go back to full screen. B again, or the
  browser's SPLIT / FULL SCREEN, or the browser closing (it tells us).
- Never: the projector's window, its calibration, the drawing's coordinates or the camera. Nothing is placed on the
  projector's display; with no laptop display of its own (the projector the only one), the split is refused.
"""

from __future__ import annotations

from ..browser import launcher, link
from . import windows


class SplitScreen:
    def __init__(self, operator, projector, displays, *, inbox=None, send=link.send,
                 starter=launcher.start, lister=launcher.browser_windows, area_of=windows.work_area):
        self.operator, self.projector, self._displays = operator, projector, displays
        self._inbox, self._send, self._start, self._windows, self._area = inbox, send, starter, lister, area_of
        self.on = False
        self.log: list[str] = []

    def _halves(self):
        laptop = windows.laptop_display(self._displays(), self.projector)
        area = None if laptop is None else self._area(laptop)
        return None if area is None else windows.halves(area)

    def open(self, *, from_browser: bool = False) -> str:
        if self.on:
            return "The split screen is on."
        halves = self._halves()
        if halves is None:
            return "The split screen needs the laptop's own screen (the projector is the only display)."
        _left, right = halves
        placed = self.operator.set_layout(right)
        self.on = True
        self.log.append(f"laptop window on the right half {right}: {'placed' if placed else 'not exact'}")
        if not from_browser:
            if self._windows():
                self._send(link.browser_port(), "split")
                self.log.append("browser told: split")
            else:
                self._start("split")
                self.log.append("browser started on the left half")
        return "Split screen: the browser on the left, Invisible Canvas on the right. B again ends it."

    def close(self, *, from_browser: bool = False) -> str:
        if not self.on:
            return "The split screen is off."
        self.operator.set_layout(None)
        self.on = False
        self.log.append("laptop window back")
        if not from_browser:
            self._send(link.browser_port(), "full")
        return "Split screen off."

    def toggle(self) -> str:
        return self.close() if self.on else self.open()

    def poll(self) -> str | None:
        """What the browser said since the last call (its SPLIT, its FULL SCREEN, its closing): done here; the text
        to show, or None."""
        if self._inbox is None:
            return None
        text = None
        for message in self._inbox.take({"split", "unsplit"}):     # D101: the inbox is shared with the board
            if message.word == "split":
                text = self.open(from_browser=True) if not self.on else text
            elif message.word == "unsplit":
                text = self.close(from_browser=True) if self.on else text
        return text

    def shutdown(self) -> None:
        if self._inbox is not None:
            self._inbox.close()
