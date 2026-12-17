"""Look of the windows: open-source Sun Valley ttk theme (sv-ttk, MIT) and the
Fluent UI Emoji "Wrapped gift" icon (Microsoft, MIT; see assets/icon/LICENSE-fluentui-emoji.txt).

Everything degrades gracefully: without sv-ttk the native Windows style is used.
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

# Colours for plain tk widgets (Label / Text) that the ttk theme does not style.
PALETTE = {
    "light": {"bg": "#fafafa", "fg": "#1c1c1c", "muted": "#5f5f5f", "panel": "#f0f0f0", "text_bg": "#ffffff"},
    "dark": {"bg": "#1c1c1c", "fg": "#f0f0f0", "muted": "#b0b0b0", "panel": "#2b2b2b", "text_bg": "#232323"},
}


def has_sv_ttk() -> bool:
    try:
        import sv_ttk  # noqa: F401
    except ImportError:
        return False
    return True


def apply_theme(root, mode: str = "light") -> str:
    """Apply Sun Valley light/dark; returns the mode in use ("native" without sv-ttk)."""
    from tkinter import ttk

    try:
        import sv_ttk

        sv_ttk.set_theme(mode)
        used = mode
    except Exception:  # noqa: BLE001 - missing package or Tcl error: keep native look
        used = "native"
    style = ttk.Style(root)
    # sv-ttk uses Segoe UI; keep a font with Traditional Chinese glyphs.
    for name in (".", "TButton", "TCheckbutton", "TRadiobutton", "TLabel", "TLabelframe.Label", "TCombobox", "TSpinbox"):
        style.configure(name, font=(UI_FONT, 10))
    style.configure("Accent.TButton", font=(UI_FONT, 10, "bold"))
    return used


def palette(mode: str) -> dict[str, str]:
    return PALETTE["dark" if mode == "dark" else "light"]


def set_window_icon(window) -> None:
    """Gift icon in the title bar and taskbar (no-op if the file is missing)."""
    try:
        ico = ICON_ICO if ICON_ICO.exists() else _resolve_icon_dir() / "app.ico"
        if ico.exists():
            window.iconbitmap(default=str(ico))
    except Exception:  # noqa: BLE001 - icons are cosmetic
        pass
