"""D88: HOME in Invisible Canvas (`draw`): top right, hidden under the panels that open there, pressed by holding,
strokes stop at it, and in `draw` it ends the session as Esc does (the board saved)."""

import json

from test_draw_tool import run_tool

from invisible_canvas.canvas.model import Canvas
from invisible_canvas.canvas.render import CanvasRenderer
from invisible_canvas.canvas.toolbar import Toolbar
from invisible_canvas.interaction.drawing import DrawingController
from invisible_canvas.interaction.engine import Event
from invisible_canvas.tools import draw as draw_tool
from invisible_canvas.vision.gestures import OTHER, POINT

SIZE = (1280, 720)


def controller(**toolbar):
    return DrawingController(Canvas(SIZE), Toolbar(SIZE, **toolbar))


def hold(c, point, seconds, t0=0.0):
    t = t0
    while t <= t0 + seconds:
        c.update_pointer(t, point)
        t += 0.1
    c.update_pointer(t, None)
    return t


def test_home_sits_top_right_above_the_smart_lines_column_and_clear_of_the_toolbar():
    c = controller()
    x0, y0, x1, y1 = c.home_button.rect
    assert x1 <= 1280 - 8 and x0 >= 1280 - 160 and y0 >= 0 and y1 <= 48        # the notes' column starts at y 48
    assert y1 <= c.toolbar.top and c.home_shown


def test_holding_on_home_asks_to_go_home_and_strokes_stop_at_it():
    c = controller()
    hold(c, c.home_button.centre, 0.6)
    assert not c.home_requested                                                  # not yet: 1 s
    hold(c, c.home_button.centre, 1.2, t0=5.0)
    assert c.home_requested and c.log["press:home"] == 1
    c = controller()
    c.handle([Event("stroke_start", 0.0, c.home_button.centre)])                  # starts on HOME: refused
    c.handle([Event("stroke_point", 0.0, (900.0, 300.0)), Event("stroke_end", 0.0)])
    assert not c.canvas.strokes
    c.handle([Event("stroke_start", 0.0, (900.0, 200.0)), Event("stroke_point", 0.0, (1000.0, 120.0)),
              Event("stroke_point", 0.0, c.home_button.centre), Event("stroke_point", 0.0, (1000.0, 300.0)),
              Event("stroke_end", 0.0)])
    (s,) = c.canvas.strokes.values()
    assert max(p[0] for p in s.points) <= 1000.0                                # ended at HOME, nothing after it


def test_home_hides_while_a_top_right_panel_is_open_and_comes_back():
    c = controller(ai=True)
    c.press("pages")
    assert c.board_open and not c.home_shown
    hold(c, c.home_button.centre, 1.5)
    assert not c.home_requested                                                  # covered: a panel's place
    c.press("pages")
    assert c.home_shown
    c.press("ai")
    assert c.panel is not None and not c.home_shown


def test_home_is_drawn_only_when_shown():
    c = controller()
    r = CanvasRenderer(SIZE)
    x0, y0, x1, y1 = c.home_button.rect
    shown = r.render(c.canvas, c, c.toolbar, mode="hover", cursor=None)
    assert shown[(y0 + y1) // 2, x0 + 8].mean() < 100                           # the dark pill on the white canvas
    c.press("pages")
    hidden = r.render(c.canvas, c, c.toolbar, mode="hover", cursor=None)
    assert (hidden[y0:y1, x0:x1] != shown[y0:y1, x0:x1]).any()


def test_draw_ends_like_esc_when_home_is_held_and_saves_the_board(tmp_path, monkeypatch):
    home = controller().home_button.centre

    def schedule(s, mapper):
        if s < 0.25:
            return OTHER, (300.0, 300.0)
        if s < 0.75:
            return POINT, (300.0 + 600 * (s - 0.25), 300.0)
        if s < 1.0:
            return OTHER, (700.0, 300.0)
        return OTHER, home                                                     # rest on HOME

    code, config, _ = run_tool(draw_tool, tmp_path, monkeypatch, ["draw", "--seconds", "6"], schedule)
    report = json.loads(sorted(config.reports_dir.glob("draw-*.json"))[-1].read_text())
    assert code == 0 and report["home_pressed"] is True and report["duration_s"] < 4.0
    assert report["strokes_on_canvas"] == 1 and json.loads(open(report["canvas"]["json"]).read())["strokes"]
