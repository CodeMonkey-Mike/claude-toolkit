"""Pins what chat_delete.delete_chat does up to its API fallback (roadmap D3, order T16, ticket T8a): reading the
chat id, the gate (the API pre-check and the live-title rule), opening the chat, and the UI path. For each answer the
page gives: every call on it in order with its arguments (each wait included), each line printed, and the result or
the exception. delete_chat deletes chats in Mike's real account and nothing here can be tried live, so these tests
and test_chat_delete_api.py are the proof that a change to it changed nothing. The page is conftest's `chat` fake."""
from __future__ import annotations

import re
from typing import Any

import pytest

import chat_delete
import chat_pool

Event = tuple[object, ...]
ID = "abc-123"
URL = f"https://chatgpt.com/c/{ID}"
LIVE = {"status": 200, "title": "b-roll: city"}  # a chat the title gate lets go
GONE = {"status": 404}
MISS = TimeoutError("Timeout 3000ms exceeded.")
OPTIONS = ('[data-testid="conversation-options-button"]', 'button[aria-label="Open conversation options"]',
           'button[aria-label*="conversation options" i]')
DELETE = ('[data-testid="delete-chat-menu-item"]', '[role="menuitem"]:has-text("Delete")',
          'div[role="menu"] :text-is("Delete")')
CONFIRM = ('[data-testid="delete-conversation-confirm-button"]', 'div[role="dialog"] button:has-text("Delete")')
GET: Event = ("evaluate", "get", ID)
HIDE: Event = ("evaluate", "hide", ID)
OPEN: list[Event] = [("goto", URL, {"wait_until": "domcontentloaded", "timeout": 30000}), ("wait", 3000)]
ESCAPES: list[Event] = [("press", "Escape"), ("press", "Escape")]
REDIRECT: Event = ("wait_for_url", (True,), {"timeout": 15000})


class Href:
    """A url that is not a str: its str is the address."""

    def __init__(self, address: str) -> None:
        self.address = address

    def __str__(self) -> str:
        return self.address


def looked(sel: str, timeout: int = 3000) -> list[Event]:
    """_try_click's look at one selector that isn't there."""
    return [("locator", sel), ("first", sel), ("wait_for", sel, {"state": "visible", "timeout": timeout})]


def clicked(sel: str, timeout: int = 3000) -> list[Event]:
    return [*looked(sel, timeout), ("click", sel, {})]


def missing(chat: Any, *selectors: str) -> None:
    for sel in selectors:
        chat.answers["wait_for", sel] = [MISS]


def waited(seconds: int) -> list[Event]:
    """One 429 on a GET: the line, the wait, and the GET again."""
    return [("print", f"   backend API 429 (rate limit) — waiting {seconds}s"), ("wait", seconds * 1000), GET]


def delete(chat: Any, url: Any = URL) -> object:
    return chat_delete.delete_chat(chat, url)


UI: list[Event] = [*clicked(OPTIONS[0]), *clicked(DELETE[0]), *clicked(CONFIRM[0], 5000), REDIRECT, GET]
NO_MENU: list[Event] = [e for sel in OPTIONS for e in looked(sel)]


# ---------------------------------------------------------------- the chat id


@pytest.mark.parametrize("url", [None, "", 0, 12345, "https://chatgpt.com/", "https://chatgpt.com/c/",
                                 "https://chatgpt.com/c/_x", "https://chatgpt.com/g/g-1"])
def test_a_url_with_no_chat_id_is_refused_with_no_call(chat: Any, url: object) -> None:
    assert delete(chat, url) == {"ok": False, "note": "not a /c/ chat url"}
    assert chat.events == []


def test_the_id_goes_to_the_api_and_the_url_to_goto_as_given(chat: Any) -> None:
    url = "HTTPS://chatgpt.com/C/AbC-9_x?model=4o"
    chat.answers["evaluate", "get"] = [LIVE, GONE]
    assert delete(chat, url) == {"ok": True, "how": "ui"}
    got: Event = ("evaluate", "get", "AbC-9")
    assert chat.events == [got, ("goto", url, OPEN[0][2]), OPEN[1], *UI[:-1], got]


def test_a_url_that_is_not_a_str_goes_to_goto_itself(chat: Any) -> None:
    url = Href(URL)
    chat.answers["evaluate", "get"] = [LIVE, GONE]
    assert delete(chat, url) == {"ok": True, "how": "ui"}
    assert chat.events == [GET, ("goto", url, OPEN[0][2]), OPEN[1], *UI]


# ---------------------------------------------------------------- the gate


def test_a_chat_already_gone_is_ok_after_one_call(chat: Any) -> None:
    chat.answers["evaluate", "get"] = [GONE]
    assert delete(chat) == {"ok": True, "how": "already-gone"}
    assert chat.events == [GET]


@pytest.mark.parametrize(("answer", "note"), [
    ({"status": 500}, "pre-check HTTP 500"),
    ({"status": 0, "note": "no access token"}, "pre-check HTTP 0 no access token"),
    ({"status": 403, "note": ""}, "pre-check HTTP 403"),
    ({}, "pre-check HTTP None"),
    ({"status": "200", "title": "b-roll"}, "pre-check HTTP 200"),
    ({"status": None, "note": 7}, "pre-check HTTP None 7"),
])
def test_any_other_status_refuses_with_it(chat: Any, answer: object, note: str) -> None:
    chat.answers["evaluate", "get"] = [answer]
    assert delete(chat) == {"ok": False, "note": note}
    assert chat.events == [GET]


@pytest.mark.parametrize(("answer", "shown"), [
    ({"status": 200, "title": "Mike's notes"}, '"Mike\'s notes"'), ({"status": 200, "title": None}, "''"),
    ({"status": 200}, "''"), ({"status": 200, "title": ""}, "''"), ({"status": 200, "title": "b-rollx"}, "'b-rollx'"),
    ({"status": 200, "title": " social"}, "' social'"), ({"status": 200, "title": "New chat"}, "'New chat'"),
])
def test_the_title_gate_refuses_a_live_title_it_does_not_match(chat: Any, answer: object, shown: str) -> None:
    chat.answers["evaluate", "get"] = [answer]
    assert delete(chat) == {"ok": False, "gated": True,
                            "note": f"TITLE GATE: live title {shown} does not start with b-roll/social - refusing "
                                    "to delete"}
    assert chat.events == [GET]


def test_the_gate_is_chat_pools_and_read_when_it_runs(chat: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chat_pool, "TITLE_GATE_RE", re.compile(r"^mine"))
    chat.answers["evaluate", "get"] = [LIVE]
    assert delete(chat) == {"ok": False, "gated": True,
                            "note": "TITLE GATE: live title 'b-roll: city' does not start with b-roll/social - "
                                    "refusing to delete"}


@pytest.mark.parametrize(("answer", "error", "message"), [
    (None, AttributeError, "'NoneType' object has no attribute 'get'"),
    ({"status": 200, "title": 5}, TypeError, "expected string or bytes-like object"),
])
def test_no_answer_or_a_title_that_is_not_text_raises_out_of_it(chat: Any, answer: object, error: type[Exception],
                                                                message: str) -> None:
    chat.answers["evaluate", "get"] = [answer]
    with pytest.raises(error, match=re.escape(message)):
        delete(chat)
    assert chat.events == [GET]


@pytest.mark.parametrize(("answer", "kind"), [([200], "list"), ("ok", "str"), (7, "int")])
def test_an_answer_that_is_not_a_dict_fails_the_pre_check(chat: Any, answer: object, kind: str) -> None:
    chat.answers["evaluate", "get"] = [answer]  # _api_get_chat itself asks it for its status
    assert delete(chat) == {"ok": False, "note": f"pre-check failed: '{kind}' object has no attribute 'get'"}
    assert chat.events == [GET]


def test_the_gate_waits_out_429s_and_a_fifth_is_a_refusal(chat: Any) -> None:
    chat.answers["evaluate", "get"] = [{"status": 429}]
    assert delete(chat) == {"ok": False, "note": "pre-check HTTP 429"}
    assert chat.events == [GET, *waited(15), *waited(30), *waited(45), *waited(60)]


def test_a_429_then_the_chat_goes_on(chat: Any) -> None:
    chat.answers["evaluate", "get"] = [{"status": 429}, {"status": 429}, LIVE, GONE]
    assert delete(chat) == {"ok": True, "how": "ui"}
    assert chat.events == [GET, *waited(15), *waited(30), *OPEN, *UI]


@pytest.mark.parametrize(("answers", "before"), [([], []), ([{"status": 429}], waited(15))])
def test_a_gate_that_raises_refuses_with_the_first_line(chat: Any, answers: list[object],
                                                        before: list[Event]) -> None:
    chat.answers["evaluate", "get"] = [*answers, RuntimeError("Target closed\nCall log: navigating")]
    assert delete(chat) == {"ok": False, "note": "pre-check failed: Target closed"}
    assert chat.events == [GET, *before]


# ---------------------------------------------------------------- opening the chat


def test_a_goto_that_raises_stops_with_the_first_line(chat: Any) -> None:
    chat.answers["evaluate", "get"] = [LIVE]
    chat.answers["goto", URL] = [RuntimeError("net::ERR_ABORTED\nat https://chatgpt.com")]
    assert delete(chat) == {"ok": False, "note": "goto failed: net::ERR_ABORTED"}
    assert chat.events == [GET, OPEN[0]]


def test_the_wait_after_the_goto_is_not_guarded(chat: Any) -> None:
    chat.answers["evaluate", "get"] = [LIVE]
    chat.answers["wait", 3000] = [RuntimeError("Target closed")]
    with pytest.raises(RuntimeError, match="Target closed"):
        delete(chat)
    assert chat.events == [GET, *OPEN]


# ---------------------------------------------------------------- the UI path


@pytest.mark.parametrize("title", ["b-roll: city", "B-ROLL", "social", "Social post: x", "b-roll-2"])
def test_the_ui_path_deletes_and_a_404_proves_it(chat: Any, title: str) -> None:
    chat.answers["evaluate", "get"] = [{"status": 200, "title": title}, GONE]
    assert delete(chat) == {"ok": True, "how": "ui"}
    assert chat.events == [GET, *OPEN, *UI]


def test_each_list_of_selectors_is_tried_in_order(chat: Any) -> None:
    missing(chat, OPTIONS[0], OPTIONS[1], DELETE[0], DELETE[1], CONFIRM[0])
    chat.answers["evaluate", "get"] = [LIVE, GONE]
    assert delete(chat) == {"ok": True, "how": "ui"}
    assert chat.events == [GET, *OPEN, *looked(OPTIONS[0]), *looked(OPTIONS[1]), *clicked(OPTIONS[2]),
                           *looked(DELETE[0]), *looked(DELETE[1]), *clicked(DELETE[2]), *looked(CONFIRM[0], 5000),
                           *clicked(CONFIRM[1], 5000), REDIRECT, GET]


@pytest.mark.parametrize(("action", "tried"), [("locator", 1), ("first", 2), ("click", 4)])
def test_any_error_on_a_selector_moves_to_the_next(chat: Any, action: str, tried: int) -> None:
    chat.answers[action, OPTIONS[0]] = [RuntimeError("element is detached")]
    chat.answers["evaluate", "get"] = [LIVE, GONE]
    assert delete(chat) == {"ok": True, "how": "ui"}
    assert chat.events == [GET, *OPEN, *clicked(OPTIONS[0])[:tried], *clicked(OPTIONS[1]), *UI[4:]]


def test_no_options_menu_goes_to_the_api_with_no_escape(chat: Any) -> None:
    missing(chat, *OPTIONS)
    chat.answers["evaluate", "get"] = [LIVE, GONE]
    chat.answers["evaluate", "hide"] = [{"status": 200}]
    assert delete(chat) == {"ok": True, "how": "api"}
    assert chat.events == [GET, *OPEN, *NO_MENU, HIDE, GET]


@pytest.mark.parametrize(("absent", "ui"), [
    (DELETE, [*clicked(OPTIONS[0]), *looked(DELETE[0]), *looked(DELETE[1]), *looked(DELETE[2])]),
    (CONFIRM, [*clicked(OPTIONS[0]), *clicked(DELETE[0]), *looked(CONFIRM[0], 5000), *looked(CONFIRM[1], 5000)]),
])
def test_a_missing_delete_item_or_confirm_button_escapes_twice(chat: Any, absent: tuple[str, ...],
                                                               ui: list[Event]) -> None:
    missing(chat, *absent)
    chat.answers["evaluate", "get"] = [LIVE, GONE]
    chat.answers["evaluate", "hide"] = [{"status": 200}]
    assert delete(chat) == {"ok": True, "how": "api"}
    assert chat.events == [GET, *OPEN, *ui, *ESCAPES, HIDE, GET]


def test_no_redirect_escapes_twice_and_falls_to_the_api(chat: Any) -> None:
    chat.landings = [URL, "https://chatgpt.com/c/abc-1234"]
    chat.answers["evaluate", "get"] = [LIVE, GONE]
    chat.answers["evaluate", "hide"] = [{"status": 404}]
    assert delete(chat) == {"ok": True, "how": "api", "note": "was already deleted"}
    assert chat.events == [GET, *OPEN, *UI[:-2], ("wait_for_url", (False, False), {"timeout": 15000}), *ESCAPES,
                           HIDE]


def test_the_redirect_is_the_id_gone_from_the_url_as_text(chat: Any) -> None:
    chat.landings = [URL, Href(URL), f"https://chatgpt.com/c/{ID}4", Href("https://chatgpt.com/"), "never asked"]
    chat.answers["evaluate", "get"] = [LIVE, GONE]
    assert delete(chat) == {"ok": True, "how": "ui"}
    assert chat.events == [GET, *OPEN, *UI[:-2], ("wait_for_url", (False, False, False, True), {"timeout": 15000}),
                           GET]


@pytest.mark.parametrize("post", [LIVE, {"status": "404"}, {}, None, [1], "gone", RuntimeError("Target closed")])
def test_a_chat_still_there_after_the_redirect_escapes_and_falls_to_the_api(chat: Any, post: object) -> None:
    chat.answers["evaluate", "get"] = [LIVE, post, GONE]
    chat.answers["evaluate", "hide"] = [{"status": 200}]
    assert delete(chat) == {"ok": True, "how": "api"}
    assert chat.events == [GET, *OPEN, *UI, *ESCAPES, HIDE, GET]


def test_each_escape_press_is_tried_on_its_own(chat: Any) -> None:
    missing(chat, *DELETE)
    chat.answers["press", "Escape"] = [RuntimeError("Target closed")]
    chat.answers["evaluate", "get"] = [LIVE, GONE]
    chat.answers["evaluate", "hide"] = [{"status": 200}]
    assert delete(chat) == {"ok": True, "how": "api"}
    assert chat.events == [GET, *OPEN, *clicked(OPTIONS[0]), *looked(DELETE[0]), *looked(DELETE[1]),
                           *looked(DELETE[2]), *ESCAPES, HIDE, GET]


# ---------------------------------------------------------------- what no `except` catches

FULL: list[Event] = [GET, *OPEN, *UI, *ESCAPES, HIDE]  # the chat is still alive after the redirect: every kind of call


@pytest.mark.parametrize(("key", "answers", "seen"), [
    (("evaluate", "get"), [], 1), (("evaluate", "get"), [LIVE], 17), (("goto", URL), [], 2), (("wait", 3000), [], 3),
    (("locator", OPTIONS[0]), [], 4), (("wait_for", DELETE[0]), [], 10), (("click", CONFIRM[0]), [], 15),
    (("wait_for_url", (True,)), [], 16), (("press", "Escape"), [], 18), (("evaluate", "hide"), [], 20),
])
def test_a_keyboard_interrupt_is_never_swallowed(chat: Any, key: tuple[object, object], answers: list[object],
                                                 seen: int) -> None:
    chat.answers["evaluate", "get"] = [LIVE, LIVE, GONE]
    chat.answers[key] = [*answers, KeyboardInterrupt()]
    with pytest.raises(KeyboardInterrupt):
        delete(chat)
    assert chat.events == FULL[:seen]


@pytest.mark.parametrize(("key", "answers", "failed"), [
    (("evaluate", "get"), [], "pre-check failed"), (("goto", URL), [], "goto failed"),
    (("evaluate", "hide"), [], "ui + api both failed"), (("evaluate", "hide"), [{"status": 429}], "api retry failed"),
])
def test_an_error_with_no_message_is_noted_by_its_class_name(
        chat: Any, key: tuple[object, object], answers: list[object], failed: str) -> None:
    missing(chat, *OPTIONS)
    chat.answers["evaluate", "get"] = [LIVE]
    chat.answers[key] = [*answers, RuntimeError("")]
    assert delete(chat) == {"ok": False, "note": f"{failed}: RuntimeError"}
    assert chat.events[-1][:2] == key
