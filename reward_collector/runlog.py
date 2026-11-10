from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any


RUN_DIR_PREFIXES = ("run_", "scan_", "doctor_", "probe_")


def prune_old_runs(runtime: Path, days: float = 7, now: float | None = None) -> tuple[int, int]:
    """Delete run folders under `runtime` not modified for `days` days.

    Only folders the collector creates (run_/scan_/doctor_/probe_ prefixes) are
    touched. Returns (folders removed, bytes freed).
    """
    import shutil

    if not runtime.is_dir():
        return 0, 0
    cutoff = (time.time() if now is None else now) - days * 86400
    removed = freed = 0
    for folder in runtime.iterdir():
        if not folder.is_dir() or not folder.name.startswith(RUN_DIR_PREFIXES):
            continue
        try:
            if folder.stat().st_mtime >= cutoff:
                continue
            size = sum(path.stat().st_size for path in folder.rglob("*") if path.is_file())
            shutil.rmtree(folder)
        except OSError:
            continue
        removed += 1
        freed += size
    return removed, freed


class RunLog:
    def __init__(self, root: Path, quiet: bool = False):
        self.root = root
        self.quiet = quiet
        self.root.mkdir(parents=True, exist_ok=True)
        self.started = time.time()
        self.events_path = self.root / "events.jsonl"

    def console(self, message: str) -> None:
        if not self.quiet:
            print(message, flush=True)

    def event(self, name: str, **fields: Any) -> None:
        payload = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "event": name,
            **fields,
        }
        with self.events_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")

    def app_dir(self, key: str) -> Path:
        path = self.root / key
        path.mkdir(parents=True, exist_ok=True)
        return path

    def write_json(self, path: Path, payload: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def summary(self, payload: Any) -> Path:
        path = self.root / "summary.json"
        self.write_json(path, payload)
        return path

    # ------------------------------------------------------------ console.log

    def start_console_log(self) -> Path:
        """Copy everything printed (stdout + stderr) to <run>/console.log with a
        time stamp per line, while it still shows in the console / window."""
        import sys

        path = self.root / "console.log"
        self._console_file = path.open("a", encoding="utf-8")
        self._saved_streams = (sys.stdout, sys.stderr)
        sys.stdout = _TimestampTee(sys.stdout, self._console_file)
        sys.stderr = _TimestampTee(sys.stderr, self._console_file)
        return path

    def stop_console_log(self) -> None:
        import sys

        saved = getattr(self, "_saved_streams", None)
        if saved is None:
            return
        sys.stdout, sys.stderr = saved
        self._saved_streams = None
        try:
            self._console_file.close()
        except OSError:
            pass


class _TimestampTee:
    """Writes to the original stream and to a log file, stamping each new line."""

    def __init__(self, original, log_file):
        self.original = original
        self.log_file = log_file
        self.encoding = getattr(original, "encoding", "utf-8") or "utf-8"
        self.errors = getattr(original, "errors", "replace")
        self._at_line_start = True

    def write(self, text: str) -> int:
        if self.original is not None:
            try:
                self.original.write(text)
            except (OSError, ValueError, UnicodeError):
                pass
        try:
            out = []
            for chunk in text.splitlines(keepends=True):
                if self._at_line_start and chunk.strip():
                    out.append(datetime.now().strftime("%H:%M:%S "))
                out.append(chunk)
                self._at_line_start = chunk.endswith("\n")
            self.log_file.write("".join(out))
            self.log_file.flush()
        except (OSError, ValueError):
            pass
        return len(text)

    def flush(self) -> None:
        for stream in (self.original, self.log_file):
            try:
                if stream is not None:
                    stream.flush()
            except (OSError, ValueError):
                pass

    def isatty(self) -> bool:
        return False
