from __future__ import annotations

from .ahealth import AHealthApp
from .base import BaseApp
from .bitwalk import BitWalkApp
from .cashzine import CashzineApp
from .hahago import HahagoApp
from .linewalk import LineLotteryApp, LineWalkApp
from .walkearn import WalkEarnApp

APP_CLASSES: tuple[type[BaseApp], ...] = (
    CashzineApp,
    HahagoApp,
    BitWalkApp,
    AHealthApp,
    WalkEarnApp,
    LineWalkApp,
    LineLotteryApp,
)

APP_ALIASES = {
    "cashzine": "cashzine",
    "cz": "cashzine",
    "hahago": "hahago",
    "ha": "hahago",
    "bitwalk": "bitwalk",
    "bit": "bitwalk",
    "ahealth": "ahealth",
    "a-health": "ahealth",
    "walkearn": "walkearn",
    "walk-earn": "walkearn",
    "walk": "walkearn",
    "linewalk": "linewalk",
    "line": "linewalk",
    "散步趣": "linewalk",
    "linelottery": "linelottery",
    "lottery": "linelottery",
    "抽抽樂": "linelottery",
    "all": "all",
}


def _custom():
    from .. import custom_apps  # late import: custom_apps imports apps.base

    return custom_apps


def all_apps() -> tuple[type[BaseApp], ...]:
    """Built-in apps that are not hidden, then the user's own apps (S27)."""
    custom = _custom()
    hidden, apps = custom.load()
    built_in = tuple(cls for cls in APP_CLASSES if cls.key not in hidden)
    return built_in + tuple(custom.make_class(app) for app in apps)


def default_apps() -> list[type[BaseApp]]:
    """What "all" / 全部 means: everything except special options (LINE 抽抽樂)."""
    return [cls for cls in all_apps() if getattr(cls, "include_in_all", True)]


def resolve_apps(names: list[str] | str | None) -> list[type[BaseApp]]:
    if not names:
        return default_apps()
    if isinstance(names, str):
        names = [names]
    available = all_apps()
    selected: list[type[BaseApp]] = []
    for raw in names:
        for part in raw.split(","):
            wanted = part.strip().casefold()
            if not wanted:
                continue
            key = APP_ALIASES.get(wanted)
            if key == "all":
                return default_apps()
            match = None
            if key:
                match = next((cls for cls in available if cls.key == key), None)
                if match is None:
                    raise ValueError(f"app {part!r} is hidden; show it again with: apps show --key {key}")
            else:
                match = next(
                    (cls for cls in available if cls.key.casefold() == wanted or cls.name.casefold() == wanted),
                    None,
                )
                if match is None:
                    choices = ", ".join(list(APP_ALIASES) + [cls.key for cls in available if cls.key.startswith("custom_")])
                    raise ValueError(f"unknown app {part!r}; choose from {choices}")
            if match not in selected:
                selected.append(match)
    return selected
