"""D107 Document Studio, phase 3 (selecting and the AI): a page's words into lines, paragraphs and sentences; what a
hold selects (a sentence, the paragraph, a longer range, an area with its picture); the AI requests through a
stand-in for the project's AI chain (local only unless the Cloud AI switch is on, the content cut and said, what goes
beyond the document kept apart, unusable answers said); the results laid out (each tool, practice's answers, Copy);
and Document Studio's flow: the hand selecting, the four tools, the contextual toolbar, the whole document, the
Cloud AI switch, practice answered by the hand and on the keyboard, earlier results, Try again."""

import time

import numpy as np
import pytest

from invisible_canvas.ai.provider import Reply
from invisible_canvas.canvas import toolbar
from invisible_canvas.studio import ai as sai
from invisible_canvas.studio import selection as S
from invisible_canvas.interaction.engine import Event
from invisible_canvas.studio.app import RESULTS_VIEW, VIEWPORT, DocumentStudio
from invisible_canvas.studio.documents import Word
from invisible_canvas.studio.results import Result, layout, plain

SIZE = (1280, 720)


def words_of(lines, x0=72, y0=80, step=26, height=18, gap_after=()):
    """Words laid out like a page: one list of words per line; an extra gap after the lines in `gap_after`."""
    out, y = [], y0
    for k, line in enumerate(lines):
        x = x0
        for text in line.split():
            w = 9 * len(text)
            out.append(Word(text, (x, y, x + w, y + height)))
            x += w + 6
        y += step + (30 if k in gap_after else 0)
    return out


PAGE = ["Cells are the units of life. The membrane", "controls what enters. Nuclei hold DNA.",
        "Enzymes speed up reactions. They have", "an active site."]


# -- the selection ------------------------------------------------------------------------------------------------------

def test_a_pages_words_are_grouped_into_lines_paragraphs_and_sentences():
    lay = S.layout(list(reversed(words_of(PAGE, gap_after=(1,)))))               # given in any order
    assert [w.text for w in lay.words][:4] == ["Cells", "are", "the", "units"]  # reading order
    assert lay.line[:8] == [0] * 8 and lay.line[8] == 1
    assert lay.para[lay.words.index(next(w for w in lay.words if w.text == "Enzymes"))] == 1   # after the gap
    a, b = lay.span("sentence", 6)                                               # "The membrane controls what enters."
    assert lay.text(a, b) == "The membrane controls what enters."
    a, b = lay.span("paragraph", 0)
    assert lay.text(a, b).endswith("Nuclei hold DNA.")


def test_a_hold_selects_a_sentence_then_its_paragraph_then_grows_to_another_sentence():
    lay = S.layout(words_of(PAGE, gap_after=(1,)))
    sel = S.select_unit(lay, "bio.pdf", 2, 1)
    assert sel.unit == "sentence" and sel.text == "Cells are the units of life." and sel.source == "bio.pdf, page 3"
    para = S.grow(sel, lay, 2)                                                   # again, inside it
    assert para.unit == "paragraph" and para.text.startswith("Cells") and para.text.endswith("DNA.")
    far = S.grow(sel, lay, lay.words.index(next(w for w in lay.words if w.text == "active")))
    assert far.unit == "range" and far.text.startswith("Cells") and far.text.endswith("an active site.")
    assert "\n" in far.text                                                      # paragraphs kept apart
    assert len(S.boxes(far, lay)) == 4                                           # one highlight per line


def test_an_area_takes_the_words_inside_it_and_an_empty_place_has_no_word():
    lay = S.layout(words_of(PAGE))
    first = lay.words[0].box
    assert lay.word_at(first[0] + 2, first[1] + 2) == 0
    assert lay.word_at(500, 600) is None and lay.word_at(first[0] - 3, first[1], slack=4) == 0
    area = S.area_selection(lay, "bio.pdf", 0, (600, 200, 60, 70))               # corners in any order
    assert area.unit == "area" and area.area == (60, 70, 600, 200) and area.text.startswith("Cells")
    assert S.boxes(area, lay) == [area.area]


# -- the AI requests ------------------------------------------------------------------------------------------------------

class Chain:
    """A stand-in for ai.provider.AIProvider: records each request and answers from a queue."""
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def chat(self, kind, system, user, schema, png=None, max_tokens=0, ollama_options=None, timeout_s=None,
             cloud_timeout_s=None, private=False):
        self.calls.append({"kind": kind, "system": system, "user": user, "png": png, "private": private,
                           "options": ollama_options})
        return self.replies.pop(0)


def test_the_content_stays_on_the_laptop_unless_the_cloud_ai_is_switched_on():
    chain = Chain(Reply(True, '{"main_idea": "Cells", "concepts": []}', provider="ollama"),
                  Reply(True, '{"main_idea": "Cells"}', provider="gemini"))
    ai = sai.StudioAI(chain)
    out = ai.analyse("Cells are the units of life.", "bio.pdf, page 1")
    assert out["ok"] and out["provider"] == "ollama" and chain.calls[0]["private"] is True
    assert "SOURCE: bio.pdf, page 1" in chain.calls[0]["user"] and "beyond" in chain.calls[0]["system"]
    assert chain.calls[0]["options"]["num_ctx"] == 8192
    ai.analyse("Cells.", "bio.pdf", png=b"PNG", cloud=True)
    assert chain.calls[1]["private"] is False and chain.calls[1]["png"] == b"PNG"


def test_long_content_is_cut_and_said_and_failures_are_sentences():
    long = "word " * 4000
    content, cut = sai.content_block(long, "big.pdf")
    assert cut and len(content) < sai.MAX_CHARS + 100 and content.endswith("...")
    chain = Chain(Reply(False, error="The AI is unavailable: no internet, and Ollama is not running."),
                  Reply(True, "not json at all", provider="ollama"),
                  Reply(True, 'Here it is: {"overview": "x", "points": []} done', provider="ollama"))
    ai = sai.StudioAI(chain)
    assert ai.summarise("text", "a.pdf") == {"ok": False, "provider": "", "cut": False,
                                             "error": "The AI is unavailable: no internet, and Ollama is not running."}
    assert ai.summarise("text", "a.pdf")["error"].startswith("The AI's answer could not be read")
    assert ai.summarise(long, "a.pdf", detailed=True)["data"]["overview"] == "x"            # JSON inside text: kept
    assert "detailed summary" in chain.calls[2]["user"] and chain.calls[2]["user"].count("word") < 2000


def test_practice_questions_are_cleaned_and_a_chosen_option_is_marked_here():
    questions = [{"kind": "mcq", "question": "Which controls entry?", "options": ["A) Nucleus", "B) Membrane",
                                                                                "C) DNA", "D) Wall"], "answer": 1,
                  "model_answer": "", "explanation": "The membrane controls entry.", "revise": "membranes"},
                 {"kind": "mcq", "question": "Broken", "options": ["only one"], "answer": 3, "model_answer": "",
                  "explanation": "", "revise": ""},
                 {"kind": "short", "question": "What do nuclei hold?", "options": [], "answer": -1,
                  "model_answer": "DNA.", "explanation": "", "revise": "nucleus"}]
    ai = sai.StudioAI(Chain(Reply(True, '{"questions": %s}' % __import__("json").dumps(questions), provider="ollama")))
    out = ai.practice("Cells...", "bio.pdf", level="hard")
    qs = out["data"]["questions"]
    assert [q["question"] for q in qs] == ["Which controls entry?", "What do nuclei hold?"]   # the broken one dropped
    assert qs[0]["options"] == ["Nucleus", "Membrane", "DNA", "Wall"]                       # letters removed
    right, wrong = sai.mark_choice(qs[0], 1), sai.mark_choice(qs[0], 0)
    assert right["verdict"] == "correct" and wrong["verdict"] == "incorrect" and wrong["correct_answer"] == "Membrane"
    assert wrong["revise"] == "membranes" and right["revise"] == ""
    empty = sai.StudioAI(Chain(Reply(True, '{"questions": []}', provider="ollama"))).practice("x", "y")
    assert not empty["ok"] and "questions could not be used" in empty["error"]


def test_an_echoed_deep_learning_title_is_dropped_and_marking_sees_the_answer():
    chain = Chain(Reply(True, '{"title": "DEEP LEARNING: teach the concept", "sections": []}', provider="ollama"),
                  Reply(True, '{"verdict": "correct"}', provider="ollama"))
    ai = sai.StudioAI(chain)
    assert ai.deep("Cells", "bio.pdf")["data"]["title"] == ""
    ai.evaluate({"question": "What do nuclei hold?", "model_answer": "DNA."}, "  genes and DNA ", "Cells", "bio.pdf")
    user = chain.calls[1]["user"]
    assert "STUDENT'S ANSWER: genes and DNA" in user and "MODEL ANSWER: DNA." in user and "mastered" in user


# -- the results ------------------------------------------------------------------------------------------------------------

def _texts(items):
    return [it[3] for it in items if it[0] == "text"]


def test_each_result_is_laid_out_with_what_goes_beyond_the_document_kept_apart():
    r = Result("analyse", "bio.pdf, page 1 (the selection)", status="done", provider="ollama", seconds=12.0,
               data={"main_idea": "Cells are life's units.", "concepts": ["Membranes"], "facts": [],
                     "terms": [{"term": "Nucleus", "meaning": "holds DNA"}], "beyond": ["Viruses are not cells."]})
    texts = _texts(layout(r, 260)[0])
    assert "Analysis" in texts and "Main idea" in texts and "Difficult terms" in texts and "Nucleus" in texts
    beyond = texts.index("Beyond the document")
    assert " ".join(texts[beyond + 1:beyond + 3]).startswith("General knowledge from the AI, not from the")
    assert texts.index("Main idea") < beyond and any("Local AI, on this laptop" in t for t in texts)
    deep = Result("deep", "x", status="done", provider="gemini", data={"title": "Cells", "sections": [
        {"heading": "Introduction", "from_content": True, "blocks": [{"type": "text", "text": "Cells...", "items": []}]},
        {"heading": "Related", "from_content": False, "blocks": [
            {"type": "table", "text": "", "items": ["Part | Job", "Nucleus | DNA"]},
            {"type": "code", "text": "print(1)", "items": ["python"]}]}]})
    items, height = layout(deep, 260)
    texts = _texts(items)
    assert "Beyond the document: general knowledge" in texts and "Nucleus" in texts and "print(1)" in texts
    assert any("sent to Google" in t for t in texts) and height > 200
    assert any(it[0] == "box" for it in items)                                   # the table and the code: boxed


def test_practice_summary_working_and_failed_results_have_their_buttons():
    q = {"kind": "mcq", "question": "Q?", "options": ["a", "b", "c", "d"], "answer": 2, "explanation": "c is right",
         "revise": ""}
    short = {"kind": "short", "question": "Why?", "options": [], "answer": -1, "model_answer": "Because.",
             "explanation": "", "revise": ""}
    r = Result("practice", "x", status="done", provider="ollama", data={"questions": [q, short]}, level="hard")
    targets = [it[1] for it in layout(r, 260)[0] if it[0] == "target"]
    assert targets == ["level:easy", "level:medium", "level:hard", "q:0:opt:0", "q:0:opt:1", "q:0:opt:2", "q:0:opt:3",
                       "q:1:type", "q:1:show"]
    r.answers[0] = sai.mark_choice(q, 0)
    states = {it[1]: it[7] for it in layout(r, 260)[0] if it[0] == "target"}
    assert states["q:0:opt:2"] == "good" and states["q:0:opt:0"] == "bad" and states["level:hard"] == "on"
    assert "Answered 1 of 2 · 0 right so far" in _texts(layout(r, 260)[0])
    s = Result("summarise", "x", status="done", provider="ollama", detailed=True, data={"overview": "o"})
    assert {it[1]: it[7] for it in layout(s, 260)[0] if it[0] == "target"} == {"length:short": "",
                                                                              "length:detailed": "on"}
    assert any(t.startswith("Working") for t in _texts(layout(Result("deep", "x"), 260)[0]))
    failed = Result("deep", "x", status="failed", error="No AI.")
    assert "retry" in [it[1] for it in layout(failed, 260)[0] if it[0] == "target"]
    copy = plain(Result("analyse", "bio.pdf", status="done", provider="ollama", data={"main_idea": "Cells."}))
    assert copy.startswith("Analysis (bio.pdf)") and "Cells." in copy and "Local AI" in copy


# -- Document Studio: selecting by hand, the tools, the switch, practice -----------------------------------------------

class FakeAI:
    """A stand-in StudioAI: answers at once, records what it was given."""
    def __init__(self, ok=True):
        self.calls, self.ok = [], ok

    def _r(self, tool, data, **kw):
        self.calls.append((tool, kw))
        if not self.ok:
            return {"ok": False, "error": "The AI is unavailable: test.", "provider": ""}
        return {"ok": True, "data": data, "provider": "gemini" if kw.get("cloud") else "ollama", "cut": False}

    def analyse(self, text, source, png=None, cloud=False):
        return self._r("analyse", {"main_idea": "Cells."}, text=text, source=source, png=png, cloud=cloud)

    def summarise(self, text, source, detailed=False, png=None, cloud=False):
        return self._r("summarise", {"overview": "Short."}, text=text, source=source, detailed=detailed, cloud=cloud)

    def deep(self, text, source, png=None, cloud=False):
        return self._r("deep", {"title": "Cells", "sections": []}, text=text, source=source, cloud=cloud)

    def practice(self, text, source, level="medium", png=None, cloud=False):
        qs = [{"kind": "mcq", "question": "Which?", "options": ["a", "b", "c", "d"], "answer": 1, "explanation": "b.",
               "revise": "x"}, {"kind": "short", "question": "Why?", "options": [], "answer": -1,
                                "model_answer": "Because.", "explanation": "", "revise": ""}]
        return self._r("practice", {"questions": qs}, text=text, level=level, cloud=cloud)

    def evaluate(self, question, answer, text, source, cloud=False):
        self.calls.append(("evaluate", {"answer": answer}))
        return {"ok": True, "data": {"verdict": "partly correct", "feedback": "Close.", "correct_answer": "Because.",
                                     "mistakes": "The reason.", "revise": "x"}, "provider": "ollama"}


def _studio(tmp_path, ai=None):
    from test_studio_documents import _open, pdf_file
    s = DocumentStudio(SIZE, tmp_path, ai=ai if ai is not None else FakeAI(), clipboard=None)
    _open(s, pdf_file(tmp_path, pages=[["Cells are the units of life. Membranes control entry.",
                                        "Nuclei hold DNA."], ["Enzymes speed up reactions."]]))
    return s


def _word_point(s, page, index):
    box = s.page_layout(page).words[index].box
    x, y, _, _ = s.view.to_viewport(page, box)
    return VIEWPORT.x + x + 4, VIEWPORT.y + y + 4


def _draw(s, points):
    """The pointing finger drawing these wall points (the interaction engine's stroke)."""
    s.handle([Event("stroke_start", 0.0, points[0])] + [Event("stroke_point", 0.0, q) for q in points[1:]]
             + [Event("stroke_end", 0.0, None)])


def _ring(s, page, first, last, pad=7, step=6):
    """A shape drawn round words first..last of a page (wall px): a loop round their boxes."""
    boxes = [s.view.to_viewport(page, s.page_layout(page).words[i].box) for i in range(first, last + 1)]
    x0, y0 = min(b[0] for b in boxes) - pad + VIEWPORT.x, min(b[1] for b in boxes) - pad + VIEWPORT.y
    x1, y1 = max(b[2] for b in boxes) + pad + VIEWPORT.x, max(b[3] for b in boxes) + pad + VIEWPORT.y
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0 + 2)]
    out = []
    for (ax, ay), (bx, by) in zip(corners, corners[1:]):
        n = max(int(max(abs(bx - ax), abs(by - ay)) / step), 1)
        out += [(ax + (bx - ax) * k / n, ay + (by - ay) * k / n) for k in range(n)]
    return out


def _select_words(s, page, first, last):
    """With Select (the default tool), drawing round words first..last."""
    _draw(s, _ring(s, page, first, last))


def _done(s):
    for _ in range(200):
        if s.result.status != "working":
            return s.result
        time.sleep(0.01)
    raise AssertionError("still working")


def test_drawing_round_words_selects_them_and_a_line_along_words_from_the_first_to_the_last(tmp_path):
    # the user (after phase 5): "anything we want to select we draw a circle or something freedrawing like that"
    s = _studio(tmp_path)
    p = _word_point(s, 0, 1)
    _select_words(s, 0, 0, 5)
    assert s.selection.unit == "words" and s.selection.text == "Cells are the units of life."
    assert s.log[-1] == "select:drawn"
    _select_words(s, 0, 0, 10)                                                     # round two lines: both
    assert "Membranes control entry." in s.selection.text and "Nuclei hold DNA." in s.selection.text
    a, b = _word_point(s, 0, 1), _word_point(s, 0, 4)
    _draw(s, [(a[0] + k * (b[0] + 8 - a[0]) / 12, a[1] + 4) for k in range(13)])  # a line along words
    assert s.selection.unit == "range" and s.selection.text == "are the units of" and s.log[-1] == "select:line"
    _select_words(s, 0, 0, 5)
    names = [t.name for t in s.targets()]
    assert names[:3] == ["ctx:analyse", "ctx:summarise", "ctx:clear"]            # beside the selection
    img = s.frame()
    y = int(p[1])
    assert (img[y, int(p[0])] != img[y, VIEWPORT.x + VIEWPORT.w // 2 + 300]).any()  # highlighted
    s.press("ctx:clear")
    assert s.selection is None and not any(n.startswith("ctx:") for n in [t.name for t in s.targets()])


def test_a_still_finger_a_touch_the_pen_or_two_fingers_select_nothing(tmp_path):
    s = _studio(tmp_path)
    p = _word_point(s, 0, 1)
    for k in range(10):                                                            # held still: no more a selection
        s.update(1.0 + k * 0.3, p)
    s.update(5.0, p, two=True)
    s.update(6.0, p, two=True)
    assert s.selection is None
    _draw(s, [p, (p[0] + 5, p[1] + 3), (p[0] + 9, p[1])])                         # a touch, not a shape
    assert s.selection is None
    s.press("pen")
    _select_words(s, 0, 0, 5)                                                      # with the pen: a note, drawn
    assert s.selection is None and s.has_notes()


def test_drawing_round_a_picture_mostly_empty_of_words_selects_an_area_with_its_picture(tmp_path):
    s = _studio(tmp_path)
    view = s.view
    x0, x1 = VIEWPORT.x + view.page_left() + 20, VIEWPORT.x + view.page_left() + view.page_width - 30
    y0, y1 = VIEWPORT.y + 30, VIEWPORT.y + 420                                     # two lines and the empty page
    ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0 + 4)]
    _draw(s, [(a[0] + (b[0] - a[0]) * k / 30, a[1] + (b[1] - a[1]) * k / 30)
              for a, b in zip(ring, ring[1:]) for k in range(30)])
    sel = s.selection
    assert sel.unit == "area" and sel.png is not None and sel.png[:4] == b"\x89PNG" and "Cells" in sel.text
    assert s.log[-1] == "select:area"


def test_the_tools_read_the_selection_or_the_page_or_the_whole_document(tmp_path):
    ai = FakeAI()
    s = _studio(tmp_path, ai)
    s.press("ai:analyse")                                                         # nothing selected: the page shown
    r = _done(s)
    assert ai.calls[-1][1]["source"].endswith("page 1 (the whole page)") and "Nuclei hold DNA." in ai.calls[-1][1]["text"]
    assert r.status == "done" and r.provider == "ollama" and ai.calls[-1][1]["cloud"] is False
    _select_words(s, 0, 0, 5)
    s.press("ctx:summarise")
    _done(s)
    assert ai.calls[-1][0] == "summarise" and ai.calls[-1][1]["text"] == "Cells are the units of life."
    assert "(the selection)" in ai.calls[-1][1]["source"]
    s.press("whole")
    s.press("ai:deep")
    _done(s)
    assert "Enzymes" in ai.calls[-1][1]["text"] and "the whole document" in ai.calls[-1][1]["source"]
    assert len(s.results) == 3 and s.shown_result == 2
    s.press("res:prev")
    assert s.result.tool == "summarise"                                            # earlier results kept


def test_the_cloud_ai_switch_decides_what_may_leave_the_laptop(tmp_path):
    ai = FakeAI()
    s = _studio(tmp_path, ai)
    assert s.cloud is False
    s.press("cloud")
    assert s.cloud and "Gemini" in s.notice
    s.press("ai:analyse")
    r = _done(s)
    assert ai.calls[-1][1]["cloud"] is True and r.provider == "gemini"
    texts = _texts(layout(r, 260)[0])
    assert any("sent to Google" in t for t in texts)                              # said with the answer
    s.press("cloud")
    assert not s.cloud and "stays on this laptop" in s.notice


def test_practice_is_answered_by_the_hand_and_on_the_keyboard(tmp_path):
    ai = FakeAI()
    s = _studio(tmp_path, ai)
    s.press("ai:practice")
    r = _done(s)
    option = next(t for t in s.targets() if t.name == "q:0:opt:0").rect
    assert RESULTS_VIEW.contains((option.x + 5, option.y + 5))
    p = (option.x + 20, option.y + 20)
    s.update(10.0, p)
    s.update(10.0 + toolbar.DWELL_S + 0.01, p)
    assert r.answers[0]["verdict"] == "incorrect" and r.answers[0]["correct_answer"] == "b"
    s.press("q:1:type")
    for ch in "Becaus":
        s.key(ord(ch))
    s.key(8)
    assert r.draft == "Becau"
    s.key(13)
    for _ in range(200):
        if 1 in r.answers:
            break
        time.sleep(0.01)
    assert r.answers[1]["verdict"] == "partly correct" and r.answers[1]["typed"] == "Becau"
    assert ai.calls[-1] == ("evaluate", {"answer": "Becau"})
    s.press("level:hard")
    _done(s)
    assert s.result.level == "hard" and ai.calls[-1][1]["level"] == "hard" and len(s.results) == 2


def test_a_failed_answer_says_why_and_try_again_asks_again(tmp_path):
    ai = FakeAI(ok=False)
    s = _studio(tmp_path, ai)
    s.press("ai:summarise")
    r = _done(s)
    assert r.status == "failed" and r.error == "The AI is unavailable: test."
    ai.ok = True
    s.press("retry")
    assert _done(s).status == "done" and len(ai.calls) == 2 and len(s.results) == 1
    s.press("length:detailed")
    _done(s)
    assert s.result.detailed and ai.calls[-1][1]["detailed"] is True and ai.calls[-1][1]["text"] == r.content


def test_copy_puts_the_answer_on_the_laptops_clipboard_and_the_results_scroll(tmp_path):
    copied = []
    s = _studio(tmp_path)
    s.clipboard = copied.append
    s.press("ai:analyse")
    _done(s)
    s.press("res:copy")
    assert copied and copied[0].startswith("Analysis") and "Pasted" not in s.notice and "Copied" in s.notice
    s.press("res:down")
    assert s.result_scroll == 0.0                                                 # a short answer: nothing to scroll
    img = s.frame()
    assert img[RESULTS_VIEW.y + 10:RESULTS_VIEW.y + 40, RESULTS_VIEW.x:RESULTS_VIEW.right].min() < 120   # its title


def test_no_document_and_no_ai_are_said(tmp_path):
    s = DocumentStudio(SIZE, tmp_path, ai=FakeAI())
    s.press("ai:analyse")
    assert "Open a document first" in s.notice and s.results == []
    assert np.asarray(s.frame()).shape == (720, 1280, 3)
