"""The built-in browser's window (brain.md D100): Chromium (Qt WebEngine) with large, touch-sized controls in
Invisible Canvas's look (D95 white and ink blue; D96 dark when Settings says so).

- The bar: BACK, FORWARD, RELOAD (STOP while loading), HOME, the address bar (a lock for HTTPS, "Not secure" for
  http), the star (bookmark this page), BOOKMARKS, HISTORY, the profile (PERSONAL / GUEST, switched there), SPLIT
  (the laptop's left half, Invisible Canvas on the right), FULL SCREEN, SETTINGS, CLOSE. Tabs below it: large, each
  with its own close button; + opens one. The usual keys work too (Ctrl+T, Ctrl+W, Ctrl+L, Alt+Left, F5, F11...).
- One profile per window and per program (`app`): Personal keeps its sign-ins, cookies, bookmarks, history and the
  open tabs on this laptop; Guest keeps nothing (an off-the-record profile; its lists in memory). Switching starts
  the other profile's window and closes this one: the two never share a program, a page or a list.
- Safety: a site's camera, microphone, screen, location, notifications, clipboard and fonts are refused (the camera
  is Invisible Canvas's own); an invalid certificate is never accepted; popups only from a click; downloads asked
  for one by one, programs and scripts refused (`BLOCKED_DOWNLOADS`); no password is ever saved (Qt WebEngine has no
  password store; nothing here keeps what is typed in a page).
- Placement: on the laptop's display only (`Placement`), never the projector's: full screen, a window, or the left
  half (`windows.place`, the same as D98's measured split). The words to and from Invisible Canvas: `link`.
- Later AI features start from `page_snapshot` (`actions`); none exists yet.
- D102: called Astraa (its mark as the window's icon); the start page's logos (kept from the pages opened, else
  fetched once from the site, `site_icons`; put into the page, and into open start pages when one comes later) and
  its wallpaper (Settings' "Astraa" section, read again for every new start page).
"""

from __future__ import annotations

import base64
import hashlib
import json
import time
from pathlib import Path
from urllib.parse import parse_qs

import shiboken6
from PySide6 import QtCore, QtGui, QtSvg, QtWidgets
from PySide6.QtCore import QPoint, QPointF, Qt, QTimer, QUrl
from PySide6.QtWebEngineCore import (QWebEngineDownloadRequest, QWebEnginePage, QWebEnginePermission,
                                     QWebEngineProfile, QWebEngineProfileBuilder, QWebEngineScript,
                                     QWebEngineSettings, QWebEngineUrlRequestJob, QWebEngineUrlScheme,
                                     QWebEngineUrlSchemeHandler)
from PySide6.QtWebEngineWidgets import QWebEngineView

from .. import style
from ..display import windows
from . import actions, launcher, link, paths, site_icons, start_page, store, urls

ICON_FONT = "Segoe Fluent Icons"
ICONS = {
    "back": "", "forward": "", "reload": "", "stop": "", "home": "", "add": "",
    "star": "", "starred": "", "bookmarks": "", "history": "", "settings": "",
    "full": "", "unfull": "", "personal": "", "guest": "", "lock": "",
    "warning": "", "globe": "", "split": "", "close": "", "x": "",
    "delete": "", "search": "", "more": "",
}
ICONS["mic"] = ""           # D103: voice search (Segoe's microphone)
VOICE_POLL_MS = 100
VOICE_PRELOAD_MS = 15000           # the speech model loaded this long after the start, in the background
VOICE_SAYS = {"loading": "Getting the mic ready...", "listening": "Listening... say what to search for",
              "hearing": "Listening...", "writing": "Got it..."}
BLOCKED_DOWNLOADS = {
    ".exe", ".msi", ".msix", ".msixbundle", ".appx", ".appxbundle", ".bat", ".cmd", ".com", ".scr", ".pif", ".cpl",
    ".ps1", ".psm1", ".psd1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".hta", ".lnk", ".url", ".reg",
    ".jar", ".dll", ".sys", ".inf", ".msc", ".application", ".gadget", ".iso", ".img", ".vhd", ".vhdx",
}
PERMISSION_NAMES = {
    "MediaAudioCapture": "the microphone", "MediaVideoCapture": "the camera",
    "MediaAudioVideoCapture": "the camera and microphone", "DesktopVideoCapture": "the screen",
    "DesktopAudioVideoCapture": "the screen and sound", "Geolocation": "the location",
    "Notifications": "notifications", "ClipboardReadWrite": "the clipboard", "LocalFontsAccess": "the fonts",
    "MouseLock": "the mouse pointer",
}
COMPACT_BELOW = 1100              # logical px: narrower (the split's half: 853), the bar folds BOOKMARKS, HISTORY,
                                  # SETTINGS and HOME into MORE, so the address bar keeps its room (live 2026-11-18)
WALL_POLL_MS = 250                 # D101: on the wall, how often the page is asked whether a text box is typed in
STATE_EVERY_S = 2.0                # ... and the state sent again even when nothing changed
TEXT_MAX = 500                     # characters typed in one message
# The user: "add a clipboard in the keyboard when we type in Astraa so the copied texts would be there": the texts
# copied on the laptop (any program: Astraa, Document Studio's Copy, ...) while Astraa runs, the latest first, in
# memory only (never on disk; gone when Astraa closes), for the wall keyboard's Copied row. What a password manager
# marks "not for clipboard history" (Windows' own flags, as Win+V honours them) is never kept.
CLIPS_MAX = 5
CLIP_SENT = 240                    # characters of each sent to the wall (the link's message is at most 8 KB)
CLIP_PRIVATE = ("ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory",
                "Clipboard Viewer Ignore")
PICTURE_SIZE = (1920, 1200)        # D102: a landscape or picture behind the start page (covers the laptop, 16:10)
KEYS = {                           # D101: the wall keyboard's keys that are not text
    "enter": (Qt.Key.Key_Return, "\r"), "backspace": (Qt.Key.Key_Backspace, ""), "tab": (Qt.Key.Key_Tab, "\t"),
    "escape": (Qt.Key.Key_Escape, ""), "left": (Qt.Key.Key_Left, ""), "right": (Qt.Key.Key_Right, ""),
    "up": (Qt.Key.Key_Up, ""), "down": (Qt.Key.Key_Down, ""), "delete": (Qt.Key.Key_Delete, ""),
    "home": (Qt.Key.Key_Home, ""), "end": (Qt.Key.Key_End, ""),
}
# D101: what is typed in now (the page's own focus, through open shadow roots): '' | 'text' | 'password'
EDITING_JS = """(function () {
  var e = document.activeElement;
  while (e && e.shadowRoot && e.shadowRoot.activeElement) { e = e.shadowRoot.activeElement; }
  if (!e) { return ''; }
  var t = (e.tagName || '').toLowerCase();
  if (e.isContentEditable || t === 'textarea') { return 'text'; }
  if (t === 'input') {
    var ty = (e.type || 'text').toLowerCase();
    if (ty === 'password') { return 'password'; }
    return ['text', 'search', 'email', 'url', 'tel', 'number', ''].indexOf(ty) >= 0 ? 'text' : '';
  }
  return '';
})()"""
# D101: the content under the hand moved by dy CSS px (the nearest scrollable box, else the page), at once
SCROLL_JS = """(function (x, y, dy) {
  var el = document.elementFromPoint(x, y);
  while (el && el !== document.body && el !== document.documentElement) {
    var s = getComputedStyle(el);
    if (/(auto|scroll|overlay)/.test(s.overflowY) && el.scrollHeight > el.clientHeight + 1) {
      var b = el.scrollTop;
      el.scrollBy({top: dy, behavior: 'instant'});
      if (el.scrollTop !== b) { return 'box'; }
    }
    el = el.parentElement;
  }
  var before = window.scrollY;
  window.scrollBy({top: dy, behavior: 'instant'});
  return window.scrollY !== before ? 'page' : 'none';
})(%f, %f, %f)"""
SESSION_SAVE_MS = 1200             # the open tabs saved this long after a change (Personal)
LINK_POLL_MS = 150
TOAST_MS = 4500


def hex_of(bgr) -> str:
    b, g, r = bgr
    return f"#{r:02x}{g:02x}{b:02x}"


def stylesheet(theme: str) -> str:
    """D101 (the user's choice "Familiar, refined"): the tabs on top as in Chrome and Edge, the selected one joined to
    one clean white bar under them; soft greys, the ink blue only where something is in use or has the focus."""
    p = style.palette(theme)
    c = {k: hex_of(getattr(p, k)) for k in ("bg", "surface", "surface_2", "edge", "text", "muted", "off", "accent",
                                            "accent_tint", "on_accent", "toast")}
    return """
QMainWindow, QWidget#central {{ background: {bg}; }}
QWidget {{ font-family: "Segoe UI"; font-size: 14px; color: {text}; }}
QFrame#tabrow {{ background: {bg}; }}
QTabBar#tabs {{ background: transparent; }}
QTabBar#tabs::tab {{ font-size: 14px; color: {muted}; background: transparent; min-width: 150px; max-width: 240px;
                    min-height: 38px; padding: 0 2px 0 14px; margin: 0 1px; border-top-left-radius: 10px;
                    border-top-right-radius: 10px; }}
QTabBar#tabs::tab:selected {{ background: {surface}; color: {text}; }}
QTabBar#tabs::tab:hover:!selected {{ background: {surface_2}; }}
QTabBar#tabs QToolButton {{ background: {bg}; min-width: 28px; min-height: 28px; max-height: 28px; font-size: 12px; }}
QFrame#bar {{ background: {surface}; border-bottom: 1px solid {edge}; }}
QToolButton {{ font-family: "{icon}"; font-size: 17px; color: {text}; background: transparent; border: none;
              border-radius: 10px; min-width: 42px; min-height: 42px; max-height: 42px; }}
QToolButton:hover {{ background: {surface_2}; }}
QToolButton:pressed, QToolButton:checked {{ background: {accent_tint}; color: {accent}; }}
QToolButton:disabled {{ color: {off}; }}
QToolButton#newtab {{ font-size: 14px; min-width: 34px; min-height: 34px; max-height: 34px; border-radius: 17px; }}
QToolButton#tabclose {{ font-size: 10px; min-width: 24px; min-height: 24px; max-height: 24px; border-radius: 12px; }}
QToolButton#profile {{ font-family: "Segoe UI Semibold"; font-size: 14px; padding: 0 14px; border: 1px solid {edge};
                      border-radius: 21px; }}
QToolButton#profile[guest="true"] {{ background: {text}; color: {surface}; border-color: {text}; }}
QToolButton::menu-indicator {{ image: none; width: 0; }}
QLineEdit#address {{ font-size: 15px; background: {surface_2}; border: 1px solid transparent; border-radius: 21px;
                    padding: 0 16px 0 42px; min-height: 40px; selection-background-color: {accent_tint};
                    selection-color: {text}; }}
QLineEdit#address:hover {{ border-color: {edge}; }}
QLineEdit#address:focus {{ border: 2px solid {accent}; background: {surface}; padding-left: 41px; }}
QLabel#secure {{ font-family: "{icon}"; font-size: 14px; color: {muted}; background: transparent; }}
QLabel#secure[state="insecure"] {{ color: #b3261e; }}
QStackedWidget#pages {{ background: {surface}; }}
QProgressBar#loading {{ background: {surface}; border: none; max-height: 2px; }}
QProgressBar#loading::chunk {{ background: {accent}; }}
QFrame#panel {{ background: {surface}; border-left: 1px solid {edge}; }}
QLabel#panelTitle {{ font-family: "Segoe UI Semibold"; font-size: 18px; }}
QLabel#hint {{ color: {muted}; font-size: 13px; }}
QListWidget {{ background: {surface}; border: none; font-size: 15px; outline: none; }}
QListWidget::item {{ min-height: 54px; padding: 4px 12px; border-radius: 10px; }}
QListWidget::item:hover {{ background: {surface_2}; }}
QListWidget::item:selected {{ background: {accent_tint}; color: {text}; }}
QPushButton {{ font-family: "Segoe UI Semibold"; font-size: 14px; color: {text}; background: {surface};
              border: 1px solid {edge}; border-radius: 10px; min-height: 42px; padding: 0 18px; }}
QPushButton:hover {{ background: {surface_2}; }}
QPushButton#primary {{ background: {accent}; color: {on_accent}; border-color: {accent}; }}
QComboBox, QLineEdit {{ font-size: 15px; background: {surface}; border: 1px solid {edge}; border-radius: 10px;
                       min-height: 42px; padding: 0 12px; }}
QComboBox:focus, QLineEdit:focus {{ border: 2px solid {accent}; }}
QComboBox QAbstractItemView {{ font-size: 15px; background: {surface}; selection-background-color: {accent_tint};
                              selection-color: {text}; }}
QLabel#toast {{ background: {toast}; color: {toast_text}; border-radius: 12px; padding: 11px 20px;
               font-family: "Segoe UI Semibold"; font-size: 15px; }}
QMenu {{ background: {surface}; border: 1px solid {edge}; border-radius: 10px; padding: 6px; font-size: 14px; }}
QMenu::item {{ padding: 9px 28px 9px 18px; border-radius: 8px; }}
QMenu::item:selected {{ background: {surface_2}; }}
QMenu::separator {{ height: 1px; background: {edge}; margin: 6px 10px; }}
QMessageBox QLabel {{ font-size: 15px; }}
""".format(icon=ICON_FONT, toast_text=c["surface"] if theme == "dark" else "#ffffff", **c)


def register_schemes() -> None:
    """D101: Invisible Canvas's own scheme for the start page (`ic://start`), registered once, before Qt starts.
    A local scheme: web pages cannot open or frame it."""
    if not QWebEngineUrlScheme.schemeByName(b"ic").name().isEmpty():
        return
    scheme = QWebEngineUrlScheme(b"ic")
    scheme.setSyntax(QWebEngineUrlScheme.Syntax.Host)
    scheme.setFlags(QWebEngineUrlScheme.Flag.SecureScheme | QWebEngineUrlScheme.Flag.LocalScheme)
    QWebEngineUrlScheme.registerScheme(scheme)


def data_url(mime: bytes, data: bytes) -> str:
    """D102: a picture inside the start page (a local page may not load another local address)."""
    return f"data:{mime.decode()};base64,{base64.b64encode(data).decode()}"


def reply(job: QWebEngineUrlRequestJob, mime: bytes, data: bytes) -> None:
    buf = QtCore.QBuffer(job)
    buf.setData(QtCore.QByteArray(data))
    buf.open(QtCore.QIODevice.OpenModeFlag.ReadOnly)
    job.reply(mime, buf)


class StartPages(QWebEngineUrlSchemeHandler):
    """`ic://start`: the start page (built for this profile now; D102: its logos and picture inside it);
    `ic://go?q=...`: its search box, turned into an address or a search (`urls.to_url`) and opened."""

    def __init__(self, browser: BrowserWindow):
        super().__init__(browser)
        self._browser = browser

    def requestStarted(self, job: QWebEngineUrlRequestJob) -> None:
        url = job.requestUrl()
        if url.host() == "start":
            reply(job, b"text/html", self._browser.start_html().encode("utf-8"))
        elif url.host() == "go":
            q = parse_qs(url.query(QUrl.ComponentFormattingOption.FullyEncoded)).get("q", [""])[0]
            target = urls.to_url(q, self._browser.settings.search_engine)
            job.redirect(QUrl(target if urls.security(target) in ("secure", "insecure") else start_page.START_URL))
        else:
            job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)


class Tabs(QtCore.QObject):
    """D101: the tab bar on its own row on top (as Chrome and Edge), the pages in a stack under the bar; the
    QTabWidget calls the window used before (addTab, widget, indexOf, ...) kept."""

    currentChanged = QtCore.Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.bar = QtWidgets.QTabBar(objectName="tabs")
        self.bar.setDocumentMode(True)
        self.bar.setMovable(True)
        self.bar.setExpanding(False)
        self.bar.setDrawBase(False)
        self.bar.setElideMode(Qt.TextElideMode.ElideRight)
        self.bar.setUsesScrollButtons(True)
        self.bar.setSizePolicy(QtWidgets.QSizePolicy.Policy.Preferred, QtWidgets.QSizePolicy.Policy.Fixed)
        self.stack = QtWidgets.QStackedWidget(objectName="pages")
        self.bar.currentChanged.connect(self._changed)
        self.bar.tabMoved.connect(self._moved)

    def _changed(self, index: int) -> None:
        if 0 <= index < self.stack.count():
            self.stack.setCurrentIndex(index)
        self.currentChanged.emit(index)

    def _moved(self, a: int, b: int) -> None:
        w = self.stack.widget(a)
        self.stack.removeWidget(w)
        self.stack.insertWidget(b, w)
        self.stack.setCurrentIndex(self.bar.currentIndex())

    def tabBar(self) -> QtWidgets.QTabBar:
        return self.bar

    def addTab(self, widget, text: str) -> int:
        self.stack.addWidget(widget)
        return self.bar.addTab(text)

    def removeTab(self, index: int) -> None:
        self.stack.removeWidget(self.stack.widget(index))
        self.bar.removeTab(index)
        if self.bar.currentIndex() >= 0:
            self.stack.setCurrentIndex(self.bar.currentIndex())

    def widget(self, index: int):
        return self.stack.widget(index)

    def indexOf(self, widget) -> int:
        return self.stack.indexOf(widget)

    def count(self) -> int:
        return self.bar.count()

    def currentIndex(self) -> int:
        return self.bar.currentIndex()

    def setCurrentIndex(self, index: int) -> None:
        self.bar.setCurrentIndex(index)

    def currentWidget(self):
        index = self.bar.currentIndex()
        return self.stack.widget(index) if index >= 0 else None

    def setTabText(self, index: int, text: str) -> None:
        self.bar.setTabText(index, text)

    def setTabToolTip(self, index: int, text: str) -> None:
        self.bar.setTabToolTip(index, text)

    def setTabIcon(self, index: int, icon) -> None:
        self.bar.setTabIcon(index, icon)


def wrappable(path) -> str:
    """A folder's path that a label can wrap (a zero-width space after each backslash)."""
    return str(path).replace(chr(92), chr(92) + chr(0x200B))


def list_widget() -> QtWidgets.QListWidget:
    w = QtWidgets.QListWidget()
    w.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    w.setTextElideMode(Qt.TextElideMode.ElideRight)
    w.setWordWrap(False)
    return w


def make_profile(profile_name: str, parent) -> QWebEngineProfile:
    """Personal: Chromium's storage in its own folder (cookies kept, session cookies too: sign-ins survive a
    restart); Guest: off the record (nothing written)."""
    folder = paths.profile_dir(profile_name)
    if folder is None:
        profile = QWebEngineProfileBuilder.createOffTheRecordProfile(parent)
    else:
        builder = QWebEngineProfileBuilder()
        builder.setPersistentStoragePath(str(folder / "Storage"))
        builder.setCachePath(str(folder / "Cache"))
        builder.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        builder.setPersistentPermissionsPolicy(QWebEngineProfile.PersistentPermissionsPolicy.AskEveryTime)
        profile = builder.createProfile("Personal", parent)
    profile.setPersistentPermissionsPolicy(QWebEngineProfile.PersistentPermissionsPolicy.AskEveryTime)
    profile.setDownloadPath(str(paths.downloads_dir()))
    profile.setSpellCheckEnabled(False)
    profile.setPushServiceEnabled(False)
    a, s = QWebEngineSettings.WebAttribute, profile.settings()
    for attribute, on in ((a.FullScreenSupportEnabled, True), (a.PdfViewerEnabled, True),
                          (a.ScrollAnimatorEnabled, True), (a.JavascriptCanOpenWindows, False),
                          (a.LocalContentCanAccessRemoteUrls, False), (a.LocalContentCanAccessFileUrls, False),
                          (a.AllowRunningInsecureContent, False), (a.AllowGeolocationOnInsecureOrigins, False),
                          (a.DnsPrefetchEnabled, False), (a.TouchIconsEnabled, True)):    # D102: large logos
        s.setAttribute(attribute, on)
    return profile


# -- D102: logos and the mark --------------------------------------------------------------------------------------

def _png(img: QtGui.QImage) -> tuple[bytes, int] | None:
    if img.isNull() or min(img.width(), img.height()) < 8:
        return None
    if max(img.width(), img.height()) > site_icons.SIZE:
        img = img.scaled(site_icons.SIZE, site_icons.SIZE, Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    buf = QtCore.QBuffer()
    buf.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data()), max(img.width(), img.height())


def decode_icon(data: bytes) -> tuple[bytes, int] | None:
    """A site's icon file (ICO with several sizes, PNG, JPEG, GIF, WebP, SVG) -> its largest picture as PNG, at most
    `site_icons.SIZE` px; None when Qt cannot read it. Safe on the fetcher's threads (QImage is)."""
    buf = QtCore.QBuffer()
    buf.setData(QtCore.QByteArray(data))
    buf.open(QtCore.QIODevice.OpenModeFlag.ReadOnly)
    reader = QtGui.QImageReader(buf)
    reader.setDecideFormatFromContent(True)
    if bytes(reader.format().data()).lower().startswith(b"svg"):
        reader.setScaledSize(QtCore.QSize(site_icons.SIZE, site_icons.SIZE))
    best = None
    for i in range(min(max(reader.imageCount(), 1), 12)):    # an ICO's sizes (live: Google's, 16 and 32 px)
        if i and not reader.jumpToImage(i):
            break
        img = reader.read()
        if not img.isNull() and (best is None or img.width() * img.height() > best.width() * best.height()):
            best = img
    return _png(best) if best is not None else None


def icon_png(icon: QtGui.QIcon) -> tuple[bytes, int] | None:
    """The largest picture of a page's icon (Chromium's) as PNG."""
    if icon.isNull():
        return None
    sizes = icon.availableSizes()
    size = max(sizes, key=lambda s: s.width() * s.height()) if sizes else QtCore.QSize(64, 64)
    return _png(icon.pixmap(size).toImage())


def mark_icon() -> QtGui.QIcon:
    """Astraa's mark (the window's and the taskbar's icon)."""
    renderer = QtSvg.QSvgRenderer(QtCore.QByteArray(start_page.mark_svg().encode("utf-8")))
    icon = QtGui.QIcon()
    for px in (16, 24, 32, 48, 64, 128, 256):
        pix = QtGui.QPixmap(px, px)
        pix.fill(Qt.GlobalColor.transparent)
        p = QtGui.QPainter(pix)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        renderer.render(p)
        p.end()
        icon.addPixmap(pix)
    return icon


class _IconsDone(QtCore.QObject):
    """A fetch's end, from the fetcher's thread to the window's (a queued signal)."""
    done = QtCore.Signal(str, bool)


class Placement:
    """The laptop's display (never the projector's): its Qt screen, its work area (physical px) and the projector's
    rectangle, which no browser window may cover."""

    def __init__(self, laptop=None, projector=None):
        self.laptop, self.projector = laptop, projector

    def screen(self) -> QtGui.QScreen:
        app = QtWidgets.QApplication.instance()
        screens = app.screens()
        if self.laptop is not None:
            for s in screens:
                if (s.geometry().x(), s.geometry().y()) == (self.laptop.x, self.laptop.y):
                    return s
        not_projector = [s for s in screens if self.projector is None
                         or (s.geometry().x(), s.geometry().y()) != (self.projector.x, self.projector.y)]
        primary = app.primaryScreen()
        return primary if primary in not_projector or not not_projector else not_projector[0]

    def area(self):
        return windows.work_area(self.laptop) if self.laptop is not None else None

    def forbidden(self):
        p = self.projector
        return None if p is None else (p.x, p.y, p.width, p.height)


class Page(QWebEnginePage):
    def __init__(self, profile: QWebEngineProfile, browser: BrowserWindow, parent):
        super().__init__(profile, parent)
        self._browser = browser
        self.permissionRequested.connect(self._permission)
        self.certificateError.connect(self._certificate)
        self.fullScreenRequested.connect(browser._page_full_screen)

    def acceptNavigationRequest(self, url, kind, main_frame):
        """D101: the start page's search box (ic://go?q=...): its address or search opened instead (live 2026-11-18:
        a redirect from the ic:// scheme to a web address was not followed)."""
        if url.scheme() == "ic" and url.host() == "listen":     # D103: the start page's mic (not a web page's)
            if main_frame and self.url().scheme() == "ic":
                QTimer.singleShot(0, self._browser.voice_toggle)
            return False
        if url.scheme() == "ic" and url.host() == "go":
            if main_frame:
                q = parse_qs(url.query(QUrl.ComponentFormattingOption.FullyEncoded)).get("q", [""])[0]
                target = urls.to_url(q, self._browser.settings.search_engine)
                if urls.security(target) in ("secure", "insecure"):
                    QTimer.singleShot(0, lambda: self.setUrl(QUrl(target)))
            return False
        return super().acceptNavigationRequest(url, kind, main_frame)

    def createWindow(self, kind):                        # a link to a new tab (target=_blank, Ctrl / middle click)
        background = kind == QWebEnginePage.WebWindowType.WebBrowserBackgroundTab
        return self._browser.new_tab(None, background=background).page()

    def _permission(self, permission: QWebEnginePermission) -> None:
        name = getattr(permission.permissionType(), "name", str(permission.permissionType()))
        permission.deny()
        what = PERMISSION_NAMES.get(name, "a permission")
        host = permission.origin().host() or "A page"
        self._browser.blocked.append((host, name))
        self._browser.toast(f"{host} asked for {what}: refused" + (" (Invisible Canvas uses the camera)"
                                                                   if "Video" in name else ""))

    def _certificate(self, error) -> None:
        error.rejectCertificate()                         # never accepted (D100: SSL never turned off)
        host = error.url().host()
        self._browser.blocked.append((host, "certificate"))
        self._browser.toast(f"{host}: its security certificate is not valid, so it was not opened")


class Tab(QWebEngineView):
    def __init__(self, browser: BrowserWindow, profile: QWebEngineProfile):
        super().__init__()
        self.setPage(Page(profile, browser, self))
        self.page().setZoomFactor(browser.settings.zoom / 100)


class AddressBar(QtWidgets.QLineEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("address")
        self.setPlaceholderText("Search or type an address")
        self.secure = QtWidgets.QLabel(self)
        self.secure.setObjectName("secure")
        self.secure.setGeometry(14, 0, 24, 40)
        self.secure.setAlignment(Qt.AlignmentFlag.AlignCenter)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.secure.setGeometry(14, 0, 24, self.height())

    def mousePressEvent(self, e):
        first = not self.hasFocus()
        super().mousePressEvent(e)
        if first:
            self.selectAll()

    def show_url(self, url: str) -> None:
        if not (self.hasFocus() and self.isModified()):
            self.setText("" if url in ("about:blank", "") or url.startswith("ic:") else url)
            self.setCursorPosition(0)
        state = urls.security(url)
        self.secure.setText(ICONS["lock"] if state == "secure" else ICONS["warning"] if state == "insecure" else
                            ICONS["search"])
        self.secure.setToolTip({"secure": "Secure (HTTPS)", "insecure": "Not secure (http)"}.get(state, ""))
        self.secure.setProperty("state", state)
        self.secure.style().unpolish(self.secure)
        self.secure.style().polish(self.secure)


class BrowserWindow(QtWidgets.QMainWindow):
    def __init__(self, profile_name: str, profile: QWebEngineProfile, settings: store.BrowserSettings, *,
                 theme: str = "light", placement: Placement | None = None, listen: bool = True,
                 restore: bool = True, ask=None, starter=launcher.start, fetch_icons=None, ic_root=None, voice=None):
        """D102: `fetch_icons(url)`: which sites a tile without a logo may ask for it (None: none; the program: every
        site, `app.run`); `ic_root`: Invisible Canvas's folder (its Settings: the start page's wallpaper, the user's
        pictures); None: the default wallpaper. D103: `voice`: the mic (`voice_search.VoiceSearch`; None: no mic)."""
        super().__init__()
        self.profile_name, self.profile, self.settings, self.theme = profile_name, profile, settings, theme
        self.voice = voice
        self.voice_state, self.voice_heard = "", ""
        self._voice_timer = QTimer(self, interval=VOICE_POLL_MS, timeout=self._voice_tick)
        if voice is not None:                            # the speech model ready before the first press
            QTimer.singleShot(VOICE_PRELOAD_MS, voice.preload)
        self.ic_root = ic_root
        folder = paths.profile_dir(profile_name)
        self.icons = site_icons.IconStore(folder / "icons" if folder is not None else None)   # Guest: memory
        self.fetcher = (site_icons.Fetcher(self.icons, decode_icon, profile.httpUserAgent(), allow=fetch_icons)
                        if fetch_icons is not None else None)
        self._icons_done = _IconsDone(self)
        self._icons_done.done.connect(self._icon_fetched, Qt.ConnectionType.QueuedConnection)
        self.pictures: dict[str, tuple[str, bool]] = {}      # the start page's pictures (a data: address, dark)
        self.placement = placement or Placement()
        self.bookmarks, self.history, self.session = store.for_profile(profile_name)
        self.layout_name = "window"
        self.blocked: list[tuple[str, str]] = []         # what pages asked for and did not get (shown, and tested)
        self.downloads: list[tuple[str, str]] = []       # (file name, what happened)
        self._ask = ask or self._ask_dialog              # a question to the user (the tests answer it)
        self._start = starter
        self._page_full = False
        self._closing = False
        self.wall: tuple[int, int] | None = None        # D101: on the wall: the page alone, this size
        self._before_wall = "full"
        self._editing = ""
        self.clips: list[str] = []                       # the texts copied on the laptop, the latest first
        QtGui.QGuiApplication.clipboard().dataChanged.connect(self._clip_changed)
        self._state_sent, self._state_at = "", 0.0
        self._switching = False                          # closing for the other profile: the split stays
        self.setWindowTitle(launcher.APP_TITLE)
        self.setStyleSheet(stylesheet(theme))
        self.setWindowIcon(mark_icon())                      # D102: Astraa's mark
        self.setMinimumSize(560, 420)
        self._start_pages = StartPages(self)                 # D101: the start page (ic://start)
        self.profile.installUrlSchemeHandler(b"ic", self._start_pages)
        self._build()
        self.profile.downloadRequested.connect(self._download)
        self._save_timer = QTimer(self, singleShot=True, interval=SESSION_SAVE_MS, timeout=self.save_session)
        self.listener = link.Listener(link.browser_port(), token=link.new_token()) if listen else None
        self._wall_timer = QTimer(self, interval=WALL_POLL_MS, timeout=self._wall_tick)
        if self.listener is not None:
            self._link_timer = QTimer(self, interval=LINK_POLL_MS, timeout=self._poll_link)
            self._link_timer.start()
        tabs, active = self.session.load() if restore else ([], 0)
        for url in tabs:
            self.new_tab(url, background=True)
        if not tabs:
            self.new_tab(self.settings.home_page)
        self.tabs.setCurrentIndex(active)
        self._sync()

    # -- building ------------------------------------------------------------------------------------------------

    def _glyph_icon(self, glyph: str) -> QtGui.QIcon:
        pix = QtGui.QPixmap(64, 64)
        pix.fill(Qt.GlobalColor.transparent)
        p = QtGui.QPainter(pix)
        p.setFont(QtGui.QFont(ICON_FONT, 34))
        p.setPen(QtGui.QColor(hex_of(style.palette(self.theme).accent)))
        p.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, glyph)
        p.end()
        return QtGui.QIcon(pix)

    def _button(self, icon: str, tip: str, slot, *, checkable=False, name=None) -> QtWidgets.QToolButton:
        b = QtWidgets.QToolButton()
        b.setText(ICONS[icon])
        b.setToolTip(tip)
        b.setAccessibleName(tip)
        b.setCheckable(checkable)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        if name:
            b.setObjectName(name)
        b.clicked.connect(slot)
        return b

    def _build(self) -> None:
        central = QtWidgets.QWidget(objectName="central")
        outer = QtWidgets.QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # D101: the tabs on their own row on top, + right after the last one
        self.tabs = Tabs(self)
        self.tabs.currentChanged.connect(lambda _i: (self._sync(), self._save_soon()))
        self.tabs.tabBar().tabMoved.connect(lambda *_: self._save_soon())
        tabrow = QtWidgets.QFrame(objectName="tabrow")
        trow = QtWidgets.QHBoxLayout(tabrow)
        trow.setContentsMargins(8, 6, 8, 0)
        trow.setSpacing(6)
        trow.addWidget(self.tabs.tabBar(), 0, Qt.AlignmentFlag.AlignBottom)
        self.new_tab_btn = self._button("add", "New tab (Ctrl+T)", self.new_start_tab, name="newtab")
        trow.addWidget(self.new_tab_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        trow.addStretch(1)
        self.tabrow = tabrow
        outer.addWidget(tabrow)

        # one bar under them
        bar = QtWidgets.QFrame(objectName="bar")
        row = QtWidgets.QHBoxLayout(bar)
        row.setContentsMargins(8, 6, 8, 6)
        row.setSpacing(2)
        self.back_btn = self._button("back", "Back (Alt+Left)", lambda: self.go(-1))
        self.forward_btn = self._button("forward", "Forward (Alt+Right)", lambda: self.go(1))
        self.reload_btn = self._button("reload", "Reload (F5)", self._reload_or_stop)
        self.home_btn = self._button("home", "Home page", self.go_home)
        self.address = AddressBar()
        self.address.setMinimumWidth(220)
        self.address.returnPressed.connect(lambda: self.navigate(self.address.text()))
        self.star_btn = self._button("star", "Bookmark this page (Ctrl+D)", self.toggle_bookmark)
        self.mic_btn = self._button("mic", "Search by voice: press, then say what to look for (Ctrl+M)",
                                    self.voice_toggle, checkable=True)       # D103
        self.mic_btn.setVisible(self.voice is not None)
        self.profile_btn = QtWidgets.QToolButton(objectName="profile")
        self.profile_btn.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        self.profile_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.profile_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        menu = QtWidgets.QMenu(self.profile_btn)
        for name, text in ((paths.PERSONAL, "Personal: kept on this laptop"),
                           (paths.GUEST, "Guest: erased when it closes")):
            act = menu.addAction(text)
            act.setCheckable(True)
            act.setChecked(name == self.profile_name)
            act.triggered.connect(lambda _=False, n=name: self.switch_profile(n))
        self.profile_btn.setMenu(menu)
        label = paths.LABELS[self.profile_name]
        self.profile_btn.setText(label)
        self.profile_btn.setToolTip(f"Profile: {label}. Choose Personal or Guest")
        self.profile_btn.setProperty("guest", self.profile_name == paths.GUEST)
        self.split_btn = self._button("split", "Split screen: Astraa on the left, Invisible Canvas on the right",
                                      self.toggle_split, checkable=True)
        self.full_btn = self._button("full", "Full screen (F11)", self.toggle_full_screen)
        self.close_btn = self._button("close", "Close Astraa", self.close)
        # the panels' buttons live in MORE (D101: one clean bar); kept for their checked state
        self.bookmarks_btn = self._button("bookmarks", "Bookmarks", lambda: self.show_panel("bookmarks"),
                                          checkable=True)
        self.history_btn = self._button("history", "History (Ctrl+H)", lambda: self.show_panel("history"),
                                        checkable=True)
        self.settings_btn = self._button("settings", "Settings", lambda: self.show_panel("settings"), checkable=True)
        for hidden in (self.bookmarks_btn, self.history_btn, self.settings_btn):
            hidden.setParent(bar)
            hidden.hide()
        self.more_btn = self._button("more", "Bookmarks, history, settings", lambda: None)
        self.more_btn.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        more = QtWidgets.QMenu(self.more_btn)
        more.addAction("New tab\tCtrl+T", self.new_start_tab)
        more.addAction("Home page", self.go_home)
        more.addSeparator()
        more.addAction("Bookmarks\tCtrl+Shift+O", lambda: self.show_panel("bookmarks"))
        more.addAction("History\tCtrl+H", lambda: self.show_panel("history"))
        more.addSeparator()
        more.addAction("Zoom in\tCtrl++", lambda: self._zoom_by(0.1))
        more.addAction("Zoom out\tCtrl+-", lambda: self._zoom_by(-0.1))
        more.addSeparator()
        more.addAction("Settings", lambda: self.show_panel("settings"))
        self.more_btn.setMenu(more)
        for w in (self.back_btn, self.forward_btn, self.reload_btn, self.home_btn):
            row.addWidget(w)
        row.addSpacing(6)
        row.addWidget(self.address, 1)
        row.addSpacing(4)
        row.addWidget(self.mic_btn)
        row.addWidget(self.star_btn)
        row.addSpacing(10)
        for w in (self.split_btn, self.full_btn):
            row.addWidget(w)
        row.addSpacing(8)
        row.addWidget(self.profile_btn)
        row.addSpacing(4)
        for w in (self.more_btn, self.close_btn):
            row.addWidget(w)
        self.bar = bar
        outer.addWidget(bar)
        self.loading = QtWidgets.QProgressBar(objectName="loading", textVisible=False)
        self.loading.setRange(0, 100)
        self.loading.setFixedHeight(2)
        self.loading.hide()
        outer.addWidget(self.loading)

        body = QtWidgets.QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self.tabs.stack, 1)
        self.panel = self._build_panel()
        self.panel.hide()
        body.addWidget(self.panel)
        outer.addLayout(body, 1)
        self.setCentralWidget(central)

        self.toast_label = QtWidgets.QLabel(central, objectName="toast")
        self.toast_label.setWordWrap(False)
        self.toast_label.hide()
        self._toast_timer = QTimer(self, singleShot=True, interval=TOAST_MS, timeout=self.toast_label.hide)
        self._shortcuts()

    def _build_panel(self) -> QtWidgets.QFrame:
        panel = QtWidgets.QFrame(objectName="panel")
        panel.setFixedWidth(440)
        v = QtWidgets.QVBoxLayout(panel)
        v.setContentsMargins(18, 14, 14, 18)
        v.setSpacing(10)
        head = QtWidgets.QHBoxLayout()
        self.panel_title = QtWidgets.QLabel(objectName="panelTitle")
        head.addWidget(self.panel_title, 1)
        head.addWidget(self._button("x", "Close", self.hide_panel))
        v.addLayout(head)
        self.panel_pages = QtWidgets.QStackedWidget()
        v.addWidget(self.panel_pages, 1)

        # bookmarks
        page = QtWidgets.QWidget()
        pv = QtWidgets.QVBoxLayout(page)
        pv.setContentsMargins(0, 0, 0, 0)
        self.bookmark_list = list_widget()
        self.bookmark_list.itemClicked.connect(self._open_item)
        pv.addWidget(self.bookmark_list, 1)
        remove = QtWidgets.QPushButton("Remove the selected bookmark")
        remove.clicked.connect(self._remove_bookmark)
        pv.addWidget(remove)
        self.bookmarks_hint = QtWidgets.QLabel(objectName="hint", wordWrap=True)
        pv.addWidget(self.bookmarks_hint)
        self.panel_pages.addWidget(page)

        # history
        page = QtWidgets.QWidget()
        pv = QtWidgets.QVBoxLayout(page)
        pv.setContentsMargins(0, 0, 0, 0)
        self.history_list = list_widget()
        self.history_list.itemClicked.connect(self._open_item)
        pv.addWidget(self.history_list, 1)
        clear = QtWidgets.QPushButton("Clear the history")
        clear.clicked.connect(self._clear_history)
        pv.addWidget(clear)
        self.history_hint = QtWidgets.QLabel(objectName="hint", wordWrap=True)
        pv.addWidget(self.history_hint)
        self.panel_pages.addWidget(page)

        # settings
        page = QtWidgets.QWidget()
        form = QtWidgets.QVBoxLayout(page)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(8)
        form.addWidget(QtWidgets.QLabel("Home page"))
        self.home_edit = QtWidgets.QLineEdit("" if self.settings.home_page == start_page.START_URL
                                             else self.settings.home_page)
        self.home_edit.setPlaceholderText("The start page")
        self.home_edit.editingFinished.connect(self._home_changed)
        form.addWidget(self.home_edit)
        use_this = QtWidgets.QPushButton("Use the page open now")
        use_this.clicked.connect(lambda: (self.home_edit.setText(
            "" if self.current().url().toString().startswith("ic:") else self.current().url().toString()),
            self._home_changed()))
        form.addWidget(use_this)
        form.addWidget(QtWidgets.QLabel("Search with"))
        self.engine_box = QtWidgets.QComboBox()
        self.engine_box.addItems(list(urls.SEARCH_ENGINES))
        self.engine_box.setCurrentText(self.settings.search_engine)
        self.engine_box.currentTextChanged.connect(self._engine_changed)
        form.addWidget(self.engine_box)
        form.addWidget(QtWidgets.QLabel("Page size (larger reads better on the wall)"))
        self.zoom_box = QtWidgets.QComboBox()
        self.zoom_box.addItems([f"{z} %" for z in store.ZOOMS])
        self.zoom_box.setCurrentText(f"{self.settings.zoom} %")
        self.zoom_box.currentTextChanged.connect(self._zoom_changed)
        form.addWidget(self.zoom_box)
        form.addWidget(QtWidgets.QLabel("Astraa starts in"))
        self.start_box = QtWidgets.QComboBox()
        self.start_box.addItems([paths.LABELS[p] for p in paths.PROFILES])
        self.start_box.setCurrentText(paths.LABELS[self.settings.start_profile])
        self.start_box.currentTextChanged.connect(self._start_changed)
        form.addWidget(self.start_box)
        if self.profile_name == paths.PERSONAL:
            clear_data = QtWidgets.QPushButton("Sign out of every site (clear cookies)")
            clear_data.clicked.connect(self._clear_cookies)
            form.addSpacing(6)
            form.addWidget(clear_data)
        about = QtWidgets.QLabel(objectName="hint", wordWrap=True)
        folder = paths.profile_dir(paths.PERSONAL) if self.profile_name == paths.PERSONAL else None
        about.setText(
            (f"Personal keeps its sign-ins, bookmarks, history and tabs in {wrappable(folder)}. " if folder else
             "Guest keeps nothing: its pages, cookies and history are erased when it closes. ")
            + f"Downloads are asked for and saved in {wrappable(paths.downloads_dir())}; programs and scripts are "
            "refused. "
            "Passwords are never saved by this browser. A site's camera, microphone and location are refused.")
        form.addSpacing(6)
        form.addWidget(about)
        form.addStretch(1)
        self.panel_pages.addWidget(page)
        return panel

    def _shortcuts(self) -> None:
        def key(seq, slot):
            QtGui.QShortcut(QtGui.QKeySequence(seq), self, activated=slot)

        key("Ctrl+T", self.new_start_tab)
        key("Ctrl+W", lambda: self.close_tab(self.tabs.currentIndex()))
        key("Ctrl+Tab", lambda: self.tabs.setCurrentIndex((self.tabs.currentIndex() + 1) % self.tabs.count()))
        key("Ctrl+Shift+Tab", lambda: self.tabs.setCurrentIndex((self.tabs.currentIndex() - 1) % self.tabs.count()))
        key("Ctrl+L", self._focus_address)
        key("F6", self._focus_address)
        key("Alt+Left", lambda: self.go(-1))
        key("Alt+Right", lambda: self.go(1))
        key("F5", lambda: self.current().reload())
        key("Ctrl+R", lambda: self.current().reload())
        key("Alt+Home", self.go_home)
        key("Ctrl+D", self.toggle_bookmark)
        key("Ctrl+M", self.voice_toggle)                 # D103: the mic
        key("Ctrl+H", lambda: self.show_panel("history"))
        key("Ctrl+Shift+O", lambda: self.show_panel("bookmarks"))
        key("F11", self.toggle_full_screen)
        key("Ctrl+=", lambda: self._zoom_by(0.1))
        key("Ctrl++", lambda: self._zoom_by(0.1))
        key("Ctrl+-", lambda: self._zoom_by(-0.1))
        key("Ctrl+0", lambda: self.current().page().setZoomFactor(self.settings.zoom / 100))
        key("Escape", self._escape)

    # -- tabs ----------------------------------------------------------------------------------------------------

    def current(self) -> Tab:
        return self.tabs.currentWidget()

    def views(self) -> list[Tab]:
        return [self.tabs.widget(i) for i in range(self.tabs.count())]

    def new_tab(self, url: str | None = None, *, background: bool = False) -> Tab:
        tab = Tab(self, self.profile)
        tab.titleChanged.connect(lambda title, t=tab: self._titled(t, title))
        tab.urlChanged.connect(lambda _u, t=tab: (self._sync() if t is self.current() else None, self._save_soon()))
        tab.iconChanged.connect(lambda icon, t=tab: (self._set_tab_icon(t, icon), self._keep_icon(t, icon)))
        tab.loadStarted.connect(lambda t=tab: self._loading(t, 0))
        tab.loadProgress.connect(lambda n, t=tab: self._loading(t, n))
        tab.loadFinished.connect(lambda ok, t=tab: self._loaded(t, ok))
        tab.page().renderProcessTerminated.connect(
            lambda *_: self.toast("This page stopped working: press Reload"))
        index = self.tabs.addTab(tab, "New tab")
        close = self._button("x", "Close this tab (Ctrl+W)", lambda _=False, t=tab: self.close_tab(self.tabs.indexOf(t)),
                             name="tabclose")
        self.tabs.tabBar().setTabButton(index, QtWidgets.QTabBar.ButtonPosition.RightSide, close)
        if url:
            tab.setUrl(QUrl(url))
        if not background:
            self.tabs.setCurrentIndex(index)
        self._save_soon()
        return tab

    def new_start_tab(self) -> Tab:
        """D101: a new tab opens on the start page (the search box and the tiles), as in Chrome and Edge."""
        tab = self.new_tab(start_page.START_URL)
        if self.wall is None:
            self.address.setFocus()
        return tab

    def start_html(self) -> str:
        tile_list = start_page.tiles(self.bookmarks.items(), self.history.items())
        logos = {}
        for _name, url in tile_list:
            got = self.icons.get(site_icons.site_key(url))
            if got is not None:
                logos[url] = (data_url(b"image/png", got[0]), got[1])
            elif self.fetcher is not None:
                self.fetcher.fetch(url, self._icons_done.done.emit)    # once per site and run; put in when it comes
        return start_page.page(tile_list, self.profile_name, self.theme, focus=self.wall is None,
                               look=self.look(), logos=logos, mic=self.voice is not None)

    # -- D102: the start page's logos and wallpaper ----------------------------------------------------------------

    def _keep_icon(self, tab: Tab, icon: QtGui.QIcon) -> None:
        """A page's icon (Chromium's) kept as its site's logo (Personal: on disk; Guest: in memory)."""
        key = site_icons.site_key(tab.url().toString())
        if key is not None and not icon.isNull():
            got = icon_png(icon)
            if got is not None:
                self.icons.keep(key, *got)

    def _icon_fetched(self, _key: str, ok: bool) -> None:
        if ok:
            self.fill_logos()

    def fill_logos(self, tab: Tab | None = None) -> None:
        """The logos that came after a start page was built, put into it (each open start page asked which of its
        tiles still show a letter)."""
        for t in [tab] if tab is not None else self.views():
            if t.url().toString().startswith(start_page.START_URL):
                t.page().runJavaScript("[...document.querySelectorAll('.logo[data-site]:not(.has)')]"
                                       ".map(l => l.dataset.site).join(' ')", 0,
                                       lambda keys, t=t: self._put_logos(t, keys))

    def _put_logos(self, tab: Tab, keys) -> None:
        if not keys or not shiboken6.isValid(tab) or tab not in self.views():
            return
        for key in sorted(set(str(keys).split())):
            got = self.icons.get(key)
            if got is not None:
                tab.page().runJavaScript(f"window.setLogo && setLogo({json.dumps(key)}, "
                                         f"{json.dumps(data_url(b'image/png', got[0]))}, "
                                         f"{start_page.logo_px(got[1])})", 0)

    # -- D103: the mic ----------------------------------------------------------------------------------------------

    def voice_toggle(self) -> None:
        """The mic pressed (the bar's, the start page's, the wall's): listen; pressed while listening: stop."""
        if self.voice is None:
            self.toast("Voice search is switched off ([voice] enabled = false in the config)")
            return
        if self.voice.active:
            self.voice.cancel()
            self._voice_shown("")
            self.toast("Voice search stopped")
            return
        self.voice_heard = ""
        if self.voice.start():
            self._voice_shown("loading")
        self._voice_timer.start()
        self._voice_tick()

    def _voice_tick(self) -> None:
        if self.voice is None:
            return
        for event in self.voice.poll():
            if event[0] == "state":
                self._voice_shown(event[1])
            elif event[0] == "heard":
                self._voice_shown("")
                self._voice_heard(event[1])
            elif event[0] == "failed":
                self._voice_shown("")
                self.toast(event[1])
        if not self.voice.active:
            self._voice_timer.stop()
            if self.voice_state:
                self._voice_shown("")

    def _voice_shown(self, state: str) -> None:
        """The mic's state on the bar's button, on the open start pages (their mic pulses), on the wall (the
        state report), and in the toast."""
        self.voice_state = state
        self.mic_btn.setChecked(bool(state))
        if state in VOICE_SAYS and self.wall is None:   # on the wall Invisible Canvas says it (live: shown twice)
            self.toast(VOICE_SAYS[state])
        for t in self.views():
            if t.url().toString().startswith(start_page.START_URL):
                t.page().runJavaScript(f"window.setListening && setListening({json.dumps(state)})", 0)
        if self.wall is not None:
            self._send_state(force=True)

    def _voice_heard(self, words: str) -> None:
        """What was said: in the address bar, then searched (or opened: an address), in this tab."""
        self.voice_heard = words
        target = urls.to_url(words, self.settings.search_engine)
        if urls.security(target) not in ("secure", "insecure"):
            self.toast(f"Heard “{words}”: not something to open")
            return
        self.address.setText(words)
        self.toast(f"Searching: {words}")
        self.current().setUrl(QUrl(target))
        if self.wall is not None:
            self._send_state(force=True)

    def chosen_wallpaper(self) -> str:
        """Settings' choice for the start page (read now: a change shows on the next new tab)."""
        from ..canvas import wallpapers
        if self.ic_root is None:
            return wallpapers.BROWSER_DEFAULT
        try:
            from ..settings import store as ic_settings
            return ic_settings.load(ic_settings.path_for(self.ic_root)).browser_wallpaper
        except Exception:                                # never a reason not to show the start page
            return wallpapers.BROWSER_DEFAULT

    def look(self) -> start_page.Look:
        from ..canvas import wallpapers
        wid = self.chosen_wallpaper()
        soft = wallpapers.SOFT_BY_ID.get(wid)
        if soft is not None:
            return start_page.Look(start_page.soft_css(soft), dark=soft.dark)
        if wid in wallpapers.BY_ID or (wid.startswith("file:") and self.ic_root is not None):
            picture = self._picture(wid)
            if picture is not None:
                src, dark = picture
                return start_page.Look(f'url("{src}") center / cover no-repeat fixed', dark=dark, picture=True)
        if wid == "plain":
            return start_page.plain_look(self.theme)
        default = wallpapers.SOFT_BY_ID[wallpapers.BROWSER_DEFAULT]          # unknown, or a picture gone
        return start_page.Look(start_page.soft_css(default), dark=default.dark)

    def _picture(self, wid: str) -> tuple[str, bool] | None:
        """A landscape or the user's picture at PICTURE_SIZE, as a JPEG data: address, and whether it is dark; kept
        for this run (a changed file: made again)."""
        import cv2

        from ..canvas import wallpapers
        stamp = ""
        if wid.startswith("file:"):
            f = wallpapers.user_dir(self.ic_root) / Path(wid[5:]).name
            try:
                stamp = str(f.stat().st_mtime_ns)
            except OSError:
                return None
        token = hashlib.sha1(f"{wid}|{stamp}".encode("utf-8")).hexdigest()[:16]
        if token not in self.pictures:
            if wid.startswith("file:"):
                img = wallpapers.image_wallpaper(f, PICTURE_SIZE)
            else:
                img = wallpapers.make(wid, PICTURE_SIZE, self.ic_root or ".", self.theme)
            if img is None:
                return None
            ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 88])
            if not ok:
                return None
            dark = float(wallpapers.luma(img[: int(img.shape[0] * 0.75)]).mean()) < 120   # where the text is
            if len(self.pictures) >= 4:
                self.pictures.pop(next(iter(self.pictures)))
            self.pictures[token] = (data_url(b"image/jpeg", jpg.tobytes()), dark)
        return self.pictures[token]

    def close_tab(self, index: int) -> None:
        if index < 0 or index >= self.tabs.count():
            return
        tab = self.tabs.widget(index)
        self.tabs.removeTab(index)
        tab.setParent(None)
        tab.deleteLater()
        if self.tabs.count() == 0:                        # never an empty window: the home page again
            self.new_tab(self.settings.home_page)
        self._sync()
        self._save_soon()

    def _titled(self, tab: Tab, title: str) -> None:
        i = self.tabs.indexOf(tab)
        if i >= 0:
            self.tabs.setTabText(i, title or "New tab")
            self.tabs.setTabToolTip(i, title)
        self.history.retitle(tab.url().toString(), title)
        if tab is self.current():
            self._sync()

    def _set_tab_icon(self, tab: Tab, icon) -> None:
        i = self.tabs.indexOf(tab)
        if i >= 0:
            self.tabs.setTabIcon(i, icon)

    def _loading(self, tab: Tab, percent: int) -> None:
        tab.setProperty("loading", percent < 100)
        if tab is self.current():
            self.loading.setValue(percent)
            self.loading.setVisible(percent < 100)
            self._sync_reload(True)

    def _loaded(self, tab: Tab, ok: bool) -> None:
        tab.setProperty("loading", False)
        if ok:
            self.history.add(tab.url().toString(), tab.title())
            if tab.url().toString().startswith(start_page.START_URL):
                self.fill_logos(tab)                         # D102: a logo that came while it loaded
        if tab is self.current():
            self.loading.hide()
            self._sync()

    # -- navigation ----------------------------------------------------------------------------------------------

    def navigate(self, text: str) -> None:
        url = urls.to_url(text, self.settings.search_engine)
        if not url:
            return
        self.current().setUrl(QUrl(url))
        self.current().setFocus()

    def go(self, step: int) -> None:
        """Back (-1) or forward (+1) in the tab's history. Through the history itself: live 2026-11-18, Qt's
        view.back() did nothing after a reload (the history's back() went at once)."""
        history = self.current().page().history()
        if step < 0 and history.canGoBack():
            history.back()
        elif step > 0 and history.canGoForward():
            history.forward()

    def go_home(self) -> None:
        self.current().setUrl(QUrl(self.settings.home_page))

    def _reload_or_stop(self) -> None:
        tab = self.current()
        if tab.property("loading"):
            tab.stop()
        else:
            tab.reload()

    def _focus_address(self) -> None:
        self.address.setFocus()
        self.address.selectAll()

    def _zoom_by(self, step: float) -> None:
        page = self.current().page()
        page.setZoomFactor(max(0.5, min(3.0, page.zoomFactor() + step)))

    def _escape(self) -> None:
        if self._page_full:
            self.current().page().triggerAction(QWebEnginePage.WebAction.ExitFullScreen)
        elif self.panel.isVisible():
            self.hide_panel()
        elif self.current().property("loading"):
            self.current().stop()

    def _sync_reload(self, loading: bool) -> None:
        self.reload_btn.setText(ICONS["stop"] if loading else ICONS["reload"])
        self.reload_btn.setToolTip("Stop" if loading else "Reload (F5)")

    def _sync(self) -> None:
        tab = self.current()
        if tab is None:
            return
        url = tab.url().toString()
        self.address.show_url(url)
        history = tab.page().history()
        self.back_btn.setEnabled(history.canGoBack())
        self.forward_btn.setEnabled(history.canGoForward())
        self._sync_reload(bool(tab.property("loading")))
        starred = self.bookmarks.has(url)
        self.star_btn.setText(ICONS["starred"] if starred else ICONS["star"])
        self.star_btn.setToolTip("Remove this bookmark" if starred else "Bookmark this page (Ctrl+D)")
        self.star_btn.setEnabled(urls.security(url) in ("secure", "insecure"))
        title = tab.title() if tab.title() and tab.title() != url else urls.host_of(url)
        who = paths.LABELS[self.profile_name]
        self.setWindowTitle(f"{title} - {launcher.APP_TITLE} ({who})" if title else
                            f"{launcher.APP_TITLE} ({who})")

    # -- bookmarks, history, settings ----------------------------------------------------------------------------

    def toggle_bookmark(self) -> None:
        tab = self.current()
        url = tab.url().toString()
        if urls.security(url) not in ("secure", "insecure"):
            return
        added = self.bookmarks.toggle(url, tab.title())
        self.toast("Bookmarked" if added else "Bookmark removed")
        self._sync()
        if self.panel.isVisible():
            self._fill_lists()

    def show_panel(self, which: str) -> None:
        index = {"bookmarks": 0, "history": 1, "settings": 2}[which]
        if self.panel.isVisible() and self.panel_pages.currentIndex() == index:
            self.hide_panel()
            return
        self.panel_title.setText({"bookmarks": "Bookmarks", "history": "History", "settings": "Astraa settings"}
                                 [which])
        self.panel_pages.setCurrentIndex(index)
        self._fill_lists()
        self.panel.show()
        for name, btn in (("bookmarks", self.bookmarks_btn), ("history", self.history_btn),
                          ("settings", self.settings_btn)):
            btn.setChecked(name == which)

    def hide_panel(self) -> None:
        self.panel.hide()
        for btn in (self.bookmarks_btn, self.history_btn, self.settings_btn):
            btn.setChecked(False)

    def _fill_lists(self) -> None:
        def fill(widget, items):
            widget.clear()
            for it in items:
                row = QtWidgets.QListWidgetItem(f"{it['title']}\n{urls.host_of(it['url'])}")
                row.setData(Qt.ItemDataRole.UserRole, it["url"])
                row.setToolTip(it["url"])
                widget.addItem(row)

        fill(self.bookmark_list, self.bookmarks.items())
        fill(self.history_list, self.history.items()[:500])
        guest = self.profile_name == paths.GUEST
        self.bookmarks_hint.setText(("Guest's bookmarks are erased when Guest closes. " if guest else "")
                                    + ("No bookmarks yet: the star in the bar adds this page."
                                       if not self.bookmarks.items() else ""))
        self.history_hint.setText("Guest's history is erased when Guest closes." if guest else
                                  "Kept on this laptop, in the Personal profile only.")

    def _open_item(self, item: QtWidgets.QListWidgetItem) -> None:
        self.current().setUrl(QUrl(item.data(Qt.ItemDataRole.UserRole)))

    def _remove_bookmark(self) -> None:
        item = self.bookmark_list.currentItem()
        if item is not None:
            self.bookmarks.remove(item.data(Qt.ItemDataRole.UserRole))
            self._fill_lists()
            self._sync()

    def _clear_history(self) -> None:
        if self._ask("Clear the history", "Clear the whole history of this profile?"):
            self.history.clear()
            self.profile.clearAllVisitedLinks()
            self._fill_lists()
            self.toast("History cleared")

    def _clear_cookies(self) -> None:
        if self._ask("Sign out of every site", "Delete every cookie of the Personal profile? Every site signs out."):
            self.profile.cookieStore().deleteAllCookies()
            self.profile.clearHttpCache()
            self.toast("Cookies deleted: signed out of every site")

    def _save_settings(self) -> None:
        self.settings.save(paths.settings_file())

    def _home_changed(self) -> None:
        text = self.home_edit.text().strip()
        url = start_page.START_URL if not text else urls.to_url(text)
        if url == start_page.START_URL or urls.security(url) in ("secure", "insecure"):
            self.settings.home_page = url
            self._save_settings()
        self.home_edit.setText("" if self.settings.home_page == start_page.START_URL else self.settings.home_page)

    def _engine_changed(self, name: str) -> None:
        if name in urls.SEARCH_ENGINES:
            self.settings.search_engine = name
            self._save_settings()

    def _zoom_changed(self, text: str) -> None:
        zoom = int(text.split()[0])
        if zoom in store.ZOOMS:
            self.settings.zoom = zoom
            self._save_settings()
            for tab in self.views():
                tab.page().setZoomFactor(zoom / 100)

    def _start_changed(self, label: str) -> None:
        for name, text in paths.LABELS.items():
            if text == label:
                self.settings.start_profile = name
                self._save_settings()

    # -- profiles ------------------------------------------------------------------------------------------------

    def switch_profile(self, name: str) -> None:
        if name == self.profile_name:
            self.profile_btn.menu().actions()[paths.PROFILES.index(name)].setChecked(True)
            return
        if self.profile_name == paths.GUEST and not self._ask(
                "Leave Guest", "Guest's pages, cookies and history are erased now. Go on?"):
            self.profile_btn.menu().actions()[paths.PROFILES.index(self.profile_name)].setChecked(True)
            self.profile_btn.menu().actions()[paths.PROFILES.index(name)].setChecked(False)
            return
        self.save_session()
        self._switching = True
        self._start(self.layout_name, name)
        self.toast(f"Opening {paths.LABELS[name]}...")
        QTimer.singleShot(300, self.close)

    # -- the layout ----------------------------------------------------------------------------------------------

    def _onto_laptop(self) -> None:
        screen = self.placement.screen()
        if self.screen() is not screen or not self.isVisible():
            if self.isFullScreen() or self.isMaximized():
                self.showNormal()
            geo = screen.availableGeometry()
            self.setGeometry(geo.adjusted(geo.width() // 10, geo.height() // 10, -geo.width() // 10,
                                          -geo.height() // 10))

    def set_layout(self, name: str, *, tell: bool = True) -> bool:
        """'full' (the laptop's whole screen), 'window' (a window filling its work area) or 'split' (its left half;
        Invisible Canvas is told to take the right half). True when the window is where it was asked."""
        was_split = self.layout_name == "split"
        if name == "split":
            area = self.placement.area()
            if area is None:
                self.toast("The split screen needs the laptop's own screen")
                self.split_btn.setChecked(False)
                return False
            if self.isFullScreen() or self.isMaximized():
                self.showNormal()
            if not self.isVisible():
                self._onto_laptop()
                self.show()
            QtWidgets.QApplication.processEvents()
            left, _right = windows.halves(area)
            placed = windows.place(int(self.winId()), left, self.placement.forbidden())
            self.layout_name = "split"
            if tell:
                link.send(link.ic_port(), "split")
            self._sync_layout()
            return placed
        self._onto_laptop()
        if name == "full":
            self.showFullScreen()
        else:
            self.showMaximized()
        self.layout_name = "full" if name == "full" else "window"
        if tell and was_split:
            link.send(link.ic_port(), "unsplit")
        self._sync_layout()
        return True

    def _sync_layout(self) -> None:
        self.split_btn.setChecked(self.layout_name == "split")
        full = self.layout_name == "full"
        self.full_btn.setText(ICONS["unfull"] if full else ICONS["full"])
        self.full_btn.setToolTip("Leave full screen (F11)" if full else "Full screen (F11)")

    def toggle_split(self) -> None:
        self.set_layout("full" if self.layout_name == "split" else "split")

    def toggle_full_screen(self) -> None:
        self.set_layout("window" if self.layout_name == "full" else "full")

    def _poll_link(self) -> None:
        for message in self.listener.poll():
            word = message.word
            if word in link.STEER:
                if message.authed:                      # D101: only with this program's token
                    try:
                        self.steer(word, message.arg)
                    except (ValueError, IndexError, KeyError):
                        pass
            elif word == "split" and self.layout_name != "split" and self.wall is None:
                self.set_layout("split", tell=False)
            elif word == "full" and self.layout_name == "split":
                self.set_layout("full", tell=False)
            elif word == "front":
                if self.isMinimized():
                    if self.layout_name == "split":
                        self.showNormal()
                    else:
                        self.set_layout(self.layout_name, tell=False)
                self.raise_()
                self.activateWindow()

    def _page_full_screen(self, request) -> None:
        """A page's own full screen (a video): the page alone on the laptop's screen until it is left. D101: on the
        wall the page is alone already: the video fills it, the window stays."""
        request.accept()
        self._page_full = request.toggleOn()
        if self.wall is not None:
            return
        self.tabrow.setVisible(not self._page_full)
        self.bar.setVisible(not self._page_full)
        if self._page_full:
            self.hide_panel()
            self._before_page_full = self.layout_name
            self.showFullScreen()
        else:
            self.set_layout(getattr(self, "_before_page_full", "full"), tell=False)

    # -- the wall (D101): the page alone, steered by the hand on the wall ----------------------------------------

    def _chrome_shown(self, on: bool) -> None:
        self.tabrow.setVisible(on)
        self.bar.setVisible(on)
        if not on:
            self.loading.hide()
            self.hide_panel()
            self.toast_label.hide()

    def set_wall(self, w: int, h: int) -> None:
        """The page alone, `w` x `h` px (the wall's page area: one page px to one projector px), at the laptop's top
        left; the bar and the tabs are on the wall instead (Invisible Canvas draws them). A split screen ends."""
        w, h = max(320, min(int(w), 2560)), max(200, min(int(h), 1600))
        if self.wall is None:
            self._before_wall = "full" if self.layout_name == "split" else self.layout_name
            if self.layout_name == "split":
                link.send(link.ic_port(), "unsplit")
                self.layout_name = "full"
                self._sync_layout()
        self.wall = (w, h)
        self._chrome_shown(False)
        if self.isFullScreen() or self.isMaximized():
            self.showNormal()
        if not self.isVisible():
            self._onto_laptop()
            self.show()
        geo = self.placement.screen().availableGeometry()
        self.resize(w, h)
        self.move(geo.topLeft())
        self._wall_timer.start()
        self._send_state(force=True)

    def unwall(self) -> None:
        if self.wall is None:
            return
        self.wall = None
        self._wall_timer.stop()
        self._editing = ""
        self._chrome_shown(True)
        self.set_layout(self._before_wall or "full", tell=False)
        self._send_state(force=True)

    def _page_widget(self) -> QtWidgets.QWidget:
        view = self.current()
        return view.focusProxy() or view

    def _point(self, fx: float, fy: float) -> QPointF:
        w = self._page_widget()
        return QPointF(max(0.0, min(1.0, fx)) * w.width(), max(0.0, min(1.0, fy)) * w.height())

    def _mouse(self, kind, point: QPointF, button=Qt.MouseButton.NoButton, buttons=Qt.MouseButton.NoButton) -> None:
        target = self._page_widget()
        where = QPointF(target.mapToGlobal(QPoint(int(point.x()), int(point.y()))))
        QtCore.QCoreApplication.sendEvent(target, QtGui.QMouseEvent(kind, point, where, button, buttons,
                                                                   Qt.KeyboardModifier.NoModifier))

    def _key(self, key, text: str = "") -> None:
        target = self._page_widget()
        for kind in (QtCore.QEvent.Type.KeyPress, QtCore.QEvent.Type.KeyRelease):
            QtCore.QCoreApplication.sendEvent(target, QtGui.QKeyEvent(kind, key, Qt.KeyboardModifier.NoModifier,
                                                                      text))

    def steer(self, word: str, arg: str) -> None:
        """A word from Invisible Canvas (with this program's token): the hand on the wall, as mouse, wheel and keys
        on the page (Qt events into the page itself: the laptop's own mouse pointer is never moved)."""
        parts = arg.split()
        T, B = QtCore.QEvent.Type, Qt.MouseButton
        if word == "wall":
            self.set_wall(int(parts[0]), int(parts[1]))
        elif word == "unwall":
            self.unwall()
        elif word in ("hover", "click"):
            point = self._point(float(parts[0]), float(parts[1]))
            self._mouse(T.MouseMove, point)
            if word == "click":
                self.current().setFocus()
                self._mouse(T.MouseButtonPress, point, B.LeftButton, B.LeftButton)
                self._mouse(T.MouseButtonRelease, point, B.LeftButton, B.NoButton)
        elif word == "scroll":
            self._scroll(float(parts[0]), float(parts[1]), float(parts[2]))
        elif word == "text":
            for ch in link.unquoted(arg)[:TEXT_MAX]:
                if ch.isprintable():
                    self._key(0, ch)
        elif word == "key":
            self._key(*KEYS[arg])
        elif word == "paste" and arg.isdigit():
            self.paste_clip(int(arg))
        elif word == "nav":
            {"back": lambda: self.go(-1), "forward": lambda: self.go(1), "reload": self.current().reload,
             "stop": self.current().stop, "home": self.go_home}[arg]()
        elif word == "go":
            self.navigate(link.unquoted(arg)[:2000])
        elif word == "tab":
            if parts[0] == "new":
                self.new_start_tab()
            elif parts[0] == "next":
                self.tabs.setCurrentIndex((self.tabs.currentIndex() + 1) % self.tabs.count())
            elif parts[0] == "select":
                self.tabs.setCurrentIndex(max(0, min(int(parts[1]), self.tabs.count() - 1)))
            elif parts[0] == "close":
                self.close_tab(int(parts[1]))
        elif word == "zoom":
            if arg == "reset":
                self.current().page().setZoomFactor(self.settings.zoom / 100)
            else:
                self._zoom_by(0.1 if arg == "in" else -0.1)
        elif word == "listen":                           # D103: the wall's mic
            self.voice_toggle()
        self._send_state()

    def _scroll(self, fx: float, fy: float, dy: float) -> None:
        page = self.current().page()
        point, zoom = self._point(fx, fy), page.zoomFactor() or 1.0
        code = SCROLL_JS % (point.x() / zoom, point.y() / zoom, dy / zoom)
        page.runJavaScript(code, QWebEngineScript.ScriptWorldId.ApplicationWorld,
                           lambda how: self._scrolled(how, point, dy))

    def _scrolled(self, how, point: QPointF, dy: float) -> None:
        """Nothing scrolled by the page itself (a frame of another site under the hand): a wheel turn there."""
        if how != "none":
            return
        target = self._page_widget()
        step = QPoint(0, int(round(-dy)))
        QtCore.QCoreApplication.sendEvent(target, QtGui.QWheelEvent(
            point, QPointF(target.mapToGlobal(point.toPoint())), step, step, Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))

    def _wall_tick(self) -> None:
        self.current().page().runJavaScript(EDITING_JS, QWebEngineScript.ScriptWorldId.ApplicationWorld,
                                            self._edited)

    def _edited(self, kind) -> None:
        self._editing = kind if kind in ("text", "password") else ""
        self._send_state()

    def _clip_changed(self) -> None:
        """Something was copied on the laptop: kept for the wall keyboard (a password manager's copy never)."""
        try:
            data = QtGui.QGuiApplication.clipboard().mimeData()
        except RuntimeError:                             # the window is going
            return
        if data is None or not data.hasText():
            return
        if any(flag in f for f in data.formats() for flag in CLIP_PRIVATE):
            return
        text = data.text().strip()[:TEXT_MAX]
        if not text:
            return
        if text in self.clips:
            self.clips.remove(text)
        self.clips.insert(0, text)
        del self.clips[CLIPS_MAX:]
        self._send_state()

    def paste_clip(self, k: int) -> bool:
        """The wall keyboard's Copied row: the k-th text pasted into the page's text box (the page's own Paste, so
        a text box keeps its lines; the clip becomes the latest copied)."""
        if not 0 <= k < len(self.clips):
            return False
        QtGui.QGuiApplication.clipboard().setText(self.clips[k])
        self.current().page().triggerAction(QWebEnginePage.WebAction.Paste)
        return True

    def wall_state(self) -> dict:
        tab = self.current()
        history = tab.page().history()
        url = tab.url().toString()
        return {"wall": self.wall is not None, "url": url, "title": (tab.title() or urls.host_of(url))[:120],
                "back": history.canGoBack(), "forward": history.canGoForward(),
                "loading": bool(tab.property("loading")), "editing": self._editing,
                "tabs": [(v.title() or urls.host_of(v.url().toString()) or "New tab")[:40] for v in self.views()][:20],
                "active": self.tabs.currentIndex(), "zoom": int(round(tab.page().zoomFactor() * 100)),
                "profile": self.profile_name, "voice": self.voice_state, "heard": self.voice_heard,
                "mic": self.voice is not None, "clips": [c[:CLIP_SENT] for c in self.clips]}

    def _send_state(self, force: bool = False) -> None:
        if self.listener is None:
            return
        data = json.dumps(self.wall_state(), separators=(",", ":"), ensure_ascii=False)
        now = time.monotonic()
        if force or data != self._state_sent or now - self._state_at >= STATE_EVERY_S:
            self._state_sent, self._state_at = data, now
            link.send(link.ic_port(), "state", data)

    # -- downloads -----------------------------------------------------------------------------------------------

    def _download(self, request: QWebEngineDownloadRequest) -> None:
        name = request.downloadFileName()
        host = request.url().host() or "this page"
        if Path(name).suffix.lower() in BLOCKED_DOWNLOADS:
            request.cancel()
            self.downloads.append((name, "refused"))
            self.toast(f"{name}: programs and scripts are not downloaded by Astraa")
            return
        if not self._ask("Download", f"Save “{name}” from {host} in your Downloads folder?"):
            request.cancel()
            self.downloads.append((name, "cancelled"))
            return
        request.setDownloadDirectory(str(paths.downloads_dir()))
        request.isFinishedChanged.connect(lambda r=request: self._downloaded(r))
        request.accept()
        self.downloads.append((name, "started"))
        self.toast(f"Downloading {name}...")

    def _downloaded(self, request: QWebEngineDownloadRequest) -> None:
        name = request.downloadFileName()
        done = request.state() == QWebEngineDownloadRequest.DownloadState.DownloadCompleted
        self.downloads.append((name, "saved" if done else "failed"))
        self.toast(f"Saved in Downloads: {name}" if done else f"{name} was not downloaded")

    # -- notices, questions, closing -----------------------------------------------------------------------------

    def toast(self, text: str) -> None:
        self.toast_label.setText(text)
        self.toast_label.adjustSize()
        parent = self.toast_label.parentWidget()
        x = max((parent.width() - self.toast_label.width()) // 2, 8)
        self.toast_label.move(x, max(parent.height() - self.toast_label.height() - 28, 8))
        self.toast_label.show()
        self.toast_label.raise_()
        self._toast_timer.start()

    def _ask_dialog(self, title: str, text: str) -> bool:
        box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.Question, title, text,
                                    QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
                                    self)
        box.setDefaultButton(QtWidgets.QMessageBox.StandardButton.No)
        return box.exec() == QtWidgets.QMessageBox.StandardButton.Yes

    def _save_soon(self) -> None:
        if self.session.path is not None and not self._closing:
            self._save_timer.start()

    def save_session(self) -> None:
        if self.session.path is not None:
            self.session.save([t.url().toString() for t in self.views()], self.tabs.currentIndex())

    def page_snapshot(self, done) -> None:
        """The page open now (address, title, selection, text): for later AI features (`actions`)."""
        actions.snapshot(self.current().page(), done)

    def _fit_bar(self) -> None:
        compact = self.width() < COMPACT_BELOW
        self.home_btn.setVisible(not compact)                # HOME is in MORE too
        self.panel.setFixedWidth(360 if compact else 420)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit_bar()
        if self.toast_label.isVisible():
            self.toast(self.toast_label.text())

    def closeEvent(self, e):
        self._closing = True
        self._save_timer.stop()
        self.save_session()
        if self.layout_name == "split" and not self._switching:
            link.send(link.ic_port(), "unsplit")
        self._wall_timer.stop()
        if self.listener is not None:
            self._link_timer.stop()
            self.listener.close()
        if self.fetcher is not None:
            self.fetcher.close()
        self._voice_timer.stop()
        if self.voice is not None:                       # D103: the microphone closed with the window
            self.voice.cancel()
            close = getattr(self.voice.listener, "close", None)
            if close is not None:
                close()
        super().closeEvent(e)

    def release_pages(self) -> None:
        """Every page deleted before the profile is (Qt WebEngine's order: pages first)."""
        while self.tabs.count():
            tab = self.tabs.widget(0)
            self.tabs.removeTab(0)
            tab.setParent(None)
            tab.deleteLater()                            # its page with it (the page's parent)
