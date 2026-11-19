"""D107 Document Studio, phase 5 (questions, sessions, selection and annotation, Find): the question request (the
conversation so far, the answer on show, local unless the Cloud AI switch is on); questions laid out with what the
document says apart from general knowledge; asking on the laptop's keyboard and by voice, follow-ups without
selecting again, a new selection asked about; the session kept on the laptop and put back (the board, the answers,
recent documents with their page, zoom and notes; notes only on the same file), Clear session (only Document
Studio's own files); a pointing drag with Select choosing words on a page and on the board; the pen's inks and a
see-through highlighter; Find across the pages."""

import json
import os
import time

import numpy as np

from invisible_canvas.ai.provider import Reply
from invisible_canvas.interaction.engine import Event
from invisible_canvas.studio import ai as sai
from invisible_canvas.studio.app import ASK_BOX, TEXT_AREA, VIEWPORT, DocumentStudio
from invisible_canvas.studio.dictation import Dictation
from invisible_canvas.studio.results import Result, Turn, layout, plain
from invisible_canvas.studio.session import Session

SIZE = (1280, 720)


def _texts(items):
    return [it[3] for it in items if it[0] == "text"]


def _stroke(points):
    return ([Event("stroke_start", 0.0, points[0])] + [Event("stroke_point", 0.0, p) for p in points[1:]]
            + [Event("stroke_end", 0.0, None)])


def _type(s, text, enter=True):
    for ch in text:
        s.key(ord(ch))
    if enter:
        s.key(13)


# -- the question request and its layout -----------------------------------------------------------------------------

def test_a_question_sends_the_conversation_and_the_answer_on_show_and_stays_local_unless_allowed():
    from test_studio_ai import Chain
    ok = '{"answer": "It controls entry.", "from_content": true, "points": [], "beyond": []}'
    chain = Chain(Reply(True, ok, provider="ollama"), Reply(True, ok, provider="gemini"))
    ai = sai.StudioAI(chain)
    history = [(f"Q{k}?", f"A{k}.") for k in range(6)]
    out = ai.ask("What does the membrane do?", "The membrane controls entry.", "bio.pdf, page 1",
                 history=history, explanation="Analysis: " + "word " * 1000)
    user = chain.calls[0]["user"]
    assert out["ok"] and out["data"]["from_content"] and chain.calls[0]["private"] is True
    assert "QUESTION: What does the membrane do?" in user and "SOURCE: bio.pdf, page 1" in user
    assert "Student: Q5?" in user and "Student: Q2?" in user and "Student: Q1?" not in user   # the last 4
    assert "THE EXPLANATION ON SHOW" in user and len(user) < 2500 + 3000                      # cut
    ai.ask("And why?", "x", "bio.pdf", cloud=True)
    assert chain.calls[1]["private"] is False and "EXPLANATION" not in chain.calls[1]["user"]


def test_questions_are_laid_out_with_the_documents_answer_apart_from_general_knowledge():
    r = Result("analyse", "bio.pdf, page 1 (the selection)", "Cells.", status="done",
               data={"main_idea": "Cells are units of life."}, provider="ollama")
    t1 = Turn("What is a cell?", status="done", provider="ollama",
              data={"answer": "The unit of life.", "from_content": True, "points": ["The page says so."],
                    "beyond": ["Cells were named by Hooke."]})
    t2 = Turn("Who discovered DNA?", status="done", provider="gemini",
              data={"answer": "The page does not say.", "from_content": False, "points": [], "beyond": ["Miescher."]})
    t3 = Turn("Why?", status="failed", error="The AI is unavailable.")
    r.turns += [t1, t2, t3]
    items, _ = layout(r, 250)
    texts = _texts(items)
    assert "You asked" in texts and "From the document" in texts and "Not in the document: general knowledge" in texts
    assert any(t.startswith("Beyond the document: general knowledge") for t in texts)
    assert any(it[0] == "target" and it[1] == "turn:2:retry" for it in items)
    assert "What is a cell?" not in plain(r, turns=False) and "What is a cell?" in plain(r)
    board = Result("ask", "Dictation board (the selected words)", "x", status="done")
    board.turns.append(Turn("Q?", status="done", data={"answer": "A.", "from_content": True}))
    assert "From the board" in _texts(layout(board, 250)[0])
    assert r.history() == [("What is a cell?", "The unit of life."), ("Who discovered DNA?", "The page does not say.")]


# -- asking in Document Studio --------------------------------------------------------------------------------------

class AskAI:
    def __init__(self):
        from test_studio_ai import FakeAI
        self.base, self.calls = FakeAI(), []

    def __getattr__(self, name):
        return getattr(self.base, name)

    def ask(self, question, text, source, history=(), explanation="", png=None, cloud=False):
        self.calls.append({"question": question, "text": text, "source": source, "history": list(history),
                           "explanation": explanation, "cloud": cloud})
        return {"ok": True, "provider": "ollama", "cut": False,
                "data": {"answer": f"About {question}", "from_content": True, "points": [], "beyond": []}}


def _doc(tmp_path, ai=None, voice=None, session=None):
    from test_studio_documents import _open, pdf_file
    s = DocumentStudio(SIZE, tmp_path, ai=ai or AskAI(), voice=voice, session=session)
    _open(s, pdf_file(tmp_path, pages=[["Cells are the units of life. Membranes control entry.", "Nuclei hold DNA."],
                                        ["Enzymes speed up reactions. Glucose gives energy."]]))
    return s


def _settle(s, r=None):
    for _ in range(200):
        r = s.result
        if r is not None and all(t.status != "working" for t in r.turns) and r.status != "working":
            return r
        time.sleep(0.01)
    raise AssertionError("still working")


def test_a_typed_question_asks_about_the_page_then_follows_up_without_selecting_again(tmp_path):
    ai = AskAI()
    s = _doc(tmp_path, ai)
    s.update(1.0, None)
    assert s.ask_target()[1].startswith("About notes.pdf, page 1")
    s.press("ask:type")
    assert s.typing_question
    _type(s, "What do membranes do?x", enter=False)
    s.key(8)                                                               # Backspace
    s.key(13)
    r = _settle(s)
    assert r.tool == "ask" and r.source == "notes.pdf, page 1 (the whole page)" and len(r.turns) == 1
    assert ai.calls[-1]["question"] == "What do membranes do?" and "Membranes control entry" in ai.calls[-1]["text"]
    s.update(2.0, None)
    assert s.ask_target()[0] is r                                          # a follow-up now
    s.press("ask:type")
    _type(s, "And nuclei?")
    _settle(s)
    assert len(s.results) == 1 and len(r.turns) == 2
    assert ai.calls[-1]["history"] == [("What do membranes do?", "About What do membranes do?")]
    s.press("ask:type")
    _type(s, "Never sent", enter=False)
    s.key(27)                                                              # Esc: not asked
    assert not s.typing_question and len(r.turns) == 2


def test_a_question_follows_up_an_analysis_until_a_new_selection_is_made(tmp_path):
    from test_studio_ai import _done, _hold_on, _word_point
    ai = AskAI()
    s = _doc(tmp_path, ai)
    s.press("ai:analyse")
    a = _done(s)
    s.update(1.0, None)
    assert s.ask_target()[0] is a and "the analysis of" in s.ask_target()[1]
    s.ask("Explain the main idea simply.")
    _settle(s)
    assert a.turns and ai.calls[-1]["explanation"].startswith("Analysis") and "Main idea" in ai.calls[-1]["explanation"]
    _hold_on(s, _word_point(s, 0, 1), 3.0)                                  # a new selection: asked about it
    s.update(4.0, None)
    assert s.ask_target()[0] is None and "(the selection)" in s.ask_target()[1]
    s.ask("What does this sentence mean?")
    q = _settle(s)
    assert q is not a and q.tool == "ask" and ai.calls[-1]["text"] == "Cells are the units of life."
    s.press("res:prev")                                                    # back to the analysis: its follow-up
    assert s.ask_target()[0] is a


def test_asking_by_voice_takes_the_next_utterance_and_nothing_is_written_on_the_board(tmp_path):
    from test_studio_board import FakeListener
    lis = FakeListener()
    ai = AskAI()
    s = _doc(tmp_path, ai, voice=Dictation(lis, ""))
    s.press("ask:voice")
    assert s.voice_question is not None and lis.requests == [("start", "")]
    lis.events += [("status", "listening", ""), ("text", 1, "What is a nucleus?", 600.0)]
    s.update(1.0, None)
    _settle(s)
    assert ai.calls[-1]["question"] == "What is a nucleus?" and s.voice_question is None
    assert lis.requests[-1] == ("stop", "") and not s.board.has_text           # the mic closed, the board untouched
    s.press("switch")                                                       # dictating on the board: one question
    s.press("voice")
    s.press("ask:voice")
    lis.events += [("text", 2, "Why is it important?", 600.0), ("text", 3, "Back to dictation.", 600.0)]
    s.update(2.0, None)
    _settle(s)
    assert ai.calls[-1]["question"] == "Why is it important?" and s.dictating
    assert s.board.plain_text() == "Back to dictation."
    s.press("ask:voice")
    lis.events += [("status", "listening", "")]
    s.update(3.0, None)
    s.update(3.0 + 13.0, None)                                              # nothing said
    assert s.voice_question is None and "No question heard" in s.notice and s.dictating


def test_no_document_and_no_ai_are_said_when_asking(tmp_path):
    s = DocumentStudio(SIZE, tmp_path, ai=AskAI())
    s.update(1.0, None)
    assert s.ask_target()[1] == "Open a document or dictate first"
    s.ask("Anything?")
    assert "first" in s.notice and not s.results
    s2 = DocumentStudio(SIZE, tmp_path)
    s2.ask("Anything?")
    assert s2.notice == "The AI is not available here."
    s.press("ask:voice")
    assert "not available" in s.notice                                       # no voice given


# -- the session --------------------------------------------------------------------------------------------------------

def test_the_session_is_kept_and_put_back_with_notes_page_and_zoom(tmp_path):
    session = Session(tmp_path / "studio" / "session.json")
    s = _doc(tmp_path, session=session)
    d = s.document
    s.press("pen")
    y = VIEWPORT.y + 120
    s.handle(_stroke([(VIEWPORT.x + 150 + 8 * k, y) for k in range(20)]))
    s.press("zoom:in")
    s.view.go_to(1)
    s.board.write("Kept on the board.")
    s.press("ai:analyse")
    _settle(s)
    s.ask("A question kept too?")
    _settle(s)
    s.cloud = True
    s.close()
    data = json.loads(session.path.read_text("utf-8"))
    assert data["version"] == 1 and data["recent"][0]["name"] == "notes.pdf" and data["recent"][0]["notes"]["0"]
    assert not list(session.path.parent.glob("*.tmp"))                    # written whole, then put in place
    s2 = DocumentStudio(SIZE, tmp_path, session=session)
    assert s2.board.plain_text() == "Kept on the board." and [r.tool for r in s2.results] == ["analyse"]
    assert s2.results[0].turns[0].question == "A question kept too?" and not s2.cloud   # Cloud AI starts off
    assert [t.name for t in s2.recent_targets()] == ["recent:0", "session:clear"]
    s2.press("recent:0")
    from test_studio_documents import _wait
    _wait(s2)
    assert s2.document.name == "notes.pdf" and s2.view.current == 1 and s2.view.zoom > 1.0
    assert len(s2.notes[id(s2.document)][0].strokes) == 1 and "notes:restored" in s2.log
    assert d.path.read_bytes()[:4] == b"%PDF"                               # the file itself untouched


def test_notes_are_not_put_back_on_a_changed_file_and_a_damaged_session_starts_empty(tmp_path):
    session = Session(tmp_path / "studio" / "session.json")
    s = _doc(tmp_path, session=session)
    s.press("pen")
    s.handle(_stroke([(VIEWPORT.x + 150 + 8 * k, VIEWPORT.y + 120) for k in range(20)]))
    s.close()
    path = s.document.path
    os.utime(path, (time.time() + 100, time.time() + 100))                # the file changed since
    s2 = DocumentStudio(SIZE, tmp_path, session=session)
    s2.press("recent:0")
    from test_studio_documents import _wait
    _wait(s2)
    assert not s2.has_notes() and "changed since" in s2.notice
    session.path.write_text("{ not json", "utf-8")
    s3 = DocumentStudio(SIZE, tmp_path, session=session)
    assert not s3.recent and not s3.results and not s3.board.has_content


def test_clear_session_pressed_twice_forgets_everything_and_removes_only_its_own_files(tmp_path):
    folder = tmp_path / "studio"
    session = Session(folder / "session.json", folder / "converted")
    (folder / "converted").mkdir(parents=True)
    (folder / "converted" / "abc.pdf").write_bytes(b"%PDF converted")
    (folder / "converted" / "keep.txt").write_text("not ours to remove")
    s = _doc(tmp_path, session=session)
    s.board.write("Something.")
    s.close()
    user_file = s.document.path
    s.now = 10.0
    s.press("docs")
    assert "session:clear" in [t.name for t in s.doc_rows()]
    s.press("session:clear")
    assert s.recent and "again" in s.notice                                 # once: asks
    s.now = 11.0
    s.press("session:clear")
    assert not s.recent and not s.results and not s.board.has_content and s.document is None
    assert not session.path.exists() and not (folder / "converted" / "abc.pdf").exists()
    assert (folder / "converted" / "keep.txt").exists() and user_file.exists()


# -- selecting by dragging; the pen's inks ------------------------------------------------------------------------------

def test_a_pointing_drag_with_select_chooses_the_words_along_it_on_a_page_and_on_the_board(tmp_path):
    from test_studio_ai import _word_point
    s = _doc(tmp_path)
    a, b = _word_point(s, 0, 1), _word_point(s, 0, 4)
    s.handle(_stroke([a, ((a[0] + b[0]) / 2, a[1]), (b[0] + 2, b[1])]))
    assert s.selection.unit == "range" and s.selection.text == "are the units of" and s.log[-1] == "select:drag"
    s.selection = None
    s.handle(_stroke([a, (a[0] + 3, a[1])]))                               # barely moved: the hold decides
    assert s.selection is None
    s.press("switch")
    s.board.write("Plants make food from light.")
    lay = s.board.word_layout()

    def at(i):
        w = lay.words[i].box
        return s.board.to_screen(((w[0] + w[2]) / 2, (w[1] + w[3]) / 2))
    s.handle(_stroke([at(1), at(2), at(3)]))
    assert s.current_selection.text == "make food from" and s.current_selection.source == "Dictation board"


def test_the_pen_has_inks_and_a_see_through_highlighter_for_each_workspace(tmp_path):
    from test_studio_ai import _word_point
    s = _doc(tmp_path)
    s.press("pen")
    s.press("pen")                                                         # again: the inks
    names = [t.name for t in s.targets() if t.name.startswith("ink:")]
    assert s.palette_open and names == ["ink:red", "ink:blue", "ink:green", "ink:black", "ink:highlight"]
    s.press("ink:highlight")
    assert not s.palette_open and s.ink == {"document": "highlight", "board": "blue"}
    a, b = _word_point(s, 0, 0), _word_point(s, 0, 3)
    y = a[1] + 6
    s.handle(_stroke([(a[0], y), (b[0] + 30, y)]))
    st = next(iter(s.notes[id(s.document)][0].strokes.values()))
    from invisible_canvas.studio import theme as T
    assert tuple(st.color) == T.HIGHLIGHTER and st.width > 10                   # wide, in page units
    img = s.frame()
    band = img[int(y) - 4:int(y) + 4, int(a[0]):int(b[0])].reshape(-1, 3).astype(int)
    assert (band.sum(axis=1) < 200).any()                                     # the words stay dark under it
    yellow = (band[:, 2] > 200) & (band[:, 1] > 180) & (band[:, 0] < 160)
    assert yellow.sum() > 50                                                  # the paper yellow
    s.press("switch")                                                      # the board keeps its own ink
    assert s.tool == "pen" and s.ink["board"] == "blue" and s._pen() == (tuple(T.BALLPOINT), 4.0)


# -- Find ----------------------------------------------------------------------------------------------------------------

def test_find_marks_a_word_on_every_page_and_steps_through_the_matches(tmp_path):
    s = _doc(tmp_path)
    s.key(ord("/"))
    assert s.find is not None and s.find["typing"]
    _type(s, "energy")
    f = s.find
    assert [m[0] for m in f["matches"]] == [1] and f["at"] == 0 and s.log[-1] == "find:1"
    assert s.view.current == 1                                              # the view moved to it
    s.press("find")
    s.key(8)
    _type(s, "", enter=False)
    for _ in range(6):
        s.key(8)
    _type(s, "units of")                                                    # words in a row
    assert len(s.find["matches"]) == 1 and s.find["matches"][0][0] == 0
    s.press("find:type")
    for _ in range(20):
        s.key(8)
    _type(s, "e")                                                           # many: next and previous wrap
    n, at0 = len(s.find["matches"]), s.find["at"]
    assert n > 3
    s.press("find:prev")
    assert s.find["at"] == (at0 - 1) % n
    for _ in range(n):
        s.press("find:next")
    assert s.find["at"] == (at0 - 1) % n                                     # round the end and back
    s.press("find:type")
    for _ in range(5):
        s.key(8)
    _type(s, "zebra")
    assert not s.find["matches"] and "is not in notes.pdf" in s.notice
    img = s.frame()
    assert img.shape == (720, 1280, 3)
    s.key(27)
    assert s.find is None


def test_the_ask_box_and_find_bar_stay_cheap_and_large_enough(tmp_path):
    s = _doc(tmp_path)
    s.press("find")
    _type(s, "cells")
    for k in range(3):
        s.update(1.0 + k * 0.03, (700, 400))
        s.frame((700, 400))
    t = time.perf_counter()
    for k in range(20):
        s.update(2.0 + k * 0.03, (700, 400))
        s.frame((700, 400))
    assert (time.perf_counter() - t) / 20 < 0.03
    for t in s.targets():
        if t.name.startswith(("find:", "ask:", "recent:", "ink:")):
            assert t.rect.h >= 42 and t.rect.w >= 44, t.name
    assert ASK_BOX.bottom <= 720 and TEXT_AREA.right < ASK_BOX.x
    assert np.array_equal(s.frame()[0:1, 0:1], s.frame()[0:1, 0:1])
