"""Document Studio's document view (brain.md D107, phase 2): the pages one under the other, scrolled, zoomed, drawn
into the desk's viewport. Pure arithmetic and drawing over a `documents.Document`.

- Zoom 1.0 = fit width (the page as wide as the viewport less a margin); `ZOOMS` from half to three times that.
- `scroll` (down) and `pan` (across, only when a page is wider than the viewport) in px of the zoomed layout.
- The current page: the one under a third of the way down the viewport. Prev / next: that page's top.
- A zoom keeps the point at the viewport's centre in place; fit width keeps the current page."""

from __future__ import annotations

import numpy as np

from . import theme as T

ZOOMS = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0)
GAP = 16                              # px between pages
SIDE = 20                             # px each side of a page fitted to the width
TOP_PAD = 12


class DocView:
    def __init__(self, document, viewport_size: tuple[int, int]):
        self.document = document
        self.vw, self.vh = int(viewport_size[0]), int(viewport_size[1])
        self.zoom = 1.0
        self.scroll = 0.0
        self.pan = 0.0

    # -- the layout --------------------------------------------------------------------------------------------------

    @property
    def page_width(self) -> int:
        return max(40, int(round((self.vw - 2 * SIDE) * self.zoom)))

    def heights(self) -> list[int]:
        w = self.page_width
        return [max(16, int(round(w * h / pw))) for pw, h in (self.document.size(i) for i in range(self.document.count))]

    def tops(self) -> list[int]:
        out, y = [], TOP_PAD
        for h in self.heights():
            out.append(y)
            y += h + GAP
        return out

    @property
    def total(self) -> int:
        hs = self.heights()
        return TOP_PAD + sum(hs) + GAP * (len(hs) - 1) + TOP_PAD

    @property
    def max_scroll(self) -> float:
        return float(max(0, self.total - self.vh))

    @property
    def max_pan(self) -> float:
        return float(max(0, self.page_width + 2 * SIDE - self.vw))

    def clamp(self) -> None:
        self.scroll = min(max(self.scroll, 0.0), self.max_scroll)
        self.pan = min(max(self.pan, 0.0), self.max_pan)

    @property
    def current(self) -> int:
        """The page under a third of the way down the viewport."""
        y = self.scroll + self.vh / 3
        tops, hs = self.tops(), self.heights()
        for i, (top, h) in enumerate(zip(tops, hs)):
            if y < top + h + GAP:
                return i
        return len(tops) - 1

    # -- moving ------------------------------------------------------------------------------------------------------

    def go_to(self, page: int) -> None:
        page = min(max(page, 0), self.document.count - 1)
        self.scroll = self.tops()[page] - TOP_PAD
        self.clamp()

    def step(self, pages: int) -> None:
        self.go_to(self.current + pages)

    def scroll_by(self, dy: float, dx: float = 0.0) -> None:
        self.scroll += dy
        self.pan += dx
        self.clamp()

    def set_zoom(self, zoom: float) -> None:
        """A new zoom, the point at the viewport's centre kept in place."""
        zoom = min(max(zoom, ZOOMS[0]), ZOOMS[-1])
        if zoom == self.zoom:
            return
        old_total = max(1, self.total)
        fy = (self.scroll + self.vh / 2) / old_total
        old_w = self.page_width + 2 * SIDE
        fx = (self.pan + self.vw / 2) / old_w if old_w > self.vw else 0.5
        self.zoom = zoom
        self.scroll = fy * self.total - self.vh / 2
        new_w = self.page_width + 2 * SIDE
        self.pan = fx * new_w - self.vw / 2 if new_w > self.vw else 0.0
        self.clamp()

    def zoom_step(self, direction: int) -> None:
        k = min(range(len(ZOOMS)), key=lambda i: abs(ZOOMS[i] - self.zoom))
        self.set_zoom(ZOOMS[min(max(k + direction, 0), len(ZOOMS) - 1)])

    def fit_width(self) -> None:
        page = self.current
        self.zoom = 1.0
        self.pan = 0.0
        self.go_to(page)

    # -- where things are ------------------------------------------------------------------------------------------

    def page_left(self) -> int:
        """The pages' left edge in the viewport."""
        w = self.page_width
        return (self.vw - w) // 2 if w + 2 * SIDE <= self.vw else SIDE - int(round(self.pan))

    def page_at(self, x: float, y: float):
        """(page, x, y in page units) under a viewport point, or None (the desk between pages)."""
        left = self.page_left()
        w = self.page_width
        for i, (top, h) in enumerate(zip(self.tops(), self.heights())):
            py = y + self.scroll - top
            if 0 <= py < h and left <= x < left + w:
                pw, ph = self.document.size(i)
                return i, (x - left) * pw / w, py * ph / h
        return None

    def to_viewport(self, page: int, box) -> tuple[float, float, float, float]:
        """A box in page units -> viewport px."""
        pw, ph = self.document.size(page)
        w, h = self.page_width, self.heights()[page]
        sx, sy = w / pw, h / ph
        left, top = self.page_left(), self.tops()[page] - self.scroll
        return (left + box[0] * sx, top + box[1] * sy, left + box[2] * sx, top + box[3] * sy)

    # -- drawing -----------------------------------------------------------------------------------------------------

    def draw(self, out: np.ndarray) -> None:
        """The visible pages into `out` (the viewport, BGR, already the desk's colour)."""
        vh, vw = out.shape[:2]
        left, w = self.page_left(), self.page_width
        for i, (top, h) in enumerate(zip(self.tops(), self.heights())):
            y0 = int(round(top - self.scroll))
            if y0 >= vh or y0 + h <= 0:
                continue
            page = self.document.render(i, w)
            ys, ye = max(0, y0), min(vh, y0 + h)
            xs, xe = max(0, left), min(vw, left + w)
            if ye <= ys or xe <= xs:
                continue
            sy0, sx0 = ys - y0, xs - left
            sh_y, sh_x = min(vh, ye + 3), min(vw, xe + 3)             # a thin shadow, right and below
            out[ys + 3:sh_y, xs + 3:sh_x] = (out[ys + 3:sh_y, xs + 3:sh_x] * 0.86).astype(np.uint8)
            out[ys:ye, xs:xe] = page[sy0:sy0 + (ye - ys), sx0:sx0 + (xe - xs)]
            out[ys:ye, xs] = T.EDGE
            out[ys:ye, xe - 1] = T.EDGE
            if ys == y0:
                out[ys, xs:xe] = T.EDGE
            if ye == y0 + h:
                out[ye - 1, xs:xe] = T.EDGE
