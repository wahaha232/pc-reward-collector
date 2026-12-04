# 第 32 階段：CASHZINE 首頁漂浮金幣＋翻倍廣告

先讀共同規則：`git show origin/main:docs/kilo-local-pc-parity/00_共同規則.md`

## 背景
CASHZINE 首頁會隨機漂浮幾枚金色金幣（位置、數量都不固定），點了會跳 Awarded 對話框，上面有「Win double rewards」（看廣告翻倍，使用者 2026-11-18 要翻倍）。金幣沒有文字，只能用顏色找。手機版的偵測規則（2026-11-18 用 3 張截圖、8 枚金幣測過，0 誤判）照搬到 PC（用 opencv＋numpy）。

## 範圍
- 修改 `reward_collector/cashzine_rules.py`（新增 `find_coins`）
- 修改 `reward_collector/apps/cashzine.py`（`_step_coins`）
- 新增 `tests/test_cashzine_coins.py`

## 規格

### 1. `find_coins(image_bgr) -> list[Bounds]`
輸入是 `cv2.imread(path)` 的 BGR 陣列（None 或尺寸太小 → 空清單）。
- 轉 HSV（OpenCV：H 0～180、S/V 0～255），金色遮罩：`H 18～35`、`S >= 120`、`V >= 200`。
- 3×3 核心做一次膨脹再一次侵蝕（closing）。若你為了速度先每 4 px 取樣縮小圖片（手機版做法），closing 用 3×3 等同原圖約 9 px；不縮小就用 9×9。兩種都可以，要在註解寫清楚你選哪個。
- `cv2.connectedComponentsWithStats`（4 連通）取每個區塊的外框：
  - 寬、高都在 88～204 px（原圖尺寸）；
  - 長寬比 0.8～1.25；
  - 填滿率（區塊像素 / 外框面積）> 0.6；
  - **中間三分之一**的金色比例 >= 0.5（實心金幣；「$500」橫幅裡金色的「0」是空心環，要排除）；
  - 外框中心 y 在 `h*0.08`（上方錢袋）～`h*0.87`（底部列）之間。
- 依中心 y 由上到下排序回傳。

### 2. `_step_coins()`
常數：`COINS_MAX = 12`。
- `_cz_home("cz_coins")` 失敗 → return。
- 迴圈（`found < COINS_MAX`，達收取上限也停）：
  1. `_cz_screen("cz_coins_scan")`；前景不對、或畫面是 Awarded → `misses += 1`，`misses >= 3` 或 `_cz_home()` 失敗就結束，否則 continue。
  2. `find_coins(cv2.imread(str(snapshot.image)))`。
  3. 取第一個和已試過的位置（`tried`）都不接近（中心 x、y 差都 < 80 px 算接近）的金幣；沒有 → 結束。
  4. 加入 `tried`；隨機等 1.0～2.5 秒；點金幣中心（事件 `cz_coin_tap`）；等 2 秒。
  5. 截圖：不是 Awarded → 記 `cz_coin_no_award`、`misses += 1`（>= 3 結束）、`_cz_home()`、continue。
  6. 是 Awarded：`found += 1`、`misses = 0`、`_reward_done(result, "cz_coin")`、記 `reward_collected`（kind=cz_coin、amount）。
  7. `double_button(award)` 有且 `not _videos_out()` → 點（`cz_coin_double`）→ `_cz_ad_reward(f"cz_coin_double_{found}", award, depth=1, extra=True)`；否則 `_cz_close_awarded()`。
  8. `_cz_home(f"cz_coin_after_{found}")`。

## 測試案例（tests/test_cashzine_coins.py）
用 numpy 造圖（不需要真實截圖）：`img = np.full((2712, 1220, 3), 255, np.uint8)`，用 `cv2.circle` 畫金色實心圓（BGR 約 `(0, 190, 255)`，換算 HSV 約 H 22、S 255、V 255）。
1. 畫面中間一顆半徑 60 的金幣 → 回傳 1 個，中心誤差 < 10 px。
2. 兩顆（y=800、y=1600）→ 回傳 2 個，y 小的在前。
3. 金色空心環（`cv2.circle` 厚度 15）→ 0 個。
4. 太小（半徑 20）→ 0 個；太大（半徑 150）→ 0 個。
5. 在最上方 5% 或最下方 10% 的金幣 → 0 個。
6. 藍色圓 → 0 個；`find_coins(None)` → 空清單。
7. `_step_coins` 流程：替換截圖與 `find_coins`，第一次找到金幣 → 點擊後畫面 Awarded（有 Win double rewards）→ 呼叫 `_cz_ad_reward(..., extra=True)`；第二次找不到 → 結束。rewards +1。

## 完成條件
- 雲端測試全部通過。
- 提交訊息：`feat(cashzine): floating home coins with double ad (S32)`
- 回報時說明：金幣顏色門檻來自手機截圖，PC 截圖是同一支手機的畫面，理論上相同，但要實機確認。
