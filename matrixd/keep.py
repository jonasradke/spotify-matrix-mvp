"""Small JSON files for things worth keeping over a restart (pet, high scores, listening stats).

Writes are atomic (temp file + rename) and rare; a broken file starts over empty.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path


class Keep:
    def __init__(self, path: Path | None) -> None:
        self.path = Path(path) if path else None
        self.data: dict = {}
        if self.path is not None:
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                self.data = loaded if isinstance(loaded, dict) else {}
            except (OSError, ValueError):
                self.data = {}

    def section(self, name: str) -> dict:
        v = self.data.get(name)
        if not isinstance(v, dict):
            v = self.data[name] = {}
        return v

    def save(self) -> None:
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".keep-", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f, separators=(",", ":"))
            os.replace(tmp, self.path)
        except OSError:
            pass
