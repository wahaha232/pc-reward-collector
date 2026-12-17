from __future__ import annotations

import re

from .base import BaseApp, TabScroll


class AHealthApp(BaseApp):
    key = "ahealth"
    name = "AHEALTH"
    package = "com.tracerofficial"
    use_nodes = False
    # Home strip + walk + sleep like the phone guard 1.2.64 (user 2026-11-14 / 11-25).
    collection_tabs = ("首頁", "步行", "睡眠")
    tab_points = {
        "首頁": (150, 2550),
        "福利": (720, 2550),
    }
    tab_paths = {"步行": ("首頁", "步行"), "睡眠": ("首頁", "睡眠")}
    # Never scroll the home page down: "更多健康習慣" starts exercise tracking.
    tab_scrolls = {
        "首頁": TabScroll(pages=6, horizontal=True, at_y=0.75),
        # One coin per 500 steps, about 2 per screen: 20,000 steps are 40 coins.
        # Scrolling stops early once a swipe changes nothing (phone 1.2.71).
        "步行": TabScroll(pages=30, horizontal=True, at_y=0.36),
        "睡眠": TabScroll(pages=3, horizontal=True, at_y=0.77),
    }
    alt_chrome_terms = ("領取步數點數", "每500步數獲得隨機點數", "每睡滿2小時可獲得隨機點數", "每週睡眠報告")
    # 「聽聽好話」 survey dialog on the home page (run_20261217_105911): close it
    # with its round ✕, never tap 「參與問卷調查」 (no points, opens a survey).
    x_dialog_terms = ("本次問卷沒有點數", "參與問卷調查", "問卷沒有點數")
    done_terms = ("完成",)
    blocker_screens = {"睡眠模式已開啟": "AHEALTH 睡眠模式中，請手動按「我醒了」"}
    reward_terms = (
        "領取",
        "簽到",
        "每日簽到",
        "獲得更多積分",
    )
    ad_button_words = ("廣告", "影片", "watch", "video", "獲得更多積分")
    avoid_terms = (
        "已領取",
        "已完成",
        "健康年齡",
        "禮物商店",
        "福利",
        "首頁",
        "庫存",
        "Stock: 0",
        "剩餘",
        "取消",
        "返回",
        "兌換",
        "購買",
        "更多健康習慣",
        "設定",
        "分享",
        "邀請",
        "成就",
        "遊戲",
        "瀏覽遊戲",
        "付款記錄",
        "廣告也不長",
        "所以我會",
        "評論",
        "賺錢遊戲",
        "好友邀請",
        "培育植物",
        "立即下載",
        "安裝",
        "領取步數點數",
        "步數點數",
        "2倍點數",
        "倍點數",
        "觀看廣告",
        "短片",
        "短影音",
        "影音",
        "觀看",
        "看影片",
        "問卷",
    )
    chrome_terms = ("首頁", "健康年齡", "福利", "禮物商店")
    page_markers = ("付款記錄", "瀏覽遊戲", "玩遊戲賺取點數")
    # Top-right points pill ("P 80,983" / "85 , 306") confirms 獲得更多積分 ad
    # rewards when the received sheet does not appear (phone 12-07).
    # Reject lines containing ":" / "：" so clock strings like "14:35" never match;
    # BaseApp._balance also skips the status bar (y1 < height * 0.035).
    balance_pattern = re.compile(
        r"^(?!.*[:：])(?:\s*|.*?\bP\s*)(\d{1,3}(?:,\d{3})+|\d{2,7})(?![\d,])\b",
        re.IGNORECASE,
    )
    balance_top_ratio = 0.16
    balance_left_ratio = 0.55
    ad_min_watch = 5.0
    ad_timeout = 60.0
    max_rewards = 60
    max_repeat_per_target = 2
