"""D107 Document Studio, phase 4 (the dictation board): the board's text (voice writing's own) and the hand's writing
on it with one history; selecting dictated words; the AI on them; dictation through a stand-in listener (the states
the prompt names, the microphone falling back to Windows' default, the texts once, pause, closing); Document Studio:
VOICE opening the board, voice writing's commands, the pen and the eraser through the interaction engine's strokes
on the board and as notes on a document's pages (kept apart from the file, on the same words at any zoom), SWITCH
keeping both workspaces, HOME closing the microphone, and the runner writing with a pointing hand."""

import time
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from invisible_canvas.canvas import toolbar
from invisible_canvas.canvas.voice_text import NEW_PARAGRAPH
from invisible_canvas.interaction.engine import Event, HandInput
from invisible_canvas.studio import board as B
from invisible_canvas.studio.app import (NOTEBOOK, TEXT_AREA, VIEWPORT, DocumentStudio, board_bar,
                                         page_bar)
from invisible_canvas.studio.dictation import DONE_S, Dictation
from invisible_canvas.vision.gestures import POINT

SIZE = (1280, 720)
AREA = (TEXT_AREA.x, TEXT_AREA.y, TEXT_AREA.right, TEXT_AREA.bottom)


def _board() -> B.Board:
    return B.Board(AREA)


def _stroke(points):
    return ([Event("stroke_start", 0.0, points[0])] + [Event("stroke_point", 0.0, p) for p in points[1:]]
            + [Event("stroke_end", 0.0, None)])


def _line(x0, y, x1, step=6):
    return [(float(x), float(y)) for x in range(int(x0), int(x1), step)]


# -- the board: text, handwriting, one history ----------------------------------------------------------------------

def test_dictated_text_wraps_whole_words_on_the_lines_and_the_view_follows_the_end():
    b = _board()
    for k in range(30):
        b.write(f"Sentence number {k} is about photosynthesis in green leaves.")
    lines = b.lines()
    assert len(lines) > b.layout.rows and b.layout.line_height == B.LINE_H
    for line in lines:
        for dx, piece, _ in line.words:                                  # no word crosses the area's right edge
            assert dx + b.layout._w(piece) <= b.layout.width + 1
    assert b.first_line() == len(lines) - b.layout.rows                   # the end in view
    b.scroll_by(3)
    assert b.first_line() == len(lines) - b.layout.rows - 3
    b.scroll_by(10 ** 6)
    assert b.scroll == b.max_scroll and b.first_line() == 0
    b.write("More.")
    assert b.scroll == 0                                                  # writing brings the end back


def test_the_text_and_the_handwriting_share_one_history():
    b = _board()
    b.write("Cells are small.")
    st = B.new_stroke(b, (TEXT_AREA.x + 30, TEXT_AREA.y + 100))
    st.append(b.to_content((TEXT_AREA.x + 200, TEXT_AREA.y + 100)))
    assert b.add_stroke(st)
    b.write("They divide.")
    assert b.undo() and b.plain_text() == "Cells are small." and len(b.ink.strokes) == 1
    assert b.undo() and not b.ink.strokes and b.plain_text() == "Cells are small."      # the stroke's own step
    assert b.redo() and len(b.ink.strokes) == 1
    b.write("New.")                                                       # a new change: nothing left to redo
    assert not b.can_redo
    assert b.clear() and not b.has_content
    assert b.undo() and b.plain_text() == "Cells are small. New." and len(b.ink.strokes) == 1   # all of it back


def test_the_eraser_takes_only_handwriting_and_rubbing_nothing_is_no_step():
    b = _board()
    b.write("Mitochondria release energy.")
    y = TEXT_AREA.y + B.PAD + B.LINE_H // 2                               # over the dictated words
    st = B.new_stroke(b, (TEXT_AREA.x + 20, y))
    for x in range(TEXT_AREA.x + 20, TEXT_AREA.x + 300, 10):
        st.append(b.to_content((x, y)))
    b.add_stroke(st)
    steps = len(b._undo)
    b.begin_erase()
    b.erase_at(b.to_content((TEXT_AREA.x + 160, y)), 26.0)
    assert b.end_erase() and len(b.ink.strokes) == 2                       # cut in two
    assert b.plain_text() == "Mitochondria release energy."                # the text stays
    b.begin_erase()
    b.erase_at(b.to_content((TEXT_AREA.x + 500, TEXT_AREA.y + 380)), 26.0)
    assert not b.end_erase() and len(b._undo) == steps + 1                 # nothing touched: no step


def test_handwriting_stays_beside_its_text_when_the_text_scrolls():
    b = _board()
    b.write("First line.")
    p = (TEXT_AREA.x + 300, TEXT_AREA.y + B.PAD + B.LINE_H // 2)
    st = B.new_stroke(b, p)
    st.append(b.to_content((p[0] + 60, p[1])))
    b.add_stroke(st)
    for k in range(25):                                                   # the view follows the end
        b.write(f"Line {k}.")
        b.text.new_line()
    first = b.first_line()
    assert first > 0
    x, y = b.to_screen(next(iter(b.ink.strokes.values())).points[0])
    assert x == pytest.approx(p[0]) and y == pytest.approx(p[1] - first * B.LINE_H)   # moved up with its line


def _round(lay, i0, i1, pad=5):
    """A shape round words i0..i1 (content coordinates)."""
    boxes = [lay.words[i].box for i in range(i0, i1 + 1)]
    x0, y0 = min(b[0] for b in boxes) - pad, min(b[1] for b in boxes) - pad
    x1, y1 = max(b[2] for b in boxes) + pad, max(b[3] for b in boxes) + pad
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _middle(lay, i):
    w = lay.words[i].box
    return (w[0] + w[2]) / 2, (w[1] + w[3]) / 2


def test_drawing_round_dictated_words_selects_exactly_them_and_a_line_from_the_first_to_the_last():
    from invisible_canvas.studio import selection as S
    b = _board()
    b.write("Plants make food. They need light.")
    b.change(b.text.new_paragraph)
    b.write("Animals eat plants.")
    lay = b.word_layout()
    texts = [w.text for w in lay.words]
    i, j = texts.index("They"), texts.index("light.")
    sel = b.keep(S.lasso(lay, B.NAME, 0, _round(lay, i, j), area_png=False), lay)
    assert sel.unit == "words" and sel.text == "They need light." and sel.source == B.NAME
    line = S.along(lay, B.NAME, 0, [_middle(lay, texts.index("make")), _middle(lay, texts.index("need"))], 8.0)
    assert line.unit == "range" and line.text == "make food. They need"
    assert S.lasso(lay, B.NAME, 0, [(500, 330), (540, 330), (540, 370), (500, 370)], area_png=False) is None
    assert b.valid(sel)
    b.write("Fungi too.")                                                # writing after it: still the same words
    assert b.valid(sel)
    assert b.delete_selection(sel) and b.plain_text() == "Plants make food.\n\nAnimals eat plants. Fungi too."
    assert b.undo() and b.valid(sel)
    b.change(lambda: b.text.delete_words([0]))                           # an earlier word deleted: not the same
    assert not b.valid(sel)


def test_the_board_for_the_ai_is_its_text_and_a_picture_with_the_handwriting():
    b = _board()
    assert b.picture() is None
    b.write("Water boils at 100 degrees.")
    b.change(b.text.new_paragraph)
    b.write("Ice melts at zero.")
    assert b.plain_text() == "Water boils at 100 degrees.\n\nIce melts at zero."
    assert b.text.tokens.count(NEW_PARAGRAPH) == 1
    st = B.new_stroke(b, (TEXT_AREA.x + 40, TEXT_AREA.y + 200))
    st.append(b.to_content((TEXT_AREA.x + 400, TEXT_AREA.y + 260)))
    b.add_stroke(st)
    img = cv2.imdecode(np.frombuffer(b.picture(), np.uint8), cv2.IMREAD_COLOR)
    assert img.shape[1] == TEXT_AREA.w and img.shape[0] >= 260
    assert (img < 100).any() and img[0, 0].tolist() == [255, 255, 255]     # dark text and ink on white


# -- dictation: the listener's states for the board -------------------------------------------------------------------

class FakeListener:
    """A stand-in VoiceListener: what was asked of it; events the test puts in."""
    def __init__(self):
        self.paused = False
        self.events = []
        self.requests = []
        self.closed = 0
        self.status = SimpleNamespace(level=-30.0, device="Microphone Array (test)")
        self.transcriber = SimpleNamespace(preloaded=0)
        self.transcriber.preload = lambda: setattr(self.transcriber, "preloaded", self.transcriber.preloaded + 1)

    def request(self, kind, device=""):
        self.requests.append((kind, device))

    def poll(self):
        out, self.events = self.events, []
        return out

    def close(self):
        self.closed += 1


def test_dictation_says_the_prompts_states_and_hands_each_text_over():
    lis = FakeListener()
    d = Dictation(lis, "")
    assert d.display(0.0)[:2] == ("off", "Voice off")
    d.start()
    assert lis.requests == [("start", "")] and d.active
    lis.events += [("status", "off", ""), ("status", "loading", "")]
    d.poll(0.0)
    assert d.display(0.0)[1] == "Getting ready"
    lis.events += [("status", "listening", "")]
    d.poll(0.1)
    assert d.display(0.1)[1] == "Listening"
    lis.events += [("status", "hearing", "")]
    d.poll(0.2)
    assert d.display(0.2)[:2] == ("hearing", "Listening")
    lis.events += [("status", "writing", "")]
    d.poll(0.3)
    assert d.display(0.3)[1] == "Processing"
    lis.events += [("text", 1, "Hello there.", 812.0), ("status", "listening", "")]
    assert d.poll(1.0) == [(1, "Hello there.", 812.0)]
    assert d.display(1.0)[1] == "Transcription complete"
    assert d.display(1.0 + DONE_S + 0.1)[1] == "Listening"
    d.pause()
    assert lis.paused and d.display(2.0)[1] == "Paused"
    d.resume()
    assert not lis.paused
    lis.events += [("status", "error", "recognition failed: boom")]
    d.poll(3.0)
    assert d.display(3.0)[:2] == ("bad", "Recognition error") and d.active      # one utterance failed: still on
    d.stop()
    assert lis.requests[-1] == ("stop", "") and not d.active and d.display(4.0)[1] == "Voice off"


def test_a_missing_named_microphone_falls_back_to_the_default_and_a_real_failure_is_said():
    lis = FakeListener()
    d = Dictation(lis, "USBAudio")
    d.start()
    lis.events += [("status", "unavailable", 'no microphone named "USBAudio" (found: Microphone Array)')]
    d.poll(0.0)
    assert lis.requests == [("start", "USBAudio"), ("start", "")] and d.active   # Windows' default, quietly
    assert d.display(0.0)[1] == "Getting ready"
    lis.events += [("status", "unavailable", "the microphone could not be opened: busy")]
    d.poll(0.1)
    kind, label, detail = d.display(0.1)
    assert (kind, label) == ("bad", "Microphone unavailable") and "busy" in detail and not d.active
    d2 = Dictation(FakeListener(), "")
    d2.start()
    d2.listener.events += [("status", "error", "the speech model could not be loaded: missing")]
    d2.poll(0.0)
    assert d2.display(0.0)[1] == "Recognition error" and not d2.active
    d2.preload()
    d2.preload()
    time.sleep(0.05)
    assert d2.listener.transcriber.preloaded == 1                         # once
    d2.close()
    time.sleep(0.05)
    assert d2.listener.closed == 1


# -- Document Studio: VOICE, the board, the commands ----------------------------------------------------------------------

def _studio(tmp_path, ai=None, voice=True):
    from test_studio_ai import FakeAI
    lis = FakeListener()
    s = DocumentStudio(SIZE, tmp_path, ai=ai if ai is not None else FakeAI(), voice=Dictation(lis, "") if voice
                       else None)
    return s, lis


def _say(s, lis, *texts, t=1.0):
    n = len(s._seen)
    lis.events += [("text", n + k + 1, text, 700.0) for k, text in enumerate(texts)]
    s.update(t, None)


def test_voice_opens_the_board_and_listens_and_the_bar_stops_and_pauses(tmp_path):
    s, lis = _studio(tmp_path)
    assert s.mode == "document"
    s.press("voice")
    assert s.mode == "board" and s.dictating and lis.requests == [("start", "")]
    lis.events += [("status", "listening", "")]
    s.update(1.0, None)
    names = [t.name for t in s.targets()]
    assert {"dict:toggle", "dict:pause", "board:undo", "board:redo", "board:clear"} <= set(names)
    s.press("dict:pause")
    assert s.voice.paused and lis.paused
    s.press("dict:pause")
    assert not s.voice.paused
    s.press("dict:toggle")
    assert not s.dictating and lis.requests[-1] == ("stop", "")
    s.press("voice")                                                      # on the board, VOICE starts again
    assert s.dictating


def test_dictated_words_are_written_and_voice_writings_commands_edit_them(tmp_path):
    s, lis = _studio(tmp_path)
    s.press("voice")
    _say(s, lis, "The capital of India is Mumbai.", "I mean the capital of India is New Delhi.")
    assert s.board.plain_text() == "The capital of India is New Delhi."
    _say(s, lis, "New paragraph.", "Rivers flow to the sea", "Full stop.", "Lakes are still water.", "Scratch that.")
    assert s.board.plain_text() == "The capital of India is New Delhi.\n\nRivers flow to the sea."
    _say(s, lis, "Delete last word.")
    assert s.board.plain_text().endswith("Rivers flow to the")
    _say(s, lis, "Undo.")
    assert s.board.plain_text().endswith("to the sea.")
    _say(s, lis, "Clear current line.")
    assert "again" in s.notice and s.board.plain_text().endswith("sea.")  # said once: asked to say it again
    _say(s, lis, "Clear current line.", t=2.0)
    assert s.board.plain_text() == "The capital of India is New Delhi."
    _say(s, lis, "Stop listening.", "This is not written.", "Resume listening.", "This is.")
    assert s.board.plain_text() == "The capital of India is New Delhi.\n\nThis is."      # not the paused one
    lis.events += [("text", 2, "Again the second.", 1.0)]                 # a number seen before: not again
    s.update(3.0, None)
    assert "Again" not in s.board.plain_text()
    assert [e.get("ignored") for e in s.voice_log if e["text"] == "This is not written."] == ["paused"]


def test_a_microphone_failure_is_shown_with_its_reason(tmp_path):
    s, lis = _studio(tmp_path)
    s.press("voice")
    lis.events += [("status", "unavailable", "the microphone could not be opened: device unavailable")]
    s.update(1.0, None)
    assert s.notice.startswith("Microphone unavailable:") and "device unavailable" in s.notice
    assert not s.dictating and s.log[-1] == "voice:unavailable"
    img = s.frame()
    r = board_bar()[0][1]
    red = img[r.y + 6:r.y + 20, r.x + 10:r.x + 200].reshape(-1, 3)
    assert ((red[:, 2].astype(int) - red[:, 1]) > 80).any()               # the state said in red


def test_switch_keeps_both_workspaces_and_stops_dictation(tmp_path):
    from test_studio_ai import _select_words, _studio as doc_studio
    s = doc_studio(tmp_path)
    lis = FakeListener()
    s.voice = Dictation(lis, "")
    s.view.go_to(1)
    page, scroll = s.view.current, s.view.scroll
    s.view.go_to(0)
    _select_words(s, 0, 0, 5)                                              # a sentence selected on the document
    doc_sel = s.selection
    s.view.go_to(1)
    s.press("voice")
    _say(s, lis, "Notes from the lesson.", t=3.0)
    s.press("pen")
    s.handle(_stroke(_line(TEXT_AREA.x + 40, TEXT_AREA.y + 200, TEXT_AREA.x + 300)))
    s.press("switch")
    assert s.mode == "document" and not s.dictating and "Dictation stopped" in s.notice
    assert s.view.current == page and s.view.scroll == scroll and s.selection is doc_sel   # all as it was
    s.press("switch")
    assert s.board.plain_text() == "Notes from the lesson." and len(s.board.ink.strokes) == 1


# -- the pen and the eraser ------------------------------------------------------------------------------------------------

def test_the_pen_writes_on_the_board_and_a_stroke_from_a_button_or_onto_one_is_cut(tmp_path):
    s, _ = _studio(tmp_path)
    s.press("switch")
    s.press("pen")
    s.handle(_stroke(_line(TEXT_AREA.x + 40, TEXT_AREA.y + 150, TEXT_AREA.x + 400)))
    assert len(s.board.ink.strokes) == 1 and s.log[-1] == "board:stroke"
    bar = board_bar()[1][1]                                                # starting on the bar's Start: nothing
    s.handle(_stroke([(bar.x + 10, bar.y + 10), (TEXT_AREA.x + 100, TEXT_AREA.y + 100)]))
    assert len(s.board.ink.strokes) == 1 and "ink:refused" in s.log
    y = TEXT_AREA.bottom - 30                                              # running off the board onto the toolbar
    s.handle(_stroke([(TEXT_AREA.x + 100, y), (TEXT_AREA.x + 100, y + 20), (TEXT_AREA.x + 100, 700),
                      (TEXT_AREA.x + 100, y + 10)]))
    st = list(s.board.ink.strokes.values())[-1]
    assert len(s.board.ink.strokes) == 2 and max(p[1] for p in st.points) <= TEXT_AREA.h   # ended at the edge
    s.press("select")                                                      # SELECT: pointing writes nothing
    s.handle(_stroke(_line(TEXT_AREA.x + 40, TEXT_AREA.y + 300, TEXT_AREA.x + 400)))
    assert len(s.board.ink.strokes) == 2


def test_the_eraser_the_bars_undo_redo_and_clear_pressed_twice(tmp_path):
    s, _ = _studio(tmp_path)
    s.press("switch")
    s.board.write("Keep this text.")
    s.press("pen")
    s.handle(_stroke(_line(TEXT_AREA.x + 40, TEXT_AREA.y + 200, TEXT_AREA.x + 400)))
    s.press("eraser")
    s.handle(_stroke([(TEXT_AREA.x + 220, TEXT_AREA.y + 180 + d) for d in range(0, 40, 4)]))
    assert len(s.board.ink.strokes) == 2 and s.board.plain_text() == "Keep this text."
    s.press("board:undo")
    assert len(s.board.ink.strokes) == 1
    s.press("board:redo")
    assert len(s.board.ink.strokes) == 2
    s.now = 10.0
    s.press("board:clear")
    assert s.board.has_content and "again" in s.notice                     # once: asks
    s.now = 11.0
    s.press("board:clear")
    assert not s.board.has_content
    s.key(ord("z"))                                                        # z: undo
    assert s.board.plain_text() == "Keep this text." and len(s.board.ink.strokes) == 2
    s.now = 30.0
    s.press("board:clear")
    s.now = 30.0 + 6.0                                                     # too late: asks again
    s.press("board:clear")
    assert s.board.has_content


def test_notes_on_a_document_stay_on_their_words_at_any_zoom_and_never_touch_the_file(tmp_path):
    from test_studio_ai import _studio as doc_studio
    s = doc_studio(tmp_path)
    d = s.document
    path_bytes = d.path.read_bytes()
    before = d.render(0, 400).copy()
    word = s.page_layout(0).words[2].box                                   # under words of page 1
    x0, y0, _, y1 = s.view.to_viewport(0, word)
    x1 = s.view.to_viewport(0, s.page_layout(0).words[6].box)[2]
    s.press("pen")
    s.handle(_stroke(_line(VIEWPORT.x + x0, VIEWPORT.y + y1 + 3, VIEWPORT.x + x1)))
    notes = s.notes[id(d)][0]
    assert len(notes.strokes) == 1 and "notes:stroke" in s.log
    st = next(iter(notes.strokes.values()))
    px, py = st.points[0]                                                  # page units
    assert word[0] - 2 <= px <= word[2] and word[3] <= py <= word[3] + 12
    s.press("zoom:in")
    s.press("zoom:in")
    vx, vy, _, _ = s.view.to_viewport(0, (px, py, px, py))
    wx0, _, _, wy1 = s.view.to_viewport(0, word)
    assert abs(vx - wx0) < 8 * s.view.zoom and 0 <= vy - wy1 < 16 * s.view.zoom   # still under that word
    s.press("zoom:fit")
    s.press("eraser")
    mid = ((x0 + x1) / 2 + VIEWPORT.x, y1 + 3 + VIEWPORT.y)
    s.handle(_stroke([mid, (mid[0] + 2, mid[1])]))
    assert len(notes.strokes) == 2                                          # cut where it was rubbed
    assert d.path.read_bytes() == path_bytes and np.array_equal(d.render(0, 400), before)   # the file untouched
    assert "notes:undo" in [t.name for t in s.targets()]
    s.press("notes:undo")
    assert len(notes.strokes) == 1
    s.key(ord("y"))
    assert len(notes.strokes) == 2
    img = s.frame()
    red = img[VIEWPORT.y:VIEWPORT.bottom, VIEWPORT.x:VIEWPORT.right].reshape(-1, 3).astype(int)
    assert ((red[:, 2] - red[:, 1] > 100) & (red[:, 2] > 150)).sum() > 20   # the red notes drawn on the page


def test_a_stroke_on_the_page_bar_or_off_the_pages_writes_nothing(tmp_path):
    from test_studio_ai import _studio as doc_studio
    s = doc_studio(tmp_path)
    s.press("pen")
    r = next(r for name, r, _ in page_bar() if name == "page:next")
    s.handle(_stroke([(r.x + 5, r.y + 5), (r.x + 30, r.y + 30)]))
    left = s.view.page_left() + VIEWPORT.x
    s.handle(_stroke([(left - 12, VIEWPORT.y + 100), (left - 6, VIEWPORT.y + 140)]))   # the desk beside the page
    assert not s.has_notes() and s.log.count("ink:refused") == 2


# -- selecting on the board, and the AI on it ---------------------------------------------------------------------------

def test_drawing_round_dictated_words_selects_them_then_delete_or_the_ai_tools_use_them(tmp_path):
    from test_studio_ai import FakeAI, _done
    ai = FakeAI()
    s, lis = _studio(tmp_path, ai=ai)
    s.press("voice")
    _say(s, lis, "Photosynthesis makes glucose. It needs light.")
    lay = s.board.word_layout()
    ring = [s.board.to_screen(q) for q in _round(lay, 3, 5)]               # round "It needs light."
    ring.append(ring[0])
    s.handle(_stroke([(a[0] + (b[0] - a[0]) * k / 10, a[1] + (b[1] - a[1]) * k / 10)
                      for a, b in zip(ring, ring[1:]) for k in range(10)]))
    sel = s.current_selection
    assert sel is not None and sel.text == "It needs light." and s.log[-1] == "board:select:drawn"
    names = [t.name for t in s.ctx_targets()]
    assert names == ["ctx:analyse", "ctx:summarise", "ctx:delete", "ctx:clear"]
    s.press("ctx:analyse")
    r = _done(s)
    assert ai.calls[-1][1]["text"] == "It needs light." and r.source == "Dictation board (the selected words)"
    s.press("ctx:delete")
    assert s.board.plain_text() == "Photosynthesis makes glucose." and s.current_selection is None
    s.press("board:undo")
    assert s.board.plain_text().endswith("It needs light.")


def test_the_ai_on_the_whole_board_gets_its_text_and_with_handwriting_its_picture(tmp_path):
    from test_studio_ai import FakeAI, _done
    ai = FakeAI()
    s, lis = _studio(tmp_path, ai=ai)
    s.press("switch")
    s.press("ai:analyse")
    assert "board first" in s.notice and not ai.calls                       # an empty board: said
    s.board.write("Gravity pulls things down.")
    s.press("ai:summarise")
    _done(s)
    assert ai.calls[-1][1]["text"] == "Gravity pulls things down." and "png" not in ai.calls[-1][1]
    s.press("pen")
    s.handle(_stroke(_line(TEXT_AREA.x + 40, TEXT_AREA.y + 200, TEXT_AREA.x + 300)))
    s.press("ai:analyse")
    r = _done(s)
    assert ai.calls[-1][1]["png"] is not None and r.source.endswith("with handwriting)")
    s.press("whole")
    assert s.whole and "whole board" in s.notice
    s.press("switch")
    assert not s.whole                                                     # each workspace its own


# -- leaving, the runner and the hand -------------------------------------------------------------------------------------

def test_home_and_esc_close_the_microphone(tmp_path):
    s, lis = _studio(tmp_path)
    s.press("voice")
    assert s.press("home") == "home" and not s.dictating
    time.sleep(0.05)
    assert lis.closed == 1
    s2, lis2 = _studio(tmp_path)
    s2.press("voice")
    assert s2.key(27) == "home"
    time.sleep(0.05)
    assert lis2.closed == 1


class _Projector:
    def __init__(self):
        self.shown = 0

    def show(self, img):
        self.shown += 1


def test_the_runner_writes_with_the_pointing_finger_through_the_interaction_engine(tmp_path, monkeypatch):
    from invisible_canvas.tools import studio as studio_tool
    monkeypatch.setattr(studio_tool.cv2, "pollKey", lambda: -1)
    s, lis = _studio(tmp_path)
    s.press("switch")
    s.press("pen")
    xs = list(range(TEXT_AREA.x + 40, TEXT_AREA.x + 400, 12))
    y = TEXT_AREA.y + 200

    class Hand:
        def __init__(self):
            self.k = 0
            self.shape = self.frame = self.landmarks = None
            self.input = None

        def read(self):
            time.sleep(0.005)
            k, self.k = self.k, self.k + 1
            if k < len(xs):                                                 # pointing, moving right
                p = (float(xs[k]), float(y))
                self.input = HandInput(POINT, p, p, p)
                return p, None
            self.input = None                                               # the hand gone: the pen lifts
            return None, None
    session = SimpleNamespace(projector=_Projector(), operator=SimpleNamespace(show=lambda *a, **k: None),
                              camera=SimpleNamespace(latest=lambda: None))
    out = studio_tool.run_in_home(session, Hand(), [], s, seconds=1.2)
    assert out == "home" and session.projector.shown > 10
    strokes = list(s.board.ink.strokes.values())
    assert len(strokes) == 1 and strokes[0].points[-1][0] > strokes[0].points[0][0] + 200
    time.sleep(0.05)
    assert lis.closed == 1                                                  # closed whichever way it ended


def test_the_board_is_drawn_with_its_bar_text_and_ink_and_a_frame_stays_cheap(tmp_path):
    s, lis = _studio(tmp_path)
    s.press("voice")
    lis.events += [("status", "listening", "")]
    _say(s, lis, "Energy cannot be created or destroyed.")
    s.press("pen")
    s.handle(_stroke(_line(TEXT_AREA.x + 40, TEXT_AREA.y + 260, TEXT_AREA.x + 400)))
    img = s.frame((700, 400))
    text_row = img[TEXT_AREA.y + B.PAD + 8:TEXT_AREA.y + B.PAD + B.LINE_H - 8, TEXT_AREA.x + B.PAD:TEXT_AREA.x + 300]
    assert (text_row.sum(axis=2) < 250).sum() > 100                         # dark dictated words
    ink = img[TEXT_AREA.y + 255:TEXT_AREA.y + 266, TEXT_AREA.x + 60:TEXT_AREA.x + 380].reshape(-1, 3).astype(int)
    assert ((ink[:, 0] - ink[:, 2]) > 60).sum() > 100                       # the blue ballpoint
    assert NOTEBOOK.contains((TEXT_AREA.x, TEXT_AREA.y)) and NOTEBOOK.contains((TEXT_AREA.right - 1,
                                                                                TEXT_AREA.bottom - 1))
    for k in range(3):
        s.update(2.0 + k * 0.03, (700, 400))
        s.frame((700, 400))
    t = time.perf_counter()
    for k in range(20):
        s.update(3.0 + k * 0.03, (700, 400))
        s.frame((700, 400))
    assert (time.perf_counter() - t) / 20 < 0.025                           # text set once, pasted after (~5 ms)
    rects = [t.rect for t in s.targets() if t.name.startswith(("dict:", "board:"))]
    for r in rects:
        assert r.h >= 42 and r.w >= 42                                      # big enough for a hand
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            assert a.right <= b.x or b.right <= a.x or a.bottom <= b.y or b.bottom <= a.y
    assert toolbar.DWELL_S > 0
