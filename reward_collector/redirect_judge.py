"""Judge whether a foreground app is an ad redirect or the user's app.

Ported from the phone guard's RedirectJudge (user 2026-11-13: "other APPs must
not be misjudged as redirects"):
- a store or browser is always an ad redirect;
- any other app only counts as a redirect when it appears within 8 seconds of
  the guard's own last tap / back;
- a real finger touched the screen after the guard's last action -> the user's
  app, always.

Improvement from the 2026-12-04 phone log analysis: the guard's own app
(com.rewardadguard.app) in the foreground is not automatically "the user is
looking" -- without a real touch it is just the phone falling back to the
guard's home screen after the ad closed.
"""
from __future__ import annotations

OWN_ACTION_WINDOW = 8.0  # seconds
AD_REDIRECT_GRACE = 10.0  # after the ad frame, apps switched in this time are redirects
OWN_HOME_GRACE = 5.0  # home within this time after the guard pressed HOME is not the user leaving
GUARD_PACKAGE = "com.rewardadguard.app"
SHADE_PACKAGE = "com.android.systemui"
STORE_OR_BROWSER = {
    "com.android.vending",
    "com.xiaomi.market",
    "com.xiaomi.mipicks",
    "com.android.chrome",
    "com.chrome.beta",
    "com.mi.globalbrowser",
    "com.android.browser",
    "org.mozilla.firefox",
    "com.microsoft.emmx",
    "com.opera.browser",
    "com.sec.android.app.sbrowser",
    "com.brave.browser",
    "com.duckduckgo.mobile.android",
}


def is_ad_redirect(foreground: str | None, since_own_action: float, user_touched: bool = False) -> bool:
    """Is the foreground app an ad redirect instead of the user's app?

    ``since_own_action`` is seconds since the guard's last action; -1 means the
    guard has not acted yet.
    """
    package = (foreground or "").strip()
    if not package:
        return True
    if user_touched:
        return False
    if package in STORE_OR_BROWSER:
        return True
    return 0 <= since_own_action <= OWN_ACTION_WINDOW


def is_users_app(
    package: str | None,
    target: str,
    *,
    since_own_action: float,
    user_touched: bool,
    is_launcher: bool,
    is_settings: bool,
    since_own_home: float,
    remote_ad: bool,
    since_ad_frame: float,
) -> bool:
    """Is the foreground app the user's app (not the ad, not a redirect)?

    Checks in order, first match wins.
    """
    value = (package or "").strip()
    if not value or value == target or value == SHADE_PACKAGE:
        return False
    if user_touched:
        return True
    if value == GUARD_PACKAGE:
        return False
    if is_launcher or is_settings:
        return not (0 <= since_own_home <= OWN_HOME_GRACE)
    if remote_ad:
        return False
    if 0 <= since_ad_frame < AD_REDIRECT_GRACE:
        return False
    return not is_ad_redirect(value, since_own_action, user_touched)
