from __future__ import annotations

import platform
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .runlog import RunLog

PAUSE_FILE = "PAUSE"
STOP_FILE = "STOP"


class RunStopped(RuntimeError):
    """Raised at a safe point after the user stops the run."""


class Control:
    """Pause / resume / stop for a running collection.

    Three ways to control it, all optional:
    - keyboard in the console window: P pause, R resume, S stop;
    - a small always-on-top window with 暫停 / 繼續 / 停止 buttons (works when the
      console has no focus, or when the run was started from another program);
    - control files in ``control_dir``: create ``PAUSE`` to pause (delete it to
      resume), create ``STOP`` to stop.

    The run only pauses/stops at safe points (``checkpoint``), i.e. between
    screenshots and taps, never in the middle of an ADB command.
    """

    def __init__(
        self,
        enabled: bool = False,
        logger: "RunLog | None" = None,
        window: bool = False,
        control_dir: Path | None = None,
    ):
        self.logger = logger
        self._paused = threading.Event()
        self._stop = threading.Event()
        self._closed = threading.Event()
        self._lock = threading.Lock()
        self._threads: list[threading.Thread] = []
        self._enabled = enabled
        self._paused_seconds = 0.0
        self._status = "執行中"
        self._pause_reason: str | None = None
        # Callable(reason, paused_for) -> resume reason / "stop" / None, polled
        # every second while paused (automatic resume, S20).
        self.resume_check = None
        self.control_dir = control_dir
        if enabled:
            self._start_keyboard()
            if control_dir is not None:
                self._start_file_watch(control_dir)
            if window:
                self._start_window()
        elif control_dir is not None:
            # A touch still auto-pauses a --no-controls run; STOP must stay a way out.
            self._start_file_watch(control_dir, stop_only=True)

    # ------------------------------------------------------------------ state

    @property
    def paused(self) -> bool:
        return self._paused.is_set()

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    @property
    def paused_seconds(self) -> float:
        """Total time spent blocked in checkpoint() while paused."""
        with self._lock:
            return self._paused_seconds

    @property
    def pause_reason(self) -> str | None:
        """Source of the current pause (key / window / file / touch / user_left ...)."""
        with self._lock:
            return self._pause_reason if self._paused.is_set() else None

    @property
    def status(self) -> str:
        with self._lock:
            return self._status

    def set_status(self, text: str) -> None:
        """Progress line shown in the control window."""
        with self._lock:
            self._status = text

    def _log(self, name: str, **fields) -> None:
        if self.logger:
            self.logger.event(name, **fields)

    def pause(self, source: str = "key") -> None:
        with self._lock:
            if self._stop.is_set() or self._paused.is_set():
                return
            self._pause_reason = source
            self._paused.set()
        print("\n[控制] 已暫停：按 R 或控制視窗的「繼續」恢復，S 或「停止」結束", flush=True)
        self._log("paused", source=source)

    def resume(self, source: str = "key") -> None:
        with self._lock:
            if not self._paused.is_set():
                return
            reason = self._pause_reason
            self._paused.clear()
            self._pause_reason = None
        self._remove_file(PAUSE_FILE)
        print("[控制] 繼續執行", flush=True)
        self._log("resumed", source=source)
        if source.startswith("auto_"):
            self._log("auto_resumed", reason=source[len("auto_"):], paused_reason=reason)

    def stop(self, source: str = "key") -> None:
        with self._lock:
            if self._stop.is_set():
                return
            self._stop.set()
            self._paused.clear()
            self._pause_reason = None
        print("\n[控制] 收到停止指令，會在目前動作結束後停止", flush=True)
        self._log("stop_requested", source=source)

    def checkpoint(self) -> None:
        """Block while paused; raise RunStopped when the user stops."""
        if self._stop.is_set():
            raise RunStopped("stopped by user")
        if self._paused.is_set():
            started = time.monotonic()
            last_check = started
            try:
                while self._paused.is_set() and not self._stop.is_set():
                    time.sleep(0.2)
                    now = time.monotonic()
                    if self.resume_check is not None and now - last_check >= 1.0:
                        last_check = now
                        self._poll_resume_check(now - started)
            finally:
                with self._lock:
                    self._paused_seconds += time.monotonic() - started
            if self._stop.is_set():
                raise RunStopped("stopped by user")

    def _poll_resume_check(self, paused_for: float) -> None:
        with self._lock:
            reason = self._pause_reason if self._paused.is_set() else None
        if reason is None:
            return
        try:
            answer = self.resume_check(reason, paused_for)
        except Exception as exc:  # noqa: BLE001 - a failed check keeps the pause
            self._log("resume_check_error", error=str(exc))
            return
        if not answer:
            return
        if answer == "stop":
            self.stop(source="paused_too_long")
        else:
            self.resume(source="auto_" + answer)

    def close(self) -> None:
        with self._lock:
            self._stop.set()
            self._paused.clear()
            self._pause_reason = None
            self._closed.set()
            threads = list(self._threads)
        self._remove_file(PAUSE_FILE)
        self._remove_file(STOP_FILE)
        current = threading.current_thread()
        for thread in threads:
            if thread is not current and thread.is_alive():
                thread.join(timeout=1.0)

    # --------------------------------------------------------------- keyboard

    def _spawn(self, target, name: str) -> None:
        thread = threading.Thread(target=target, name=name, daemon=True)
        with self._lock:
            self._threads.append(thread)
        thread.start()

    def _start_keyboard(self) -> None:
        if platform.system() != "Windows":
            return
        try:
            import msvcrt  # noqa: F401 - availability is the capability check
        except ImportError:
            return
        self._spawn(self._listen_keyboard, "reward-control-keys")

    def _listen_keyboard(self) -> None:
        import msvcrt

        while not self._closed.is_set():
            try:
                if msvcrt.kbhit():
                    key = msvcrt.getwch().casefold()
                    if key == "p":
                        self.pause("key")
                    elif key == "r":
                        self.resume("key")
                    elif key == "s":
                        self.stop("key")
            except (OSError, ValueError):
                return
            time.sleep(0.1)

    # ------------------------------------------------------------ control files

    def _remove_file(self, name: str) -> None:
        if self.control_dir is None:
            return
        try:
            (self.control_dir / name).unlink(missing_ok=True)
        except OSError:
            pass

    def _start_file_watch(self, control_dir: Path, stop_only: bool = False) -> None:
        try:
            control_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            return
        # Leftovers from an earlier run must not pause or stop this one.
        self._remove_file(PAUSE_FILE)
        self._remove_file(STOP_FILE)
        self._spawn(lambda: self._watch_files(stop_only), "reward-control-files")

    def _watch_files(self, stop_only: bool = False) -> None:
        assert self.control_dir is not None
        paused_by_file = False
        while not self._closed.is_set():
            try:
                if (self.control_dir / STOP_FILE).exists():
                    self._remove_file(STOP_FILE)
                    self.stop("file")
                has_pause = not stop_only and (self.control_dir / PAUSE_FILE).exists()
            except OSError:
                has_pause = False
            if has_pause and not self._paused.is_set():
                paused_by_file = True
                self.pause("file")
            elif not has_pause and paused_by_file:
                paused_by_file = False
                self.resume("file")
            if not self._paused.is_set():
                paused_by_file = False
            time.sleep(0.5)

    # ----------------------------------------------------------- control window

    def _start_window(self) -> None:
        self._spawn(self._window_thread, "reward-control-window")

    def _window_thread(self) -> None:
        self._run_window()
        # Tk objects must be freed on the thread that created them; otherwise Tcl
        # prints "Tcl_AsyncDelete: async handler deleted by the wrong thread" when
        # the main thread later collects them.
        import gc

        gc.collect()

    def _run_window(self) -> None:
        try:
            import tkinter as tk
            from tkinter import messagebox
        except ImportError:
            self._log("control_window_unavailable", error="tkinter not installed")
            return
        try:
            root = tk.Tk()
        except Exception as exc:  # noqa: BLE001 - no display: keyboard/files still work
            self._log("control_window_unavailable", error=str(exc))
            return
        font = ("Microsoft JhengHei UI", 11)
        root.title("獎勵收取控制")
        root.attributes("-topmost", True)
        root.resizable(False, False)
        from .theme import set_window_icon

        set_window_icon(root)
        state = tk.Label(root, font=("Microsoft JhengHei UI", 12, "bold"), width=22)
        state.pack(padx=12, pady=(10, 2))
        detail = tk.Label(root, font=font, fg="#555555", width=28, wraplength=260)
        detail.pack(padx=12, pady=(0, 8))
        row = tk.Frame(root)
        row.pack(padx=12, pady=(0, 12))
        pause_btn = tk.Button(row, text="暫停", width=7, font=font, command=lambda: self.pause("window"))
        resume_btn = tk.Button(row, text="繼續", width=7, font=font, command=lambda: self.resume("window"))

        def ask_stop() -> None:
            if messagebox.askyesno("結束收取", "確定要結束這次收取嗎？", parent=root):
                self.stop("window")

        stop_btn = tk.Button(row, text="結束", width=7, font=font, fg="#b00020", command=ask_stop)
        for button in (pause_btn, resume_btn, stop_btn):
            button.pack(side="left", padx=4)
        # Closing the window must not stop a long run by accident: minimise it.
        root.protocol("WM_DELETE_WINDOW", root.iconify)
        root.update_idletasks()
        root.geometry(f"+{max(0, root.winfo_screenwidth() - root.winfo_width() - 40)}+40")

        def tick() -> None:
            if self._closed.is_set():
                root.destroy()
                return
            if self._stop.is_set():
                state.config(text="結束中…（目前動作完成後結束）", fg="#b00020")
            elif self._paused.is_set():
                state.config(text="⏸ 已暫停", fg="#b26a00")
            else:
                state.config(text="▶ 收取中", fg="#1b7f3b")
            detail.config(text=self.status)
            pause_btn.config(state="normal" if not self._paused.is_set() and not self._stop.is_set() else "disabled")
            resume_btn.config(state="normal" if self._paused.is_set() else "disabled")
            stop_btn.config(state="disabled" if self._stop.is_set() else "normal")
            root.after(300, tick)

        tick()
        try:
            root.mainloop()
        except Exception as exc:  # noqa: BLE001
            self._log("control_window_error", error=str(exc))
