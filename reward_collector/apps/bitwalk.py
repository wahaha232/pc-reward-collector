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
    # BitWalk 1.0.182 (2026-12-15) renamed the ad button to
    # 「250步兌換BTCp【廣告5倍】」: one stamp, one ad, the BTC dialog as before.
    # The old bare 兌換 avoid term vetoed it (run_20261217_105726: 0 taps with
    # 50 stamps waiting). Same fix as the phone guard 1.2.89.
    reward_terms = (
        "兌換BTCp",
        "廣告5倍",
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
        # 1.0.182: 「可兌換BTCp的印章：N個即將失效」 under the button, and the
        # 「點擊！」 stamp cards (a 1x exchange without the ad).
        "即將失效",
        "的印章",
        "點擊",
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
    # 1.0.182's stamp carousel labels a used stamp 「x5 GET / 250步」: a record,
    # not a button, wherever the new stamp line is on screen.
    unavailable_pairs = (("GET", "BTCp的印章"),)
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
    # The button vanishes while its ad network has nothing and comes back
    # minutes later: wait 60 s (up to 3 times) before ending (phone 1.2.85).
    repeatable_rewards = True
