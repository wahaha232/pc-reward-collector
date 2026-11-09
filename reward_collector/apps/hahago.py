from __future__ import annotations

from .base import BaseApp


class HahagoApp(BaseApp):
    key = "hahago"
    name = "HAHAGO"
    package = "com.gimmatek.hahago.aha"
    use_nodes = False
    collection_tabs = ("首頁",)
    tab_points = {
        "365": (328, 2460),
        "首頁": (140, 2460),
    }
    reward_terms = (
        "簽到",
        "每日簽到",
        "領取",
        "領取獎勵",
        "補簽",
        "觀看廣告",
        "觀看影片",
        "寶箱",
        "金幣",
    )
    avoid_terms = (
        "已完成",
        "已領取",
        "已補領",
        "已簽到",
        "補領",
        "Premium",
        "一鍵領取",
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
    )
    chrome_terms = ("首頁", "365", "兌換", "訓練", "揪團", "個人")
    page_markers = ("熱門主打", "我想了解更多", "了解更多", "分享")
    ad_min_watch = 15.0
    ad_timeout = 100.0
    max_rewards = 3
