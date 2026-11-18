"""What a page holds now (D100, "AI integration - future-ready"): its address, title, the text selected on it and
its whole text, gathered without changing the page. Nothing here sends anything anywhere: this is only the seam
where later features plug in (send the selection to AI Learning, summarise or explain a page, keep it in My
Materials), each to be built, tested and said separately. None of them exists yet.

`snapshot(page, done)`: `page` is a Qt WebEngine page (`QWebEnginePage`: `url()`, `title()`, `selectedText()`,
`toPlainText(callback)`); `done(PageSnapshot)` is called once its text has come back from the page's process.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

TEXT_LIMIT = 200_000               # characters kept of a page's text


@dataclass(frozen=True)
class PageSnapshot:
    url: str
    title: str
    selected: str                  # '' when nothing is selected
    text: str                      # the page's visible text (at most TEXT_LIMIT characters)


def snapshot(page, done: Callable[[PageSnapshot], None]) -> None:
    url, title, selected = page.url().toString(), page.title(), page.selectedText()

    def got(text) -> None:
        done(PageSnapshot(url, title, selected, (text or "")[:TEXT_LIMIT]))

    page.toPlainText(got)
