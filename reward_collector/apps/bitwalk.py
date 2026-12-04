from __future__ import annotations

import re

from .base import BaseApp


class BitWalkApp(BaseApp):
    key = "bitwalk"
    name = "BITWALK"
    package = "jp.paddleinc.walk"
    use_nodes = False
    collection_tabs = ("步行", "賺取")
    tab_points = {
        "賺取": (750, 2570),
        "步行": (450, 2570),
    }
    reward_terms = (
        "收看廣告影片",
        "收看廣告",
        "觀看廣告",
        "領取",
        "完成任務",
        "寶箱",
        "簽到",
        "GET",
        "CLAIM",
    )
    avoid_terms = (
        "步驟歷史紀錄",
        "步驟歷史記錄",
        "步行",
        "賺取",
        "內容",
        "已兌換",
        "已領取",
        "無法",
        "剩餘",
        "印章重置",
        "明天",
        "今天也要",
        "可兌換",
        "兌換",
        "步驟",
        "歷史",
        "錢包",
        "購買",
        "取消",
        "關閉",
        "返回",
        "首頁",
        "預估發放",
        "換取",
        "獲得多量",
        "明天恢復",
        "價格預測",
        "變更預測",
        "邀請朋友",
        "2倍獎勵",
        # 賺取 tab offerwall / game promos: they lead to installing games
        # ("完成任務有機會獲得10美元以上!" was tapped in run_20261109_131612).
        "有機會獲得",
        "美元",
        "遊戲",
        "立即遊玩",
        "贏取大獎",
        # Gift-card banner on the page; OCR also reads it 搜物卡 / 澧物卡
        # (phone 2026-11-15/16), so the fragment 物卡 is avoided too.
        "禮物卡",
        "物卡",
    )
    exact_terms = ("GET", "CLAIM")
    chrome_terms = ("步行", "賺取", "內容", "步驟歷史紀錄", "步驟歷史記錄")
    # Help dialog shown instead of an ad when none is available (run_20261109_153230).
    info_dialog_terms = ("什麼時候可以收到",)
    ad_min_watch = 20.0
    ad_timeout = 120.0
    # BITWALK allows up to 50 ad rewards a day ("收看廣告影片" badge counts down
    # from 50). Keep going until the button is gone or stops responding, or the
    # user stops the run; these are only safety caps above that daily limit.
    max_rewards = 60
    # Balance on the 步行 page; a rewarded ad must raise it (phone AppProfile).
    balance_pattern = re.compile(r"(\d+\s*[.·．]\s*\d+)\s*mBTC", re.IGNORECASE)
    max_repeat_per_target = 50
