from __future__ import annotations

import argparse
import inspect
import re
import subprocess
import sys
import time
import traceback
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

from . import __version__
from .adb import Adb, AdbError, connection_kind, find_adb, remember_endpoint
from .apps import APP_ALIASES, all_apps, default_apps, resolve_apps
from .apps.base import BaseApp
from .control import Control, RunStopped
from .notify import notify
from .ocr import OcrError, run_windows_ocr, windows_ocr_available
from .paths import app_root, known_devices_path, runtime_root
from .reconnect import make_reconnect_handler
from .redirect import register_device_system_packages
from .report import send_telegram, write_report
from .runlog import RunLog, prune_old_runs


def stamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


KEEP_RUNS_DAYS = 7


@dataclass
class RunOptions:
    apps: str = "all"
    serial: str | None = None
    connection: str = "auto"
    out: str | None = None
    quiet: bool = False
    max_rewards: int | None = None
    stop_after: int | None = None
    dry_run: bool = False
    no_notify: bool = False
    dim: bool = False
    scheduled: bool = False
    telegram: bool = False
    no_controls: bool = False
    no_window: bool = False
    keep_screenshots: bool = False

    @classmethod
    def from_namespace(cls, args: object) -> "RunOptions":
        if isinstance(args, cls):
            return args
        return cls(
            apps=getattr(args, "apps", "all"),
            serial=getattr(args, "serial", None),
            connection=getattr(args, "connection", "auto"),
            out=getattr(args, "out", None),
            quiet=bool(getattr(args, "quiet", False)),
            max_rewards=getattr(args, "max_rewards", None),
            stop_after=getattr(args, "stop_after", None),
            dry_run=bool(getattr(args, "dry_run", False)),
            no_notify=bool(getattr(args, "no_notify", False)),
            dim=bool(getattr(args, "dim", False)),
            scheduled=bool(getattr(args, "scheduled", False)),
            telegram=bool(getattr(args, "telegram", False)),
            no_controls=bool(getattr(args, "no_controls", False)),
            no_window=bool(getattr(args, "no_window", False)),
            keep_screenshots=bool(getattr(args, "keep_screenshots", False)),
        )


def make_run_log(args: argparse.Namespace, prefix: str) -> RunLog:
    if not getattr(args, "keep_screenshots", False):
        removed, freed = prune_old_runs(runtime_root(), days=KEEP_RUNS_DAYS)
        if removed:
            print(
                f"[清理] 已刪除 {removed} 個超過 {KEEP_RUNS_DAYS} 天的執行紀錄資料夾"
                f"（{freed / 1e6:.0f} MB；加上 --keep-screenshots 可保留）",
                flush=True,
            )
    if args.out:
        root = Path(args.out).expanduser().resolve()
    else:
        root = runtime_root() / f"{prefix}_{stamp()}"
    return RunLog(root, quiet=getattr(args, "quiet", False))


def connect(args: argparse.Namespace, logger: RunLog | None = None) -> tuple[Adb, object]:
    path = find_adb()
    adb = Adb(path=path, serial=args.serial)
    adb.known_path = known_devices_path()
    device = adb.pick_device(args.serial, connection=args.connection)
    system_packages = adb.system_packages()
    register_device_system_packages(system_packages)
    if logger:
        logger.event(
            "device",
            serial=device.serial,
            model=device.model,
            product=device.product,
            system_packages=sorted(system_packages),
        )
    return adb, device


def cmd_devices(args: argparse.Namespace) -> int:
    adb = Adb(serial=args.serial)
    print(adb.version().splitlines()[0])
    devices = adb.devices()
    if not devices:
        print("no devices")
        targets = adb.mdns_services()
        if targets:
            print("mDNS candidates:")
            for target in targets:
                print(f"  {target}")
        return 1
    for device in devices:
        print(
            f"{device.serial}\t{device.state}\t{connection_kind(device.serial)}\t"
            f"{device.model}\t{device.product}"
        )
    return 0


def cmd_connect(args: argparse.Namespace) -> int:
    adb = Adb(serial=args.serial)
    adb.known_path = known_devices_path()
    if args.target:
        result = adb.connect(args.target)
        print(result)
        if "connected to" in result and "cannot" not in result:
            remember_endpoint(known_devices_path(), args.target)
    else:
        targets = adb.mdns_services()
        if not targets:
            known = adb.connect_known()
            if known:
                print("connected to remembered address: " + ", ".join(known))
                time.sleep(1)
                return cmd_devices(args)
            print("no mDNS wireless-debugging service found")
            return 1
        for target in targets:
            print(f"{target}: {adb.connect(target)}")
    time.sleep(1)
    return cmd_devices(args)


def cmd_wireless(args: argparse.Namespace) -> int:
    adb = Adb(serial=args.serial)

    def is_wireless(serial: str) -> bool:
        return ":" in serial or "_adb-tls" in serial

    devices = adb.devices()
    usb_devices = [device for device in devices if device.online and not is_wireless(device.serial)]
    if not usb_devices:
        online = [device for device in devices if device.online]
        if online:
            print("device is already online without USB:")
            for device in online:
                print(f"  {device.serial}")
            return 0
        print("connect the phone by USB once, then retry")
        return 1
    if len(usb_devices) > 1:
        requested = getattr(args, "serial", None)
        if requested:
            matching = [device for device in usb_devices if device.serial == requested]
            if len(matching) == 1:
                target_device = matching[0]
            else:
                print(f"serial {requested!r} does not match exactly one USB device")
                return 2
        else:
            print("multiple USB devices found; pass --serial explicitly:")
            for device in usb_devices:
                print(f"  {device.serial}")
            return 2
    else:
        target_device = usb_devices[0]
        if getattr(args, "serial", None) and args.serial != target_device.serial:
            print(f"error: requested serial {args.serial} is not the selected USB device")
            return 2
    adb.serial = target_device.serial
    print(f"USB device: {target_device.serial}")
    try:
        print(adb.tcpip(args.port).strip())
        time.sleep(1)
        ip = adb.wlan_ip()
        if not ip:
            print("cannot read the phone's Wi-Fi IP")
            return 1
        result = adb.connect(f"{ip}:{args.port}")
        print(result)
        if "connected to" in result and "cannot" not in result:
            remember_endpoint(known_devices_path(), f"{ip}:{args.port}")
        time.sleep(1)
    except AdbError as exc:
        print(f"error: {exc}")
        return 1
    return cmd_devices(args)


def cmd_doctor(args: argparse.Namespace) -> int:
    logger = make_run_log(args, "doctor")
    print(f"reward-collector {__version__}")
    try:
        adb_path = find_adb()
    except AdbError as exc:
        print(f"[FAIL] adb: {exc}")
        return 1
    print(f"[OK] adb: {adb_path}")
    adb = Adb(path=adb_path, serial=args.serial)
    try:
        print(f"[OK] adb version: {adb.version().splitlines()[0]}")
        adb.known_path = known_devices_path()
        device = adb.pick_device(args.serial, connection=args.connection)
    except AdbError as exc:
        print(f"[FAIL] device: {exc}")
        return 1
    print(f"[OK] device: {device.serial} ({connection_kind(device.serial)}, {device.model or device.product})")
    try:
        width, height = adb.screen_size()
        print(f"[OK] screen: {width}x{height}")
        foreground = adb.foreground()
        print(f"[OK] foreground: {foreground.component or 'unknown'}")
        if not adb.is_screen_on():
            print("[WARN] screen: 螢幕是關閉的，執行時會先喚醒")
        if adb.is_keyguard_locked():
            print("[WARN] lock: 手機在鎖定畫面，請先解鎖（有 PIN／圖形鎖時腳本無法代為解鎖）")
        else:
            print("[OK] lock: 未鎖定")
    except AdbError as exc:
        print(f"[WARN] device info: {exc}")
        width = height = 0

    if windows_ocr_available():
        try:
            image = adb.screenshot(logger.root / "doctor.png")
            result = run_windows_ocr(image)
            preview = " | ".join(line.text for line in result.lines[:4])
            print(f"[OK] OCR: {result.engine} ({len(result.lines)} lines) {preview}")
        except (OcrError, AdbError) as exc:
            print(f"[FAIL] OCR: {exc}")
    else:
        print("[FAIL] OCR: Windows OCR bridge unavailable")
    try:
        import cv2

        print(f"[OK] X close detection: OpenCV {cv2.__version__}")
    except ImportError:
        print("[WARN] X close detection: OpenCV not installed (OCR close labels still work)")

    print("apps:")
    ok = True
    for app_cls in all_apps():
        try:
            installed = adb.package_installed(app_cls.package)
        except AdbError:
            installed = False
        mark = "OK" if installed else "MISSING"
        if not installed:
            ok = False
        print(f"  [{mark}] {app_cls.name}: {app_cls.package}")
    logger.event("doctor", serial=device.serial, apps_ok=ok)
    return 0 if ok else 2


def cmd_scan(args: argparse.Namespace) -> int:
    logger = make_run_log(args, "scan")
    adb, device = connect(args, logger)
    app_classes = resolve_apps(args.apps)
    results = []
    print(f"scan on {device.serial}; output: {logger.root}")
    for app_cls in app_classes:
        app = app_cls(adb, logger)
        try:
            result = app.scan()
        except (AdbError, OcrError) as exc:
            result = app_result_error(app, exc)
            print(f"[{app.name}] 失敗：{exc}")
        results.append(result.as_dict())
    logger.summary({"mode": "scan", "device": device.serial, "apps": results})
    print("scan complete (沒有點擊任何獎勵按鈕)")
    failed = [item for item in results if item.get("errors")]
    if failed:
        print(f"scan failed for {len(failed)} app(s)")
        return 2
    return 0


def cmd_run(
    args: argparse.Namespace | RunOptions,
    control: Control | None = None,
    on_started: "Callable[[Path, object], None] | None" = None,
    on_progress: "Callable[[str, dict], None] | None" = None,
) -> int:
    """Run a collection.

    control: supplied by the window interface (its buttons drive it); otherwise
    one is created here with keyboard / floating window / control files.
    on_started(run_dir, device): called once the phone is connected.
    on_progress(event_name, payload): optional structured RunLog event listener.
    """
    options = RunOptions.from_namespace(args)
    logger = make_run_log(options, "run")
    add_listener = getattr(logger, "add_listener", None)
    remove_listener = getattr(logger, "remove_listener", None)
    if on_progress is not None and callable(add_listener):
        add_listener(on_progress)
    # Everything shown on screen is also kept in <run>/console.log, so a test run
    # at home can be read back afterwards.
    start_log = getattr(logger, "start_console_log", None)
    log_path = start_log() if callable(start_log) else None
    try:
        if log_path is not None:
            print(f"[紀錄] 執行過程同步寫入：{log_path}", flush=True)
        return _cmd_run(options, logger, control, on_started)
    except BaseException as exc:
        if log_path is not None and not isinstance(exc, (KeyboardInterrupt, RunStopped)):
            print(f"[錯誤] {exc!r}", file=sys.stderr, flush=True)
            print(traceback.format_exc(), file=sys.stderr, flush=True)
        raise
    finally:
        if on_progress is not None and callable(remove_listener):
            remove_listener(on_progress)
        stop_log = getattr(logger, "stop_console_log", None)
        if callable(stop_log):
            stop_log()


SEQUENCE_STOP_REASONS = frozenset({"run_timeout", "paused_too_long", "lottery_tickets_low"})


def should_start_next(stop_requested: bool, previous: dict | None, keyguard_locked: bool) -> bool:
    """May "全部" open the next app? (phone 2026-11-21: 結束 still opened the next app)."""
    if stop_requested or keyguard_locked:
        return False
    if previous is None:
        return True
    if previous.get("stop_all") or previous.get("skipped_reason") in SEQUENCE_STOP_REASONS:
        return False
    return True


SCHEDULED_WAIT_MAX = 30 * 60
SCHEDULED_LOCK_POLL = 30
GUARD_BUSY_POLL = 60
SCHEDULED_IDLE_SECONDS = 180


def _sleep_interruptible(seconds: float, control: Control | None, step: float = 0.5) -> bool:
    """Sleep up to ``seconds``; return False immediately if ``control.stopped`` becomes True."""
    if seconds <= 0:
        return not (control is not None and control.stopped)
    deadline = time.monotonic() + seconds
    while True:
        if control is not None and control.stopped:
            return False
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return True
        time.sleep(min(step, remaining))


def _wait_scheduled_unlock(adb, logger, control: Control | None = None) -> bool:
    waited = 0
    while True:
        if control is not None and control.stopped:
            return False
        try:
            locked = bool(adb.is_keyguard_locked())
        except Exception:  # noqa: BLE001
            locked = False
        if not locked:
            return True
        if waited >= SCHEDULED_WAIT_MAX:
            logger.event("scheduled_locked_timeout", waited=waited)
            return False
        if waited == 0:
            print("[排程] 手機鎖著，等你解鎖（最多 30 分鐘）", flush=True)
        if not _sleep_interruptible(SCHEDULED_LOCK_POLL, control):
            return False
        waited += SCHEDULED_LOCK_POLL


def _wait_guard_idle(adb, logger, scheduled: bool, control: Control | None = None) -> bool:
    from .guard_coexist import guard_collecting

    if control is not None and control.stopped:
        return False
    if not guard_collecting(adb):
        return True
    print("手機守衛正在收取，PC 版不開始（避免兩邊搶畫面）", flush=True)
    logger.event("guard_busy", scheduled=scheduled)
    if not scheduled:
        return False
    waited = 0
    while waited < SCHEDULED_WAIT_MAX:
        if not _sleep_interruptible(GUARD_BUSY_POLL, control):
            return False
        waited += GUARD_BUSY_POLL
        if not guard_collecting(adb):
            return True
    logger.event("guard_busy_timeout", waited=waited)
    return False


def _touch_monitor_alive(monitor) -> bool:
    """The touch monitor reports available and its getevent process has not exited."""
    if monitor is None or not getattr(monitor, "available", False):
        return False
    proc = getattr(monitor, "_process", None)
    poll = getattr(proc, "poll", None)
    if callable(poll):
        try:
            if poll() is not None:
                return False
        except Exception:  # noqa: BLE001 - an unreadable process state is not "alive"
            return False
    return True


def _wait_phone_idle(monitor, logger, control: Control | None = None) -> bool:
    """Scheduled runs start only after 3 minutes without a touch (max 30 minutes).

    Fail-closed (review v0.4.3 P1-02): without a working touch monitor nobody can
    tell whether the user is holding the phone, so the scheduled run is cancelled
    instead of being treated as idle - also when the monitor dies while waiting.
    """
    if not _touch_monitor_alive(monitor):
        reason = getattr(monitor, "unavailable_reason", None) or "unavailable"
        logger.event("scheduled_no_touch_check", reason=reason, action="cancelled")
        print("[排程] 觸控偵測無法使用，無法確認你沒在用手機，這次排程取消", flush=True)
        return False
    started = time.monotonic()
    told = False
    while True:
        if control is not None and control.stopped:
            return False
        if not _touch_monitor_alive(monitor):
            logger.event("scheduled_touch_monitor_lost", waited=round(time.monotonic() - started))
            print("[排程] 等待期間觸控偵測中斷，這次排程取消", flush=True)
            return False
        now = time.monotonic()
        last = getattr(monitor, "last_touch_at", 0.0) or 0.0
        quiet_since = last if last > started else started
        if now - quiet_since >= SCHEDULED_IDLE_SECONDS:
            return True
        if now - started >= SCHEDULED_WAIT_MAX:
            logger.event("scheduled_busy_timeout")
            return False
        if not told:
            told = True
            print("[排程] 等手機 3 分鐘沒人操作後才開始", flush=True)
        if not _sleep_interruptible(5, control):
            return False


def _cmd_run(args, logger, control, on_started) -> int:
    monitor = None
    dimmer = None
    atexit_registered = False
    device = None
    results: list[dict] = []
    stopped = False
    interrupted = False
    stop_after = getattr(args, "stop_after", None) or None
    total_rewards = 0
    write_summary = False
    try:
        external_control = control is not None
        if external_control:
            control.logger = logger
        adb, device = connect(args, logger)
        app_classes = resolve_apps(args.apps)
        scheduled = bool(getattr(args, "scheduled", False))
        if scheduled and not _wait_scheduled_unlock(adb, logger, control=control):
            return 4
        if not args.dry_run and not _wait_guard_idle(adb, logger, scheduled, control=control):
            return 3
        mode = "DRY-RUN" if args.dry_run else "執行"
        print(f"{mode} on {device.serial}; output: {logger.root}")
        if on_started is not None:
            on_started(Path(logger.root), device)
        if not args.dry_run:
            print("注意：這會實際點擊獎勵/觀看廣告，可能消耗每日次數。")
        no_controls = bool(getattr(args, "no_controls", False))
        show_window = not bool(getattr(args, "no_window", False))
        control_dir = app_root() / "control"
        if not external_control:
            control = Control(
                enabled=not no_controls,
                logger=logger,
                window=show_window,
                control_dir=control_dir,
            )
        if external_control:
            print("[控制] 使用視窗的 暫停／繼續／停止 按鈕", flush=True)
        elif not no_controls:
            print("[控制] P=暫停  R=繼續  S=停止（Ctrl+C 也可停止）", flush=True)
            if show_window:
                print("[控制] 也可以用畫面右上角「獎勵收取控制」視窗的 暫停／繼續／停止 按鈕", flush=True)
            print(f"[控制] 或在 {control_dir} 建立 PAUSE 檔暫停（刪除即繼續）、建立 STOP 檔停止", flush=True)
        from . import touch_monitor as tm_mod

        monitor = tm_mod.TouchMonitor(adb, logger)
        if monitor.start():
            print("[觸控偵測] 已啟動", flush=True)
        else:
            print(f"[觸控偵測] {monitor.unavailable_reason}", flush=True)
            print("觸控偵測無法使用，使用者操作手機時不會自動暫停", flush=True)
        if scheduled:
            if not _wait_phone_idle(monitor, logger, control=control):
                return 5
            from .guard_coexist import recently_collected

            kept = []
            for app_cls in app_classes:
                if recently_collected(runtime_root(), app_cls.key, time.time()):
                    print(f"[排程] {app_cls.name} 10 分鐘內收過，這次略過", flush=True)
                    logger.event("scheduled_skip_recent", app=app_cls.key)
                else:
                    kept.append(app_cls)
            app_classes = kept
            if not _touch_monitor_alive(monitor):
                # Last health check right before the first automatic tap.
                logger.event("scheduled_touch_monitor_lost", waited=-1)
                print("[排程] 開始前觸控偵測中斷，這次排程取消", flush=True)
                return 5
        if getattr(args, "dim", False) and not args.dry_run:
            import atexit

            from .screen_dim import ScreenDimmer

            dimmer = ScreenDimmer(adb, logger)
            if dimmer.dim():
                print("[調暗] 收取期間把手機亮度調到最低，結束後還原", flush=True)
            atexit.register(dimmer.restore)
            atexit_registered = True
        if stop_after:
            print(f"[目標] 收滿 {stop_after} 個獎勵後停止", flush=True)
        if not no_controls and hasattr(adb, "reconnect_handler"):
            # A lost connection waits for the phone instead of ending the run.
            reconnect_kwargs: dict[str, object] = {}
            restart_fn = getattr(monitor, "restart", None)
            if callable(restart_fn):
                try:
                    if "on_reconnected" in inspect.signature(make_reconnect_handler).parameters:
                        reconnect_kwargs["on_reconnected"] = restart_fn
                except (TypeError, ValueError):
                    pass
            try:
                accepts_hw = "hardware_id" in inspect.signature(make_reconnect_handler).parameters
            except (TypeError, ValueError):
                accepts_hw = False
            if accepts_hw:
                # Hardware serial identifies the phone across USB / new wireless ports.
                try:
                    hardware_id = adb.shell("getprop", "ro.serialno", timeout=10).strip()
                except Exception:  # noqa: BLE001 - without it only the same address reconnects
                    hardware_id = ""
                logger.event("device_hardware_id", known=bool(hardware_id))
                reconnect_kwargs["hardware_id"] = hardware_id
            adb.reconnect_handler = make_reconnect_handler(
                control, logger, getattr(device, "model", ""), **reconnect_kwargs
            )
        write_summary = True
        previous: dict | None = None
        for app_cls in app_classes:
            app_name = getattr(app_cls, "name", app_cls.__name__)
            if previous is not None:
                locked = False
                try:
                    locked = bool(adb.is_keyguard_locked())
                except Exception:  # noqa: BLE001 - unknown lock state does not stop the run
                    locked = False
                if not should_start_next(control.stopped, previous, locked):
                    reason = (
                        "stop" if control.stopped
                        else "locked" if locked
                        else previous.get("skipped_reason") or "stop_all"
                    )
                    print(f"[{app_name}] 前一個 App 已要求結束（{reason}），不再開啟後面的 App", flush=True)
                    logger.event("sequence_stopped", reason=reason, next_app=getattr(app_cls, "key", ""))
                    break
            remaining = (stop_after - total_rewards) if stop_after else None
            app = None
            try:
                control.checkpoint()
                app = app_cls(adb, logger, control)
                app.touch = monitor
                app.keep_screenshots = bool(getattr(args, "keep_screenshots", False))
                result = app.collect(
                    dry_run=args.dry_run, max_rewards=args.max_rewards, stop_after=remaining
                )
            except RunStopped:
                print(f"[{app_name}] 已停止", flush=True)
                stopped = True
                partial = partial_result(app)
                if partial is not None:
                    results.append(partial.as_dict())
                    total_rewards += partial.rewards
                break
            except (AdbError, OcrError, ValueError) as exc:
                result = partial_result(app, exc) or app_result_error(app_cls, exc)
                print(f"[{app_name}] 失敗：{exc}")
            except KeyboardInterrupt:
                interrupted = True
                partial = partial_result(app, "interrupted")
                if partial is not None:
                    results.append(partial.as_dict())
                raise
            except Exception as exc:  # noqa: BLE001 - one app's bug must not end the whole run
                logger.event(
                    "app_crash",
                    app=getattr(app_cls, "key", ""),
                    error=repr(exc),
                    traceback=traceback.format_exc(),
                )
                result = partial_result(app, exc) or app_result_error(app_cls, exc)
                print(f"[{app_name}] 發生未預期錯誤：{exc!r}（詳細內容已寫入 events.jsonl）")
            previous = result.as_dict()
            results.append(previous)
            print(
                f"[{app_name}] tapped={len(result.tapped)} ads_closed={result.ads_closed} "
                f"rewards={result.rewards} candidates={len(result.candidates)} errors={len(result.errors)}"
            )
            total_rewards += result.rewards
            if stop_after and total_rewards >= stop_after:
                print(f"[目標] 已收滿 {total_rewards} 個獎勵，停止本次執行", flush=True)
                logger.event("stop_after_reached", rewards=total_rewards, target=stop_after)
                break
    finally:
        if dimmer is not None:
            dimmer.restore()
            if atexit_registered:
                import atexit

                atexit.unregister(dimmer.restore)
        if monitor is not None:
            monitor.stop()
        if control is not None:
            control.close()
        if write_summary and device is not None:
            # Written even on Ctrl+C or an unexpected error, so the run is never lost.
            summary_payload = {
                "mode": "dry-run" if args.dry_run else "run",
                "device": device.serial,
                "apps": results,
                "stopped": stopped,
                "interrupted": interrupted,
                "stop_after": stop_after,
                "total_rewards": total_rewards,
            }
            logger.summary(summary_payload)
            if getattr(args, "telegram", False):
                send_run_report(logger, summary_payload)
    if not stopped:
        notify_no_rewards(results, bool(args.dry_run), bool(getattr(args, "no_notify", False)))
    failed = [item for item in results if item.get("errors")]
    if stopped:
        return 130
    return 2 if failed else 0


def cmd_probe(args: argparse.Namespace) -> int:
    logger = make_run_log(args, f"probe_{args.app}")
    adb, device = connect(args, logger)
    app_classes = resolve_apps([args.app])
    if not app_classes:
        print("unknown app")
        return 1
    app = app_classes[0](adb, logger)
    try:
        snapshot = app.probe()
    except (AdbError, OcrError) as exc:
        print(f"probe failed: {exc}")
        return 1
    print(f"output: {logger.root}")
    print(f"foreground: {snapshot.foreground.component}")
    print(f"png: {snapshot.image}")
    print(f"ocr lines: {len(snapshot.ocr.lines)}")
    for line in snapshot.ocr.lines[:30]:
        print(f"  {line.text!r} @ {line.center}")
    if snapshot.tree is not None:
        print(f"ui nodes: {len(snapshot.tree.nodes)}")
    candidates = snapshot.candidates(
        app.reward_terms,
        avoid=app.avoid_terms,
        prefer_nodes=app.use_nodes,
        exact_terms=app.exact_terms,
    )
    print("candidates:")
    for candidate in candidates[:20]:
        print(f"  {candidate.text!r} @ {candidate.center} ({candidate.source}, score={candidate.score})")
    return 0


def app_result_error(app: "BaseApp | type[BaseApp]", exc: Exception):
    from .apps.base import CollectResult

    result = CollectResult(app=app.key, package=app.package)
    result.errors.append(str(exc) or repr(exc))
    return result


def partial_result(app, error: "Exception | str | None" = None):
    """What the app collected before it was interrupted (None if nothing started).

    The old code replaced it with an empty error result, so a run that had
    collected 24 rewards reported 0 (run_20261109_141534).
    """
    result = getattr(app, "last_result", None) if app is not None else None
    if result is None:
        return None
    if error is not None:
        message = error if isinstance(error, str) else (str(error) or repr(error))
        result.errors.append(message)
    return result


def parse_app_choice(raw: str) -> list[str]:
    apps = list(all_apps())
    value = raw.strip().casefold()
    if value in ("q", "quit", "0"):
        return []
    all_choice = str(len(apps) + 1)  # the number after the last app means "all"
    if not value or value in ("a", "all", all_choice):
        return [app.key for app in default_apps()]
    selected: list[str] = []
    for token in re.split(r"[\s,;]+", value):
        if not token:
            continue
        if token in ("a", "all", all_choice):
            return [app.key for app in default_apps()]
        if token.isdigit():
            index = int(token)
            if 1 <= index <= len(apps):
                key = apps[index - 1].key
                if key not in selected:
                    selected.append(key)
                continue
            raise ValueError(f"無效的 App 編號：{token}")
        key = APP_ALIASES.get(token)
        if not key or key == "all":
            raise ValueError(f"無效的 App 選項：{token}")
        if key not in selected:
            selected.append(key)
    return selected


def interactive_menu() -> int:
    apps = list(all_apps())
    print("\n獎勵守衛 - PC 自動收取")
    print("=" * 42)
    for index, app in enumerate(apps, 1):
        print(f"  {index}. {app.name:<10} {app.package}")
    all_choice = len(apps) + 1
    print(f"  {all_choice}. 全部（{len(default_apps())} 個 App，不含抽抽樂）")
    print("  q. 離開")
    try:
        raw = input(f"\n選擇要收取的 App（例如 1、1,3、{all_choice}）[{all_choice}]: ")
    except (EOFError, KeyboardInterrupt):
        print("\n非互動環境，請改用 run --apps all")
        return 1
    try:
        selected = parse_app_choice(raw)
    except ValueError as exc:
        print(f"錯誤：{exc}")
        return 2
    if not selected:
        return 0
    names = ", ".join(app.name for app in apps if app.key in selected)
    print(f"已選擇：{names}")
    stop_after = None
    while True:
        try:
            raw_count = input("收取數量（直接按 Enter = 收到 App 沒得收為止；或輸入數字，例如 10）: ")
        except KeyboardInterrupt:
            print("\n已取消")
            return 130
        except EOFError:
            raw_count = ""
        try:
            stop_after = parse_reward_count(raw_count)
            break
        except ValueError as exc:
            print(f"錯誤：{exc}")
    print("收取數量：" + (f"收滿 {stop_after} 個就停" if stop_after else "收到 App 沒得收為止（或手動停止）"))
    print("開始全自動收取獎勵...")
    args = RunOptions(
        apps=",".join(selected),
        stop_after=stop_after,
    )
    return cmd_run(args)


MAX_REWARD_COUNT = 999



def cmd_touch_test(args: argparse.Namespace) -> int:
    """測試真人觸控偵測（getevent）。"""
    from . import touch_monitor as tm_mod

    logger = make_run_log(args, "touch_test")
    adb, device = connect(args, logger)

    print(f"裝置：{device.model} ({device.serial})")
    print("啟動 touch_monitor...")
    tm = tm_mod.TouchMonitor(adb, logger)
    if not tm.start():
        print(f"Cannot read touch events: {tm.unavailable_reason}")
        return 2
    print("✓ touch_monitor 已啟動")

    end_at = time.monotonic() + args.seconds
    print(f"監聽 {args.seconds} 秒，按 Ctrl+C 提前停止...")
    last_printed = 0
    try:
        while time.monotonic() < end_at:
            time.sleep(0.5)
            if tm.touches > last_printed:
                print(f"偵測到觸控（第 {tm.touches} 次）")
                last_printed = tm.touches
    except KeyboardInterrupt:
        pass
    finally:
        tm.stop()

    print(f"總觸控次數：{tm.touches}")
    return 0


def _run_gui() -> int:
    from .gui import main_gui  # imported lazily: gui imports cli

    return main_gui()


def parse_reward_count(raw: str) -> int | None:
    """'' / '0' / '全部' -> None (no limit); '10' -> 10. Raises ValueError otherwise."""
    value = (raw or "").strip().casefold()
    if value in ("", "0", "all", "全部", "不限"):
        return None
    if not value.isdigit():
        raise ValueError("請輸入數字，或直接按 Enter 表示收到 App 沒得收為止")
    count = int(value)
    if count > MAX_REWARD_COUNT:
        raise ValueError(f"數量最多 {MAX_REWARD_COUNT}")
    return count


def cmd_schedule(args: argparse.Namespace) -> int:
    from . import schedule

    try:
        if args.schedule_command == "add":
            name = schedule.add(args.time, args.apps, bool(args.telegram))
            print(f"[排程] 已新增 {name}：每天 {args.time} 收取 {args.apps}")
        elif args.schedule_command == "remove":
            name = schedule.remove(args.time)
            print(f"[排程] 已刪除 {name}")
        else:
            entries = schedule.list_entries()
            if not entries:
                print("[排程] 目前沒有排程")
            for name, command in entries:
                print(f"{name}  {command}")
    except ValueError as exc:
        print(f"[排程] {exc}")
        return 2
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"[排程] schtasks 失敗：{exc}")
        return 1
    return 0


def cmd_apps(args: argparse.Namespace, path: Path | None = None) -> int:
    """List / add / remove custom apps, hide / show built-in apps (S27)."""
    from . import custom_apps
    from .apps import APP_CLASSES

    hidden, apps = custom_apps.load(path)
    built_in = {cls.key: cls for cls in APP_CLASSES}
    action = args.apps_command
    if action == "list":
        print("內建 App：")
        for cls in APP_CLASSES:
            mark = "（已隱藏）" if cls.key in hidden else ""
            print(f"  {cls.key:12} {cls.name}  {cls.package}{mark}")
        print("自訂 App：" if apps else "自訂 App：（沒有）")
        for app in apps:
            print(f"  [{app.id}] {app.name}  {app.package}  獎勵詞：{'、'.join(app.reward_terms)}")
        return 0
    if action == "add":
        package = (args.package or "").strip()
        name = (args.name or "").strip() or package
        if not package:
            print("[自訂 App] 請提供 --package")
            return 2
        taken = {cls.package for cls in APP_CLASSES} | {app.package for app in apps}
        if package in taken:
            print(f"[自訂 App] 套件 {package} 已經在清單裡")
            return 2
        rewards = custom_apps.split_terms(args.reward) if args.reward else list(custom_apps.DEFAULT_REWARD)
        avoid = custom_apps.split_terms(args.avoid) if args.avoid else []
        new_id = max((app.id for app in apps), default=0) + 1
        apps.append(custom_apps.CustomApp(new_id, name, package, rewards, avoid))
        custom_apps.save(hidden, apps, path)
        print(f"[自訂 App] 已新增 [{new_id}] {name}（{package}），獎勵詞：{'、'.join(rewards)}")
        return 0
    if action == "remove":
        remaining = [app for app in apps if app.id != args.id]
        if len(remaining) == len(apps):
            print(f"[自訂 App] 找不到 id {args.id}")
            return 2
        custom_apps.save(hidden, remaining, path)
        print(f"[自訂 App] 已刪除 id {args.id}")
        return 0
    if action in ("hide", "show"):
        key = (args.key or "").strip()
        if key not in built_in:
            print(f"[自訂 App] {key!r} 不是內建 App（可用：{', '.join(built_in)}）")
            return 2
        if action == "hide":
            hidden.add(key)
        else:
            if key not in hidden:
                print(f"[自訂 App] {key} 沒有被隱藏")
                return 2
            hidden.discard(key)
        custom_apps.save(hidden, apps, path)
        print(f"[自訂 App] {built_in[key].name} 已{'隱藏' if action == 'hide' else '恢復顯示'}")
        return 0
    return 2


def send_run_report(logger, summary: dict) -> int:
    """Write <run>/report.md (this run + today's totals) and send it to Telegram."""
    root = getattr(logger, "root", None)
    if root is None:
        return 127
    try:
        report = write_report(summary, Path(root))
        code = send_telegram(report)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"[Telegram] 傳送失敗：{exc!r}", flush=True)
        logger.event("telegram_error", error=repr(exc))
        return 1
    if code == 0:
        print(f"[Telegram] 已傳送執行結果：{report}", flush=True)
    elif code == 127:
        print("[Telegram] 找不到 send_report.ps1（可用環境變數 RC_TELEGRAM_SCRIPT 指定），只寫入 report.md", flush=True)
    else:
        print(f"[Telegram] 傳送失敗，結束碼 {code}；報告在 {report}", flush=True)
    logger.event("telegram", exit_code=code, report=str(report))
    return code


def notify_no_rewards(results: list[dict], dry_run: bool, no_notify: bool) -> None:
    if dry_run or no_notify or not results:
        return
    # CASHZINE collects through its own flows and leaves "tapped" empty, so
    # rewards count too (12-18: 4 collected, yet "沒有可收取獎勵" was shown).
    empty = [
        item
        for item in results
        if not item.get("tapped") and not item.get("rewards") and not item.get("errors")
    ]
    if not empty:
        return
    if len(empty) == len(results):
        notify("獎勵守衛", "目前選取的 App 都沒有可收取獎勵。")
        return
    names = ", ".join(item.get("app", "?") for item in empty)
    notify("獎勵守衛", f"{names} 目前沒有可收取獎勵。")


def _configure_streams() -> None:
    # pyinstaller's console may inherit cp950; OCR previews can contain characters
    # outside that code page, which would otherwise crash a print() or look garbled.
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
            ctypes.windll.kernel32.SetConsoleCP(65001)
        except (AttributeError, OSError):
            pass
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reward-collector",
        description="在電腦上透過無線 ADB 執行 4 個獎勵 App 的收取流程。",
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    def add_common(target: argparse.ArgumentParser) -> None:
        target.add_argument("--serial", help="ADB serial；只有一台裝置時可省略")
        target.add_argument(
            "--connection",
            choices=("auto", "usb", "wireless"),
            default="auto",
            help="連線方式：auto（預設，USB 優先）、usb 或 wireless",
        )
        target.add_argument("--out", help="輸出資料夾（預設 pc-collector/runtime/...）")
        target.add_argument("--quiet", action="store_true", help="只寫入日誌，不顯示進度")

    devices = sub.add_parser("devices", help="列出 ADB 裝置與 mDNS 無線偵錯服務")
    add_common(devices)
    devices.set_defaults(func=cmd_devices)

    connect_parser = sub.add_parser("connect", help="連線 mDNS 無線偵錯服務")
    add_common(connect_parser)
    connect_parser.add_argument("--target", help="host:port 或 mDNS 服務名稱")
    connect_parser.set_defaults(func=cmd_connect)

    wireless = sub.add_parser("wireless", help="用 USB 連線一次，開啟 tcpip 5555 並轉為無線")
    add_common(wireless)
    wireless.add_argument("--port", type=int, default=5555)
    wireless.set_defaults(func=cmd_wireless)

    doctor = sub.add_parser("doctor", help="檢查 ADB、裝置、OCR 與各 App")
    add_common(doctor)
    doctor.set_defaults(func=cmd_doctor)

    scan = sub.add_parser("scan", help="只掃描目前畫面，不點擊獎勵")
    add_common(scan)
    scan.add_argument("--apps", default="all", help="例如 hahago,bitwalk 或 all")
    scan.set_defaults(func=cmd_scan)

    run = sub.add_parser("run", help="實際執行收取（會點擊獎勵/觀看廣告）")
    add_common(run)
    run.add_argument("--apps", default="all", help="例如 hahago,bitwalk 或 all")
    run.add_argument("--max-rewards", type=int, default=None, help="每個 App 最多點擊幾個獎勵")
    run.add_argument(
        "--stop-after",
        type=int,
        default=None,
        help="總共收滿 N 個獎勵（看完一則廣告或確認一次獎勵算 1 個）就停止整次執行",
    )
    run.add_argument("--dry-run", action="store_true", help="只顯示第一個可點擊目標，不真的點擊")
    run.add_argument("--no-notify", action="store_true", help="沒有獎勵時不要跳出 Windows 通知")
    run.add_argument("--dim", action="store_true", help="收取期間把手機亮度調到最低，結束後還原")
    run.add_argument(
        "--scheduled",
        action="store_true",
        help="排程模式：等解鎖、等手機守衛收完、等 3 分鐘沒人操作，10 分鐘內收過的 App 略過",
    )
    run.add_argument("--telegram", action="store_true", help="結束後把執行結果（含今天累計）傳到 Telegram")
    run.add_argument(
        "--no-controls",
        action="store_true",
        help="不提供暫停／繼續（鍵盤、控制視窗、PAUSE 檔都關閉）；STOP 檔仍可停止",
    )
    run.add_argument("--no-window", action="store_true", help="不顯示「獎勵收取控制」視窗（鍵盤與控制檔仍可用）")
    run.add_argument(
        "--keep-screenshots",
        action="store_true",
        help="保留所有截圖：不刪成功廣告的中間截圖，也不清除超過 7 天的執行紀錄",
    )
    run.set_defaults(func=cmd_run)

    schedule_parser = sub.add_parser("schedule", help="每天定時收取（Windows 工作排程器）")
    schedule_sub = schedule_parser.add_subparsers(dest="schedule_command", required=True)
    schedule_add = schedule_sub.add_parser("add", help="新增：每天 HH:MM 收取")
    schedule_add.add_argument("--time", required=True, help="例如 08:30")
    schedule_add.add_argument("--apps", default="all", help="例如 bitwalk,linewalk 或 all")
    schedule_add.add_argument("--telegram", action="store_true", help="每次結束後傳 Telegram")
    schedule_remove = schedule_sub.add_parser("remove", help="刪除 HH:MM 的排程")
    schedule_remove.add_argument("--time", required=True)
    schedule_sub.add_parser("list", help="列出排程")
    schedule_parser.set_defaults(func=cmd_schedule)

    menu = sub.add_parser("menu", help="互動選單：選擇要收取的 App")
    menu.set_defaults(func=lambda args: interactive_menu())

    gui = sub.add_parser("gui", help="視窗介面（開始／暫停／繼續／結束、收取數量、即時畫面）")
    gui.set_defaults(func=lambda args: _run_gui())

    probe = sub.add_parser("probe", help="輸出指定 App 的截圖、OCR 與 UI 節點，供調整流程")
    add_common(probe)
    probe.add_argument("app", help="hahago / bitwalk / ahealth / walkearn")
    probe.set_defaults(func=cmd_probe)

    apps_parser = sub.add_parser("apps", help="自訂 App：列出／新增／刪除，隱藏或恢復內建 App")
    apps_sub = apps_parser.add_subparsers(dest="apps_command", required=True)
    apps_sub.add_parser("list", help="列出內建與自訂 App")
    apps_add = apps_sub.add_parser("add", help="新增自訂 App")
    apps_add.add_argument("--name", required=True, help="顯示名稱")
    apps_add.add_argument("--package", required=True, help="套件名稱，例如 com.example.app")
    apps_add.add_argument("--reward", help="獎勵詞，用逗號分隔（預設：領取,看廣告,觀看廣告,簽到,免費領取）")
    apps_add.add_argument("--avoid", help="不要點的詞，用逗號分隔")
    apps_remove = apps_sub.add_parser("remove", help="刪除自訂 App")
    apps_remove.add_argument("--id", type=int, required=True)
    apps_hide = apps_sub.add_parser("hide", help="隱藏內建 App（不在清單與「全部」裡）")
    apps_hide.add_argument("--key", required=True)
    apps_show = apps_sub.add_parser("show", help="恢復顯示內建 App")
    apps_show.add_argument("--key", required=True)
    apps_parser.set_defaults(func=cmd_apps)

    touch_test = sub.add_parser("touch-test", help="測試真人觸控偵測（getevent）")
    add_common(touch_test)
    touch_test.add_argument("--seconds", type=int, default=20, help="監聽秒數（預設 20）")
    touch_test.set_defaults(func=cmd_touch_test)

    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_streams()
    if argv is None:
        argv = sys.argv[1:]
    if not argv:
        try:
            return interactive_menu()
        except KeyboardInterrupt:
            print("\ninterrupted")
            return 130
        except (AdbError, OcrError, ValueError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            print(
                "請確認手機已接上 USB（允許 USB 偵錯）或已開啟並配對無線偵錯，然後重試。",
                file=sys.stderr,
            )
            return 1
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "apps"):
        args.apps = "all"
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        print("\ninterrupted")
        return 130
    except (AdbError, OcrError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
