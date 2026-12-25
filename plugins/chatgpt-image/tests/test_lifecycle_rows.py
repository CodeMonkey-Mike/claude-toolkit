"""More runs of test_chat_lifecycle.py's main() on test_lifecycle_script.py's fake account (roadmap D6, order T18,
ticket T8). Each row is a break of the script that no run there turned red: another count or chat than the usual one,
or a composer that keeps its text. Nothing here runs the script for real either."""
from __future__ import annotations

import pytest

import test_lifecycle_script as pins
from test_lifecycle_script import HOME, OTHER, Account, Answers, Edit, Go, but, cut, fail, instead, swap, tally

account = pins.account  # the fixture

PROMPT = instead("Reply with only the word ok.")  # what the composer still holds when Enter didn't send it


def counted(check: str, was: dict[str, int], now: dict[str, int]) -> Edit:
    """That check still passes, and its line shows the sweep's other count."""
    return swap(f"{check} — {was}", f"{check} — {now}")


def times_out(go: Go) -> object:
    raise TimeoutError("Timeout 5000ms exceeded.")


def send_clicked(lines: list[str]) -> None:
    """[A]'s message: after the look at the composer, a click on the send button."""
    at = lines.index("> page.box.inner_text()") + 1  # the first of the page: [F]'s is probe.box's
    lines[at:at] = ["""> page.locator('button[data-testid="send-button"], button[aria-label*="Send"]')""",
                    "> page.box.first.click(timeout=5000)"]


@pytest.mark.parametrize(("answers", "edits"), [
    pytest.param({"pool.get_retired 1": instead([OTHER])},
                 [fail("retire_url moves it"), cut("pool.get_active_url(", 0, 0)], id="pure: another chat is retired"),
    pytest.param({"pool.load 3": but(chats=[])}, [fail("registry entry recorded")], id="A: no chat in the registry"),
    # A chat that an earlier sweep failed to delete is still queued, so a sweep can count more than its part's own.
    pytest.param({"chat_delete.sweep_retired 1": but(deleted=2)},
                 [counted("sweep deleted the gated chat", tally(1, 0), tally(2, 0))], id="A: two chats deleted"),
    pytest.param({"chat_delete.sweep_retired 2": but(gated=2)},
                 [counted("sweep REFUSED the un-renamed chat", tally(0, 1), tally(0, 2))], id="B: two chats refused"),
    pytest.param({"chat_delete.sweep_retired 3": but(deleted=2)},
                 [counted("zero-image chat retired + deleted", tally(1, 0), tally(2, 0))], id="C: two chats deleted"),
    pytest.param({"chat_delete.sweep_retired 4": but(deleted=2)},
                 [counted("orphan E swept", tally(1, 0), tally(2, 0))], id="E: two chats deleted"),
    pytest.param({"page.url 3": instead(f"{HOME}c/CCCC-1")},
                 [swap("api_get_chat(page, 'cccccccc-1')", "api_get_chat(page, 'CCCC-1')")], id="C: an id in capitals"),
    pytest.param({"page.box.inner_text 1": PROMPT}, [send_clicked], id="A: Enter left the text in the composer"),
    pytest.param({"page.box.inner_text 1": PROMPT, "page.box.first.click 1": times_out}, [send_clicked],
                 id="A: the click on send times out"),
    pytest.param({"page.box.inner_text 1": times_out}, [], id="A: the look at the composer times out"),
])
def test_a_step_that_goes_another_way(account: Account, answers: Answers, edits: list[Edit]) -> None:
    pins.test_a_step_that_goes_another_way(account, answers, edits)  # the same comparison: its lines and its exit code
