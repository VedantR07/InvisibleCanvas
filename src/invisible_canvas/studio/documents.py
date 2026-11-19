"""Document Studio's documents (brain.md D107, phase 2): opening a file, its pages as pictures, its words with where
they are (for selecting, phase 3). The original file is only read, never written.

- PDF: PDFium (pypdfium2, as Invisible Canvas's documents, D60), read into memory once (Windows does not lock it).
- Word (DOCX, DOC, RTF) and PowerPoint (PPTX, PPT): exported to PDF by the Microsoft Office installed on the laptop
  (the user's choice), through PowerShell and COM (no new package): opened read-only, the PDF kept in
  `data/studio/converted/` under the file's name, size and time (opened again: no new export). Then as a PDF.
- Text (TXT): laid out in pages here (Segoe UI on A4-shaped pages); each word's place is known.
- Pictures (PNG, JPG, BMP, TIFF): one page.
- Words: a PDF's own text (each character's box from PDFium, grouped into words); a page with no text (a scanned
  page) and a picture are read by Windows' offline OCR (the user's choice: winrt, MIT). Page units: PDF points for
  PDFs, pixels for pictures and text pages; top-left origin.
- PDFium is not thread-safe: every call on a document holds its lock (the text is read in the background while the
  screen renders pages).
- Failures raise `StudioError` with a short message for the wall."""

from __future__ import annotations

import asyncio
import hashlib
import os
import subprocess
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

KINDS = {".pdf": "pdf", ".docx": "word", ".doc": "word", ".rtf": "word", ".pptx": "powerpoint", ".ppt": "powerpoint",
         ".txt": "text", ".png": "picture", ".jpg": "picture", ".jpeg": "picture", ".bmp": "picture",
         ".tif": "picture", ".tiff": "picture"}
KIND_NAMES = {"pdf": "PDF", "word": "Word", "powerpoint": "PowerPoint", "text": "Text", "picture": "Picture"}
FILE_TYPES = [("Documents", "*.pdf *.docx *.doc *.rtf *.pptx *.ppt *.txt *.png *.jpg *.jpeg *.bmp *.tif *.tiff"),
              ("PDF", "*.pdf"), ("Word", "*.docx *.doc *.rtf"), ("PowerPoint", "*.pptx *.ppt"), ("Text", "*.txt"),
              ("Pictures", "*.png *.jpg *.jpeg *.bmp *.tif *.tiff")]
MAX_BYTES = 300 * 1024 * 1024
CONVERT_TIMEOUT_S = 180
MAX_PICTURE_SIDE = 4000              # px: a larger picture is shown (and read) at this size
OCR_WIDTH = 1700                     # px: a scanned page is read by OCR at about this width
SCANNED_CHARS = 12                   # a PDF page with fewer characters than this is read by OCR
TEXT_PAGE = (794, 1123)              # a text file's page: A4 at 96 px an inch
TEXT_MARGIN, TEXT_SIZE, TEXT_LEADING = 72, 17, 27
RENDER_CACHE = 12                    # rendered pages kept


class StudioError(Exception):
    """A file that cannot be opened or shown; the message is for the wall."""


@dataclass
class Word:
    text: str
    box: tuple[float, float, float, float]          # x0, y0, x1, y1 in page units (top-left origin)


@dataclass
class PageText:
    words: list[Word] = field(default_factory=list)
    source: str = "none"                              # "text" (the file's own), "ocr", "none"


# -- Office -> PDF ------------------------------------------------------------------------------------------------------

_WORD = r"""
$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject Word.Application
try {
  $app.Visible = $false; $app.DisplayAlerts = 0
  $doc = $app.Documents.Open($env:IC_IN, $false, $true, $false)
  $doc.ExportAsFixedFormat($env:IC_OUT, 17)
  $doc.Close(0)
} finally { $app.Quit(); [void][Runtime.InteropServices.Marshal]::ReleaseComObject($app) }
"""
_POWERPOINT = r"""
$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject PowerPoint.Application
try {
  $pres = $app.Presentations.Open($env:IC_IN, -1, 0, 0)
  $pres.SaveAs($env:IC_OUT, 32)
  $pres.Close()
} finally { $app.Quit(); [void][Runtime.InteropServices.Marshal]::ReleaseComObject($app) }
"""


def converted_name(path: Path) -> str:
    """The converted PDF's name: the file's own name, size and time (a changed file is converted again)."""
    st = path.stat()
    key = f"{os.path.normcase(os.path.abspath(path))}|{st.st_size}|{int(st.st_mtime)}"
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:20] + ".pdf"


def office_to_pdf(path: Path, kind: str, folder: Path, runner=subprocess.run,
                  timeout: float = CONVERT_TIMEOUT_S) -> Path:
    """`path` exported to PDF by Word or PowerPoint (read-only; the original untouched); kept in `folder`."""
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / converted_name(path)
    if out.is_file() and out.stat().st_size > 0:
        return out
    tmp = out.with_suffix(".part.pdf")
    script = _WORD if kind == "word" else _POWERPOINT
    env = dict(os.environ, IC_IN=str(path.resolve()), IC_OUT=str(tmp.resolve()))
    app = "Microsoft Word" if kind == "word" else "Microsoft PowerPoint"
    try:
        done = runner(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
                      env=env, capture_output=True, text=True, timeout=timeout,
                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise StudioError(f"{path.name}: {app} took more than {int(timeout)} s to convert it.") from None
    except OSError as e:
        raise StudioError(f"{path.name}: {app} could not be started ({e}).") from None
    if done.returncode != 0 or not tmp.is_file():
        reason = (done.stderr or done.stdout or "").strip().splitlines()
        hint = next((ln for ln in reason if ln.strip() and not ln.startswith(("At line", "+", " "))), "")
        if "80040154" in (done.stderr or "") or "Retrieving the COM class factory" in (done.stderr or ""):
            hint = f"{app} is not installed"
        raise StudioError(f"{path.name}: {app} could not convert it" + (f" ({hint[:120]})." if hint else "."))
    tmp.replace(out)
    return out


# -- OCR ----------------------------------------------------------------------------------------------------------------

def ocr_words(bgr: np.ndarray) -> list[Word]:
    """Windows' offline OCR on a picture: its words with their boxes (px of the picture). [] when OCR is missing."""
    try:
        from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.storage.streams import DataWriter
    except ImportError:
        return []
    h, w = bgr.shape[:2]
    limit = int(OcrEngine.max_image_dimension)
    scale = min(1.0, limit / max(h, w))
    if scale < 1.0:
        bgr = cv2.resize(bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
        h, w = bgr.shape[:2]

    async def run():
        writer = DataWriter()
        writer.write_bytes(cv2.cvtColor(bgr, cv2.COLOR_BGR2BGRA).tobytes())
        bitmap = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8, w, h,
                                                        BitmapAlphaMode.PREMULTIPLIED)
        engine = OcrEngine.try_create_from_user_profile_languages()
        if engine is None:
            return []
        result = await engine.recognize_async(bitmap)
        out = []
        for line in result.lines:
            for word in line.words:
                r = word.bounding_rect
                out.append(Word(word.text, (r.x / scale, r.y / scale, (r.x + r.width) / scale,
                                            (r.y + r.height) / scale)))
        return out
    return asyncio.run(run())


# -- the documents ------------------------------------------------------------------------------------------------------

def _read_text(path: Path) -> str:
    data = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def layout_text(text: str, font_path: str | None = None):
    """A text file's pages: [(words with their boxes)], laid out on A4-shaped pages."""
    from PIL import ImageFont
    from ..canvas.text import font_path as fp
    font = ImageFont.truetype(font_path or str(fp("segoeui.ttf")), TEXT_SIZE)
    width = TEXT_PAGE[0] - 2 * TEXT_MARGIN
    space = font.getlength(" ")
    pages, words, y = [], [], TEXT_MARGIN
    bottom = TEXT_PAGE[1] - TEXT_MARGIN

    def new_line():
        nonlocal y, words
        y += TEXT_LEADING
        if y + TEXT_LEADING > bottom:
            pages.append(words)
            words, y = [], TEXT_MARGIN
    for paragraph in text.replace("\r\n", "\n").replace("\t", "    ").split("\n"):
        x = TEXT_MARGIN
        for token in paragraph.split(" "):
            if not token:
                x += space
                continue
            w = font.getlength(token)
            if x + w > TEXT_MARGIN + width and x > TEXT_MARGIN:
                new_line()
                x = TEXT_MARGIN
            while w > width:                              # a very long token: broken across lines
                cut = max(1, int(len(token) * width / w))
                words.append(Word(token[:cut], (x, y, x + font.getlength(token[:cut]), y + TEXT_SIZE * 1.3)))
                token = token[cut:]
                w = font.getlength(token)
                new_line()
                x = TEXT_MARGIN
            words.append(Word(token, (x, y, x + w, y + TEXT_SIZE * 1.3)))
            x += w + space
        new_line()
    if words or not pages:
        pages.append(words)
    return pages


class Document:
    """An opened file: `count` pages, each `size(i)` (page units), `render(i, width)` (BGR), `text(i)` (its words)."""

    def __init__(self, path: Path, kind: str, *, pdf=None, picture: np.ndarray | None = None, text_pages=None,
                 shown_as: Path | None = None):
        self.path, self.kind = Path(path), kind
        self.name = self.path.name
        self.shown_as = shown_as                           # the converted PDF (Word / PowerPoint)
        self._pdf, self._picture, self._text_pages = pdf, picture, text_pages
        self.lock = threading.RLock()
        self._sizes: list[tuple[float, float]] = []
        with self.lock:
            if pdf is not None:
                self._sizes = [tuple(pdf[i].get_size()) for i in range(len(pdf))]
            elif picture is not None:
                self._sizes = [(float(picture.shape[1]), float(picture.shape[0]))]
            else:
                self._sizes = [(float(TEXT_PAGE[0]), float(TEXT_PAGE[1]))] * len(text_pages)
        self._renders: OrderedDict = OrderedDict()
        self._text: dict[int, PageText] = {}

    @property
    def count(self) -> int:
        return len(self._sizes)

    @property
    def kind_name(self) -> str:
        return KIND_NAMES[self.kind]

    def size(self, i: int) -> tuple[float, float]:
        return self._sizes[i]

    def render(self, i: int, width: int) -> np.ndarray:
        """Page `i` as a picture `width` px wide (BGR), cached."""
        width = max(16, int(width))
        key = (i, width)
        if key in self._renders:
            self._renders.move_to_end(key)
            return self._renders[key]
        pw, ph = self._sizes[i]
        height = max(16, int(round(width * ph / pw)))
        if self._pdf is not None:
            with self.lock:
                bitmap = self._pdf[i].render(scale=width / pw)
                rgb = bitmap.to_numpy()
            img = cv2.cvtColor(rgb, cv2.COLOR_RGBA2BGR if rgb.shape[2] == 4 else cv2.COLOR_RGB2BGR)
            img = cv2.resize(img, (width, height), interpolation=cv2.INTER_AREA) if img.shape[1] != width else img
        elif self._picture is not None:
            img = cv2.resize(self._picture, (width, height),
                             interpolation=cv2.INTER_AREA if width < self._picture.shape[1] else cv2.INTER_LINEAR)
        else:
            img = self._text_render(i, width, height)
        self._renders[key] = img
        while len(self._renders) > RENDER_CACHE:
            self._renders.popitem(last=False)
        return img

    def _text_render(self, i: int, width: int, height: int) -> np.ndarray:
        from PIL import Image, ImageDraw, ImageFont
        from ..canvas.text import font_path
        scale = width / TEXT_PAGE[0]
        img = Image.new("RGB", (width, height), (255, 255, 255))
        draw = ImageDraw.Draw(img)
        font = ImageFont.truetype(str(font_path("segoeui.ttf")), max(6, int(round(TEXT_SIZE * scale))))
        for w in self._text_pages[i]:
            draw.text((w.box[0] * scale, w.box[1] * scale), w.text, fill=(27, 34, 48), font=font)
        return np.array(img)[:, :, ::-1].copy()

    def text(self, i: int) -> PageText:
        """Page `i`'s words (read once: the file's own text, else OCR)."""
        if i in self._text:
            return self._text[i]
        if self._text_pages is not None:
            page = PageText(list(self._text_pages[i]), "text")
        elif self._picture is not None:
            page = PageText(ocr_words(self._picture), "ocr")
        else:
            page = self._pdf_text(i)
        self._text[i] = page
        return page

    def text_ready(self, i: int) -> bool:
        return i in self._text

    def _pdf_text(self, i: int) -> PageText:
        with self.lock:
            page = self._pdf[i]
            pw, ph = page.get_size()
            textpage = page.get_textpage()
            n = textpage.count_chars()
            chars = []
            for k in range(n):
                ch = textpage.get_text_range(k, 1)
                if not ch:
                    continue
                left, bottom, right, top = textpage.get_charbox(k)
                chars.append((ch, left, ph - top, right, ph - bottom))
            textpage.close()
        if sum(1 for c in chars if not c[0].isspace()) >= SCANNED_CHARS:
            return PageText(_group_words(chars), "text")
        scale = OCR_WIDTH / pw                            # a scanned page: read the picture
        with self.lock:
            bitmap = self._pdf[i].render(scale=scale)
            rgb = bitmap.to_numpy()
        img = cv2.cvtColor(rgb, cv2.COLOR_RGBA2BGR if rgb.shape[2] == 4 else cv2.COLOR_RGB2BGR)
        words = [Word(w.text, tuple(v / scale for v in w.box)) for w in ocr_words(img)]
        return PageText(words, "ocr" if words else "none")

    def close(self) -> None:
        with self.lock:
            if self._pdf is not None:
                self._pdf.close()
                self._pdf = None


NOT_TEXT = {"�", "", "", "", "", "•", "▪", "●", "‣", "⁃"}
# ... bullets (Office's from its Symbol / Wingdings fonts come out of PDFium as U+FFFD or private codes): separators


def _group_words(chars) -> list[Word]:
    """Characters (text, x0, y0, x1, y1) into words: split at spaces, line breaks and bullets."""
    words, cur, box = [], "", None
    for ch, x0, y0, x1, y1 in chars:
        if ch.isspace() or ch in "\r\n" or ch in NOT_TEXT:
            if cur:
                words.append(Word(cur, box))
            cur, box = "", None
            continue
        if box is not None and (x0 < box[0] - 2 or y0 > box[3]):      # the next line without a space
            words.append(Word(cur, box))
            cur, box = "", None
        cur += ch
        box = (x0, y0, x1, y1) if box is None else (min(box[0], x0), min(box[1], y0), max(box[2], x1), max(box[3], y1))
    if cur:
        words.append(Word(cur, box))
    return words


def open_document(path, data_dir: Path, status=lambda text: None, convert=office_to_pdf) -> Document:
    """Open any supported file (the original only read). `status(text)` says what is happening."""
    path = Path(path)
    kind = KINDS.get(path.suffix.lower())
    if kind is None:
        raise StudioError(f"{path.name}: this kind of file cannot be opened. Try PDF, Word, PowerPoint, text or a "
                          f"picture.")
    if not path.is_file():
        raise StudioError(f"{path.name}: the file was not found.")
    size = path.stat().st_size
    if size == 0:
        raise StudioError(f"{path.name}: the file is empty.")
    if size > MAX_BYTES:
        raise StudioError(f"{path.name}: the file is too large ({size // (1024 * 1024)} MB; at most "
                          f"{MAX_BYTES // (1024 * 1024)} MB).")
    shown_as = None
    if kind in ("word", "powerpoint"):
        status(f"Converting with Microsoft {'Word' if kind == 'word' else 'PowerPoint'}...")
        shown_as = convert(path, kind, Path(data_dir) / "converted")
    if kind in ("pdf", "word", "powerpoint"):
        status("Opening the pages...")
        try:
            import pypdfium2 as pdfium
        except ImportError:
            raise StudioError("PDF support is not installed (pip install pypdfium2).") from None
        try:
            pdf = pdfium.PdfDocument((shown_as or path).read_bytes())
            count = len(pdf)
        except Exception:
            raise StudioError(f"{path.name}: it could not be opened (damaged, or protected by a password).") from None
        if count < 1:
            raise StudioError(f"{path.name}: it has no pages.")
        return Document(path, kind, pdf=pdf, shown_as=shown_as)
    if kind == "picture":
        img = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            raise StudioError(f"{path.name}: the picture could not be read (damaged, or not a picture).")
        side = max(img.shape[:2])
        if side > MAX_PICTURE_SIDE:
            s = MAX_PICTURE_SIDE / side
            img = cv2.resize(img, (int(img.shape[1] * s), int(img.shape[0] * s)), interpolation=cv2.INTER_AREA)
        return Document(path, kind, picture=img)
    status("Laying out the text...")
    return Document(path, kind, text_pages=layout_text(_read_text(path)))


class Loader:
    """Opens a document in the background: `state` loading / done / failed, `status` what is happening, `document`,
    `error`; then reads every page's words (`text_progress` pages done)."""

    def __init__(self, path, data_dir: Path, opener=open_document):
        self.path = Path(path)
        self.state, self.status, self.error = "loading", "Opening...", ""
        self.document: Document | None = None
        self.started = time.perf_counter()
        self.text_done = 0
        self._stop = False
        self._thread = threading.Thread(target=self._run, args=(data_dir, opener), daemon=True)
        self._thread.start()

    def _say(self, text: str) -> None:
        self.status = text

    def _run(self, data_dir, opener) -> None:
        try:
            self.document = opener(self.path, data_dir, self._say)
        except StudioError as e:
            self.state, self.error = "failed", str(e)
            return
        except Exception as e:                            # anything unexpected: said, never a crash
            self.state, self.error = "failed", f"{self.path.name}: it could not be opened ({type(e).__name__})."
            return
        self.state = "done"
        doc = self.document
        for i in range(doc.count):                        # the words, page by page (for selecting, phase 3)
            if self._stop:
                return
            try:
                doc.text(i)
            except Exception:
                doc._text[i] = PageText([], "none")
            self.text_done = i + 1

    def stop(self) -> None:
        self._stop = True

    def wait(self, timeout: float = 30.0) -> None:
        self._thread.join(timeout)
