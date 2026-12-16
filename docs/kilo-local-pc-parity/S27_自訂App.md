# 第 27 階段：自訂 App（新增／刪除／隱藏內建）

先讀共同規則：`git show origin/main:docs/kilo-local-pc-parity/00_共同規則.md`

## 背景（手機 CustomApps，2026-11-15）
使用者可以自己加 App：只填名稱、套件名稱、獎勵詞（可選 avoid 詞），用通用規則收取（點獎勵詞、避開危險詞、不找底部列）。內建 App 也可以隱藏（不出現在清單、不在「全部」裡）。PC 版沒有。

## 範圍
- 新增 `reward_collector/custom_apps.py`
- 修改 `reward_collector/apps/__init__.py`
- 修改 `reward_collector/cli.py`（新增 `apps` 子指令）
- 新增 `tests/test_custom_apps.py`

## 規格

### 1. `custom_apps.py`
```
GENERIC_AVOID = ("已領取", "已完成", "明天", "明日", "購買", "付款", "儲值", "訂閱", "安裝", "下載",
                 "取消", "關閉", "返回", "登出", "刪除", "分享", "邀請", "兌換", "設定")
DEFAULT_REWARD = ("領取", "看廣告", "觀看廣告", "簽到", "免費領取")

@dataclass
class CustomApp:
    id: int
    name: str
    package: str
    reward_terms: list[str]
    avoid_terms: list[str] = field(default_factory=list)
    @property
    def key(self) -> str:        # f"custom_{id}"

def store_path() -> Path         # paths.app_root() / "custom_apps.json"
def load(path: Path | None = None) -> tuple[set[str], list[CustomApp]]   # (隱藏的內建 key, 自訂 App)
def save(hidden: set[str], apps: list[CustomApp], path: Path | None = None) -> None
def split_terms(text: str) -> list[str]   # 用 , ， 、 換行 分割，去空白、去空字串、去重（保留順序）
def make_class(app: CustomApp) -> type[BaseApp]
```
- JSON 格式：`{"hidden": ["walkearn"], "apps": [{"id": 1, "name": "...", "package": "...", "reward_terms": [...], "avoid_terms": [...]}]}`，`ensure_ascii=False`、`indent=2`、UTF-8。
- `load()`：檔案不存在 → `(set(), [])`；JSON 壞掉 → 同樣回傳空的，並把壞檔改名成 `custom_apps.json.bad`（不要刪）；沒有 package 或沒有 reward_terms 的項目略過。
- `make_class()`：用 `type()` 動態建立 BaseApp 子類別：
  `key=app.key`、`name=app.name`、`package=app.package`、`collection_tabs=()`、`reward_terms=tuple(app.reward_terms)`、`avoid_terms=tuple(dict.fromkeys(app.avoid_terms + list(GENERIC_AVOID)))`、`chrome_terms=()`（沒有已知的底部列：該 package 的所有畫面都算 App 自己的）、`ad_min_watch=20.0`、`ad_timeout=120.0`、`max_rewards=30`、`max_repeat_per_target=5`、`launch_wait=8.0`、`include_in_all=True`。
- 確認 `chrome_terms=()` 時 `_has_app_chrome()` 的結果：`git grep -n "def _has_app_chrome" -A 12 -- reward_collector/apps/base.py`。手機版是「沒有 chrome 詞就一律 True」；PC 版若不是，**不要改 base**，改在 make_class 建立的類別裡覆寫 `_has_app_chrome` 回傳 `snapshot.foreground.package == self.package`。

### 2. `apps/__init__.py`
- `all_apps()` 改成：內建 `APP_CLASSES` 中 key 不在隱藏集合的 + 自訂 App 的類別。每次呼叫都重新 `load()`（檔案很小）。
- `default_apps()` 依新的 `all_apps()`。
- `resolve_apps()`：除了 `APP_ALIASES`，也接受自訂 App 的 key（`custom_1`）和名稱（不分大小寫）；被隱藏的內建 App 指名時也不回傳（丟 ValueError，訊息說明已隱藏）。
- GUI 和選單原本就用 `all_apps()`，不用改。

### 3. CLI：`apps`
```
python -m reward_collector apps list
python -m reward_collector apps add --name 名稱 --package com.x.y [--reward "領取,看廣告"] [--avoid "..."]
python -m reward_collector apps remove --id 3
python -m reward_collector apps hide --key walkearn
python -m reward_collector apps show --key walkearn
```
- `list`：列出內建（標示「已隱藏」）和自訂（id、名稱、套件、獎勵詞）。
- `add`：`--reward` 省略時用 `DEFAULT_REWARD`；id = 現有最大 id + 1；套件名稱重複（和內建或自訂）→ 印錯誤回傳 2。可選擇在手機連線時檢查 `adb.package_installed()`，沒安裝只印警告、仍然加入（不連線也能加）。
- `remove`／`hide`／`show`：找不到 → 印錯誤回傳 2。`hide` 只接受內建 key。

## 測試案例（tests/test_custom_apps.py）
用 `tempfile.TemporaryDirectory()` 的路徑傳給 load/save，不要寫到真實的 app_root。
1. save 後 load 回來內容相同（含中文）。
2. 檔案不存在 → 空；壞 JSON → 空，且產生 `.bad` 檔。
3. 缺 package 或 reward_terms 空的項目被略過。
4. `split_terms("領取, 看廣告，簽到、領取")` → `["領取", "看廣告", "簽到"]`。
5. `make_class()`：key、package、avoid 含 GENERIC_AVOID 且使用者的 avoid 在前、`max_rewards == 30`、是 BaseApp 子類別。
6. `all_apps()` / `resolve_apps()`：用 `unittest.mock.patch` 讓 `custom_apps.load` 回傳 `({"walkearn"}, [CustomApp(1, "測試", "com.test", ["領取"])])` → 清單不含 walkearn、含 custom_1；`resolve_apps("custom_1")` 回傳該類別；`resolve_apps("walkearn")` raise ValueError。
7. CLI：`apps add` 重複套件 → 回傳 2（用 patch 的暫存路徑）。

## 完成條件
- 雲端測試全部通過。
- 提交訊息：`feat: custom apps and hiding built-in apps (S27)`
