"""D107 Document Studio, phase 2 (documents and the viewer): opening every kind of file (PDF with its words and
their places, text laid out in pages, pictures and scanned pages read by Windows' OCR, Word / PowerPoint through
Office with a stand-in runner), what cannot be opened and why, the background loader, the page layout (scroll, zoom,
fit width, page <-> viewport), and Document Studio's open flow, page bar, Documents list, keys and two-finger scroll."""

import subprocess
import time
from pathlib import Path

import numpy as np
import pytest

from invisible_canvas.canvas import toolbar
from invisible_canvas.studio import app as studio_app
from invisible_canvas.studio import documents as docs
from invisible_canvas.studio.app import VIEWPORT, DocumentStudio
from invisible_canvas.studio.viewer import GAP, SIDE, TOP_PAD, ZOOMS, DocView

SIZE = (1280, 720)


def make_pdf(pages: list[list[str]], size=(612, 792)) -> bytes:
    """A small real PDF: each page's lines in Helvetica 18 pt from the top left (72 pt in)."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for lines in pages:
        text = "BT /F1 18 Tf 72 %d Td " % (size[1] - 90) + " ".join(
            "(%s) Tj 0 -26 Td" % ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for ln in lines) + " ET"
        objs.append(f"<< /Length {len(text)} >>\nstream\n{text}\nendstream")
        content = len(objs)
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {size[0]} {size[1]}] "
                    f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content} 0 R >>")
        kids.append(len(objs))
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>"
    out, offsets = b"%PDF-1.4\n", []
    for k, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{k} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


def pdf_file(tmp_path, name="notes.pdf", pages=None) -> Path:
    p = tmp_path / name
    p.write_bytes(make_pdf(pages or [["Photosynthesis makes glucose.", "Plants use light energy."],
                                     ["Respiration releases energy."], ["Enzymes are catalysts."]]))
    return p


def text_picture(lines, size=(1100, 360)):
    from PIL import Image, ImageDraw, ImageFont
    from invisible_canvas.canvas.text import font_path
    img = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(str(font_path("georgia.ttf")), 38)
    for k, ln in enumerate(lines):
        d.text((50, 50 + 70 * k), ln, fill="black", font=f)
    return img


def _has_ocr() -> bool:
    try:
        import winrt.windows.media.ocr  # noqa: F401
        return True
    except ImportError:
        return False


# -- opening documents ---------------------------------------------------------------------------------------------------

def test_a_pdf_opens_with_its_pages_sizes_and_words_in_their_places(tmp_path):
    d = docs.open_document(pdf_file(tmp_path), tmp_path / "data")
    assert d.kind == "pdf" and d.kind_name == "PDF" and d.count == 3 and d.size(0) == (612.0, 792.0)
    page = d.text(0)
    assert page.source == "text" and [w.text for w in page.words][:3] == ["Photosynthesis", "makes", "glucose."]
    x0, y0, x1, y1 = page.words[0].box
    assert 70 <= x0 <= 74 and 60 <= y0 < y1 <= 95                                # top-left origin, 72 pt in
    second = page.words[3]                                                        # "Plants": the next line, lower
    assert second.text == "Plants" and second.box[1] > page.words[0].box[3] - 2
    img = d.render(0, 400)
    assert img.shape == (518, 400, 3) and img.mean() > 200 and img.min() < 100    # a white page with dark text
    assert d.render(0, 400) is img                                                # cached
    d.close()


def test_words_are_split_at_spaces_line_breaks_and_bullets():
    chars = [(c, 10 * k, 0, 10 * k + 9, 12) for k, c in enumerate("ab cd")]
    chars += [("�", 60, 0, 66, 12), ("e", 70, 0, 79, 12),                    # an Office bullet, then a word
              ("f", 0, 20, 9, 32)]                                                # the next line with no space
    words = docs._group_words(chars)
    assert [w.text for w in words] == ["ab", "cd", "e", "f"]
    assert words[0].box == (0, 0, 19, 12) and words[3].box == (0, 20, 9, 32)


def test_a_text_file_is_laid_out_in_pages_and_its_words_are_where_they_are_drawn(tmp_path):
    p = tmp_path / "notes.txt"
    p.write_text("Newton's laws of motion\n\n" + "Every action has an equal and opposite reaction. " * 220,
                 encoding="utf-8")
    d = docs.open_document(p, tmp_path)
    assert d.kind == "text" and d.count >= 2 and d.size(0) == (794.0, 1123.0)
    words = d.text(0).words
    assert words[0].text == "Newton's" and d.text(0).source == "text"
    for w in words:
        assert docs.TEXT_MARGIN <= w.box[0] and w.box[2] <= 794 - docs.TEXT_MARGIN + 1
        assert w.box[3] <= 1123 - docs.TEXT_MARGIN + docs.TEXT_LEADING
    img = d.render(0, 794)
    x0, y0, x1, y1 = (int(v) for v in words[0].box)
    assert img[y0:y1, x0:x1].min() < 120                                          # ink where the word is


def test_a_text_file_in_utf16_or_cp1252_is_read(tmp_path):
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    a.write_text("Café résumé", encoding="utf-16")
    b.write_bytes("Café".encode("cp1252"))
    assert [w.text for w in docs.open_document(a, tmp_path).text(0).words] == ["Café", "résumé"]
    assert docs.open_document(b, tmp_path).text(0).words[0].text == "Café"


@pytest.mark.skipif(not _has_ocr(), reason="Windows OCR (winrt) not installed")
def test_a_picture_and_a_scanned_page_are_read_by_windows_ocr(tmp_path):
    img = text_picture(["Photosynthesis makes glucose", "from carbon dioxide and water."])
    img.save(tmp_path / "photo.png")
    img.save(tmp_path / "scan.pdf")                                               # a PDF with no text, only a picture
    photo = docs.open_document(tmp_path / "photo.png", tmp_path)
    page = photo.text(0)
    assert photo.kind == "picture" and page.source == "ocr"
    assert {"Photosynthesis", "glucose", "carbon"} <= {w.text for w in page.words}
    first = next(w for w in page.words if w.text == "Photosynthesis")
    assert 40 <= first.box[0] <= 60 and 45 <= first.box[1] <= 70                   # where it was drawn (px)
    scan = docs.open_document(tmp_path / "scan.pdf", tmp_path)
    page = scan.text(0)
    assert page.source == "ocr" and "Photosynthesis" in {w.text for w in page.words}
    w = next(w for w in page.words if w.text == "Photosynthesis")
    assert 30 <= w.box[0] <= 70                                                   # in the page's own units


def test_office_files_are_converted_by_office_once_and_the_original_is_untouched(tmp_path):
    original = tmp_path / "lesson.docx"
    original.write_bytes(b"pretend docx")
    calls = []

    def runner(cmd, env, **kw):
        calls.append((cmd[-1], env["IC_IN"], env["IC_OUT"]))
        Path(env["IC_OUT"]).write_bytes(make_pdf([["Converted by Word."]]))
        return subprocess.CompletedProcess(cmd, 0, "", "")
    pdf = docs.office_to_pdf(original, "word", tmp_path / "converted", runner=runner)
    script, src, out = calls[0]
    assert "Word.Application" in script and "ExportAsFixedFormat" in script and "$true" in script   # read-only
    assert Path(src) == original.resolve() and pdf.is_file() and pdf.suffix == ".pdf"
    assert docs.office_to_pdf(original, "word", tmp_path / "converted", runner=runner) == pdf and len(calls) == 1
    assert original.read_bytes() == b"pretend docx"
    ppt = tmp_path / "slides.pptx"
    ppt.write_bytes(b"pretend pptx")
    docs.office_to_pdf(ppt, "powerpoint", tmp_path / "converted", runner=runner)
    assert "PowerPoint.Application" in calls[1][0] and "SaveAs($env:IC_OUT, 32)" in calls[1][0]
    d = docs.open_document(original, tmp_path, convert=lambda p, k, f: docs.office_to_pdf(p, k, f, runner=runner))
    assert d.kind_name == "Word" and d.shown_as == pdf and d.text(0).words[0].text == "Converted"


def test_office_failures_say_what_went_wrong(tmp_path):
    f = tmp_path / "lesson.docx"
    f.write_bytes(b"x")

    def missing(cmd, env, **kw):
        return subprocess.CompletedProcess(cmd, 1, "", "Retrieving the COM class factory ... 80040154 Class not registered")

    def slow(cmd, env, **kw):
        raise subprocess.TimeoutExpired(cmd, kw["timeout"])
    with pytest.raises(docs.StudioError, match="Microsoft Word is not installed"):
        docs.office_to_pdf(f, "word", tmp_path / "c", runner=missing)
    with pytest.raises(docs.StudioError, match="took more than 180 s"):
        docs.office_to_pdf(f, "word", tmp_path / "c", runner=slow)


def test_files_that_cannot_be_opened_say_why(tmp_path, monkeypatch):
    cases = {"song.mp3": b"ID3", "empty.pdf": b"", "broken.pdf": b"%PDF-1.4 not really", "bad.png": b"not a png"}
    for name, data in cases.items():
        (tmp_path / name).write_bytes(data)
    expect = {"song.mp3": "cannot be opened", "empty.pdf": "empty", "broken.pdf": "damaged", "bad.png": "not a picture"}
    for name, words in expect.items():
        with pytest.raises(docs.StudioError, match=words):
            docs.open_document(tmp_path / name, tmp_path)
    with pytest.raises(docs.StudioError, match="not found"):
        docs.open_document(tmp_path / "gone.pdf", tmp_path)
    monkeypatch.setattr(docs, "MAX_BYTES", 10)
    with pytest.raises(docs.StudioError, match="too large"):
        docs.open_document(pdf_file(tmp_path), tmp_path)


def test_the_loader_opens_in_the_background_then_reads_every_page(tmp_path):
    loader = docs.Loader(pdf_file(tmp_path), tmp_path)
    loader.wait()
    assert loader.state == "done" and loader.text_done == 3 and loader.document.text_ready(2)
    bad = tmp_path / "x.mp3"
    bad.write_bytes(b"x")
    failed = docs.Loader(bad, tmp_path)
    failed.wait()
    assert failed.state == "failed" and "cannot be opened" in failed.error


# -- the view ----------------------------------------------------------------------------------------------------------

class Sheets:
    """A stand-in document: pages of given sizes, each drawn in one grey."""
    def __init__(self, sizes):
        self.sizes, self.count = sizes, len(sizes)

    def size(self, i):
        return self.sizes[i]

    def render(self, i, width):
        h = int(round(width * self.sizes[i][1] / self.sizes[i][0]))
        return np.full((h, width, 3), 100 + i, np.uint8)


def test_the_pages_lie_one_under_the_other_and_scroll_within_bounds():
    v = DocView(Sheets([(600, 800), (600, 800), (800, 600)]), (700, 500))
    w = v.page_width
    assert w == 700 - 2 * SIDE and v.heights() == [880, 880, 495]
    assert v.tops() == [TOP_PAD, TOP_PAD + 880 + GAP, TOP_PAD + 2 * (880 + GAP)]
    assert v.current == 0 and v.max_scroll == v.total - 500
    v.step(1)
    assert v.scroll == v.tops()[1] - TOP_PAD and v.current == 1
    v.scroll_by(1e6)
    assert v.scroll == v.max_scroll and v.current == 2
    v.scroll_by(-1e6, -50)
    assert v.scroll == 0 and v.pan == 0                                           # never past either end


def test_zoom_keeps_the_middle_and_fit_width_keeps_the_page():
    v = DocView(Sheets([(600, 800)] * 4), (700, 500))
    v.go_to(2)
    middle = (v.scroll + 250) / v.total
    v.zoom_step(1)
    assert v.zoom == 1.25 and abs((v.scroll + 250) / v.total - middle) < 0.01
    assert v.max_pan > 0 and abs(v.pan - v.max_pan / 2) < 2                       # wider than the view: centred
    v.set_zoom(99)
    assert v.zoom == ZOOMS[-1]
    page = v.current
    v.fit_width()
    assert v.zoom == 1.0 and v.pan == 0 and v.current == page


def test_points_on_the_pages_map_to_page_units_and_back():
    v = DocView(Sheets([(600, 800), (600, 800)]), (700, 500))
    v.scroll = 300
    hit = v.page_at(200, 100)
    assert hit is not None and hit[0] == 0
    page, px, py = hit
    box = v.to_viewport(page, (px, py, px + 10, py + 10))
    assert abs(box[0] - 200) < 1e-6 and abs(box[1] - 100) < 1e-6
    gap_y = v.tops()[1] - GAP / 2 - v.scroll                                      # between the two pages
    assert v.page_at(200, gap_y) is None and v.page_at(5, 100) is None            # and beside them


def test_the_visible_pages_are_drawn_into_the_viewport():
    v = DocView(Sheets([(600, 800), (600, 800)]), (700, 500))
    out = np.full((500, 700, 3), 7, np.uint8)
    v.draw(out)
    assert (out[200, 350] == 100).all() and (out[200, 5] == 7).all()             # the page, the desk beside it
    v.scroll = v.tops()[1] - TOP_PAD
    v.draw(out)
    assert (out[200, 350] == 101).all()                                           # the second page now


# -- Document Studio: opening, the page bar, the list, the keys, the hand ---------------------------------------------

def _wait(s: DocumentStudio, t: float = 0.0):
    for _ in range(300):
        s.update(t, None)
        if s.loader is None:
            return
        time.sleep(0.02)
    raise AssertionError("still loading")


def _open(s: DocumentStudio, path):
    s.chooser = lambda: path
    s.press("upload")
    assert s.want_file
    s.choose_file()
    _wait(s)


def test_open_file_asks_the_laptop_then_opens_in_the_background_with_a_card(tmp_path):
    path = pdf_file(tmp_path)

    def slow_open(p, data_dir, status):
        status("Converting with Microsoft Word...")
        time.sleep(0.3)
        return docs.open_document(p, data_dir, status)
    s = DocumentStudio(SIZE, tmp_path, chooser=lambda: path, opener=slow_open)
    s.press("upload")
    assert s.want_file and "laptop" in s.notice
    s.choose_file()
    assert s.loading is not None and not s.want_file
    time.sleep(0.05)
    empty = DocumentStudio(SIZE, tmp_path).frame()
    card = s.frame()
    c = studio_app.CARD
    assert np.abs(card[c.y + 20:c.bottom - 20, c.x + 20:c.right - 20].astype(int)
                  - empty[c.y + 20:c.bottom - 20, c.x + 20:c.right - 20].astype(int)).sum() > 0   # the card
    assert "upload" not in [t.name for t in s.targets() if t.rect.y > studio_app.TOP + 60]          # none on the desk
    _wait(s)
    assert s.document.name == "notes.pdf" and s.view is not None and s.log[-1] == "opened:notes.pdf"
    names = [t.name for t in s.targets()]
    assert {"page:prev", "page:next", "zoom:out", "zoom:in", "zoom:fit", "docs"} <= set(names)
    img = s.frame()
    assert img[VIEWPORT.y + 200, VIEWPORT.x + VIEWPORT.w // 2].mean() > 240        # a white page on the desk
    assert s.text_status()[0] == "Text ready"


def test_a_cancelled_dialog_and_a_failed_file_are_said_and_back_returns(tmp_path):
    s = DocumentStudio(SIZE, tmp_path, chooser=lambda: None)
    s.press("upload")
    s.choose_file()
    assert s.notice == "No file chosen." and s.loader is None
    _open(s, pdf_file(tmp_path))
    bad = tmp_path / "broken.pdf"
    bad.write_bytes(b"%PDF-1.4 nope")
    _open(s, bad)
    assert "damaged" in s.error and s.document.name == "notes.pdf"                # the open one kept
    names = [t.name for t in s.targets()]
    assert "error:back" in names and "upload" in names and "page:next" not in names
    s.press("error:back")
    assert s.error == "" and "page:next" in [t.name for t in s.targets()]


def test_the_page_bar_turns_pages_zooms_and_fits(tmp_path):
    s = DocumentStudio(SIZE, tmp_path)
    _open(s, pdf_file(tmp_path))
    s.press("page:next")
    assert s.view.current == 1
    s.press("page:prev")
    s.press("page:prev")                                                          # at the first: stays
    assert s.view.current == 0
    s.press("zoom:in")
    s.press("zoom:in")
    assert s.view.zoom == 1.5
    s.press("zoom:fit")
    assert s.view.zoom == 1.0
    held = next(t for t in s.targets() if t.name == "page:next").rect           # by the hand
    p = (held.x + 10, held.y + 10)
    s.update(1.0, p)
    s.update(1.0 + toolbar.DWELL_S + 0.01, p)
    assert s.view.current == 1


def test_two_fingers_over_the_pages_scroll_them_and_one_finger_does_not(tmp_path):
    s = DocumentStudio(SIZE, tmp_path)
    _open(s, pdf_file(tmp_path))
    x, y = VIEWPORT.x + 300, VIEWPORT.y + 300
    s.update(1.0, (x, y), two=False)
    s.update(1.1, (x, y - 100), two=False)
    assert s.view.scroll == 0                                                     # one finger: nothing
    s.update(1.2, (x, y), two=True)
    s.update(1.3, (x, y - 100), two=True)                                         # the hand up: the page up
    gain = studio_app.SCROLL_GAIN
    assert s.view.target[0] == pytest.approx(100 * gain) and 0 < s.view.scroll < 100 * gain   # gliding there
    for k in range(12):
        s.update(1.33 + 0.03 * k, (x, y - 100), two=True)
    assert s.view.scroll == pytest.approx(100 * gain, abs=0.6)
    s.update(1.8, (x, y - 103), two=True)
    assert s.view.target[0] == pytest.approx(103 * gain)                           # once moving, every px counts


def test_the_documents_list_switches_files_and_each_keeps_its_place(tmp_path):
    s = DocumentStudio(SIZE, tmp_path)
    first = pdf_file(tmp_path, "first.pdf")
    _open(s, first)
    s.press("page:next")
    _open(s, pdf_file(tmp_path, "second.pdf"))
    assert s.document.name == "second.pdf" and s.view.current == 0
    s.press("docs")
    rows = [t.name for t in s.targets() if t.name.startswith("doc:")]
    assert rows == ["doc:0", "doc:1", "doc:open"]
    s.press("doc:1")
    assert s.document.name == "first.pdf" and s.view.current == 1 and not s.docs_open   # its page kept
    _open(s, first)                                                               # opened again: shown, not reloaded
    assert s.document.name == "first.pdf" and len(s.opened) == 2 and "open again" in s.notice


def test_the_laptop_keys_scroll_turn_zoom_and_close_the_list(tmp_path):
    s = DocumentStudio(SIZE, tmp_path)
    _open(s, pdf_file(tmp_path))
    s.key(0x220000)                                                               # PgDn
    assert s.view.scroll == pytest.approx(min(s.view.max_scroll, s.view.vh * 0.9))
    s.key(0x230000)                                                               # End
    assert s.view.current == 2
    s.key(0x240000)                                                               # Home
    assert s.view.scroll == 0
    s.key(ord("+"))
    assert s.view.zoom == 1.25
    s.key(ord("f"))
    assert s.view.zoom == 1.0
    s.key(ord("d"))
    assert s.docs_open
    assert s.key(27) is None and not s.docs_open                                  # Esc: the list first
    assert s.key(27) == "home"


def test_switching_to_the_board_and_back_keeps_the_document_and_its_place(tmp_path):
    s = DocumentStudio(SIZE, tmp_path)
    _open(s, pdf_file(tmp_path))
    s.press("page:next")
    doc, scroll = s.document, s.view.scroll
    s.press("switch")
    assert s.mode == "board" and not any(t.name.startswith("page:") for t in s.targets())
    s.press("switch")
    assert s.document is doc and s.view.scroll == scroll
