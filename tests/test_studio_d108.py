"""D108 (the user, after D107: "in document one make the scroll more smooth ... the select option is not good, the
holding one; make it like we select the select button and anything we want to select we draw a circle or something
freedrawing like that ... improve the app logo of astra, document one and also ai learning, it looks like ai
generated"): the pages and the results glide after the hand and carry on after a flick; the next pages are drawn
ahead; drawing round words selects exactly those inside (across lines), shown while drawn; Astraa's new mark."""

import time

import numpy as np
import pytest
from test_studio_ai import FakeAI, _draw, _studio, _word_point

from invisible_canvas.studio import viewer as V
from invisible_canvas.studio.app import RESULTS_VIEW, VIEWPORT, DocumentStudio


def _long(tmp_path, pages=6):
    from test_studio_documents import _open, pdf_file
    s = DocumentStudio((1280, 720), tmp_path, ai=FakeAI())
    _open(s, pdf_file(tmp_path, "long.pdf", pages=[[f"Page {k + 1} line {j}." for j in range(20)]
                                                   for k in range(pages)]))
    return s


def test_a_flick_carries_the_pages_on_slowing_down_and_stops_at_the_end(tmp_path):
    s = _long(tmp_path)
    x, y = VIEWPORT.x + 300, VIEWPORT.y + 400
    t = 1.0
    s.update(t, (x, y), two=True)
    for k in range(1, 7):                                                  # a quick flick up: 40 px a frame
        t += 1 / 30
        s.update(t, (x, y - 40 * k), two=True)
    target = s.view.target[0]
    speeds = []
    last = s.view.scroll
    for k in range(75):                                                    # let go (2.5 s)
        t += 1 / 30
        s.update(t, None)
        speeds.append(s.view.scroll - last)
        last = s.view.scroll
    assert s.view.scroll > target + 300                                    # it carried on past where the hand left it
    assert speeds[5] > speeds[20] > speeds[35] >= 0                        # slowing down (about 1.5 s)
    assert not s.view.moving                                                # and stopped
    s.update(t + 1, (x, y), two=True)                                       # a slow drag: no fling
    for k in range(1, 30):
        s.update(t + 1 + k / 30, (x, y - 2 * k), two=True)
    s.update(t + 3, None)
    assert s.view.velocity == (0.0, 0.0)


def test_the_view_glides_within_the_document_and_the_keys_still_jump(tmp_path):
    s = _long(tmp_path)
    v = s.view
    v.glide_by(-500)                                                       # above the top: held at 0
    assert v.target == (0.0, 0.0)
    v.fling(-3000)
    for _ in range(30):
        v.advance(1 / 30)
    assert v.scroll == 0.0 and not v.moving                                 # stopped at the top
    v.glide_by(10 ** 6)
    assert v.target[0] == v.max_scroll
    s.key(0x220000)                                                        # PgDn: at once, the glide stopped
    assert v.target is None and v.scroll == pytest.approx(v.vh * 0.9)


def test_the_next_pages_are_drawn_ahead_in_the_background(tmp_path):
    s = _long(tmp_path)
    d, v = s.document, s.view
    w = v.page_width
    d._renders.pop((1, w), None)
    v.prefetch()
    for _ in range(100):
        if (1, w) in d._renders:
            break
        time.sleep(0.02)
    assert (1, w) in d._renders                                            # page 2 ready before it is seen


def test_the_results_glide_after_the_hand(tmp_path):
    from invisible_canvas.studio.results import Result
    s = _studio(tmp_path)
    s.results.append(Result("analyse", "notes.pdf", "x", status="done", provider="ollama", data={
        "main_idea": "Cells are the units of life.", "concepts": ["A long point about cells and membranes. " * 3] * 12}))
    s.shown_result = 0                                                     # a long answer
    x, y = RESULTS_VIEW.x + 100, RESULTS_VIEW.y + 300
    s.update(1.0, (x, y), two=True)
    s.update(1.1, (x, y - 120), two=True)
    assert s._result_target is not None and 0 < s.result_scroll < s._result_target
    for k in range(15):
        s.update(1.13 + k * 0.03, (x, y - 120), two=True)
    assert s.result_scroll == pytest.approx(min(120 * 1.5, s._result_items()[1] - RESULTS_VIEW.h), abs=1.0)
    s.press("res:up")                                                      # the arrows glide too
    assert s._result_target is not None


def test_drawing_round_words_across_lines_takes_exactly_those_inside_and_the_shape_shows_while_drawn(tmp_path):
    s = _studio(tmp_path)
    lay = s.page_layout(0)
    view = s.view
    first = [i for i in range(len(lay.words)) if lay.line[i] == 0]
    second = [i for i in range(len(lay.words)) if lay.line[i] == 1]
    i, j = first[2], second[0]                                            # a strip down through two lines
    bi, bj = view.to_viewport(0, lay.words[i].box), view.to_viewport(0, lay.words[j].box)
    x0 = VIEWPORT.x + min(bi[0], bj[0]) - 4
    x1 = VIEWPORT.x + max(bi[2], bj[2]) + 4
    y0, y1 = VIEWPORT.y + bi[1] - 8, VIEWPORT.y + bj[3] + 8
    ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0 + 2)]
    pts = [(p[0] + (q[0] - p[0]) * k / 20, p[1] + (q[1] - p[1]) * k / 20) for p, q in zip(ring, ring[1:])
           for k in range(20)]
    from invisible_canvas.interaction.engine import Event
    s.handle([Event("stroke_start", 0.0, pts[0])] + [Event("stroke_point", 0.0, q) for q in pts[1:40]])
    img = s.frame((pts[39][0], pts[39][1]))
    seg = img[int(y0) - 3:int(y0) + 4, int(x0) + 20:int(x1) - 20].reshape(-1, 3).astype(int)
    assert ((seg[:, 0] > 150) & (seg[:, 2] < 90)).sum() > 30               # the shape drawn so far, in blue
    seg = s.frame(None)[int(y0) - 3:int(y0) + 4, int(x0) + 20:int(x1) - 20].reshape(-1, 3).astype(int)
    assert ((seg[:, 0] > 150) & (seg[:, 2] < 90)).sum() > 30               # also on a frame without the hand (live)
    s.handle([Event("stroke_point", 0.0, q) for q in pts[40:]] + [Event("stroke_end", 0.0, None)])
    sel = s.selection
    assert sel.unit == "words" and i in sel.picked and j in sel.picked
    assert tuple(sel.picked) != tuple(range(sel.first, sel.last + 1))     # exactly inside: not all between
    assert lay.words[first[-1]].text not in sel.text.split()                # the line's end, outside, not taken


def test_astraas_mark_is_the_a_and_its_ring_with_no_swoosh_or_star():
    from invisible_canvas.browser import start_page
    svg = start_page.mark_svg()
    assert "<polygon" in svg and "<ellipse" in svg and "clip-path" in svg and "#F0A020" in svg
    assert not hasattr(start_page, "STAR") and not hasattr(start_page, "SWOOSH")
    dark = start_page.mark_svg(dark=True)
    assert "#FFFFFF" in dark and 'width="40"' in start_page.mark_svg(size=40)
    from invisible_canvas.canvas import app_icons
    pic = app_icons.icon("astraa", 112)
    m = app_icons.margin(112)
    centre = pic[m + 20:m + 92, m + 20:m + 92, :3]
    assert (centre.min(axis=2) > 235).sum() > 300                          # the white A
    assert ((centre[..., 2] > 220) & (centre[..., 0] < 110)).sum() > 40      # the amber ring
    assert np.ptp(pic[m + 4, m + 40:m + 72, :3], axis=0).max() < 12         # a plain navy tile, no gloss
