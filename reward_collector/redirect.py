from __future__ import annotations

# Ported from PackageClassifier / RedirectDetector / SystemOverlayPackages in the
# Android guard. Any foreground change away from the reward app is a redirect and
# is blocked; system surfaces are not destinations.
KNOWN_BROWSERS = {
    "com.android.chrome",
    "com.chrome.beta",
    "com.chrome.dev",
    "com.chrome.canary",
    "org.mozilla.firefox",
    "org.mozilla.firefox_beta",
    "com.brave.browser",
    "com.microsoft.emmx",
    "com.opera.browser",
    "com.opera.mini.native",
    "com.sec.android.app.sbrowser",
    "com.miui.browser",
    "com.mi.globalbrowser",
    "com.android.browser",
    "com.quark.browser",
    "com.UCMobile.intl",
    "com.heytap.browser",
    "com.vivo.browser",
    "com.duckduckgo.mobile.android",
}
KNOWN_STORES = {
    "com.android.vending",
    "com.google.android.finsky",
    "com.huawei.appmarket",
    "com.xiaomi.market",
    "com.xiaomi.mipicks",
    "com.sec.android.app.samsungapps",
    "com.oppo.market",
    "com.heytap.market",
    "com.bbk.appstore",
    "com.amazon.venezia",
    "com.aptoide.partners",
}
STORE_OR_BROWSER: frozenset[str] = frozenset(KNOWN_BROWSERS | KNOWN_STORES)
SYSTEM_SURFACES = {
    "com.android.systemui",
    "miui.systemui.plugin",
    "com.android.intentresolver",
    # HyperOS 音效 floating window (phone 1.2.71): taken for the foreground,
    # every HAHAGO tab switch looked like the user leaving.
    "com.miui.misound",
    # Its 「請選擇要使用的應用程式」 sheet (Facebook 雙開) is taken for the user's
    # app otherwise: two runs paused on it (2026-12-26).
    "com.miui.securitycore",
    "android",
    "com.google.android.permissioncontroller",
    "com.android.permissioncontroller",
}
# Installing an app or changing settings is never part of collecting a reward.
INSTALLERS = {
    "com.google.android.packageinstaller",
    "com.android.packageinstaller",
}
SETTINGS = {"com.android.settings"}
# Fallback lists when the phone cannot be asked (exact package names only;
# substring hints such as "home"/"ime" matched games like com.playrix.homescapes).
KNOWN_LAUNCHERS = {
    "com.google.android.apps.nexuslauncher",
    "com.android.launcher",
    "com.android.launcher2",
    "com.android.launcher3",
    "com.sec.android.app.launcher",
    "com.miui.home",
    "com.huawei.android.launcher",
    "net.oneplus.launcher",
    "com.oppo.launcher",
    "com.bbk.launcher2",
    "com.asus.launcher",
    "com.sonymobile.home",
    "com.motorola.launcher3",
}
KNOWN_IMES = {
    "com.google.android.inputmethod.latin",
    "com.samsung.android.honeyboard",
    "com.touchtype.swiftkey",
    "com.sohu.inputmethod.sogou",
    "com.baidu.input",
    "com.iflytek.inputmethod",
    "com.google.android.apps.inputmethod.zhuyin",
    "com.google.android.inputmethod.pinyin",
}
DEEP_LINK_HINTS = ("deeplink", "shortlink", "redirect")

BLOCKED_KINDS = {"BROWSER", "STORE", "GAME", "DEEP_LINK", "EXTERNAL_APP", "INSTALLER", "SETTINGS"}

# Launcher / IME packages reported by the connected phone (see Adb.system_packages).
_DEVICE_SYSTEM_PACKAGES: set[str] = set()


def register_device_system_packages(packages) -> None:
    """Remember the phone's real launcher and input methods for exact matching."""
    _DEVICE_SYSTEM_PACKAGES.clear()
    _DEVICE_SYSTEM_PACKAGES.update(pkg.strip() for pkg in packages if pkg and pkg.strip())


def is_system_overlay(package: str | None) -> bool:
    """Transient system surfaces or IMEs that are neither a user app nor the home launcher."""
    value = (package or "").strip()
    return bool(value) and (value in SYSTEM_SURFACES or value in KNOWN_IMES)


def is_dual_app_chooser(package: str | None, activity: str | None) -> bool:
    """HyperOS asks which of two Facebooks opens the ad; 取消 goes on to the ad (user 12-23)."""
    return (package or "").strip() == "com.miui.securitycore" and "XSpaceResolve" in (activity or "")


def is_launcher_package(package: str | None) -> bool:
    """True only for an actual home launcher, excluding system overlays and IMEs."""
    value = (package or "").strip()
    if not value or is_system_overlay(value):
        return False
    return value in KNOWN_LAUNCHERS or value in _DEVICE_SYSTEM_PACKAGES


def classify_destination(package: str, source_package: str) -> str:
    value = (package or "").strip()
    if not value:
        return "UNKNOWN"
    if value == source_package:
        return "SELF"
    if value in SYSTEM_SURFACES or value in _DEVICE_SYSTEM_PACKAGES:
        return "SYSTEM"
    if value in KNOWN_LAUNCHERS or value in KNOWN_IMES:
        return "SYSTEM"
    if value in INSTALLERS:
        return "INSTALLER"
    if value in SETTINGS:
        return "SETTINGS"
    if value in KNOWN_BROWSERS:
        return "BROWSER"
    if value in KNOWN_STORES:
        return "STORE"
    lower = value.casefold()
    if any(hint in lower for hint in DEEP_LINK_HINTS):
        return "DEEP_LINK"
    return "EXTERNAL_APP"


def should_block_redirect(package: str, source_package: str) -> bool:
    return classify_destination(package, source_package) in BLOCKED_KINDS


# Text that must never be treated as a reward target (store/redirect CTAs).
# "領取" is intentionally absent: it is a normal reward button inside these apps.
UNSAFE_REWARD_TEXT = (
    "立即下載",
    "下载",
    "下載",
    "立即安裝",
    "安裝",
    "安装",
    "前往商店",
    "前往 Google Play",
    "google play",
    "goog play",
    "skip to goog",
    "play store",
    "app store",
    "open in app",
    "在應用程式中開啟",
    "visit website",
    "立即購買",
    "購買",
    "了解更多",
    "learn more",
    "get it on",
)


def is_unsafe_reward_text(text: str) -> bool:
    # Compare without whitespace: Windows OCR returns "下 載 應 用 程 式".
    value = "".join((text or "").split()).casefold()
    return any("".join(term.split()).casefold() in value for term in UNSAFE_REWARD_TEXT)
