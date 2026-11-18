"""Invisible Canvas's own browser (brain.md D100, the user's prompt "Build a Dedicated Built-in Chromium Browser for
Invisible Canvas"): Chromium through Qt WebEngine (PySide6), its own window and its own data; the laptop's Chrome is
never started, controlled or read.

Run: `python -m invisible_canvas browser [--profile personal|guest] [--layout full|window|split] [--url URL]`; the
home screen's BROWSER tile (and W) starts it the same way (`launcher.start`).

- `paths`: where its data lives (`%LOCALAPPDATA%\\InvisibleCanvas\\Browser`; Personal in `Personal\\`; Guest nowhere).
- `urls`: what is typed in the address bar -> an address (HTTPS unless asked or local) or a search.
- `store`: bookmarks, history, the open tabs and the browser's settings (JSON; Guest's in memory only).
- `link`: the few words the browser and Invisible Canvas send each other on this laptop (the split screen).
- `launcher`: Invisible Canvas's side: is it running, start it (this Python, this module: never Chrome).
- `actions`: what a page holds now (its address, title, selected text, text): the seam for later AI features.
- `window`, `app`: the Qt window and its start (these alone import PySide6).
- `start_page`, `site_icons` (D101, D102): Astraa's start page and the sites' logos on it.

D102 (the user: "for now name it astraa"): the browser is called Astraa (`NAME`): its window and taskbar title, the
start page, the home screen's tile. Its data folder keeps its D100 name (`paths.home()`): Personal's sign-ins stay.
"""

NAME = "Astraa"
