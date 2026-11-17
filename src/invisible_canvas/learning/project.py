"""Learning projects on disk (brain.md §9.20): one folder per project under `data/learning/projects/<id>/`.

`project.json` holds the title and times; `board.json` the blackboard's strokes (projector px, as the Invisible
Canvas board). Later phases add their own files to the same folder (materials, lessons, practice). Every write goes
to a temporary file first and then replaces the old one, so an interrupted save never leaves half a file."""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ..canvas.model import Canvas
from .lesson import Lesson

FORMAT = "invisible-canvas/learning-project"
BOARD_FORMAT = "invisible-canvas/learning-board"
VERSION = 1


class ProjectError(RuntimeError):
    pass


@dataclass
class Project:
    id: str
    title: str
    created_at: str
    updated_at: str
    directory: Path

    def to_dict(self) -> dict:
        return {"format": FORMAT, "version": VERSION, "id": self.id, "title": self.title,
                "created_at": self.created_at, "updated_at": self.updated_at}


def _now(now: datetime | None = None) -> datetime:
    return (now or datetime.now()).astimezone()


def _write(path: Path, data: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


class ProjectStore:
    def __init__(self, root: Path):
        self.root = Path(root)

    def projects(self) -> list[Project]:
        """Every readable project, the most recently used first; unreadable folders are skipped."""
        found = []
        if self.root.is_dir():
            for d in self.root.iterdir():
                try:
                    data = json.loads((d / "project.json").read_text(encoding="utf-8"))
                    if data.get("format") != FORMAT:
                        continue
                    found.append(Project(str(data["id"]), str(data["title"]), str(data["created_at"]),
                                         str(data["updated_at"]), d))
                except (OSError, ValueError, KeyError, TypeError):
                    continue
        return sorted(found, key=lambda p: (p.updated_at, p.id), reverse=True)

    def get(self, project_id: str) -> Project | None:
        return next((p for p in self.projects() if p.id == project_id), None)

    def create(self, now: datetime | None = None) -> Project:
        t = _now(now)
        base = t.strftime("%Y%m%d-%H%M%S")
        pid, n = base, 2
        while (self.root / pid).exists():
            pid, n = f"{base}-{n}", n + 1
        stamp = t.isoformat(timespec="seconds")
        title = f"Board {len(self.projects()) + 1}"
        project = Project(pid, title, stamp, stamp, self.root / pid)
        project.directory.mkdir(parents=True, exist_ok=False)
        _write(project.directory / "project.json", project.to_dict())
        return project

    def load_board(self, project: Project, size: tuple[int, int]) -> Canvas:
        """The project's strokes on a canvas of `size` (an empty board if it has none yet)."""
        path = project.directory / "board.json"
        if not path.exists():
            return Canvas(size)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("format") != BOARD_FORMAT:
                raise ProjectError(f"{path} is not a learning board")
            canvas = Canvas.from_dict(data["canvas"])
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise ProjectError(f"the board of '{project.title}' could not be read: {e}") from e
        if canvas.size != tuple(size):
            raise ProjectError(f"the board of '{project.title}' is {canvas.size[0]} x {canvas.size[1]} px, "
                               f"not {size[0]} x {size[1]}")
        return canvas

    def topic(self, project: Project) -> str:
        """D91: the board's topic for RECENT ("Board 7 - Algebra"); empty when it has none."""
        try:
            return str(json.loads((project.directory / "lesson.json").read_text(encoding="utf-8")).get("topic", ""))
        except (OSError, ValueError, AttributeError):
            return ""

    def label(self, project: Project) -> str:
        topic = self.topic(project)
        return f"{project.title} – {topic}" if topic else project.title

    def delete(self, project: Project) -> Path:
        """D91 (the user: a cross to delete a board): the board's folder is moved to `../trash/<id>` (out of RECENT,
        recoverable by hand), never erased."""
        trash = self.root.parent / "trash"
        trash.mkdir(parents=True, exist_ok=True)
        target, n = trash / project.id, 2
        while target.exists():
            target, n = trash / f"{project.id}-{n}", n + 1
        shutil.move(str(project.directory), str(target))
        return target

    def load_lesson(self, project: Project) -> Lesson:
        """D89: the board's lesson (its topic and the three modes' content); a new lesson if there is none or it
        cannot be read (the board itself is unaffected)."""
        path = project.directory / "lesson.json"
        try:
            return Lesson.from_dict(json.loads(path.read_text(encoding="utf-8"))) if path.exists() else Lesson()
        except (OSError, ValueError, KeyError, TypeError):
            return Lesson()

    def save_lesson(self, project: Project, lesson: Lesson) -> Path:
        path = project.directory / "lesson.json"
        _write(path, lesson.to_dict())
        return path

    def save(self, project: Project, canvas: Canvas, now: datetime | None = None) -> Path:
        project.updated_at = _now(now).isoformat(timespec="seconds")
        path = project.directory / "board.json"
        _write(path, {"format": BOARD_FORMAT, "version": VERSION, "canvas": canvas.to_dict()})
        _write(project.directory / "project.json", project.to_dict())
        return path
