"""When an automatic pause may end by itself (phone guard 1.2.63 - 1.2.64).

- A real touch pauses the run (``touch``); it resumes once the phone is
  unlocked, the target app is in front and the screen has been quiet 5 s.
- The user switching to another app pauses it (``user_left``); it resumes when
  the user comes back to the target app (quiet 5 s) or leaves the phone on the
  home screen for 3 minutes.
- A pause the user asked for (keyboard, window, PAUSE file, GUI) only ends when
  the user resumes it.
- Automatic pauses (``touch`` / ``keyguard``) longer than 10 minutes stop the
  run; ``user_left`` and the user's own pauses never time out.
"""
from __future__ import annotations

AUTO_RESUME_QUIET = 5.0
USER_LEFT_IDLE_RESUME = 180.0
MAX_AUTO_PAUSE = 600.0
REASON_TOUCH = "touch"
REASON_KEYGUARD = "keyguard"
REASON_USER_LEFT = "user_left"
USER_REQUESTED = {"key", "window", "file", "gui", "user"}

_AUTO_REASONS = {REASON_TOUCH, REASON_KEYGUARD}


def can_auto_resume(
    reason: str | None,
    keyguard_locked: bool,
    last_touch_at: float,
    now: float,
    target_in_front: bool,
) -> bool:
    """May a ``touch`` / ``keyguard`` pause end now?"""
    if reason not in _AUTO_REASONS:
        return False
    if keyguard_locked or not target_in_front:
        return False
    return last_touch_at <= 0 or now - last_touch_at >= AUTO_RESUME_QUIET


def user_left_resume(
    keyguard_locked: bool,
    front: str | None,
    target: str | None,
    front_is_home: bool,
    user_left_at: float,
    last_touch_at: float,
    now: float,
) -> str | None:
    """Reason to end a ``user_left`` pause, or None to keep waiting."""
    if keyguard_locked or not front or not target:
        return None
    if front == target:
        if last_touch_at <= 0 or now - last_touch_at >= AUTO_RESUME_QUIET:
            return "target_front"
        return None
    if front_is_home:
        since = max(user_left_at, last_touch_at)
        if since > 0 and now - since >= USER_LEFT_IDLE_RESUME:
            return "idle_home"
    return None


def pause_times_out(reason: str | None) -> bool:
    """Only automatic pauses stop the run after MAX_AUTO_PAUSE."""
    return reason in _AUTO_REASONS
