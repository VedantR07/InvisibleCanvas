"""AI Learning, phase 1 (brain.md §9.20): the layout, the blackboard controller, projects on disk, the renderer, and
the `learn` tool end to end with a fake session (the real setup check, engine, controller and renderer)."""

import json

import cv2
import numpy as np
import pytest
from test_draw_tool import run_tool

from invisible_canvas.canvas.model import Canvas
from invisible_canvas.canvas.toolbar import CLEAR_DWELL_S, DWELL_S
from invisible_canvas.interaction.engine import Event
from invisible_canvas.learning import theme
from invisible_canvas.learning.controller import LearningController
from invisible_canvas.learning.layout import BOTTOM, SIDE, TOP, LearningLayout, Rect
from invisible_canvas.learning.project import ProjectError, ProjectStore
from invisible_canvas.learning.render import LearningRenderer
from invisible_canvas.tools import learn as learn_tool
from invisible_canvas.vision.gestures import OTHER, POINT

SIZE = (1280, 720)


def controller():
    return LearningController(LearningLayout(SIZE))


def stroke(c, points):
    c.handle([Event("stroke_start", 0.0, points[0])] + [Event("stroke_point", 0.0, p) for p in points[1:]]
             + [Event("stroke_end", 0.0)])


def hold(c, name, seconds, t0=0.0, step=0.1):
    """The cursor held on the button `name` for `seconds` (one frame every `step` s); returns the end time."""
    b = next(b for b in c.buttons() if b.name == name)
    t = t0
    while t <= t0 + seconds + 1e-9:
        c.update_pointer(t, b.centre)
        t += step
    c.update_pointer(t, None)                             # the cursor leaves
    return t


def line(x0, x1, y, n=30):
    return [(x0 + (x1 - x0) * k / (n - 1), y) for k in range(n)]


# -- layout ---------------------------------------------------------------------------------------------------------

def test_the_bars_frame_the_board_and_the_buttons_do_not_overlap():
    lay = LearningLayout(SIZE)
    board = lay.board(sidebar_open=True)
    assert (board.x, board.y, board.right, board.bottom) == (SIDE, TOP, 1280, 720 - BOTTOM)
    assert lay.board(sidebar_open=False).x == 0
    rects = [b.rect for b in lay.tools]
    for a, b in zip(rects, rects[1:]):
        assert a.right <= b.x                                           # side by side, no overlap
    assert all(lay.bottom_bar.contains((r.x, r.y)) and r.bottom <= 720 for r in rects)
    assert [b.name for b in lay.tools] == ["pen", "size", "colour", "eraser", "select", "undo", "redo", "clear"]
    assert lay.tool("clear").dwell_s == CLEAR_DWELL_S and lay.tool("pen").dwell_s == DWELL_S
    frame, swatches = lay.palette(list(theme.INKS))
    assert len(swatches) == 6 and frame.x >= 0 and frame.right <= 1280 and frame.bottom <= lay.bottom_bar.y
    with pytest.raises(ValueError):
        LearningLayout((640, 360))


def test_the_recent_panel_lists_as_many_boards_as_fit():
    lay = LearningLayout(SIZE)
    panel, rows = lay.recent_panel([(str(i), f"Board {i}") for i in range(20)])
    assert rows[0].name == "project:new" and rows[1].name == "project:0"
    assert all(panel.contains((r.rect.x, r.rect.bottom - 1)) for r in rows) and 3 <= len(rows) < 21


# -- the blackboard -------------------------------------------------------------------------------------------------

def test_the_pen_writes_dark_blue_by_default_and_undo_redo_take_it_back_and_forth():
    c = controller()                                                   # D91: the white board's dark blue ink
    stroke(c, line(300, 600, 300))
    (s,) = c.canvas.strokes.values()
    assert theme.DEFAULT_INK == "navy" and s.color == theme.INKS["navy"] and s.width == theme.SIZES["medium"] and c.log["strokes"] == 1
    c.undo()
    assert not c.canvas.strokes
    c.redo()
    assert len(c.canvas.strokes) == 1


def test_nothing_is_drawn_on_the_bars_and_a_stroke_ends_where_it_reaches_one():
    c = controller()
    stroke(c, line(300, 600, 700))                                      # starts on the bottom row
    assert not c.canvas.strokes and c.log["strokes_refused_on_ui"] == 1
    c.handle([Event("stroke_start", 0.0, (300.0, 300.0)), Event("stroke_point", 0.0, (300.0, 600.0)),
              Event("stroke_point", 0.0, (300.0, 700.0)), Event("stroke_point", 0.0, (300.0, 400.0))])
    assert c.blocked == "ui" and len(c.canvas.strokes) == 1             # ended at the bar, nothing after it
    (s,) = c.canvas.strokes.values()
    assert max(p[1] for p in s.points) <= 600.0
    c.handle([Event("stroke_end", 0.0)])
    assert c.blocked is None
    stroke(c, line(40, 70, 300))                                        # on the sidebar
    assert len(c.canvas.strokes) == 1


def test_the_eraser_rubs_out_only_what_it_touches_in_one_undo_step():
    c = controller()
    stroke(c, line(300, 700, 300))
    c.tool = "eraser"
    stroke(c, [(500.0, 250.0 + k * 5) for k in range(21)])              # down across the line at x 500
    pieces = list(c.canvas.strokes.values())
    assert len(pieces) == 2 and c.log["erases"] == 1
    assert all(abs(p[0] - 500) > 20 for s in pieces for p in s.points)
    c.undo()
    (s,) = c.canvas.strokes.values()
    assert min(p[0] for p in s.points) < 310 and max(p[0] for p in s.points) > 690


def test_select_loops_round_strokes_and_undo_right_after_deselects():
    c = controller()
    stroke(c, line(300, 400, 300))
    stroke(c, line(700, 800, 300))
    c.tool = "select"
    loop = [(350 + 120 * np.cos(a), 300 + 80 * np.sin(a)) for a in np.linspace(0, 2 * np.pi, 40)]
    stroke(c, loop)
    assert c.selection == [1] and len(c.canvas.strokes) == 2            # nothing changed on the board
    c.undo()                                                            # UNDO takes the selection back, not ink
    assert c.selection == [] and len(c.canvas.strokes) == 2 and c.log["deselect"] == 1
    stroke(c, loop)
    stroke(c, [(1000 + 50 * np.cos(a), 500 + 50 * np.sin(a)) for a in np.linspace(0, 2 * np.pi, 40)])
    assert c.selection == [] and c.log["selections_empty"] == 1         # a loop round nothing deselects


def test_clear_needs_two_seconds_and_is_undone():
    c = controller()
    stroke(c, line(300, 600, 300))
    hold(c, "clear", 1.5)
    assert len(c.canvas.strokes) == 1                                   # not yet
    hold(c, "clear", CLEAR_DWELL_S + 0.2, t0=10.0)
    assert not c.canvas.strokes and c.log["clear"] == 1
    c.undo()
    assert len(c.canvas.strokes) == 1


def test_a_button_is_pressed_once_per_hold():
    c = controller()
    hold(c, "size", 3.5)                                                # held 3.5 s: one press
    assert c.size == "thick" and c.log["press:size"] == 1
    hold(c, "size", 1.2, t0=10.0)
    assert c.size == "thin"                                             # thin -> medium -> thick -> thin


def test_colour_opens_the_palette_and_a_swatch_picks_the_ink_and_the_pen():
    c = controller()
    c.tool = "eraser"
    hold(c, "colour", 1.2)
    assert c.palette_open
    hold(c, "ink:red", 1.2, t0=5.0)
    assert c.ink == "red" and c.tool == "pen" and not c.palette_open
    stroke(c, line(300, 500, 300))
    assert next(iter(c.canvas.strokes.values())).color == theme.INKS["red"]
    c.palette_open = True
    stroke(c, line(300, 500, c.palette()[0].centre[1]))                 # on the palette: no ink
    assert len(c.canvas.strokes) == 1


def test_the_sidebar_folds_away_and_the_recent_panel_asks_for_the_projects():
    c = controller()
    hold(c, "menu", 1.2)
    assert not c.sidebar_open and c.board_rect.x == 0
    stroke(c, line(20, 60, 300))                                        # where the sidebar was: now the board
    assert len(c.canvas.strokes) == 1
    hold(c, "menu", 1.2, t0=5.0)
    hold(c, "nav:recent", 1.2, t0=10.0)
    assert c.panel == "recent" and c.requests == ["list_projects"]
    c.projects = [("p1", "Board 1"), ("p2", "Board 2")]
    hold(c, "project:p2", 1.2, t0=15.0)
    hold(c, "nav:recent", 1.2, t0=20.0)
    hold(c, "project:new", 1.2, t0=25.0)
    hold(c, "home", 1.2, t0=30.0)
    assert c.requests == ["list_projects", "open:p2", "list_projects", "new_project", "home"] and c.panel is None


def test_loading_another_board_carries_nothing_over():
    c = controller()
    stroke(c, line(300, 600, 300))
    c.selection = [1]
    other = Canvas(SIZE)
    c.load(other, "Board 2")
    assert c.canvas is other and c.title == "Board 2" and not c.selection and not c.history.can_undo


# -- projects -------------------------------------------------------------------------------------------------------

def test_projects_are_saved_listed_newest_first_and_read_back(tmp_path):
    from datetime import datetime
    store = ProjectStore(tmp_path / "projects")
    a = store.create(datetime(2026, 11, 17, 10, 0))
    b = store.create(datetime(2026, 11, 17, 10, 0))                     # same second: its own folder
    assert a.id != b.id and (a.title, b.title) == ("Board 1", "Board 2")
    c = controller()
    stroke(c, line(300, 600, 300))
    store.save(a, c.canvas, datetime(2026, 11, 17, 11, 0))
    assert [p.id for p in store.projects()] == [a.id, b.id]             # a used last
    back = store.load_board(store.get(a.id), SIZE)
    assert [s.points for s in back.strokes.values()] == [[(round(x, 2), round(y, 2)) for x, y in s.points]
                                                         for s in c.canvas.strokes.values()]   # saved to 0.01 px
    assert not store.load_board(b, SIZE).strokes                        # nothing saved yet: an empty board
    with pytest.raises(ProjectError):
        store.load_board(a, (1920, 1080))
    (a.directory / "board.json").write_text("{broken", encoding="utf-8")
    with pytest.raises(ProjectError):
        store.load_board(a, SIZE)
    (tmp_path / "projects" / "junk").mkdir()
    assert len(store.projects()) == 2                                   # a folder that is not a project: skipped


# -- rendering ------------------------------------------------------------------------------------------------------

def test_the_frame_shows_the_board_the_bars_the_ink_and_the_cursor_and_reuses_its_base():
    c = controller()
    r = LearningRenderer(SIZE)
    blank = r.render(c)
    card = c.board_card
    assert tuple(blank[360, 640]) == theme.BOARD and tuple(blank[5, 640]) == theme.CHROME
    assert tuple(blank[card.y - 4, 640]) == theme.WORK and tuple(blank[card.y + 2, 640]) == theme.BOARD   # D91
    stroke(c, line(400, 800, 360))
    img = r.render(c, cursor=(640, 200))
    assert tuple(img[360, 600]) == theme.INKS["navy"]
    assert (img[150:250, 560:720] != r.base(c)[150:250, 560:720]).any()    # the ring cursor
    base = r.base(c)
    r.render(c)
    assert r.base(c) is base                                            # nothing changed: not drawn again


# -- the tool -------------------------------------------------------------------------------------------------------

def test_learn_writes_on_the_board_saves_the_project_and_goes_home_by_dwell(tmp_path, monkeypatch):
    home = LearningLayout(SIZE).home.centre

    def schedule(s, mapper):
        if s < 0.25:
            return OTHER, (400.0, 300.0)
        if s < 0.75:
            return POINT, (400.0 + 600 * (s - 0.25), 300.0)            # a line 300 px long
        if s < 1.0:
            return OTHER, (700.0, 300.0)
        return OTHER, home                                              # rest on HOME: back to the home screen

    code, config, shown = run_tool(learn_tool, tmp_path, monkeypatch, ["learn", "--seconds", "6"], schedule)
    assert code == 0
    report = json.loads(sorted(config.reports_dir.glob("learn-*.json"))[-1].read_text())
    assert report["ended_by"] == "home" and report["duration_s"] < 4.0
    assert report["actions"].get("strokes") == 1 and report["strokes_on_board"] == 1
    assert report["project"]["title"] == "Board 1" and report["setup_check"]["setup_variation_px"] < 2.0
    board = json.loads(open(report["project"]["board"], encoding="utf-8").read())
    (s,) = board["canvas"]["strokes"]
    assert min(p[0] for p in s["points"]) < 420 and max(p[0] for p in s["points"]) > 660
    assert shown and shown[-1].shape == (720, 1280, 3)


def test_check_setup_is_held_two_seconds_and_sits_left_of_home():
    # D87: the dark board hides the projection from the setup watch (R44): the check on request instead
    lay = LearningLayout(SIZE)
    assert lay.check.rect.right <= lay.home.rect.x and lay.top_bar.contains(lay.check.centre)
    assert lay.check.dwell_s == CLEAR_DWELL_S
    c = controller()
    hold(c, "check", 1.5)
    assert c.requests == []
    hold(c, "check", CLEAR_DWELL_S + 0.2, t0=5.0)
    assert c.requests == ["check_setup"]


def test_check_setup_runs_the_setup_check_from_the_button_and_the_c_key(tmp_path, monkeypatch):
    check = LearningLayout(SIZE).check.centre
    sent = {"c": False}

    def schedule(s, mapper):
        return (OTHER, check) if s < 2.6 else (OTHER, (700.0, 300.0))   # held 2.6 s on CHECK SETUP

    def keys(s):
        if s > 6.0 and not sent["c"]:
            sent["c"] = True
            return ord("c")
        return -1

    monkeypatch.setattr(learn_tool, "CHECK_COUNTDOWN_S", 1)            # 4 s on the wall (D87b)
    code, config, _ = run_tool(learn_tool, tmp_path, monkeypatch, ["learn", "--seconds", "9"], schedule, keys=keys)
    report = json.loads(sorted(config.reports_dir.glob("learn-*.json"))[-1].read_text())
    assert code == 0 and report["setup_watch"]["trusted"] is False            # D91c: the fake camera shows no board
    assert [(c["how"], c["status"]) for c in report["setup_checks"]] == [("button", "unchanged"), ("key", "unchanged")]
    assert report["actions"].get("press:check") == 1


def test_a_failed_check_is_said_in_a_notice_and_the_board_stays_usable(tmp_path, monkeypatch):
    # D87b: a failed check (here: no setup check possible) leaves the old calibration and says so for a while
    check = LearningLayout(SIZE).check.centre

    def schedule(s, mapper):
        if s < 2.6:
            return OTHER, check
        if s < 3.0:
            return OTHER, (400.0, 300.0)
        if s < 3.5:
            return POINT, (400.0 + 400 * (s - 3.0), 300.0)            # writing still works after it
        return OTHER, (700.0, 300.0)

    calls = {"n": 0}
    real = learn_tool.checked_mapper

    def checked_mapper(*a, **k):
        calls["n"] += 1
        return real(*a, **k) if calls["n"] == 1 else None             # the start passes, the asked check fails

    monkeypatch.setattr(learn_tool, "checked_mapper", checked_mapper)
    monkeypatch.setattr(learn_tool, "CHECK_COUNTDOWN_S", 1)
    code, config, shown = run_tool(learn_tool, tmp_path, monkeypatch, ["learn", "--seconds", "5"], schedule)
    report = json.loads(sorted(config.reports_dir.glob("learn-*.json"))[-1].read_text())
    assert code == 0 and [c["status"] for c in report["setup_checks"]] == ["failed"]
    assert report["actions"].get("strokes") == 1


def test_the_board_card_leaves_a_margin_and_gives_way_to_the_ai_panel():
    # D91: only the white card is drawn on; with the AI panel shown it ends before the panel, and stays the larger
    from invisible_canvas.learning.lesson import Lesson
    c = controller()
    full = c.board_card
    assert (full.x, full.y) == (SIDE + 12, TOP + 12) and full.right == 1280 - 12
    stroke(c, line(full.x - 8, full.x - 2, 300))                        # in the margin: refused
    assert not c.canvas.strokes
    c.lesson, c.sheet_open = Lesson(topic="SQL"), True
    card, panel = c.board_card, c.sheet_geo().rect
    assert card.right + 12 == panel.x and card.w * card.h > 1.3 * panel.w * panel.h


def test_recent_rows_have_an_x_that_deletes_the_board_into_the_trash(tmp_path):
    from invisible_canvas.learning.project import ProjectStore
    store = ProjectStore(tmp_path / "projects")
    a, b = store.create(), store.create()
    lay = LearningLayout(SIZE)
    panel, buttons = lay.recent_panel([(a.id, "Board 1"), (b.id, "Board 2 \u2013 SQL")])
    rows = [x for x in buttons if x.name.startswith("project:")]
    xs = [x for x in buttons if x.name.startswith("delete:")]
    assert [x.name for x in xs] == [f"delete:{a.id}", f"delete:{b.id}"] and xs[0].dwell_s == CLEAR_DWELL_S
    assert all(r.rect.right <= x.rect.x for r, x in zip(rows[1:], xs))      # the x is not part of the row
    c = controller()
    c.projects, c.panel = [(a.id, "Board 1")], "recent"
    hold(c, f"delete:{a.id}", 1.5)
    assert c.requests == []                                             # held 2 s, like CLEAR
    hold(c, f"delete:{a.id}", CLEAR_DWELL_S + 0.2, t0=5.0)
    assert c.requests == [f"delete:{a.id}"]
    moved = store.delete(a)
    assert moved.parent == tmp_path / "trash" and (moved / "project.json").exists()   # kept, out of RECENT
    assert [p.id for p in store.projects()] == [b.id]


def test_learn_deletes_the_board_on_show_and_opens_the_next(tmp_path, monkeypatch):
    from invisible_canvas.learning.project import ProjectStore
    first = {}

    def schedule(s, mapper):
        return OTHER, (700.0, 300.0)

    run_tool(learn_tool, tmp_path, monkeypatch, ["learn", "--seconds", "0.5"], schedule)
    code, config, _ = run_tool(learn_tool, tmp_path, monkeypatch, ["learn", "--new", "--seconds", "0.5"], schedule)
    store = ProjectStore(learn_tool.projects_dir(config))
    newest, older = store.projects()
    first["id"] = newest.id
    lay = LearningLayout(SIZE)
    recent = lay.nav[1].centre
    x = lay.recent_panel([(newest.id, "a"), (older.id, "b")])[1][-2].centre      # the x of the newest

    def schedule2(s, mapper):
        if s < 1.3:
            return OTHER, recent                                          # RECENT
        if s < 1.5:
            return OTHER, (700.0, 300.0)
        return OTHER, x                                                   # hold the x 2 s

    code, config, _ = run_tool(learn_tool, tmp_path, monkeypatch, ["learn", "--seconds", "4.5"], schedule2)
    report = json.loads(sorted(config.reports_dir.glob("learn-*.json"))[-1].read_text())
    assert report["deleted"] and report["deleted"][0]["project"] == newest.id and report["deleted"][0]["was_open"]
    assert [p.id for p in store.projects()] == [older.id] and report["project"]["id"] == older.id


def test_learn_continues_the_last_board_or_starts_a_new_one(tmp_path, monkeypatch):
    def schedule(s, mapper):
        return (POINT, (400.0 + 400 * s, 300.0)) if s < 0.5 else (OTHER, (700.0, 300.0))

    run_tool(learn_tool, tmp_path, monkeypatch, ["learn", "--seconds", "1"], schedule)
    code, config, _ = run_tool(learn_tool, tmp_path, monkeypatch, ["learn", "--seconds", "1"], schedule)
    store = ProjectStore(learn_tool.projects_dir(config))
    (p,) = store.projects()
    assert len(store.load_board(p, SIZE).strokes) == 2                  # the same board, continued
    run_tool(learn_tool, tmp_path, monkeypatch, ["learn", "--new", "--seconds", "1"], schedule)
    assert len(store.projects()) == 2


def test_d95_the_white_screen_is_one_bright_region_the_setup_watch_finds_whatever_is_open():
    """D95: light bars and workspace: the whole projection is the bright region (as in Invisible Canvas), so the
    watch watches its outline, the same with the panel, the sidebar or RECENT open."""
    from synthetic_camera import CAMERA, H_REAL, truth, warp

    from invisible_canvas.calibration.watch import canvas_corners, canvas_quad, moved_by
    from invisible_canvas.tools.learn import watched
    c = controller()
    c.ai = True
    assert watched(c) == Rect(0, 0, *SIZE)
    expected = truth(H_REAL, canvas_corners(SIZE))
    rng = np.random.default_rng(0)
    for state in ({}, {"sheet_open": True}, {"sidebar_open": True, "panel": "recent"}):
        for k, v in state.items():
            setattr(c, k, v)
        screen = LearningRenderer(SIZE).render(c)
        frame = np.clip(55 + 0.6 * warp(screen, H_REAL) + rng.normal(0, 2, (CAMERA[1], CAMERA[0])), 0, 255)
        corners = canvas_quad(frame.astype(np.uint8))
        assert corners is not None and np.abs(corners - expected).max() < 4.5 and moved_by(expected, corners) is None
        assert watched(c) == Rect(0, 0, *SIZE)
