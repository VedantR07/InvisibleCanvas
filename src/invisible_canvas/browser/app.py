"""The built-in browser's program (D100): one profile, one window, on the laptop's screen.

`run(config, args)`: the profile (`--profile`, else the browser's setting "starts in"), the window in Invisible
Canvas's theme (Settings, D96), placed on the laptop's display (`--layout`), then Qt's loop. When the window closes,
its pages go first and the profile after (Qt WebEngine's order; Personal's cookies are written then); Guest's
off-the-record profile ends with the program: nothing of it is left.
"""

from __future__ import annotations

import os
import sys

from ..display import monitors, windows
from . import paths, store, urls

LAYOUTS = ("full", "window", "split")
SETTLE_S = 1.5                     # after the profile is deleted: Chromium writes Personal's cookies then
EXIT_GRACE_S = 6.0                 # Qt's own shutdown, at most this long (`end_watch`)
_quiet = None


def placement_for(config):
    from .window import Placement
    try:
        displays = monitors.list_displays(with_modes=False)
    except OSError:
        return Placement()
    try:
        projector, _rule = monitors.select_projector(displays, config.projector.match)
    except monitors.ProjectorNotFound:
        projector = None
    return Placement(windows.laptop_display(displays, projector), projector)


def theme_for(config) -> str:
    try:
        from ..settings import store as ic_settings
        return ic_settings.load(ic_settings.path_for(config.root)).theme
    except Exception:                                    # never a reason not to open the browser
        return "light"


def run(config, args) -> int:
    from PySide6 import QtCore, QtWidgets

    from .window import BrowserWindow, make_profile, register_schemes

    QtCore.QCoreApplication.setOrganizationName("InvisibleCanvas")
    QtCore.QCoreApplication.setApplicationName("Browser")
    settings = store.BrowserSettings.load(paths.settings_file())
    profile_name = getattr(args, "profile", None) or settings.start_profile
    register_schemes()                                   # D101: ic://start, before Qt starts
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([sys.argv[0]])
    profile = make_profile(profile_name, app)
    from .voice_search import from_config as voice_for
    window = BrowserWindow(profile_name, profile, settings, theme=theme_for(config), placement=placement_for(config),
                           fetch_icons=lambda url: True, ic_root=config.root,      # D102: logos, the wallpaper
                           voice=voice_for(config))                                 # D103: the mic
    if getattr(args, "url", None):
        url = urls.to_url(args.url, settings.search_engine)
        if url:
            window.new_tab(url)
    layout = getattr(args, "layout", None) or "full"
    window.set_layout(layout if layout in LAYOUTS else "full")
    print(f"browser: {paths.LABELS[profile_name]} profile, {layout}; data: "
          f"{paths.profile_dir(profile_name) or 'none (Guest: in memory, erased on close)'}", flush=True)
    seconds = getattr(args, "seconds", None)
    if seconds:
        QtCore.QTimer.singleShot(int(seconds * 1000), window.close)
    code = app.exec()
    close_down(window, profile)
    print("browser: closed", flush=True)
    end_watch()
    return int(code)


def end_watch(grace_s: float = EXIT_GRACE_S) -> None:
    """Live 2026-11-18: after Google's sign-in page (Guest and Personal, offscreen and on the screen; not after a
    local page or Wikipedia), Qt WebEngine's own shutdown (QApplication's) never ended: 90 s and more, the program
    left running with no window. Everything is saved by then (`close_down`: the pages and the profile deleted, and
    Personal's cookies written in its settle time), so a watchdog ends the program if Qt's shutdown takes longer than
    `grace_s`. faulthandler's: its own
    native thread, which needs no Python lock (Qt holds it while it hangs); its report goes nowhere."""
    import faulthandler
    global _quiet
    _quiet = _quiet or open(os.devnull, "w")
    faulthandler.dump_traceback_later(grace_s, exit=True, file=_quiet)


def close_down(window, profile, settle_s: float = SETTLE_S) -> None:
    """The pages first, then the window, then the profile (Qt WebEngine's order); then `settle_s` of Qt's events:
    Chromium writes Personal's cookies to its folder in that time (live 2026-11-18: a program ended at once after the
    profile's deletion had lost the cookies set just before; ended 1 s later, it had them all). Guest's
    off-the-record profile is simply gone."""
    import time

    from PySide6 import QtCore

    def flush():
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        QtCore.QCoreApplication.processEvents()

    window.release_pages()
    flush()
    window.deleteLater()
    flush()
    profile.deleteLater()
    flush()
    end = time.monotonic() + settle_s
    while time.monotonic() < end:
        QtCore.QCoreApplication.processEvents()
        time.sleep(0.01)
