"""Document Studio's session (brain.md D107, phase 5): what the user did, kept on this laptop between openings, until
the user clears it. Pure file handling and (de)serialisation; nothing is sent anywhere.

`data/studio/session.json` (git-ignored, like all of `data/`): the recent documents (their path, name, kind, pages,
when opened, the page and zoom they were left at, the notes written on them, and the file's size and time so notes
are only put back on the same file), the dictation board (its text's tokens and the hand's strokes) and the AI's
results with their questions (text only: an area's picture is not kept). The Cloud AI switch is not kept: it starts
off each time (the user's choice: local first). Written whole to a temporary file, then put in place, so a crash
never leaves half a session. Clearing removes it and Document Studio's converted copies of Office files
(`data/studio/converted/`); the user's own files are never touched."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

VERSION = 1
RECENT_MAX = 12
RESULTS_MAX = 40
TOOLS = ("analyse", "summarise", "deep", "practice", "ask")


def doc_key(path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def file_stamp(path) -> list | None:
    """The file's size and modification time, or None when it is not there."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return [int(st.st_size), round(st.st_mtime, 2)]


def strokes_out(canvas) -> list:
    return [s.to_dict() for s in canvas.strokes.values()]


def strokes_in(items) -> list:
    from ..canvas.model import Stroke
    out = []
    for d in items or []:
        try:
            st = Stroke.from_dict(d)
        except (KeyError, TypeError, ValueError):
            continue
        if st.points:
            out.append(st)
    return out


def result_out(r) -> dict:
    """A result as JSON (its picture left out)."""
    return {"tool": r.tool, "source": r.source, "content": r.content, "cloud": r.cloud, "detailed": r.detailed,
            "level": r.level, "status": r.status if r.status != "working" else "failed", "data": r.data,
            "provider": r.provider, "error": r.error if r.status != "working" else "Interrupted: try again.",
            "cut": r.cut, "seconds": round(r.seconds, 1),
            "answers": {str(k): v for k, v in r.answers.items()},
            "turns": [{"question": t.question, "cloud": t.cloud,
                       "status": t.status if t.status != "working" else "failed", "data": t.data,
                       "provider": t.provider, "seconds": round(t.seconds, 1),
                       "error": t.error if t.status != "working" else "Interrupted: ask again."} for t in r.turns]}


def result_in(d: dict):
    from .results import Result, Turn
    if not isinstance(d, dict) or d.get("tool") not in TOOLS:
        return None
    r = Result(d["tool"], str(d.get("source", "")), str(d.get("content", "")), None, bool(d.get("cloud")),
               bool(d.get("detailed")), str(d.get("level", "medium")))
    r.status = d.get("status") if d.get("status") in ("done", "failed") else "failed"
    r.data, r.provider, r.error = d.get("data"), str(d.get("provider", "")), str(d.get("error", ""))
    r.cut, r.seconds = bool(d.get("cut")), float(d.get("seconds", 0.0))
    r.answers = {int(k): v for k, v in (d.get("answers") or {}).items() if str(k).isdigit()}
    for t in d.get("turns") or []:
        turn = Turn(str(t.get("question", "")), bool(t.get("cloud")))
        turn.status = t.get("status") if t.get("status") in ("done", "failed") else "failed"
        turn.data, turn.provider = t.get("data"), str(t.get("provider", ""))
        turn.seconds, turn.error = float(t.get("seconds", 0.0)), str(t.get("error", ""))
        r.turns.append(turn)
    return r


class Session:
    def __init__(self, path, converted_dir=None):
        self.path = Path(path)
        self.converted_dir = Path(converted_dir) if converted_dir is not None else self.path.parent / "converted"
        self.saved_at = 0.0
        self.saves = 0
        self.error = ""

    def load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) and data.get("version") == VERSION else {}

    def save(self, data: dict) -> bool:
        """Written whole, then put in place (a crash leaves the last good one)."""
        data = dict(data, version=VERSION, saved=time.strftime("%Y-%m-%dT%H:%M:%S"))
        tmp = self.path.with_suffix(".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError as e:
            self.error = f"The session could not be saved ({type(e).__name__})."
            return False
        self.saved_at, self.saves, self.error = time.perf_counter(), self.saves + 1, ""
        return True

    def clear(self) -> int:
        """The session file and the converted copies of Office files gone; how many files were removed. Only files
        directly in Document Studio's own folders, never the user's documents."""
        removed = 0
        for p in [self.path, self.path.with_suffix(".tmp")]:
            if p.is_file():
                p.unlink()
                removed += 1
        if self.converted_dir.is_dir():
            for p in self.converted_dir.iterdir():
                if p.is_file() and p.suffix.lower() == ".pdf":
                    p.unlink()
                    removed += 1
        return removed
