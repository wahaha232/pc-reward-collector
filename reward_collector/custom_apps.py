"""User-added apps and hidden built-in apps (phone CustomApps, 2026-11-15, S27).

A custom app only needs a name, a package and its reward words; it is
collected with the generic rules (tap reward words, avoid risky words, no
known bottom tab bar). Built-in apps can be hidden: they leave the list and
"全部".
"""
from __future__ import annotations

import json
import os
import re
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .apps.base import BaseApp
from .paths import app_root

GENERIC_AVOID = (
    "已領取", "已完成", "明天", "明日", "購買", "付款", "儲值", "訂閱", "安裝", "下載",
    "取消", "關閉", "返回", "登出", "刪除", "分享", "邀請", "兌換", "設定",
)
DEFAULT_REWARD = ("領取", "看廣告", "觀看廣告", "簽到", "免費領取")


@dataclass
class CustomApp:
    id: int
    name: str
    package: str
    reward_terms: list[str]
    avoid_terms: list[str] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"custom_{self.id}"


def store_path() -> Path:
    return app_root() / "custom_apps.json"


def load(path: Path | None = None) -> tuple[set[str], list[CustomApp]]:
    """(hidden built-in keys, custom apps); a broken file is renamed to .bad."""
    path = path or store_path()
    if not path.exists():
        return set(), []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("not an object")
    except OSError:
        return set(), []
    except ValueError:
        try:
            path.replace(path.with_name(path.name + ".bad"))
        except OSError:
            pass
        return set(), []
    hidden = {str(key) for key in data.get("hidden") or [] if key}
    apps: list[CustomApp] = []
    for item in data.get("apps") or []:
        if not isinstance(item, dict):
            continue
        package = str(item.get("package") or "").strip()
        rewards = [str(term) for term in item.get("reward_terms") or [] if str(term).strip()]
        if not package or not rewards:
            continue
        try:
            app_id = int(item.get("id"))
        except (TypeError, ValueError):
            continue
        apps.append(
            CustomApp(
                id=app_id,
                name=str(item.get("name") or package),
                package=package,
                reward_terms=rewards,
                avoid_terms=[str(term) for term in item.get("avoid_terms") or [] if str(term).strip()],
            )
        )
    return hidden, apps


def save(hidden: set[str], apps: list[CustomApp], path: Path | None = None) -> None:
    path = path or store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"hidden": sorted(hidden), "apps": [asdict(app) for app in apps]}
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def split_terms(text: str) -> list[str]:
    """Split on , ， 、 and newlines; trim, drop empties and duplicates (keep order)."""
    parts = [part.strip() for part in re.split(r"[,，、\r\n]+", text or "")]
    return list(dict.fromkeys(part for part in parts if part))


_CLASS_CACHE: dict[tuple, type[BaseApp]] = {}


def make_class(app: CustomApp) -> type[BaseApp]:
    signature = (app.id, app.name, app.package, tuple(app.reward_terms), tuple(app.avoid_terms))
    cached = _CLASS_CACHE.get(signature)
    if cached is not None:
        return cached
    cls = type(
        f"CustomApp{app.id}",
        (BaseApp,),
        {
            "key": app.key,
            "name": app.name,
            "package": app.package,
            "collection_tabs": (),
            "reward_terms": tuple(app.reward_terms),
            "avoid_terms": tuple(dict.fromkeys(list(app.avoid_terms) + list(GENERIC_AVOID))),
            # No known bottom tab bar: BaseApp._has_app_chrome is True for every
            # screen when chrome_terms is empty (same as the phone).
            "chrome_terms": (),
            "ad_min_watch": 20.0,
            "ad_timeout": 120.0,
            "max_rewards": 30,
            "max_repeat_per_target": 5,
            "launch_wait": 8.0,
            "include_in_all": True,
        },
    )
    _CLASS_CACHE[signature] = cls
    return cls
