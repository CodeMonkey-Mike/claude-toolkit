"""Pins what gen_notice makes of the text on ChatGPT's page: is there a usage-limit notice, and how long to wait for it.
60 s is the margin past the stated time; 15 min is the wait when the notice names no time."""
from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest

import gen_notice

AT_18_02 = datetime(2027, 1, 1, 18, 2)
TO_19_01 = 59 * 60 + 60


@pytest.mark.parametrize(("text", "wait"), [
    ("There's no more usage left until 7:01 PM.", TO_19_01),
    ("You have no usage left. Your limit resets at 7:01 PM.", TO_19_01),
    ("You've hit your limit. Please try again after 7:01 p.m.", TO_19_01),
    ("You\u2019ve reached your image creation limit until 7:01", TO_19_01),
    ("Usage limit reached. Try again at 7:01pm", TO_19_01),
    ("You're out of messages. Try again in 2 hours.", 2 * 3600 + 60),
    ("You're out of image creations for now. Try again in 15 minutes.", 15 * 60 + 60),
    ("You've hit the Plus plan limit.", 15 * 60)])
def test_a_notice_and_its_wait(text: str, wait: int) -> None:
    found = gen_notice.notice_wait_s(f"ChatGPT 5 Share {text} Upgrade", AT_18_02)
    assert found is not None
    assert text[:30] in found[0]
    assert found[1] == wait


@pytest.mark.parametrize("text", ["", "ChatGPT can make mistakes. Check important info.", "Ask anything",
                                  "Scheduled until 7:01 PM", "Something went wrong. Try again in 5 minutes."])
def test_a_page_without_a_notice(text: str) -> None:
    assert gen_notice.notice_wait_s(text, AT_18_02) is None


def test_a_time_far_from_the_notice_is_not_its_time() -> None:
    found = gen_notice.notice_wait_s("Usage limit reached. " + "word " * 60 + "until 7:01 PM", AT_18_02)
    assert found is not None
    assert found[1] == 15 * 60


@pytest.mark.parametrize("answer", [RuntimeError("the page is closed"), None])
def test_a_page_that_cannot_be_read_has_no_notice(world: Any, answer: object) -> None:
    world.page.evals["notices"] = [answer]
    assert gen_notice.page_notice(world.page) is None
