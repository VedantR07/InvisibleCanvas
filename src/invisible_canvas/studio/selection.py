"""Document Studio's selection (brain.md D107, phase 3): a page's words grouped into lines, paragraphs and sentences,
and what is selected on it. On a projected wall a fingertip cannot pick letters, so the hand selects in units:

- hold one finger still on a word: its sentence; hold again inside the selection: the whole paragraph;
- hold on a word outside the selection (the same page): the selection grows to that word's sentence;
- hold on an empty place of the page: one corner of an area; hold again on the page: the other corner -> the area
  (a diagram or a picture: its words if it has any, and its picture for an AI that reads pictures).

A selection keeps its document's name and page number with it (the prompt's "store the document name, the page").

The user (after phase 5): "the holding one ... make it like we select the select button and anything we want to
select we draw a circle or something freedrawing like that and it gets selected": with SELECT the pointing finger
draws round what it wants (`lasso`: the words whose middles lie inside the drawn shape; round a picture or diagram,
an area with its picture), or along a line of words (`along`: from the first word it crosses to the last)."""

from __future__ import annotations

from dataclasses import dataclass, field

SENTENCE_END = (".", "!", "?", ".\"", "?\"", "!\"", ".)", ".'", ":")
PICTURE_TEXT = 0.12      # words covering less of a drawn shape than this: round a picture (text fills ~0.4-0.6)
LOOP_MIN = 0.08          # a drawn shape is round something when it closes this much of a circle of its length's area


@dataclass
class Layout:
    """A page's words in reading order with the line, paragraph and sentence each belongs to."""
    words: list                                   # documents.Word, in reading order
    line: list[int] = field(default_factory=list)
    para: list[int] = field(default_factory=list)
    sentence: list[int] = field(default_factory=list)

    def span(self, kind: str, i: int) -> tuple[int, int]:
        """The first and last word of word `i`'s sentence or paragraph."""
        ids = self.sentence if kind == "sentence" else self.para
        k = ids[i]
        first = i
        while first > 0 and ids[first - 1] == k:
            first -= 1
        last = i
        while last < len(ids) - 1 and ids[last + 1] == k:
            last += 1
        return first, last

    def text(self, a: int, b: int) -> str:
        """Words a..b as text: a space between words, a new line between paragraphs."""
        out = []
        for i in range(a, b + 1):
            if i > a:
                out.append("\n" if self.para[i] != self.para[i - 1] else " ")
            out.append(self.words[i].text)
        return "".join(out)

    def text_of(self, indices) -> str:
        """The words at `indices` (in reading order): a space between words, a new line between paragraphs."""
        out, last = [], None
        for i in sorted(indices):
            if last is not None:
                out.append("\n" if self.para[i] != self.para[last] else " ")
            out.append(self.words[i].text)
            last = i
        return "".join(out)

    def word_at(self, x: float, y: float, slack: float = 4.0) -> int | None:
        """The word under a point (page units), or the nearest within `slack`; None on an empty place."""
        best, dist = None, slack
        for i, w in enumerate(self.words):
            x0, y0, x1, y1 = w.box
            dx = max(x0 - x, 0.0, x - x1)
            dy = max(y0 - y, 0.0, y - y1)
            d = max(dx, dy)
            if d <= dist:
                best, dist = i, d
                if d == 0:
                    break
        return best


def layout(words) -> Layout:
    """Reading order (lines top to bottom, words left to right), then paragraphs (a gap between lines larger than
    0.8 of a line's height, or a line much shorter than the widest ending one) and sentences."""
    if not words:
        return Layout([])
    items = sorted(words, key=lambda w: ((w.box[1] + w.box[3]) / 2, w.box[0]))
    lines: list[list] = []
    for w in items:
        cy = (w.box[1] + w.box[3]) / 2
        if lines:
            last = lines[-1]
            top = min(v.box[1] for v in last)
            bottom = max(v.box[3] for v in last)
            if top - 1 <= cy <= bottom + 1:
                last.append(w)
                continue
        lines.append([w])
    for ln in lines:
        ln.sort(key=lambda w: w.box[0])
    heights = sorted(max(v.box[3] for v in ln) - min(v.box[1] for v in ln) for ln in lines)
    typical = heights[len(heights) // 2] or 1.0
    ordered, line_of, para_of = [], [], []
    para = 0
    for k, ln in enumerate(lines):
        if k > 0:
            prev = lines[k - 1]
            gap = min(v.box[1] for v in ln) - max(v.box[3] for v in prev)
            if gap > 0.8 * typical:
                para += 1
        for w in ln:
            ordered.append(w)
            line_of.append(k)
            para_of.append(para)
    sentence, s = [], 0
    for i, w in enumerate(ordered):
        if i > 0 and (para_of[i] != para_of[i - 1] or ordered[i - 1].text.endswith(SENTENCE_END)):
            s += 1
        sentence.append(s)
    return Layout(ordered, line_of, para_of, sentence)


@dataclass
class Selection:
    document: str                                 # the file's name
    page: int                                     # 0-based (shown 1-based)
    first: int = -1                               # words first..last of the page's layout (-1: none)
    last: int = -1
    unit: str = "sentence"                        # "sentence" | "paragraph" | "range" | "area"
    area: tuple | None = None                     # x0, y0, x1, y1 in page units (an area)
    text: str = ""
    png: bytes | None = None                      # the area's picture (for an AI that reads pictures)
    where: str = ""                               # phase 4: said instead of the file and page (the dictation board)
    picked: tuple | None = None                   # drawn round: exactly these words (not all of first..last)
    tokens: tuple | None = None                   # phase 4: the board's first and last token and the tokens then

    @property
    def source(self) -> str:
        return self.where or f"{self.document}, page {self.page + 1}"


def select_unit(lay: Layout, document: str, page: int, i: int, unit: str = "sentence") -> Selection:
    a, b = lay.span(unit, i)
    return Selection(document, page, a, b, unit, text=lay.text(a, b))


def grow(sel: Selection, lay: Layout, i: int) -> Selection:
    """A hold at word `i` with a selection on the page: inside it -> its paragraph(s); outside -> the selection
    stretched to that word's sentence."""
    if sel.first <= i <= sel.last:
        a, _ = lay.span("paragraph", sel.first)
        _, b = lay.span("paragraph", sel.last)
        return Selection(sel.document, sel.page, a, b, "paragraph", text=lay.text(a, b))
    sa, sb = lay.span("sentence", i)
    a, b = min(sel.first, sa), max(sel.last, sb)
    return Selection(sel.document, sel.page, a, b, "range", text=lay.text(a, b))


def area_selection(lay: Layout, document: str, page: int, box) -> Selection:
    """An area: the words whose centres lie in it."""
    x0, y0, x1, y1 = min(box[0], box[2]), min(box[1], box[3]), max(box[0], box[2]), max(box[1], box[3])
    inside = [i for i, w in enumerate(lay.words)
              if x0 <= (w.box[0] + w.box[2]) / 2 <= x1 and y0 <= (w.box[1] + w.box[3]) / 2 <= y1]
    text = " ".join(lay.words[i].text for i in inside)
    first, last = (inside[0], inside[-1]) if inside else (-1, -1)
    return Selection(document, page, first, last, "area", area=(x0, y0, x1, y1), text=text)


def inside(poly, x: float, y: float) -> bool:
    """Is (x, y) inside the shape `poly` (its points, closed from the last back to the first)?"""
    hit, n = False, len(poly)
    for k in range(n):
        x0, y0 = poly[k]
        x1, y1 = poly[(k + 1) % n]
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            hit = not hit
    return hit


def shape_area(poly) -> float:
    """The area the drawn shape closes (the shoelace formula)."""
    n = len(poly)
    return abs(sum(poly[k][0] * poly[(k + 1) % n][1] - poly[(k + 1) % n][0] * poly[k][1] for k in range(n))) / 2


def lasso(lay: Layout, document: str, page: int, poly, area_png: bool = True) -> Selection | None:
    """A shape drawn round words: the words whose middles lie inside it. Round something that is mostly not text (a
    picture, a diagram: the words inside cover under `PICTURE_TEXT` of the shape, or there are none), an area: its
    picture (the shape's box) and the words in it. None: not a shape round anything."""
    if len(poly) < 3:
        return None
    n = len(poly)
    perimeter = sum(((poly[k][0] - poly[(k + 1) % n][0]) ** 2 + (poly[k][1] - poly[(k + 1) % n][1]) ** 2) ** 0.5
                    for k in range(n))
    if shape_area(poly) < LOOP_MIN * perimeter ** 2 / (4 * 3.141592653589793):
        return None                                      # a line (or a sliver), not a shape drawn round anything
    picked = [i for i, w in enumerate(lay.words)
              if inside(poly, (w.box[0] + w.box[2]) / 2, (w.box[1] + w.box[3]) / 2)]
    xs, ys = [q[0] for q in poly], [q[1] for q in poly]
    box = (min(xs), min(ys), max(xs), max(ys))
    covered = sum((lay.words[i].box[2] - lay.words[i].box[0]) * (lay.words[i].box[3] - lay.words[i].box[1])
                  for i in picked)
    if area_png and covered < PICTURE_TEXT * shape_area(poly):
        sel = area_selection(lay, document, page, box)
        if picked:
            sel.first, sel.last, sel.picked, sel.text = picked[0], picked[-1], tuple(picked), lay.text_of(picked)
        return sel
    if not picked:
        return None
    return Selection(document, page, picked[0], picked[-1], "words", text=lay.text_of(picked), picked=tuple(picked))


def along(lay: Layout, document: str, page: int, path, slack: float) -> Selection | None:
    """A line drawn across words (round none of them): from the first word it touches to the last, in reading
    order."""
    hit = {i for q in path for i in [lay.word_at(q[0], q[1], slack)] if i is not None}
    if not hit:
        return None
    a, b = min(hit), max(hit)
    return Selection(document, page, a, b, "range", text=lay.text(a, b))


def boxes(sel: Selection, lay: Layout) -> list[tuple]:
    """What to highlight (page units): one box per line of the selected words, or the area."""
    if sel.unit == "area":
        return [sel.area]
    out, cur, cur_line = [], None, None
    for i in (sel.picked if sel.picked else range(sel.first, sel.last + 1)):
        x0, y0, x1, y1 = lay.words[i].box
        if cur is not None and lay.line[i] == cur_line:
            cur = (cur[0], min(cur[1], y0), x1, max(cur[3], y1))
        else:
            if cur is not None:
                out.append(cur)
            cur, cur_line = (x0, y0, x1, y1), lay.line[i]
    if cur is not None:
        out.append(cur)
    return out
