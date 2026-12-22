"""Window interface (Tkinter) for the reward collector.

The collection itself is the same code as `run.bat run ...` (cli.cmd_run). It
runs in a background thread; the window talks to it only through a queue and
the shared Control object. Everything printed is written to the console window
as before (live progress stays visible in CMD) and copied into the window log.
"""
from __future__ import annotations

import argparse
import inspect
import os
import queue
import re
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from .apps import all_apps
from .cli import MAX_REWARD_COUNT, RunOptions, cmd_doctor, cmd_run
from .control import Control, RunStopped
from .paths import app_root, runtime_root
from .screen import latest_screenshot
from .theme import UI_FONT, apply_theme, palette, set_window_icon

DEFAULT_APPS = ("bitwalk",)
LOG_LIMIT_LINES = 3000
POLL_MS = 200
PREVIEW_EVERY_S = 2.0
# "[BITWALK] 已收取獎勵 12" or "…12/50": the count is per app, so totals are summed per app.
REWARD_RE = re.compile(r"\[([^\]\n]+)\]\s*已收取獎勵\s+(\d+)")


class StreamTee:
    """Writes to the original stream (CMD window) and copies text to a queue.

    Also supports attaching an optional run console.log file so background threads
    do not overwrite or restore global ``sys.stdout`` / ``sys.stderr``.
    """

    def __init__(self, original, sink: "queue.Queue[tuple[str, object]]"):
        self.original = original
        self.sink = sink
        self.encoding = getattr(original, "encoding", "utf-8") or "utf-8"
        self.errors = getattr(original, "errors", "replace")
        self._lock = threading.Lock()
        self._log_file = None
        self._log_lock: threading.Lock | None = None
        self._at_line_start = True

    def attach_console_log(self, log_file, lock: threading.Lock | None = None) -> None:
        with self._lock:
            self._log_file = log_file
            self._log_lock = lock
            self._at_line_start = True

    def detach_console_log(self, log_file=None) -> None:
        with self._lock:
            if log_file is None or self._log_file is log_file:
                self._log_file = None
                self._log_lock = None
                self._at_line_start = True

    def write(self, text: str) -> int:
        with self._lock:
            if self.original is not None:
                try:
                    self.original.write(text)
                    self.original.flush()
                except (OSError, ValueError, UnicodeError):
                    pass
            log_file = self._log_file
            log_lock = self._log_lock
            if log_file is not None and text:
                out = []
                for chunk in text.splitlines(keepends=True):
                    if self._at_line_start and chunk.strip():
                        out.append(datetime.now().strftime("%H:%M:%S "))
                    out.append(chunk)
                    self._at_line_start = chunk.endswith("\n")
                stamped = "".join(out)
                try:
                    if log_lock is not None:
                        with log_lock:
                            log_file.write(stamped)
                            log_file.flush()
                    else:
                        log_file.write(stamped)
                        log_file.flush()
                except (OSError, ValueError, UnicodeError):
                    pass
        if text:
            self.sink.put(("log", text))
        return len(text)

    def flush(self) -> None:
        with self._lock:
            if self.original is not None:
                try:
                    self.original.flush()
                except (OSError, ValueError):
                    pass
            log_file = self._log_file
            log_lock = self._log_lock
            if log_file is not None:
                try:
                    if log_lock is not None:
                        with log_lock:
                            log_file.flush()
                    else:
                        log_file.flush()
                except (OSError, ValueError):
                    pass

    def isatty(self) -> bool:
        return False


def format_device_label(device: object) -> str:
    from .adb import connection_kind

    serial = getattr(device, "serial", "")
    model = getattr(device, "model", "")
    kind = "無線" if connection_kind(serial) == "wireless" else "USB"
    return f"{model or serial}（{kind} {serial}）"


def find_online_devices(adb) -> list:
    """Online phones; when none, connect the way `run`/`doctor` do: remembered
    addresses, then mDNS. 2026-12-22: wireless debugging had moved to a new
    random port, the GUI only tried the stale remembered 5555 and said 未連線."""
    from .adb import AdbError

    devices = [device for device in adb.devices() if device.online]
    if devices:
        return devices
    try:
        adb.pick_device()
    except AdbError:
        pass
    return [device for device in adb.devices() if device.online]


def build_run_args(
    apps: list[str],
    stop_after: int | None,
    connection: str = "auto",
    keep_screenshots: bool = False,
    serial: str | None = None,
) -> RunOptions:
    if not apps:
        raise ValueError("請至少勾選一個 App")
    if stop_after is not None and not (1 <= stop_after <= MAX_REWARD_COUNT):
        raise ValueError(f"收取數量要在 1～{MAX_REWARD_COUNT} 之間")
    return RunOptions(
        apps=",".join(apps),
        serial=serial,
        connection=connection,
        no_window=True,
        stop_after=stop_after,
        keep_screenshots=keep_screenshots,
    )


def find_latest_screenshot(run_dir: Path | None) -> Path | None:
    """Newest phone screenshot of this run, as recorded by screen.capture().

    No folder scan: a long run has hundreds of files and this runs every 2 s.
    """
    if run_dir is None:
        return None
    path = latest_screenshot()
    if path is None:
        return None
    try:
        path.relative_to(run_dir)
    except ValueError:
        return None
    return path


def format_elapsed(seconds: float) -> str:
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


class RewardGui:
    def __init__(self, root):
        import tkinter as tk
        from tkinter import ttk
        from tkinter.scrolledtext import ScrolledText

        self.tk = tk
        self.root = root
        self.events: "queue.Queue[tuple[str, object]]" = queue.Queue()
        self.control: Control | None = None
        self.worker: threading.Thread | None = None
        self.doctor_worker: threading.Thread | None = None
        self._doctor_running = False
        self.run_dir: Path | None = None
        self.started_at = 0.0
        self.paused_since: float | None = None
        self.paused_total = 0.0
        self.rewards = 0
        self.app_rewards: dict[str, int] = {}
        self._structured_progress = False
        self.closing = False
        self._preview_path: Path | None = None
        self._preview_mtime = 0.0
        self._preview_at = 0.0
        self._photo = None
        self._device_map: dict[str, str] = {}
        self._last_serial: str | None = None

        root.title("獎勵守衛 - PC 自動收取")
        root.minsize(900, 660)
        bold = (UI_FONT, 11, "bold")
        set_window_icon(root)
        self.theme_mode = apply_theme(root, "light")
        self.sv = self.theme_mode != "native"

        # --- device row
        top = ttk.Frame(root, padding=(10, 8, 10, 0))
        top.pack(fill="x")
        ttk.Label(top, text="手機：").pack(side="left")
        self.device_var = tk.StringVar(value="檢查中…")
        self.device_combo = ttk.Combobox(
            top, textvariable=self.device_var, values=("檢查中…",), width=42, state="disabled"
        )
        self.device_combo.pack(side="left", fill="x", expand=True)
        self.device_combo.bind("<<ComboboxSelected>>", self._on_device_selected)
        self.refresh_btn = ttk.Button(top, text="重新檢查", command=self.refresh_device)
        self.refresh_btn.pack(side="left", padx=8)
        ttk.Label(top, text="連線方式：").pack(side="left", padx=(8, 0))
        self.connection_var = tk.StringVar(value="auto")
        ttk.Combobox(
            top, textvariable=self.connection_var, values=("auto", "usb", "wireless"), width=9, state="readonly"
        ).pack(side="left")

        # --- settings
        settings = ttk.LabelFrame(root, text="收取設定", padding=10)
        settings.pack(fill="x", padx=10, pady=8)
        apps_row = ttk.Frame(settings)
        apps_row.pack(fill="x")
        ttk.Label(apps_row, text="App：").pack(side="left")
        self.app_vars: dict[str, "tk.BooleanVar"] = {}
        for app_cls in all_apps():
            var = tk.BooleanVar(value=app_cls.key in DEFAULT_APPS)
            self.app_vars[app_cls.key] = var
            ttk.Checkbutton(apps_row, text=app_cls.name, variable=var).pack(side="left", padx=6)

        count_row = ttk.Frame(settings)
        count_row.pack(fill="x", pady=(8, 0))
        ttk.Label(count_row, text="收取數量：").pack(side="left")
        self.count_mode = tk.StringVar(value="all")
        ttk.Radiobutton(
            count_row, text="收到 App 沒得收為止（或手動停止）", value="all", variable=self.count_mode,
            command=self._sync_count,
        ).pack(side="left", padx=6)
        ttk.Radiobutton(
            count_row, text="收滿", value="limit", variable=self.count_mode, command=self._sync_count
        ).pack(side="left", padx=(16, 2))
        self.count_var = tk.StringVar(value="10")
        self.count_box = ttk.Spinbox(count_row, from_=1, to=MAX_REWARD_COUNT, textvariable=self.count_var, width=6)
        self.count_box.pack(side="left")
        ttk.Label(count_row, text="個就停").pack(side="left", padx=4)
        self.keep_shots_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            apps_row,
            text="保留所有截圖（不自動清理）",
            variable=self.keep_shots_var,
        ).pack(side="right")
        self.dark_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            count_row,
            text="深色模式",
            variable=self.dark_var,
            style="Switch.TCheckbutton" if self.sv else "TCheckbutton",
            command=self.toggle_theme,
        ).pack(side="right")
        self._sync_count()

        # --- control buttons
        buttons = ttk.Frame(root, padding=(10, 0))
        buttons.pack(fill="x")
        self.start_btn = ttk.Button(
            buttons, text="▶ 開始", command=self.start, style="Accent.TButton" if self.sv else "TButton"
        )
        self.pause_btn = ttk.Button(buttons, text="⏸ 暫停", command=self.pause)
        self.resume_btn = ttk.Button(buttons, text="▶ 繼續", command=self.resume)
        self.stop_btn = ttk.Button(buttons, text="■ 結束", command=self.stop)
        for button in (self.start_btn, self.pause_btn, self.resume_btn, self.stop_btn):
            button.pack(side="left", padx=4, ipadx=6, ipady=2)
        ttk.Button(buttons, text="開啟紀錄資料夾", command=self.open_folder).pack(side="right", padx=4)
        self.doctor_btn = ttk.Button(buttons, text="檢查環境", command=self.run_doctor)
        self.doctor_btn.pack(side="right", padx=4)
        self.update_btn = ttk.Button(buttons, text="檢查更新", command=lambda: self.check_update(manual=True))
        self.update_btn.pack(side="right", padx=4)
        self._updating = False

        # --- status
        status = ttk.Frame(root, padding=(10, 8))
        status.pack(fill="x")
        self.state_var = tk.StringVar(value="待命")
        self.state_label = tk.Label(
            status, textvariable=self.state_var, font=bold, fg=palette(self.theme_mode)["muted"]
        )
        self.state_label.pack(side="left")
        self.detail_var = tk.StringVar(value="")
        ttk.Label(status, textvariable=self.detail_var).pack(side="left", padx=12)
        self.summary_var = tk.StringVar(value="已收取 0 個　耗時 00:00")
        ttk.Label(status, textvariable=self.summary_var, font=bold).pack(side="right")

        # --- preview + log
        body = ttk.Frame(root, padding=(10, 0, 10, 10))
        body.pack(fill="both", expand=True)
        preview_box = ttk.LabelFrame(body, text="目前畫面", padding=4)
        preview_box.pack(side="left", fill="y")
        self.preview = tk.Label(preview_box, text="（開始後顯示手機截圖）", width=30, anchor="center", bg="#f2f2f2")
        self.preview.pack(fill="both", expand=True)
        log_box = ttk.LabelFrame(body, text="執行紀錄", padding=4)
        log_box.pack(side="left", fill="both", expand=True, padx=(8, 0))
        self.log = ScrolledText(log_box, font=("Consolas", 10), wrap="word", state="disabled", height=20)
        self.log.pack(fill="both", expand=True)

        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._apply_colors()
        self._update_buttons()
        self.refresh_device()
        root.after(POLL_MS, self._poll)
        if getattr(sys, "frozen", False):  # source checkouts update with git pull
            root.after(3000, self.check_update)

    # ------------------------------------------------------------ cloud update

    def check_update(self, manual: bool = False) -> None:
        if self._updating or self.running:
            return
        self._updating = True

        def work() -> None:
            from . import updater

            try:
                release = updater.check_latest()
            except updater.UpdateError as exc:
                self.events.put(("update_result", (manual, None, str(exc))))
                return
            self.events.put(("update_result", (manual, release, "")))

        threading.Thread(target=work, daemon=True).start()

    def _on_update_result(self, payload) -> None:
        from tkinter import messagebox

        from . import __version__, updater

        manual, release, error = payload
        self._updating = False
        if release is None:
            if manual:
                messagebox.showwarning("檢查更新", error, parent=self.root)
            return
        if not updater.is_newer(release.version):
            if manual:
                messagebox.showinfo("檢查更新", f"已是最新版本（v{__version__}）", parent=self.root)
            return
        if not updater.can_self_update():
            if manual:
                messagebox.showinfo(
                    "檢查更新",
                    f"有新版 v{release.version}（目前 v{__version__}）。\n"
                    "這裡不是攜帶版 EXE（或資料夾不能寫入），請手動下載更新。",
                    parent=self.root,
                )
            else:
                self._append_log(f"[更新] 有新版 v{release.version}（目前 v{__version__}）\n")
            return
        if self.running:
            self._append_log(f"[更新] 有新版 v{release.version}，收取結束後按「檢查更新」安裝\n")
            return
        notes = release.notes.strip()[:500]
        if not messagebox.askyesno(
            "有新版本",
            f"目前 v{__version__} → 新版 v{release.version}\n\n{notes}\n\n"
            "要現在下載並更新嗎？更新時程式會關閉，完成後自動重新開啟（紀錄與設定會保留）。",
            parent=self.root,
        ):
            return
        self._updating = True
        self.state_var.set("下載更新中…")

        def work() -> None:
            def progress(done: int, total: int) -> None:
                self.events.put(("update_progress", (done, total)))

            try:
                staging = updater.prepare_update(release, progress)
            except updater.UpdateError as exc:
                self.events.put(("update_failed", str(exc)))
                return
            self.events.put(("update_ready", staging))

        threading.Thread(target=work, daemon=True).start()

    def _apply_update(self, staging) -> None:
        import os

        from . import updater

        try:
            updater.launch_swap(Path(staging), updater.install_dir(), os.getpid())
        except OSError as exc:
            self._on_update_failed(f"無法啟動更新：{exc}")
            return
        self.root.destroy()

    def _on_update_failed(self, message: str) -> None:
        from tkinter import messagebox

        self._updating = False
        self.state_var.set("待命")
        self.detail_var.set("")
        messagebox.showerror("更新失敗", message, parent=self.root)

    # ------------------------------------------------------------ appearance

    def toggle_theme(self) -> None:
        self.theme_mode = apply_theme(self.root, "dark" if self.dark_var.get() else "light")
        self.sv = self.theme_mode != "native"
        self._apply_colors()

    def _apply_colors(self) -> None:
        """Plain tk widgets are not styled by the ttk theme: colour them to match."""
        if self.theme_mode == "native":
            return
        colors = palette(self.theme_mode)
        self.state_label.config(bg=colors["bg"])
        self.preview.config(bg=colors["panel"], fg=colors["muted"])
        self.log.config(bg=colors["text_bg"], fg=colors["fg"], insertbackground=colors["fg"])

    # ------------------------------------------------------------ settings

    def _sync_count(self) -> None:
        self.count_box.config(state="normal" if self.count_mode.get() == "limit" else "disabled")

    def selected_serial(self) -> str | None:
        return self._device_map.get(self.device_var.get())

    def _on_device_selected(self, _event=None) -> None:
        serial = self.selected_serial()
        if serial:
            self._last_serial = serial

    def _apply_devices(self, devices: list[object]) -> None:
        if not devices:
            self._device_map = {}
            label = "未連線（請接 USB 或開啟無線偵錯）"
            self.device_combo.config(values=(label,), state="disabled")
            self.device_var.set(label)
            return
        self._device_map = {format_device_label(device): getattr(device, "serial", "") for device in devices}
        labels = tuple(self._device_map.keys())
        self.device_combo.config(values=labels, state="disabled" if self.running else "readonly")
        chosen = None
        if self._last_serial:
            for label, serial in self._device_map.items():
                if serial == self._last_serial:
                    chosen = label
                    break
        if chosen is None:
            chosen = labels[0]
        self.device_var.set(chosen)
        self._last_serial = self._device_map[chosen]

    def selected_apps(self) -> list[str]:
        return [key for key, var in self.app_vars.items() if var.get()]

    def selected_count(self) -> int | None:
        if self.count_mode.get() != "limit":
            return None
        raw = self.count_var.get().strip()
        if not raw.isdigit():
            raise ValueError("收取數量請輸入數字")
        return int(raw)

    # ------------------------------------------------------------ actions

    @property
    def running(self) -> bool:
        return self.worker is not None and self.worker.is_alive()

    @property
    def doctor_running(self) -> bool:
        return self._doctor_running or (self.doctor_worker is not None and self.doctor_worker.is_alive())

    def start(self) -> None:
        from tkinter import messagebox

        if self.running or self.doctor_running:
            return
        try:
            args = build_run_args(
                self.selected_apps(),
                self.selected_count(),
                self.connection_var.get(),
                keep_screenshots=self.keep_shots_var.get(),
                serial=self.selected_serial(),
            )
        except ValueError as exc:
            messagebox.showwarning("設定有誤", str(exc), parent=self.root)
            return
        self.control = Control(enabled=True, window=False, control_dir=app_root() / "control")
        self.run_dir = None
        self.rewards = 0
        self.app_rewards = {}
        self._structured_progress = False
        self.started_at = time.monotonic()
        self.paused_total = 0.0
        self.paused_since = None
        self._preview_path = None
        self._append_log(f"\n===== 開始收取：{args.apps}，" + (
            f"收滿 {args.stop_after} 個就停" if args.stop_after else "收到 App 沒得收為止") + " =====\n")
        self.worker = threading.Thread(target=self._run_worker, args=(args, self.control), daemon=True)
        self.worker.start()
        self._update_buttons()

    def _on_progress_event(self, name: str, payload: dict) -> None:
        if name == "reward_collected" and "app" in payload and "count" in payload:
            try:
                self.events.put(("progress", (str(payload["app"]), int(payload["count"]))))
            except (TypeError, ValueError):
                pass

    def _run_worker(self, args: RunOptions | argparse.Namespace, control: Control) -> None:
        code: object = None
        try:
            kwargs: dict[str, object] = {
                "control": control,
                "on_started": lambda path, device: self.events.put(
                    ("started", (path, getattr(device, "serial", ""), getattr(device, "model", "")))
                ),
            }
            try:
                if "on_progress" in inspect.signature(cmd_run).parameters:
                    kwargs["on_progress"] = self._on_progress_event
            except (TypeError, ValueError):
                pass
            code = cmd_run(args, **kwargs)
        except RunStopped:
            code = 130
        except Exception as exc:  # noqa: BLE001 - show any failure in the window
            print(f"[錯誤] {exc}", flush=True)
            code = f"錯誤：{exc}"
        finally:
            control.close()
            self.events.put(("done", code))

    def pause(self) -> None:
        if self.control and self.running:
            self.control.pause("window")

    def resume(self) -> None:
        if self.control and self.running:
            self.control.resume("window")

    def stop(self) -> None:
        from tkinter import messagebox

        if self.control and self.running and messagebox.askyesno(
            "結束收取", "確定要結束這次收取嗎？", parent=self.root
        ):
            self.control.stop("window")

    def open_folder(self) -> None:
        target = self.run_dir if self.run_dir and self.run_dir.exists() else runtime_root()
        target.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(target))  # type: ignore[attr-defined]  # Windows only
        except (AttributeError, OSError) as exc:
            self._append_log(f"[錯誤] 無法開啟資料夾：{exc}\n")

    def run_doctor(self) -> None:
        if self.running or self.doctor_running:
            return
        self._doctor_running = True
        args = argparse.Namespace(
            serial=self.selected_serial(),
            connection=self.connection_var.get(),
            out=None,
            quiet=False,
        )

        def work() -> None:
            try:
                cmd_doctor(args)
            except Exception as exc:  # noqa: BLE001
                print(f"[錯誤] {exc}", flush=True)
            finally:
                self.events.put(("doctor_done", None))

        self._append_log("\n===== 檢查環境 =====\n")
        self.doctor_worker = threading.Thread(target=work, daemon=True)
        self.doctor_worker.start()
        self._update_buttons()

    def refresh_device(self) -> None:
        current = self.selected_serial()
        if current:
            self._last_serial = current
        self.device_var.set("檢查中…")
        self.device_combo.config(values=("檢查中…",), state="disabled")

        def work() -> None:
            try:
                from .adb import Adb
                from .paths import known_devices_path

                adb = Adb()
                adb.known_path = known_devices_path()
                self.events.put(("devices", find_online_devices(adb)))
            except Exception as exc:  # noqa: BLE001
                self.events.put(("device_error", f"無法檢查：{exc}"))

        threading.Thread(target=work, daemon=True).start()

    def on_close(self) -> None:
        from tkinter import messagebox

        if not self.running:
            self.root.destroy()
            return
        if messagebox.askyesno("結束程式", "正在收取中，要結束收取並關閉程式嗎？", parent=self.root):
            self.closing = True
            if self.control:
                self.control.stop("window")
            self.state_var.set("結束中，目前動作完成後關閉…")

    # ------------------------------------------------------------ refresh loop

    def _append_log(self, text: str) -> None:
        self.log.config(state="normal")
        self.log.insert("end", text)
        lines = int(self.log.index("end-1c").split(".")[0])
        if lines > LOG_LIMIT_LINES:
            self.log.delete("1.0", f"{lines - LOG_LIMIT_LINES}.0")
        self.log.see("end")
        self.log.config(state="disabled")

    def _poll(self) -> None:
        chunks: list[str] = []
        while True:
            try:
                kind, payload = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "log":
                chunks.append(str(payload))
                if not self._structured_progress:
                    for match in REWARD_RE.finditer(str(payload)):
                        self.app_rewards[match.group(1)] = int(match.group(2))
                        self.rewards = sum(self.app_rewards.values())
            elif kind == "progress":
                app_key, count = payload  # type: ignore[misc]
                if not self._structured_progress:
                    self._structured_progress = True
                    self.app_rewards = {}
                self.app_rewards[str(app_key)] = int(count)
                self.rewards = sum(self.app_rewards.values())
            elif kind == "started":
                path, serial, model = payload  # type: ignore[misc]
                self.run_dir = Path(path)
                if serial:
                    self._last_serial = serial
                self.device_var.set(f"{model or serial}（{serial}）　● 收取中")
            elif kind == "devices":
                self._apply_devices(payload)  # type: ignore[arg-type]
            elif kind == "device_error":
                self._device_map = {}
                text = str(payload)
                self.device_combo.config(values=(text,), state="disabled")
                self.device_var.set(text)
            elif kind == "device":
                self.device_var.set(str(payload))
            elif kind == "doctor_done":
                self._doctor_running = False
            elif kind == "done":
                self._finish(payload)
            elif kind == "update_result":
                self._on_update_result(payload)
            elif kind == "update_progress":
                done, total = payload  # type: ignore[misc]
                self.detail_var.set(f"{done / 1048576:.1f} / {total / 1048576:.1f} MB")
            elif kind == "update_failed":
                self._on_update_failed(str(payload))
            elif kind == "update_ready":
                self._apply_update(payload)
                return
        if chunks:
            self._append_log("".join(chunks))
        self._refresh_status()
        self._refresh_preview()
        self._update_buttons()
        if self.closing and not self.running:
            self.root.destroy()
            return
        self.root.after(POLL_MS, self._poll)

    def _finish(self, code: object) -> None:
        if code == 0:
            message = "完成"
        elif code == 130:
            message = "已結束"
        elif code == 2:
            message = "完成（有錯誤，請看紀錄）"
        else:
            message = f"結束：{code}"
        self.state_var.set(message)
        self.state_label.config(fg=palette(self.theme_mode)["muted"])
        self._append_log(f"===== {message}，共收取 {self.rewards} 個獎勵 =====\n")
        self.refresh_device()

    def _refresh_status(self) -> None:
        control = self.control
        if not self.running or control is None:
            if self.started_at:
                self.summary_var.set(f"已收取 {self.rewards} 個　耗時 {format_elapsed(self._elapsed())}")
            return
        now = time.monotonic()
        if control.paused and self.paused_since is None:
            self.paused_since = now
        elif not control.paused and self.paused_since is not None:
            self.paused_total += now - self.paused_since
            self.paused_since = None
        if control.stopped:
            self.state_var.set("結束中…（目前動作完成後結束）")
            self.state_label.config(fg="#b00020")
        elif control.paused:
            self.state_var.set("⏸ 已暫停")
            self.state_label.config(fg="#b26a00")
        else:
            self.state_var.set("▶ 收取中")
            self.state_label.config(fg="#1b7f3b")
        self.detail_var.set(control.status)
        self.summary_var.set(f"已收取 {self.rewards} 個　耗時 {format_elapsed(self._elapsed())}")

    def _elapsed(self) -> float:
        if not self.started_at:
            return 0.0
        paused = self.paused_total + ((time.monotonic() - self.paused_since) if self.paused_since else 0.0)
        return time.monotonic() - self.started_at - paused

    def _refresh_preview(self) -> None:
        now = time.monotonic()
        if now - self._preview_at < PREVIEW_EVERY_S:
            return
        self._preview_at = now
        path = find_latest_screenshot(self.run_dir)
        if path is None:
            return
        try:
            mtime = path.stat().st_mtime
        except OSError:
            return
        if path == self._preview_path and mtime == self._preview_mtime:
            return
        try:
            from PIL import Image, ImageTk

            with Image.open(path) as image:
                image.thumbnail((240, 520))
                self._photo = ImageTk.PhotoImage(image.copy())
        except Exception:  # noqa: BLE001 - a half-written PNG is retried next time
            return
        self._preview_path, self._preview_mtime = path, mtime
        self.preview.config(image=self._photo, text="", width=240)

    def _update_buttons(self) -> None:
        running = self.running
        busy = running or self.doctor_running
        paused = bool(self.control and self.control.paused)
        stopping = bool(self.control and self.control.stopped)
        states = (
            (self.start_btn, "disabled" if busy else "normal"),
            (self.pause_btn, "normal" if running and not paused and not stopping else "disabled"),
            (self.resume_btn, "normal" if running and paused else "disabled"),
            (self.stop_btn, "normal" if running and not stopping else "disabled"),
            (self.doctor_btn, "disabled" if busy else "normal"),
            (self.update_btn, "disabled" if busy or self._updating else "normal"),
            (self.refresh_btn, "disabled" if busy else "normal"),
            (self.device_combo, "disabled" if (busy or not self._device_map) else "readonly"),
        )
        for widget, state in states:
            # Re-setting an unchanged state still redraws the themed widget every poll (UI lag, 12-22).
            if str(widget.cget("state")) != state:
                widget.config(state=state)


def _enable_dpi_awareness() -> None:
    """Sharp text on high-DPI screens (otherwise Windows bitmap-scales the window)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass


def main_gui() -> int:
    import tkinter as tk

    _enable_dpi_awareness()
    root = tk.Tk()
    gui = RewardGui(root)
    original_out, original_err = sys.stdout, sys.stderr
    sys.stdout = StreamTee(original_out, gui.events)
    sys.stderr = StreamTee(original_err, gui.events)
    print("獎勵守衛 - PC 自動收取（視窗版）已開啟。", flush=True)
    try:
        root.mainloop()
    finally:
        sys.stdout, sys.stderr = original_out, original_err
    return 0
