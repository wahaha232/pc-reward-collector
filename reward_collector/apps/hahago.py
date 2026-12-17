from __future__ import annotations

import re

from .base import BaseApp, TabScroll


class HahagoApp(BaseApp):
    key = "hahago"
    name = "HAHAGO"
    package = "com.gimmatek.hahago.aha"
    use_nodes = False
    # Home + 365 + 個人→任務 like the phone guard 1.2.64 (user 2026-11-14 / 11-24).
    # 補領 (phone 1.2.72, user 12-09): 首頁's top-right 補領 opens 點數紀錄, one
    # row per missed milestone of earlier days with a green 領取 each (20 coins,
    # 恭喜獲得哈幣 / 確認, no ad). 一鍵領取 needs Premium.
    collection_tabs = ("首頁", "365", "任務", "補領")
    tab_points = {
        "365": (328, 2480),
        "首頁": (140, 2480),
        "個人": (1078, 2480),
        "補領": (1072, 270),
    }
    tab_paths = {"任務": ("個人", "任務"), "補領": ("首頁", "補領")}
    tab_scrolls = {"任務": TabScroll(pages=3), "補領": TabScroll(pages=4)}
    alt_chrome_terms = ("每月任務", "任務說明", "點數紀錄")
    # The 2K / 4K icons beside each 點數紀錄 row are not buttons.
    unavailable_pairs = tuple((term, "點數紀錄") for term in ("2k", "4k", "6k", "8k", "10k", "20"))
    # 4k..10k joined by the bar read as one line "4k 6k 8k 10k" and the "20 H"
    # bubble missed the exact terms (phone 12-09): cut such lines per milestone.
    # "2K步數任務" (a 點數紀錄 row title) is not split.
    split_pattern = re.compile(r"(?<![\d.,])(\d{1,2}\s*[kK])(?=\s|\d|$)|^\s*(20)\s*[HhⒽ]?\s*$")
    # 365 > 全民365 (phone 1.2.68, user 12-07): until this week's activity is
    # joined there is a green 「參加」, and 個人 > 任務 rewards cannot be claimed.
    join_terms = {"365": ("參加", "立即參加")}
    reward_terms = (
        "上傳步數",
        "簽到",
        "領取",
        "領取獎勵",
        "補簽",
        "觀看廣告",
        "觀看影片",
        "2k",
        "4k",
        "6k",
        "8k",
        "10k",
        "20",
    )
    # "今日上傳步數：9,977 步" (tapped 6 times on 11-14), "每日7500步簽到" and
    # "12 / 7分" must not match: these labels count only when the whole line equals them.
    exact_terms = ("上傳步數", "簽到", "2k", "4k", "6k", "8k", "10k", "20")
    avoid_terms = (
        "已完成",
        "已領取",
        "已補領",
        "已簽到",
        "補領",
        "Premium",
        "一鍵領取",
        "待領取",
        "當日哈幣",
        "HAHAGO Premium",
        "去除廣告",
        "不影響挖礦",
        "挖礦",
        "兌換",
        "取消",
        "返回",
        "首頁",
        "365",
        "訓練",
        "揪團",
        "個人",
        "更多",
        "規則",
        "說明",
        "分享",
        "邀請",
        "設定",
        "登出",
        "商店",
        "購買",
        "儲值",
        "活動辦法",
        "上傳紀錄",
        "還沒上傳",
        "前往",
        "得獎名單",
        "總次數",
        "今日上傳步數",
        "今日獲得積分",
        "更新時間",
        "總步數",
        "總積分",
    )
    chrome_terms = ("首頁", "365", "兌換", "訓練", "揪團", "個人")
    page_markers = ("熱門主打", "我想了解更多", "了解更多", "分享")
    ad_min_watch = 15.0
    ad_timeout = 100.0
    max_rewards = 12
    max_repeat_per_target = 2
    # Finished buttons only turn grey (phone 2026-11-26 / 12-02).
    skip_no_reward_repeat = True
    skip_grey_buttons = True
