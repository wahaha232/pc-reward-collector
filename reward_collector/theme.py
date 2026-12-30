"""Look of the windows: native Windows widgets and the Fluent UI Emoji
"Wrapped gift" icon (Microsoft, MIT; see assets/icon/LICENSE-fluentui-emoji.txt).
"""
from __future__ import annotations

from pathlib import Path

from .paths import resource_root


def _resolve_icon_dir() -> Path:
    candidate = resource_root() / "reward_collector" / "assets" / "icon"
    if candidate.is_dir():
        return candidate
    return Path(__file__).resolve().parent / "assets" / "icon"


ICON_DIR = _resolve_icon_dir()
ICON_ICO = ICON_DIR / "app.ico"
ICON_PNG = ICON_DIR / "app.png"
UI_FONT = "Microsoft JhengHei UI"

MUTED = "#5f5f5f"


def apply_theme(root) -> None:
    """Native Windows widgets: the image-based Sun Valley theme took about 2 s per
    resize step on a busy PC, native 0.4 s (2026-12-30)."""
    from tkinter import ttk

    style = ttk.Style(root)
    # A font with Traditional Chinese glyphs.
    for name in (".", "TButton", "TCheckbutton", "TRadiobutton", "TLabel", "TLabelframe.Label", "TCombobox", "TSpinbox"):
        style.configure(name, font=(UI_FONT, 10))
    style.configure("Accent.TButton", font=(UI_FONT, 10, "bold"))


def set_window_icon(window) -> None:
    """Gift icon in the title bar and taskbar (no-op if the file is missing)."""
    try:
        ico = ICON_ICO if ICON_ICO.exists() else _resolve_icon_dir() / "app.ico"
        if ico.exists():
            window.iconbitmap(default=str(ico))
    except Exception:  # noqa: BLE001 - icons are cosmetic
        pass
