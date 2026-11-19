"""D107 Document Studio, phase 1 (the application and its interface): the home screen's sixth app and key 6, the
layout (every control inside the screen, none overlapping, large enough for the hand), holding a button, SWITCH
keeping both workspaces, the tools' active state, honest notices (phase 4: what each tool does; no voice: said), the
laptop's keys and clicks, the light look."""

from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

from invisible_canvas.canvas import app_icons, toolbar
from invisible_canvas.canvas.home import APP_GAP, APPS, STUDIO_NAME, HomeScreen
from invisible_canvas.studio import app as studio_app
from invisible_canvas.studio import theme as T
from invisible_canvas.studio.app import CENTRE, LEFT, RIGHT, DocumentStudio

SIZE = (1280, 720)


def _studio(tmp_path=Path(".")) -> DocumentStudio:
    return DocumentStudio(SIZE, tmp_path)


def _hold(s: DocumentStudio, name: str, start: float = 0.0):
    """The hand held on a button until it is pressed; what the press returned."""
    r = next(t for t in s.targets() if t.name == name).rect
    p = (r.x + r.w / 2, r.y + r.h / 2)
    s.update(start, p)
    return s.update(start + toolbar.DWELL_S + 0.01, p)


# -- the home screen ---------------------------------------------------------------------------------------------------

def test_document_studio_is_the_sixth_app_with_its_icon_and_the_row_fits_the_screen():
    assert APPS[-1] == STUDIO_NAME == "Document Studio" and len(APPS) == 6
    home = HomeScreen(SIZE, "Raipur")
    xs = [home.centre_of(i)[0] for i in range(6)]
    assert abs((xs[0] + xs[-1]) / 2 - 640) <= 1 and xs[0] - 56 > 0 and xs[-1] + 56 < 1280
    assert xs[1] - xs[0] < APP_GAP                                               # closer, to fit six
    five = HomeScreen(SIZE, "Raipur", apps=APPS[:5])
    assert five.centre_of(1)[0] - five.centre_of(0)[0] == APP_GAP                # five: as before (D104)
    img = home.frame(datetime(2026, 11, 19, 10, 42), None, {})
    x0, y0, _, _ = home.tiles[5]
    red = img[y0 + 10:y0 + 16, x0 + 8:x0 + 14].reshape(-1, 3).mean(axis=0)     # BGR
    assert red[2] > red[1] + 80 and red[2] > red[0] + 80                         # the red tile
    assert home.app_at(home.centre_of(5)) == 5
    assert app_icons.icon("studio").shape[2] == 4


def test_key_6_or_holding_its_icon_opens_document_studio_in_the_home_loop_and_home_comes_back(monkeypatch):
    from test_home import run_home
    from invisible_canvas.tools import home as home_tool
    opened = []

    def run_in_home(s, hand, clicks, studio, seconds=0):
        opened.append((studio.size, hand is not None, studio.mode))
        return "home"
    monkeypatch.setattr(home_tool.studio_tool, "run_in_home", run_in_home)
    code, log = run_home(monkeypatch, [], [-1, ord("6"), -1, -1])
    assert code == 0 and opened == [(SIZE, True, "document")] and not log["launched"]
    assert log["checks"] == 1 and log["shown"]                                    # the checked setup, then home again


# -- the layout --------------------------------------------------------------------------------------------------------

def test_every_control_is_inside_the_screen_large_and_apart():
    s = _studio()
    rects = [t.rect for t in s.targets()]
    names = [t.name for t in s.targets()]
    assert {"home", "upload", "use_selection", "select", "pen", "eraser", "switch", "voice"} <= set(names)
    assert [n for n in names if n.startswith("ai:")] == ["ai:analyse", "ai:summarise", "ai:deep", "ai:practice"]
    for t in s.targets():
        r = t.rect
        assert 0 <= r.x and r.right <= 1280 and 0 <= r.y and r.bottom <= 720
        assert r.h >= 42 and r.w >= (44 if t.name == "ask:voice" else 100)        # big enough for a hand (the mic: an icon)
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            assert a.right <= b.x or b.right <= a.x or a.bottom <= b.y or b.bottom <= a.y   # no overlap
    assert CENTRE.w > LEFT.w + 300 and CENTRE.w > RIGHT.w + 300                  # the workspace is the largest
    assert LEFT.right <= CENTRE.x and CENTRE.right <= RIGHT.x                     # side by side, nothing covering it


# -- the hand, the keys, the clicks -------------------------------------------------------------------------------------

def test_holding_a_button_presses_it_once_and_home_closes_the_app():
    s = _studio()
    assert _hold(s, "switch") is None and s.mode == "board"
    r = next(t for t in s.targets() if t.name == "switch").rect
    s.update(5.0, (r.x + 5, r.y + 5))                                             # still there: not again
    assert s.mode == "board" and s.log == ["switch"]
    assert _hold(s, "home", 10.0) == "home"


def test_switch_keeps_both_workspaces_and_never_clears_them():
    s = _studio()
    doc = s.workspaces["document"]
    doc["page"] = 7
    s.board.write("Photosynthesis makes glucose.")                               # phase 4: the board's own text
    s.press("switch")
    assert s.mode == "board" and "kept" in s.notice
    s.press("switch")
    assert s.mode == "document" and s.workspaces["document"] is doc and doc["page"] == 7
    assert s.workspaces["board"]["board"] is s.board and s.board.plain_text() == "Photosynthesis makes glucose."


def test_one_tool_is_active_and_each_says_what_it_does_and_no_voice_is_said_not_pretended():
    s = _studio()
    assert s.tool == "select"
    s.press("pen")
    assert s.tool == "pen" and "kept apart from the file" in s.notice                # phase 4: notes on the page
    s.press("eraser")
    assert s.tool == "eraser" and "never touched" in s.notice
    s.press("voice")                                                                 # no voice given: said
    assert s.mode == "board" and "not available" in s.notice and not s.dictating
    s.press("switch")
    s.press("select")
    assert s.tool == "select" and "Hold one finger still on a word" in s.notice      # phase 3: how to select
    s.press("ai:analyse")
    assert s.notice == "The AI is not available here." and s.results == []          # no AI given: said


def test_the_laptop_keys_and_a_click_do_what_the_hand_does():
    s = _studio()
    assert s.key(9) is None and s.mode == "board"                                 # Tab: SWITCH
    s.key(ord("P"))
    assert s.tool == "pen"
    s.key(ord("e"))
    assert s.tool == "eraser"
    s.key(ord("1"))
    assert s.log[-1] == "ai:analyse"
    assert s.key(0x250000) is None                                                # an arrow: nothing
    assert s.key(27) == "home"
    r = next(t for t in s.targets() if t.name == "select").rect
    assert s.click((r.x + 4, r.y + 4)) is None and s.tool == "select"
    assert s.click((CENTRE.x + 50, CENTRE.y + 50)) is None                         # the empty workspace: nothing
    home = next(t for t in s.targets() if t.name == "home").rect
    assert s.click((home.x + 4, home.y + 4)) == "home"


# -- the look ----------------------------------------------------------------------------------------------------------

def test_the_screen_is_light_a_white_page_on_a_grey_desk_and_drawn_once_per_state():
    # the user (after the dark first look): "make it look good, non-AI-generated, visible, attractive"
    from invisible_canvas.style import LIGHT
    s = _studio()
    img = s.frame()
    assert img.shape == (720, 1280, 3) and T.BG == LIGHT.bg and T.ACCENT == LIGHT.accent    # the product's look
    sheet = studio_app.SHEET
    page = img[sheet.y + 40, sheet.x + 10].astype(int)
    desk = img[sheet.y + 40, studio_app.CENTRE.x + 6].astype(int)
    assert (page == 255).all() and desk.sum() < page.sum() - 40                  # a white page on the grey desk
    under = img[sheet.bottom + 4, sheet.x + sheet.w // 2].astype(int)
    assert under.sum() < desk.sum()                                              # its soft shadow
    redraws = s.redraws
    s.frame((500, 300))
    s.update(1.0, (500, 300))
    s.frame((500, 300))
    assert s.redraws == redraws                                                   # the hand moving: no redraw
    s.press("switch")
    board = s.frame()
    assert s.redraws == redraws + 1                                               # a new state: drawn once
    n = studio_app.NOTEBOOK
    margin = board[n.y + 300, studio_app.MARGIN_X].astype(int)
    assert margin[2] > margin[1] + 50                                             # the exercise book's red margin
    from invisible_canvas.studio.board import LINE_H, PAD
    top = studio_app.TEXT_AREA.y + PAD
    paper = board[top + 6 * LINE_H + LINE_H // 2 - 8, n.x + 200].astype(int)    # between two ruled lines
    assert paper[2] >= paper[0] and paper.min() > 235                             # cream paper
    rule = board[top + 6 * LINE_H - 8, n.x + 200].astype(int)                     # a ruled line: under a text line
    assert rule[0] > rule[2] + 20


def test_open_file_is_on_the_bar_and_on_the_empty_page_and_each_is_held_on_its_own():
    s = _studio()
    uploads = [t for t in s.targets() if t.name == "upload"]
    assert len(uploads) == 2 and uploads[1].rect.y > uploads[0].rect.y + 200
    page_button = uploads[1].rect
    p = (page_button.x + 20, page_button.y + 20)
    s.update(0.0, p)
    assert s.update(toolbar.DWELL_S + 0.01, p) is None and s.log == ["upload"] and s.want_file        # phase 2: the dialog
    s.want_file = False
    s.press("switch")
    assert [t.name for t in s.targets()].count("upload") == 1                     # the board: the bar's only
    s.ignore_hand_at((uploads[0].rect.x + 5, uploads[0].rect.y + 5), 10.0)        # the hand that opened the app
    assert s.update(10.0 + toolbar.DWELL_S + 0.5, (uploads[0].rect.x + 5, uploads[0].rect.y + 5)) is None
    assert s.log == ["upload", "switch"]                                          # not pressed under it


def test_a_notice_shows_then_goes_and_the_cursor_is_drawn():
    s = _studio()
    s.now = 1.0
    s.press("upload")
    shown = s.frame()
    s.now = 1.0 + studio_app.NOTICE_S + 0.1
    gone = s.frame()
    top = studio_app.bar_rect().y
    band = (slice(top - 50, top - 18), slice(CENTRE.x + 150, CENTRE.right - 150))
    assert gone[band].mean() > shown[band].mean() + 20                            # the dark notice, then not
    with_cursor = s.frame((640, 300))
    assert np.abs(with_cursor.astype(int) - gone.astype(int)).sum() > 0
