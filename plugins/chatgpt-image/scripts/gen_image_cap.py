# gen_image_cap.py — ChatGPT's IMAGE CAP reply: is a reply the cap, and how long to wait it out.
# Pure: text in, seconds out. Moved out of gen_images.py (roadmap D3, order T16), which imports every
# name here back, so `from gen_images import image_limit_wait_s` and the rest keep working.

from __future__ import annotations
import re
from datetime import datetime, timedelta

# ChatGPT's IMAGE CAP replies (seen live 2026-11-23, batch evaa-pieverse): "You're out of image
# creations for now. Try again in 15 minutes." and "... will be available after 10:59 AM. Do you
# want to try ...". The capture loop used to read either as a hung render: ~8 min of reload/API
# waits, the one retry, then IMG FAIL, so the cap ate the row's attempts (and a caller re-running
# the list kept poking the cap). Now the reply is recognised, the run WAITS until the stated time
# and re-sends the same item (no image was made, so a re-send cannot duplicate one).
IMAGE_LIMIT_RE = re.compile(
    r"out of image creations|image (?:generation|creation)s?\s+limit|"
    r"(?:hit|reached)\s+(?:the|your)\s+(?:\w+\s+)?limit|\brate limit", re.I)
LIMIT_AFTER_RE = re.compile(r"available\s+(?:again\s+)?after\s+(\d{1,2}):(\d{2})\s*([AaPp])?\.?\s*[Mm]?\.?", re.I)
LIMIT_IN_RE = re.compile(
    r"(?:try again|available(?: again)?)\s+in\s+(?:about\s+|around\s+|roughly\s+)?(\d+)\s*"
    r"(seconds?|secs?|minutes?|mins?|hours?|hrs?)", re.I)
LIMIT_DEFAULT_WAIT_S = 15 * 60       # a cap reply that names no time
LIMIT_MARGIN_S = 60                  # wait a minute past the stated time
LIMIT_MAX_TOTAL_S = 3 * 3600         # past this the row fails loudly instead of waiting on
_SECONDS_PER_UNIT = {"s": 1, "h": 3600}  # by the unit's first letter (LIMIT_IN_RE's units); minutes: 60


def image_limit_wait_s(text: str | None, now: datetime | None = None) -> int | None:
    """Seconds to wait when `text` is ChatGPT's image-cap reply, else None. `now` = a naive local
    datetime (tests pass one; the clock times ChatGPT prints are the browser's local time)."""
    t = " ".join((text or "").split())
    if not t or not (IMAGE_LIMIT_RE.search(t) or LIMIT_AFTER_RE.search(t)):
        return None
    now = now or datetime.now()
    after = LIMIT_AFTER_RE.search(t)
    wait = clock_wait_s(after, now) if after else None
    if wait is not None:
        return wait
    stated = stated_wait_s(t)
    return LIMIT_DEFAULT_WAIT_S if stated is None else stated


def clock_wait_s(after: re.Match[str], now: datetime) -> int | None:
    """Seconds until the clock time an "available after 10:59 AM" reply names, plus the margin;
    None when no clock shows that time (25:00, 10:75), so the other rules decide."""
    ap = (after.group(3) or "").lower()
    hh, mm = _hour_24(int(after.group(1)), ap), int(after.group(2))
    if not (hh < 24 and mm < 60):
        return None
    target = _next_occurrence(now.replace(hour=hh, minute=mm, second=0, microsecond=0), now, ap)
    return max(0, int((target - now).total_seconds())) + LIMIT_MARGIN_S


def _hour_24(hh: int, ap: str) -> int:
    """The hour on a 24-hour clock: PM adds 12, and 12 AM is hour 0."""
    if ap == "p" and hh < 12:
        return hh + 12
    if ap == "a" and hh == 12:
        return 0
    return hh


def _next_occurrence(target: datetime, now: datetime, ap: str) -> datetime:
    """`target`, or its next occurrence when it is more than 5 minutes ago: an earlier clock time
    than now means the evening when no AM/PM was given, or tomorrow's time (12 h steps when no AM/PM)."""
    step = timedelta(hours=12 if not ap else 24)
    while target < now - timedelta(minutes=5):
        target += step
    return target


def stated_wait_s(text: str) -> int | None:
    """The wait a "try again in 15 minutes" reply states, in seconds, plus the margin; None when it states none."""
    stated = LIMIT_IN_RE.search(text)
    if stated is None:
        return None
    n, unit = int(stated.group(1)), stated.group(2).lower()
    return n * _SECONDS_PER_UNIT.get(unit[0], 60) + LIMIT_MARGIN_S
