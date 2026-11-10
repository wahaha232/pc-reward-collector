from __future__ import annotations

from .ahealth import AHealthApp
from .base import BaseApp
from .bitwalk import BitWalkApp
from .hahago import HahagoApp
from .linewalk import LineWalkApp
from .walkearn import WalkEarnApp

APP_CLASSES: tuple[type[BaseApp], ...] = (
    HahagoApp,
    BitWalkApp,
    AHealthApp,
    WalkEarnApp,
    LineWalkApp,
)

APP_ALIASES = {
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
    "all": "all",
}


def all_apps() -> tuple[type[BaseApp], ...]:
    return APP_CLASSES


def resolve_apps(names: list[str] | str | None) -> list[type[BaseApp]]:
    if not names:
        return list(APP_CLASSES)
    if isinstance(names, str):
        names = [names]
    selected: list[type[BaseApp]] = []
    for raw in names:
        for part in raw.split(","):
            key = APP_ALIASES.get(part.strip().casefold())
            if not key:
                raise ValueError(f"unknown app {part!r}; choose from {', '.join(APP_ALIASES)}")
            if key == "all":
                return list(APP_CLASSES)
            for app_cls in APP_CLASSES:
                if app_cls.key == key and app_cls not in selected:
                    selected.append(app_cls)
    return selected
