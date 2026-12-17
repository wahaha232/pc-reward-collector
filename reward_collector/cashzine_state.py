"""CASHZINE daily progress kept between runs (S30)."""
from __future__ import annotations

import json
import os
import re
import threading
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

from .paths import app_root

_DATED = re.compile(r"^(?:done_)?(?:reading|shorts)_(\d{4}-\d{2}-\d{2})$")
KEEP_DAYS = 7


class CzState:
    def __init__(self, path: Path | None = None, today: Callable[[], date] = date.today):
        self.path = path or (app_root() / "cashzine_state.json")
        self._today = today
        self._data: dict = {}
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                self._data = loaded
        except (OSError, ValueError):
            self._data = {}

    def _key(self, kind: str) -> str:
        return f"{kind}_{self._today().isoformat()}"

    def _save(self) -> None:
        cutoff = self._today() - timedelta(days=KEEP_DAYS)
        for key in list(self._data):
            match = _DATED.match(key)
            if match:
                try:
                    if date.fromisoformat(match.group(1)) < cutoff:
                        del self._data[key]
                except ValueError:
                    del self._data[key]
        tmp = self.path.with_name(f"{self.path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass

    def reading_today(self) -> int:
        return int(self._data.get(self._key("reading"), 0))

    def add_reading(self, amount: int) -> None:
        self._data[self._key("reading")] = self.reading_today() + int(amount)
        self._save()

    def shorts_today(self) -> int:
        return int(self._data.get(self._key("shorts"), 0))

    def add_shorts(self, amount: int) -> None:
        self._data[self._key("shorts")] = self.shorts_today() + int(amount)
        self._save()

    def done_today(self, kind: str) -> bool:
        return bool(self._data.get(self._key(f"done_{kind}"), False))

    def mark_done(self, kind: str) -> None:
        self._data[self._key(f"done_{kind}")] = True
        self._save()

    @property
    def watch_due_at(self) -> float:
        return float(self._data.get("watch_due_at", 0.0) or 0.0)

    @watch_due_at.setter
    def watch_due_at(self, value: float) -> None:
        self._data["watch_due_at"] = float(value)
        self._save()
