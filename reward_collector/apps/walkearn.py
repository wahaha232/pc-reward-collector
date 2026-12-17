from __future__ import annotations

from .base import BaseApp


class WalkEarnApp(BaseApp):
    key = "walkearn"
    name = "WALK EARN"
    package = "com.walkearn.stepscash"
    use_nodes = False
    collection_tabs = ("Home", "Mine")
    tab_points = {
        "Home": (120, 2570),
        "Mine": (1080, 2570),
    }
    reward_terms = (
        "Lucky box",
        "GO",
        "CLAIM",
        "WATCH",
        "COLLECT",
        "DAILY",
        "BONUS",
        "CHECK IN",
        "CHECK-IN",
        "GET",
        "Get Gift",
        "領取",
    )
    avoid_terms = (
        "Home",
        "Report",
        "Cash out",
        "Mine",
        "Cash for you",
        "Your coins",
        "Stock: 0",
        "Log out",
        "Settings",
        "Privacy",
        "Terms",
        "Redeem",
        "Withdraw",
        "History",
        "Invite",
        "About",
        "Walk Earn",
        "Walk everyday",
        "This may contain ads",
        "Your Goal",
        "withdrew",
        "mins ago",
        # Descriptive lines that merely contain 領取 ("…即可領取點數") are not
        # buttons; tapping them opened a sleep-record flow (phone 11-12).
        "即可領取",
        "睡眠",
        "昨晚",
        "錄咋晚",
        "點數",
    )
    exact_terms = ("GO", "GET")
    chrome_terms = ("Home", "Report", "Cash out", "Mine")
    launch_wait = 35.0
    ad_min_watch = 10.0
    ad_timeout = 90.0
    max_rewards = 8
    max_repeat_per_target = 3
