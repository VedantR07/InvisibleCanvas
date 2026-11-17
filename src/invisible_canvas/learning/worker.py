"""AI Learning's background worker (brain.md §9.20, D89): one daemon thread runs the AI requests one at a time, so the
camera loop never waits for the model. A job is (priority, function, arguments); the loop `poll`s the results.
Priority 0 comes first (what the student is waiting for: reading the board, a mode's first content, marking); 1 is
background (the rest of the DEEP LEARNING sections). `clear` drops the jobs not started yet (a new topic)."""

from __future__ import annotations

import itertools
import queue
import threading


class LearningWorker:
    def __init__(self):
        self._jobs: queue.PriorityQueue = queue.PriorityQueue()
        self._results: queue.Queue = queue.Queue()
        self._order = itertools.count()
        self._stop = threading.Event()
        self.busy = False
        self.running: str | None = None              # the job running now (its tag)
        self._thread = threading.Thread(target=self._run, name="learning-ai", daemon=True)
        self._thread.start()

    def submit(self, tag: str, fn, *args, priority: int = 0) -> None:
        self._jobs.put((priority, next(self._order), tag, fn, args))

    def clear(self) -> None:
        while True:
            try:
                self._jobs.get_nowait()
            except queue.Empty:
                return

    def poll(self) -> list:
        out = []
        while True:
            try:
                out.append(self._results.get_nowait())
            except queue.Empty:
                return out

    @property
    def pending(self) -> int:
        return self._jobs.qsize() + (1 if self.busy else 0)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                _, _, tag, fn, args = self._jobs.get(timeout=0.2)
            except queue.Empty:
                continue
            self.busy, self.running = True, tag
            try:
                result = fn(*args)
            except Exception as e:                   # a bug in a job must not end the thread
                result = {"ok": False, "error": f"The AI request failed ({type(e).__name__})."}
            self.busy, self.running = False, None
            self._results.put((tag, result))

    def close(self, timeout: float = 0.2) -> None:
        self._stop.set()
        self.clear()
        self._thread.join(timeout)
