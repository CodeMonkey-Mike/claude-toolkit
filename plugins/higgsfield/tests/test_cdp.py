"""Pins _cdp.wait_for_new_mp3 on a fake page: the three ways a new take shows up, tried in this order each second
(the network, the page's <audio> srcs, a new History card whose Play is clicked), and every call it makes on the page.

conftest.py puts the skill's folder on sys.path and gives the fakes.
Run:  python -m pytest -q -p no:cacheprovider plugins/higgsfield/tests
"""
from __future__ import annotations

from typing import Any

import pytest
from _cdp import COUNT_ROWS_JS, DOM_AUDIO_JS, TOP_PLAY_JS, wait_for_new_mp3

COUNT = ("evaluate", COUNT_ROWS_JS)
DOM = ("evaluate", DOM_AUDIO_JS)
TOP = ("evaluate", TOP_PLAY_JS)
SECOND = ("wait", 1000)
OLD = "https://cdn/old.mp3"
NEW = "https://cdn/new.mp3"


def test_each_second_waits_first_then_takes_a_new_url_already_in_seen(page: Any) -> None:
    page.answers[COUNT_ROWS_JS] = [3]
    assert wait_for_new_mp3(page, {OLD: True, NEW: True}, {OLD}, 10) == NEW
    assert page.calls == [COUNT, SECOND]


def test_the_first_new_network_mp3_is_returned_in_the_second_it_arrives(page: Any, capsys: Any) -> None:
    seen = {OLD: True}
    page.answers[COUNT_ROWS_JS] = [3]
    page.after_wait[2] = lambda: (seen.setdefault(NEW, True), seen.setdefault("https://cdn/newer.mp3", True))
    assert wait_for_new_mp3(page, seen, {OLD}, 10) == NEW
    assert page.calls == [COUNT, SECOND, COUNT, SECOND]  # no dom_before: the page's srcs are never read
    assert capsys.readouterr().out == ""


def test_with_dom_before_a_new_mp3_src_in_any_case_is_returned(page: Any) -> None:
    page.answers[COUNT_ROWS_JS] = [3]
    page.answers[DOM_AUDIO_JS] = [[OLD, "https://cdn/new.wav"],
                                  [OLD, "https://cdn/new.wav", "https://cdn/NEW.MP3?sig=1"]]
    assert wait_for_new_mp3(page, {}, set(), 10, dom_before={OLD}) == "https://cdn/NEW.MP3?sig=1"
    assert page.calls == [COUNT, SECOND, DOM, COUNT, SECOND, DOM]


def test_a_new_history_card_is_played_its_mp3_returned_and_it_is_paused(page: Any) -> None:
    seen: dict[str, bool] = {}
    page.answers[COUNT_ROWS_JS] = [2, 2, 3]
    page.answers[TOP_PLAY_JS] = [{"x": 10, "y": 20}]
    page.after_wait[6] = lambda: seen.setdefault(NEW, True)  # waits 4 to 6 are the 250 ms polls
    assert wait_for_new_mp3(page, seen, set(), 10) == NEW
    assert page.calls == [COUNT, SECOND, COUNT, SECOND, COUNT, ("wait", 1500), TOP, ("mouse.click", 10, 20),
                          ("wait", 250), ("wait", 250), ("wait", 250), ("mouse.click", 10, 20)]


def test_a_url_seen_before_does_not_end_the_card_polls(page: Any) -> None:
    seen: dict[str, bool] = {}
    page.answers[COUNT_ROWS_JS] = [0, 1]
    page.answers[TOP_PLAY_JS] = [{"x": 1, "y": 2}]
    page.after_wait[3] = lambda: seen.setdefault(OLD, True)
    page.after_wait[5] = lambda: seen.setdefault(NEW, True)
    assert wait_for_new_mp3(page, seen, {OLD}, 10) == NEW
    assert page.calls == [COUNT, SECOND, COUNT, ("wait", 1500), TOP, ("mouse.click", 1, 2),
                          ("wait", 250), ("wait", 250), ("wait", 250), ("mouse.click", 1, 2)]


def test_a_card_that_loads_nothing_is_paused_after_24_polls_and_the_wait_goes_on(page: Any, capsys: Any) -> None:
    page.answers[COUNT_ROWS_JS] = [0, 1]
    page.answers[TOP_PLAY_JS] = [{"x": 5, "y": 6}, None]
    assert wait_for_new_mp3(page, {}, set(), 2) is None
    assert page.calls == [COUNT, SECOND, COUNT, ("wait", 1500), TOP, ("mouse.click", 5, 6), *[("wait", 250)] * 24,
                          ("mouse.click", 5, 6),
                          SECOND, COUNT, ("wait", 1500), TOP]  # no Play button this time: no click
    assert capsys.readouterr().out == ""


def test_none_after_seconds_rounds_with_a_waiting_line_every_log_every(page: Any, capsys: Any) -> None:
    page.answers[COUNT_ROWS_JS] = [0]
    assert wait_for_new_mp3(page, {}, set(), 5, log_every=2) is None
    assert page.calls == [COUNT, *[SECOND, COUNT] * 5]
    assert capsys.readouterr().out == "  waiting... 0s\n  waiting... 2s\n  waiting... 4s\n"


@pytest.mark.parametrize(("found_at_wait", "lines"), [(1, ""), (3, "  waiting... 0s\n  waiting... 1s\n")])
def test_no_waiting_line_in_the_second_that_returns(page: Any, capsys: Any, found_at_wait: int, lines: str) -> None:
    seen: dict[str, bool] = {}
    page.answers[COUNT_ROWS_JS] = [0]
    page.after_wait[found_at_wait] = lambda: seen.setdefault(NEW, True)
    assert wait_for_new_mp3(page, seen, set(), 9, log_every=1) == NEW
    assert capsys.readouterr().out == lines
