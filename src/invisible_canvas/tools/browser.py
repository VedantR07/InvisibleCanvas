"""`browser` (brain.md D100): Invisible Canvas's own browser (Chromium through Qt WebEngine), on the laptop's screen.
The home screen's BROWSER tile starts it the same way; it never starts the laptop's Chrome or Edge."""

from __future__ import annotations

import argparse

from ..browser import paths


def add_parser(subparsers) -> None:
    p = subparsers.add_parser("browser", help="Invisible Canvas's own browser: Personal or Guest, full screen or the "
                                              "laptop's left half (D100)")
    p.add_argument("--profile", choices=paths.PROFILES,
                   help="personal (kept on this laptop) or guest (erased when it closes); default: its setting")
    p.add_argument("--layout", choices=("full", "window", "split"), default="full",
                   help="full screen (default), a window, or the laptop's left half beside Invisible Canvas")
    p.add_argument("--url", help="also open this address (or search for it) in a new tab")
    p.add_argument("--display", help="projector override (the browser keeps off it): EDID name/id or GDI name")
    p.add_argument("--seconds", type=float, default=0.0, help=argparse.SUPPRESS)     # tests: close after this
    p.set_defaults(func=run)


def run(config, args) -> int:
    try:
        from ..browser import app
    except ImportError as e:                             # PySide6 (Qt WebEngine) not installed
        print(f"the browser needs PySide6 (pip install -e .[browser]): {e}")
        return 2
    return app.run(config, args)
