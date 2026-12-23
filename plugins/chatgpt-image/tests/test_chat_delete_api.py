"""Pins chat_delete.delete_chat's API fallback (roadmap D3, order T16, ticket T8a): the PATCH that hides the chat, its
429 backoff, the GET that verifies a 200, and each result. The gate lets the chat go and the options button is not
there, so delete_chat goes straight to the API path, as after any UI path that missed (test_chat_delete.py pins
those). Also pinned: the backoff reads RATE_LIMIT_WAITS_MS when it runs, and a patch on the module reaches the calls
inside delete_chat. The page is conftest's `chat` fake."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

import chat_delete

Event = tuple[object, ...]
ID = "abc-123"
URL = f"https://chatgpt.com/c/{ID}"
LIVE = {"status": 200, "title": "b-roll: city"}
GONE = {"status": 404}
OPTIONS = ('[data-testid="conversation-options-button"]', 'button[aria-label="Open conversation options"]',
           'button[aria-label*="conversation options" i]')
GET: Event = ("evaluate", "get", ID)
HIDE: Event = ("evaluate", "hide", ID)
UNTIL_THE_API: list[Event] = [
    GET, ("goto", URL, {"wait_until": "domcontentloaded", "timeout": 30000}), ("wait", 3000),
    *[e for sel in OPTIONS for e in [("locator", sel), ("first", sel),
                                     ("wait_for", sel, {"state": "visible", "timeout": 3000})]]]


def to_api(chat: Any, *hides: object, gets: tuple[object, ...] = (GONE,)) -> None:
    """The PATCH answers `hides`, and the GETs after the gate's answer `gets`."""
    chat.answers["evaluate", "get"] = [LIVE, *gets]
    chat.answers["evaluate", "hide"] = list(hides)
    for sel in OPTIONS:
        chat.answers["wait_for", sel] = [TimeoutError("Timeout 3000ms exceeded.")]


def patched_again(seconds: int) -> list[Event]:
    """One 429 on the PATCH: the line, the wait, and the PATCH again."""
    return [("print", f"   backend API 429 on delete (rate limit) — waiting {seconds}s"), ("wait", seconds * 1000),
            HIDE]


def delete(chat: Any) -> object:
    return chat_delete.delete_chat(chat, URL)


def failed(shown: str) -> dict[str, object]:
    return {"ok": False, "note": f"delete failed (ui selectors missed; api status {shown})"}


def test_a_200_then_a_404_is_a_verified_delete(chat: Any) -> None:
    to_api(chat, {"status": 200})
    assert delete(chat) == {"ok": True, "how": "api"}
    assert chat.events == [*UNTIL_THE_API, HIDE, GET]


def test_a_404_on_the_patch_was_already_deleted(chat: Any) -> None:
    to_api(chat, {"status": 404})
    assert delete(chat) == {"ok": True, "how": "api", "note": "was already deleted"}
    assert chat.events == [*UNTIL_THE_API, HIDE]


@pytest.mark.parametrize(("post", "shown"), [
    (LIVE, "200"), ({"status": "404"}, "404"), ({}, "{}"), (None, "None"), ([1], "None"),
    (RuntimeError("Target closed"), "None"), ({"status": 0, "note": "no access token"}, "0"),
])
def test_a_200_with_the_chat_still_alive_is_a_failure(chat: Any, post: object, shown: str) -> None:
    to_api(chat, {"status": 200}, gets=(post,))
    assert delete(chat) == {"ok": False,
                            "note": f"api PATCH returned 200 but the chat is still alive (post-check {shown})"}
    assert chat.events == [*UNTIL_THE_API, HIDE, GET]


def test_the_verifying_get_waits_out_429s_too(chat: Any) -> None:
    to_api(chat, {"status": 200}, gets=({"status": 429},))
    assert delete(chat) == {"ok": False,
                            "note": "api PATCH returned 200 but the chat is still alive (post-check 429)"}
    waits = [e for s in (15, 30, 45, 60) for e in [("print", f"   backend API 429 (rate limit) — waiting {s}s"),
                                                   ("wait", s * 1000), GET]]
    assert chat.events == [*UNTIL_THE_API, HIDE, GET, *waits]


@pytest.mark.parametrize(("answer", "shown"), [
    ({"status": 500}, "500"), ({"status": 0, "note": "no access token"}, "0 no access token"),
    ({"status": 403, "note": ""}, "403"), ({"status": "200"}, "200"), (None, "None"), ({}, "{}"), (0, "0"),
    ("", ""), ({"note": "x"}, "None x"),
])
def test_any_other_answer_to_the_patch_is_a_failure(chat: Any, answer: object, shown: str) -> None:
    to_api(chat, answer)
    assert delete(chat) == failed(shown)
    assert chat.events == [*UNTIL_THE_API, HIDE]


@pytest.mark.parametrize(("answer", "kind"), [([1], "list"), ("text", "str")])
def test_a_truthy_answer_that_is_not_a_dict_raises_out_of_it(chat: Any, answer: object, kind: str) -> None:
    to_api(chat, answer)
    with pytest.raises(AttributeError, match=f"'{kind}' object has no attribute 'get'"):
        delete(chat)
    assert chat.events == [*UNTIL_THE_API, HIDE]


def test_a_patch_that_raises_fails_with_the_first_line(chat: Any) -> None:
    to_api(chat, RuntimeError("Execution context was destroyed\nmost likely a navigation"))
    assert delete(chat) == {"ok": False, "note": "ui + api both failed: Execution context was destroyed"}
    assert chat.events == [*UNTIL_THE_API, HIDE]


def test_the_patch_waits_out_429s_and_a_fifth_is_a_failure(chat: Any) -> None:
    to_api(chat, {"status": 429})
    assert delete(chat) == failed("429")
    assert chat.events == [*UNTIL_THE_API, HIDE, *patched_again(15), *patched_again(30), *patched_again(45),
                           *patched_again(60)]


@pytest.mark.parametrize(("then", "result", "tail"), [
    ({"status": 200}, {"ok": True, "how": "api"}, [GET]),
    ({"status": 404}, {"ok": True, "how": "api", "note": "was already deleted"}, []),
    (None, failed("None"), []),
    ({"status": 503}, failed("503"), []),
    (RuntimeError("Target closed\nmore"), {"ok": False, "note": "api retry failed: Target closed"}, []),
])
def test_after_a_429_the_next_answer_decides(chat: Any, then: object, result: object, tail: list[Event]) -> None:
    to_api(chat, {"status": 429}, then)
    assert delete(chat) == result
    assert chat.events == [*UNTIL_THE_API, HIDE, *patched_again(15), *tail]


def test_a_wait_in_the_backoff_is_not_guarded(chat: Any) -> None:
    to_api(chat, {"status": 429})
    chat.answers["wait", 15000] = [RuntimeError("Target closed")]
    with pytest.raises(RuntimeError, match="Target closed"):
        delete(chat)
    assert chat.events == [*UNTIL_THE_API, HIDE, *patched_again(15)[:2]]


def test_the_backoff_reads_its_waits_when_it_runs_and_the_get_when_it_was_defined(
        chat: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chat_delete, "RATE_LIMIT_WAITS_MS", (1000,))
    to_api(chat, {"status": 429})
    chat.answers["evaluate", "get"] = [{"status": 429}, LIVE]
    assert delete(chat) == failed("429")
    assert chat.events == [GET, ("print", "   backend API 429 (rate limit) — waiting 15s"), ("wait", 15000),
                           *UNTIL_THE_API, HIDE, *patched_again(1)]


def spy(calls: list[str], name: str, real: Callable[..., Any]) -> Callable[..., Any]:
    def call(*args: object, **kwargs: object) -> Any:
        calls.append(name)
        return real(*args, **kwargs)
    return call


def test_a_patch_on_the_module_reaches_the_calls_inside_it(chat: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    for name in ("_api_get_chat", "_try_click"):
        monkeypatch.setattr(chat_delete, name, spy(calls, name, getattr(chat_delete, name)))
    to_api(chat, {"status": 200})
    assert delete(chat) == {"ok": True, "how": "api"}
    assert calls == ["_api_get_chat", "_try_click", "_api_get_chat"]
    assert chat.events == [*UNTIL_THE_API, HIDE, GET]
