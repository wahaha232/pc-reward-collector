from __future__ import annotations

import atexit
import json
import platform
import queue
import shutil
import subprocess
import threading
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

from .adb import CREATE_NO_WINDOW
from .paths import resource_root
from .ui import Bounds, best_terms_match, normalize_loose

OCR_SCRIPT = resource_root() / "scripts" / "ocr.ps1"


class OcrError(RuntimeError):
    pass


class OcrImageError(OcrError):
    """The OCR script reported an error for one image; the daemon itself is fine."""


@dataclass(frozen=True)
class OcrWord:
    text: str
    bounds: Bounds


@dataclass(frozen=True)
class OcrLine:
    text: str
    bounds: Bounds
    words: tuple[OcrWord, ...] = ()

    @property
    def center(self) -> tuple[int, int]:
        return self.bounds.center


@dataclass
class OcrResult:
    width: int
    height: int
    lines: list[OcrLine] = field(default_factory=list)
    engine: str = ""

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)

    def matches(
        self,
        terms: Sequence[str],
        avoid: Sequence[str] = (),
        exact_terms: Sequence[str] = (),
        min_score: int = 1,
    ) -> list[OcrMatch]:
        results: list[OcrMatch] = []
        avoided = [normalize_loose(term) for term in avoid if term]
        exact = {normalize_loose(term) for term in exact_terms if term}
        for index, line in enumerate(self.lines):
            line_value = normalize_loose(line.text)
            if not line_value:
                continue
            if any(term and term in line_value for term in avoided):
                continue
            score = best_terms_match(line.text, terms, avoid=(), exact_terms=exact)
            if score < min_score:
                continue
            target = self._target_bounds(line, terms)
            results.append(
                OcrMatch(
                    text=line.text,
                    bounds=target,
                    score=score,
                    line_index=index,
                    source="line",
                )
            )
        results.sort(key=lambda item: (item.score, -item.bounds.area), reverse=True)
        return results

    def _target_bounds(self, line: OcrLine, terms: Sequence[str]) -> Bounds:
        wanted = [normalize_loose(term) for term in terms if term]
        if not wanted or not line.words:
            return line.bounds
        spans: list[tuple[int, int, OcrWord]] = []
        parts: list[str] = []
        cursor = 0
        for word in line.words:
            norm = normalize_loose(word.text)
            if not norm:
                continue
            end = cursor + len(norm)
            spans.append((cursor, end, word))
            parts.append(norm)
            cursor = end
        joined = "".join(parts)
        for term in sorted(wanted, key=len, reverse=True):
            for word in line.words:
                if normalize_loose(word.text) == term:
                    return word.bounds
            if len(term) > 1 and joined:
                pos = joined.find(term)
                if pos >= 0:
                    term_end = pos + len(term)
                    overlapping = [word for start, end, word in spans if end > pos and start < term_end]
                    if overlapping:
                        union = overlapping[0].bounds
                        for part in overlapping[1:]:
                            union = union.union(part.bounds)
                        return union
        return line.bounds

    def find(
        self,
        terms: Sequence[str],
        avoid: Sequence[str] = (),
        exact_terms: Sequence[str] = (),
    ) -> "OcrMatch | None":
        matches = self.matches(terms, avoid=avoid, exact_terms=exact_terms)
        return matches[0] if matches else None

    def find_line(self, text: str, exact: bool = False) -> OcrLine | None:
        wanted = normalize_loose(text)
        for line in self.lines:
            value = normalize_loose(line.text)
            if (exact and value == wanted) or (not exact and wanted in value):
                return line
        return None

    def contains(self, term: str) -> bool:
        wanted = normalize_loose(term)
        return any(wanted in normalize_loose(line.text) for line in self.lines)


@dataclass(frozen=True)
class OcrMatch:
    text: str
    bounds: Bounds
    score: int
    line_index: int = 0
    source: str = "ocr"

    @property
    def center(self) -> tuple[int, int]:
        return self.bounds.center


def parse_ocr_json(payload: str) -> OcrResult:
    data = json.loads(payload)
    if isinstance(data, dict):
        if data.get("fatal"):
            raise OcrError(str(data["fatal"]))
        if data.get("error"):
            raise OcrImageError(str(data["error"]))
    lines: list[OcrLine] = []
    for raw_line in data.get("lines", []):
        bounds = Bounds(
            int(raw_line.get("x", 0)),
            int(raw_line.get("y", 0)),
            int(raw_line.get("x", 0)) + int(raw_line.get("w", 0)),
            int(raw_line.get("y", 0)) + int(raw_line.get("h", 0)),
        )
        words = tuple(
            OcrWord(
                text=str(raw_word.get("text", "")),
                bounds=Bounds(
                    int(raw_word.get("x", 0)),
                    int(raw_word.get("y", 0)),
                    int(raw_word.get("x", 0)) + int(raw_word.get("w", 0)),
                    int(raw_word.get("y", 0)) + int(raw_word.get("h", 0)),
                ),
            )
            for raw_word in raw_line.get("words", [])
        )
        lines.append(OcrLine(text=str(raw_line.get("text", "")), bounds=bounds, words=words))
    return OcrResult(
        width=int(data.get("width", 0)),
        height=int(data.get("height", 0)),
        lines=lines,
        engine=str(data.get("engine", "")),
    )


def windows_ocr_available() -> bool:
    if platform.system() != "Windows":
        return False
    return shutil.which("powershell") is not None and OCR_SCRIPT.exists()


def _scale_result(result: OcrResult, factor: float, width: int, height: int) -> OcrResult:
    def scale_bounds(bounds: Bounds) -> Bounds:
        return Bounds(
            round(bounds.x1 * factor),
            round(bounds.y1 * factor),
            round(bounds.x2 * factor),
            round(bounds.y2 * factor),
        )

    lines = [
        OcrLine(
            text=line.text,
            bounds=scale_bounds(line.bounds),
            words=tuple(OcrWord(text=word.text, bounds=scale_bounds(word.bounds)) for word in line.words),
        )
        for line in result.lines
    ]
    return OcrResult(width=width, height=height, lines=lines, engine=result.engine)


def _preprocess_image(image_path: Path, scale: float) -> tuple[Path, int, int]:
    try:
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise OcrError("Pillow is required for OCR preprocessing. Install it with: pip install Pillow") from exc
    with Image.open(image_path) as image:
        original_width, original_height = image.size
        prepared = image.convert("L")
        if scale != 1.0:
            prepared = prepared.resize(
                (round(prepared.width * scale), round(prepared.height * scale)),
                Image.BILINEAR,
            )
        prepared = ImageOps.autocontrast(prepared)
        target = image_path.with_name(f"{image_path.stem}.ocr{scale:g}.{uuid.uuid4().hex[:8]}.bmp")
        prepared.save(target)
    return target, original_width, original_height


def _powershell() -> str:
    powershell = shutil.which("powershell") or shutil.which("powershell.exe")
    if not powershell:
        raise OcrError("powershell.exe not found")
    return powershell


def _single_shot(image_path: Path, timeout: float) -> OcrResult:
    powershell = _powershell()
    try:
        proc = subprocess.run(
            [
                powershell,
                "-NoLogo",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(OCR_SCRIPT),
                "-Path",
                str(image_path),
            ],
            capture_output=True,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired as exc:
        raise OcrError(f"OCR timeout after {timeout:g}s for {image_path}") from exc
    except OSError as exc:
        raise OcrError(f"OCR process failed: {exc}") from exc
    stdout = proc.stdout.decode("utf-8-sig", errors="replace").strip()
    stderr = proc.stderr.decode("utf-8", errors="replace").strip()
    if not stdout:
        raise OcrError(stderr or f"OCR failed with exit code {proc.returncode}")
    if not stdout.startswith("{"):
        start = stdout.find("{")
        end = stdout.rfind("}")
        if start >= 0 and end > start:
            stdout = stdout[start : end + 1]
    result = parse_ocr_json(stdout)
    if proc.returncode != 0 and not result.lines:
        raise OcrError(stderr or "OCR failed")
    return result


class _OcrWorker:
    """A serialized PowerShell OCR daemon with one automatic restart/retry."""

    def __init__(self, script: Path = OCR_SCRIPT, timeout: float = 90):
        self.script = script
        self.timeout = timeout
        self._lock = threading.RLock()
        self._process: subprocess.Popen[str] | None = None
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._stderr: deque[str] = deque(maxlen=20)
        self._stderr_lock = threading.Lock()

    def _start(self) -> None:
        if platform.system() != "Windows":
            raise OcrError("Windows OCR is only available on Windows")
        if not self.script.exists():
            raise OcrError(f"OCR bridge not found: {self.script}")
        with self._stderr_lock:
            self._stderr.clear()
        powershell = _powershell()
        process = subprocess.Popen(
            [
                powershell,
                "-NoLogo",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(self.script),
                "-Daemon",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=CREATE_NO_WINDOW,
        )
        self._process = process
        self._queue = queue.Queue()
        threading.Thread(target=self._read_stdout, args=(process, self._queue), daemon=True).start()
        threading.Thread(target=self._read_stderr, args=(process,), daemon=True).start()

    def _read_stdout(self, process: subprocess.Popen[str], target: queue.Queue[str | None]) -> None:
        try:
            assert process.stdout is not None
            for line in process.stdout:
                value = line.strip()
                if value:
                    target.put(value)
        except (OSError, ValueError):
            pass
        finally:
            target.put(None)

    def _read_stderr(self, process: subprocess.Popen[str]) -> None:
        try:
            assert process.stderr is not None
            for line in process.stderr:
                value = line.strip()
                if value:
                    with self._stderr_lock:
                        self._stderr.append(value)
        except (OSError, ValueError):
            pass

    def _stop(self) -> None:
        process = self._process
        self._process = None
        if process is None:
            return
        try:
            if process.stdin is not None:
                process.stdin.write("EXIT\n")
                process.stdin.flush()
        except (OSError, ValueError):
            pass
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
        for stream in (process.stdin, process.stdout, process.stderr):
            try:
                if stream is not None:
                    stream.close()
            except (OSError, ValueError):
                pass

    def _restart(self) -> None:
        self._stop()
        self._start()

    def run(self, image_path: Path, timeout: float | None = None) -> OcrResult:
        limit = self.timeout if timeout is None else timeout
        with self._lock:
            last_error: Exception | None = None
            for attempt in range(2):
                try:
                    if self._process is None or self._process.poll() is not None:
                        self._start()
                    assert self._process is not None and self._process.stdin is not None
                    self._process.stdin.write(str(image_path) + "\n")
                    self._process.stdin.flush()
                    try:
                        line = self._queue.get(timeout=limit)
                    except queue.Empty as exc:
                        raise OcrError(f"OCR worker timeout after {limit:g}s") from exc
                    if line is None:
                        raise OcrError("OCR worker exited unexpectedly")
                    return parse_ocr_json(line)
                except OcrImageError:
                    # A bad / unreadable image: restarting PowerShell (1-2 s) and
                    # retrying the same file would only fail again.
                    raise
                except (BrokenPipeError, OSError, OcrError, ValueError) as exc:
                    last_error = exc
                    try:
                        self._restart()
                    except (OSError, ValueError) as restart_exc:
                        last_error = restart_exc
                        break
            with self._stderr_lock:
                stderr = " | ".join(list(self._stderr))
            raise OcrError(f"OCR worker failed: {last_error}" + (f" ({stderr})" if stderr else ""))

    def close(self) -> None:
        with self._lock:
            self._stop()


_WORKER: _OcrWorker | None = None
_WORKER_LOCK = threading.Lock()
_USE_DAEMON = True


def _get_worker() -> _OcrWorker:
    global _WORKER
    with _WORKER_LOCK:
        if _WORKER is None:
            _WORKER = _OcrWorker()
        return _WORKER


def _close_worker() -> None:
    global _WORKER
    with _WORKER_LOCK:
        worker, _WORKER = _WORKER, None
    if worker is not None:
        worker.close()


atexit.register(_close_worker)


def run_windows_ocr(image_path: Path, timeout: float = 90, scale: float = 1.0) -> OcrResult:
    if platform.system() != "Windows":
        raise OcrError("Windows OCR is only available on Windows")
    if not OCR_SCRIPT.exists():
        raise OcrError(f"OCR bridge not found: {OCR_SCRIPT}")
    image_path = Path(image_path).resolve()
    original_width = original_height = 0
    target = image_path
    if scale != 1.0:
        target, original_width, original_height = _preprocess_image(image_path, scale)
    try:
        if _USE_DAEMON:
            result = _get_worker().run(target, timeout=timeout)
        else:
            result = _single_shot(target, timeout)
    finally:
        if scale != 1.0:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
    if scale != 1.0:
        result = _scale_result(result, 1.0 / scale, original_width, original_height)
    return result
