"""Pins what gen_images.image_limit_wait_s does (roadmap D3, order T16): how long a run waits when ChatGPT answers
with its image cap. It takes `now`, so no clock is stubbed. 60 s is the margin past the stated time; 15 min is the
wait when the reply names no time."""
from __future__ import annotations

from datetime import datetime

import pytest

import gen_images

AT_10 = datetime(2026, 11, 23, 10, 0, 0)
MARGIN = 60
DEFAULT = 15 * 60


@pytest.mark.parametrize("text", [None, "", "  \n\t ", "Here is your image of a kitten.",
                                  "Try again in 15 minutes.", "This chart has a limit line."])
def test_a_reply_that_is_not_the_cap_needs_no_wait(text: str | None) -> None:
    assert gen_images.image_limit_wait_s(text, AT_10) is None


@pytest.mark.parametrize(("text", "wait"), [
    ("You're out of image creations for now. Try again in 15 minutes.", 15 * 60 + MARGIN),
    ("You've hit the image generation limit. Try again in 30 seconds.", 30 + MARGIN),
    ("Image creation limit reached, try again in 45 secs", 45 + MARGIN),
    ("You've reached your daily limit. Try again in 2 hours.", 2 * 3600 + MARGIN),
    ("Rate limit hit. Try again in about 2 hours.", 2 * 3600 + MARGIN),
    ("rate limit: available again in roughly 3 hrs", 3 * 3600 + MARGIN),
    ("rate limit: available in around 5 mins", 5 * 60 + MARGIN),
    ("rate limit: try again in 1 minute", 60 + MARGIN),
    ("rate limit: try again in 4min", 4 * 60 + MARGIN),
    ("OUT OF IMAGE CREATIONS. TRY AGAIN IN 2 HOURS.", 2 * 3600 + MARGIN),
    ("OUT OF IMAGE CREATIONS. TRY AGAIN IN 20 SECONDS.", 20 + MARGIN),
])
def test_a_wait_stated_in_seconds_minutes_or_hours(text: str, wait: int) -> None:
    assert gen_images.image_limit_wait_s(text, AT_10) == wait


@pytest.mark.parametrize(("text", "now", "wait"), [
    # later today
    ("It will be available after 10:59 AM. Do you want to try something else?", AT_10, 59 * 60),
    ("available again after 11:15 AM", AT_10, 75 * 60),
    ("available after 2:30 PM", AT_10, 4 * 3600 + 30 * 60),
    ("available after 2:30 p.m.", AT_10, 4 * 3600 + 30 * 60),
    ("available after 2:30pm", AT_10, 4 * 3600 + 30 * 60),
    ("available after 12:30 PM", AT_10, 2 * 3600 + 30 * 60),
    ("available after 14:00 PM", AT_10, 4 * 3600),
    ("available after 10:59", AT_10, 59 * 60),
    # 12:05 AM is hour 0: already past today, so tomorrow (AM/PM given: 24-hour steps)
    ("available after 12:05 AM", AT_10, 14 * 3600 + 5 * 60),
    # an earlier time with AM/PM: tomorrow
    ("available after 10:59 AM", datetime(2026, 11, 23, 11, 30), 23 * 3600 + 29 * 60),
    # an earlier time without AM/PM: 12-hour steps, as many as it takes
    ("available after 10:59", datetime(2026, 11, 23, 14, 0), 8 * 3600 + 59 * 60),
    ("available after 10:00", datetime(2026, 11, 23, 23, 30), 10 * 3600 + 30 * 60),
    # less than 5 minutes ago counts as now: no step, and never a negative wait
    ("available after 10:59 AM", datetime(2026, 11, 23, 11, 2), 0),
    ("available after 10:59 AM", datetime(2026, 11, 23, 11, 4), 0),
    ("available after 10:59 AM", datetime(2026, 11, 23, 11, 4, 1), 23 * 3600 + 54 * 60 + 59),
    # the target is on the minute, and the wait is cut to whole seconds
    ("available after 10:59 AM", datetime(2026, 11, 23, 10, 0, 30, 500000), 58 * 60 + 29),
])
def test_a_wait_until_a_clock_time(text: str, now: datetime, wait: int) -> None:
    assert gen_images.image_limit_wait_s(text, now) == wait + MARGIN


@pytest.mark.parametrize(("text", "wait"), [
    ("Image creation will be available after 25:00. Try again in 15 minutes.", 15 * 60 + MARGIN),
    ("Image creation will be available after 10:75 AM.", DEFAULT),
    ("available after 11:75 PM", DEFAULT),
    ("available after 24:00", DEFAULT),
])
def test_an_impossible_clock_time_falls_through(text: str, wait: int) -> None:
    assert gen_images.image_limit_wait_s(text, AT_10) == wait


@pytest.mark.parametrize("text", ["You've reached your image limit.", "You've hit a rate limit.",
                                  "Image generations limit reached for now."])
def test_a_cap_reply_with_no_time_waits_the_default(text: str) -> None:
    assert gen_images.image_limit_wait_s(text, AT_10) == DEFAULT


def test_whitespace_and_newlines_are_folded_first() -> None:
    text = "  You're out of image\ncreations for now.\n\nTry again   in\t15 minutes.  "
    assert gen_images.image_limit_wait_s(text, AT_10) == 15 * 60 + MARGIN


def test_a_clock_time_wins_over_a_stated_wait() -> None:
    text = "You're out of image creations. Try again in 15 minutes, or it is available after 10:30 AM."
    assert gen_images.image_limit_wait_s(text, AT_10) == 30 * 60 + MARGIN


def test_now_defaults_to_the_clock() -> None:
    assert gen_images.image_limit_wait_s("You're out of image creations. Try again in 15 minutes.") == 15 * 60 + MARGIN
    wait = gen_images.image_limit_wait_s("available after 10:59 AM")
    assert wait is not None and MARGIN <= wait <= 24 * 3600 + MARGIN
