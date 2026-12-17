from __future__ import annotations

import json
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable


RUN_DIR_PREFIXES = ("run_", "scan_", "doctor_", "probe_")


MAX_RUNS_BYTES = 100 * 1024 * 1024


def _folder_size(folder: Path) -> int:
    return sum(path.stat().st_size for path in folder.rglob("*") if path.is_file())


def prune_old_runs(
    runtime: Path,
    days: float = 7,
    now: float | None = None,
    max_bytes: int | None = MAX_RUNS_BYTES,
) -> tuple[int, int]:
    """Delete run folders under `runtime` older than `days`, then the oldest ones
    until the rest fit in `max_bytes` (phone: 7 days and 100 MB).

    Only folders the collector creates (run_/scan_/doctor_/probe_ prefixes) are
    touched, and the newest one (maybe the run in progress) is always kept.
    Returns (folders removed, bytes freed).
    """
    import shutil

    if not runtime.is_dir():
        return 0, 0
    cutoff = (time.time() if now is None else now) - days * 86400
    removed = freed = 0
    entries: list[tuple[float, int, Path]] = []
    for folder in runtime.iterdir():
        if not folder.is_dir() or not folder.name.startswith(RUN_DIR_PREFIXES):
            continue
        try:
            mtime = folder.stat().st_mtime
            size = _folder_size(folder)
        except OSError:
            continue
        entries.append((mtime, size, folder))
    if len(entries) <= 1:
        return 0, 0
    entries.sort()
    newest = entries[-1]
    kept: list[tuple[float, int, Path]] = []
    for mtime, size, folder in entries[:-1]:  # never the newest
        if mtime >= cutoff:
            kept.append((mtime, size, folder))
            continue
        try:
            shutil.rmtree(folder)
        except OSError:
            kept.append((mtime, size, folder))
            continue
        removed += 1
        freed += size
    kept.append(newest)
    if max_bytes is not None:
        total = sum(size for _, size, _ in kept)
        for _, size, folder in kept[:-1]:  # never the newest
            if total <= max_bytes:
                break
            try:
                shutil.rmtree(folder)
            except OSError:
                continue
            total -= size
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
        self._event_lock = threading.Lock()
        self._listeners: list[Callable[[str, dict[str, Any]], None]] = []
        self._console_active = False
        self._attached_streams: tuple[Any, Any] | None = None
        self._saved_streams: tuple[Any, Any] | None = None
        self._console_file: Any = None

    def add_listener(self, callback: Callable[[str, dict[str, Any]], None]) -> None:
        with self._event_lock:
            if callback not in self._listeners:
                self._listeners.append(callback)

    def remove_listener(self, callback: Callable[[str, dict[str, Any]], None]) -> None:
        with self._event_lock:
            if callback in self._listeners:
                self._listeners.remove(callback)

    def console(self, message: str) -> None:
        if not self.quiet:
            print(message, flush=True)

    def event(self, name: str, **fields: Any) -> None:
        payload = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "event": name,
            **fields,
        }
        line = json.dumps(payload, ensure_ascii=False) + "\n"
        with self._event_lock:
            try:
                with self.events_path.open("a", encoding="utf-8") as handle:
                    handle.write(line)
            except OSError:
                pass
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener(name, payload)
            except Exception:  # noqa: BLE001
                pass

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
        if self._console_active:
            return path
        self._console_file = path.open("a", encoding="utf-8")
        lock = threading.Lock()
        stdout_attach = getattr(sys.stdout, "attach_console_log", None)
        stderr_attach = getattr(sys.stderr, "attach_console_log", None)
        if callable(stdout_attach) and callable(stderr_attach):
            stdout_attach(self._console_file, lock)
            stderr_attach(self._console_file, lock)
            self._attached_streams = (sys.stdout, sys.stderr)
            self._saved_streams = None
        else:
            self._saved_streams = (sys.stdout, sys.stderr)
            self._attached_streams = None
            sys.stdout = _TimestampTee(sys.stdout, self._console_file, lock=lock)
            sys.stderr = _TimestampTee(sys.stderr, self._console_file, lock=lock)
        self._console_active = True
        return path

    def stop_console_log(self) -> None:
        import sys

        if not self._console_active:
            return
        self._console_active = False
        attached = self._attached_streams
        self._attached_streams = None
        if attached is not None:
            for stream in attached:
                detach = getattr(stream, "detach_console_log", None)
                if callable(detach):
                    detach(self._console_file)
        saved = self._saved_streams
        self._saved_streams = None
        if saved is not None:
            sys.stdout, sys.stderr = saved
        console_file = self._console_file
        self._console_file = None
        if console_file is not None:
            try:
                console_file.close()
            except OSError:
                pass


class _TimestampTee:
    """Writes to the original stream and to a log file, stamping each new line."""

    def __init__(self, original, log_file, lock: threading.Lock | None = None):
        self.original = original
        self.log_file = log_file
        self.encoding = getattr(original, "encoding", "utf-8") or "utf-8"
        self.errors = getattr(original, "errors", "replace")
        self._at_line_start = True
        self._lock = lock or threading.Lock()

    def write(self, text: str) -> int:
        with self._lock:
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
            except (OSError, ValueError, UnicodeError):
                pass
        return len(text)

    def flush(self) -> None:
        with self._lock:
            for stream in (self.original, self.log_file):
                try:
                    if stream is not None:
                        stream.flush()
                except (OSError, ValueError):
                    pass

    def isatty(self) -> bool:
        return False
