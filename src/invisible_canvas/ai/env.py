"""Settings from the environment and a `.env` file in the project folder (brain.md D93). Pure apart from reading it.

The Gemini API key is read only from here (the environment variable GEMINI_API_KEY, or the git-ignored `.env`),
never from config/default.toml and never written anywhere. An environment variable wins over the same name in `.env`.
`.env` lines: `NAME=value` (quotes around the value allowed); `#` starts a comment."""

from __future__ import annotations

import os
from pathlib import Path


def read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return values
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name, value = name.strip(), value.strip()
        if name.startswith("export "):
            name = name[7:].strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        if name:
            values[name] = value
    return values


class EnvSettings:
    """`get(name, default)`: the environment first, then `.env`, then the default."""

    def __init__(self, root: Path, environ=None):
        self.file = read_env_file(Path(root) / ".env")
        self.environ = os.environ if environ is None else environ

    def get(self, name: str, default: str = "") -> str:
        value = self.environ.get(name)
        if value is None or value == "":
            value = self.file.get(name, default)
        return value
