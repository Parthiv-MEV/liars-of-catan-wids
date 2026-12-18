"""``self.memory``: a dict that lasts as long as your agent does."""

from __future__ import annotations

import json
import os
from pathlib import Path


class Memory(dict):
    """A dict for your notes, kept for the whole game.

    Args:
        path: a JSON file to load now and write at the end of each game, so the notes also
            last between games. Only put plain values in it then: text, numbers, lists, dicts.
    """

    def __init__(self, path: str | Path | None = None):
        super().__init__()
        self.path = Path(path) if path else None
        if self.path and self.path.exists():
            self.update(json.loads(self.path.read_text(encoding="utf-8")))

    def save(self) -> None:
        """Write the file now. Does nothing without a path."""
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        temporary.write_text(json.dumps(self, indent=2), encoding="utf-8")
        temporary.replace(self.path)
