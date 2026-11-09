from __future__ import annotations

from .base import BaseApp


class AHealthApp(BaseApp):
    key = "ahealth"
    name = "AHEALTH"
    package = "com.tracerofficial"
    use_nodes = False
    collection_tabs = ("首頁",)
    tab_points = {
        "首頁": (150, 2550),
        "福利": (720, 2550),
    }
    reward_terms = (
        "領取",
        "簽到",
        "每日簽到",
    )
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
        "更多",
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
    )
    chrome_terms = ("首頁", "健康年齡", "福利", "禮物商店")
    page_markers = ("付款記錄", "瀏覽遊戲", "玩遊戲賺取點數")
    ad_min_watch = 5.0
    ad_timeout = 60.0
    max_rewards = 3
