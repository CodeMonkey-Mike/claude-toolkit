"""Four more pins on chat_delete (roadmap D3, order T16, ticket T8b), on what the T8a tasting found open after the
split: heal_titles judges each entry just before its own turn, a KeyboardInterrupt from the verifying GET or from a
PATCH retry comes out of delete_chat, and the PATCH's 429 loop reads RATE_LIMIT_WAITS_MS only after the first PATCH
has answered. The page is conftest's `chat` fake."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import chat_delete

Event = tuple[object, ...]
TITLE = "b-roll: city"
ID = "abc-123"
URL = f"https://chatgpt.com/c/{ID}"
LIVE = {"status": 200, "title": TITLE}
GET: Event = ("evaluate", "get", ID)
HIDE: Event = ("evaluate", "hide", ID)
OPTIONS = ('[data-testid="conversation-options-button"]', 'button[aria-label="Open conversation options"]',
           'button[aria-label*="conversation options" i]')
UNTIL_THE_API: list[Event] = [
    GET, ("goto", URL, {"wait_until": "domcontentloaded", "timeout": 30000}), ("wait", 3000),
    *[e for sel in OPTIONS for e in [("locator", sel), ("first", sel),
                                     ("wait_for", sel, {"state": "visible", "timeout": 3000})]]]


def to_api(chat: Any, *hides: object, gets: tuple[object, ...] = ({"status": 404},)) -> None:
    """The gate lets the chat go, the options button is not there, the PATCH answers `hides` and the GETs after the
    gate's answer `gets`."""
    chat.answers["evaluate", "get"] = [LIVE, *gets]
    chat.answers["evaluate", "hide"] = list(hides)
    for sel in OPTIONS:
        chat.answers["wait_for", sel] = [TimeoutError("Timeout 3000ms exceeded.")]


def patched_again(seconds: int) -> list[Event]:
    return [("print", f"   backend API 429 on delete (rate limit) — waiting {seconds}s"), ("wait", seconds * 1000),
            HIDE]


def test_heal_titles_judges_each_entry_just_before_its_turn(chat: Any, tmp_path: Path) -> None:
    """The first entry is read, renamed and requeued before the second's title (a number) raises."""
    first = {"url": "https://chatgpt.com/c/id-1", "title": TITLE, "purpose": "p1"}
    second = {"url": "https://chatgpt.com/c/id-2", "title": 5, "purpose": "p2"}
    path = tmp_path / "reg.json"
    path.write_text(json.dumps({"title_gate_skipped": [first, second]}), encoding="utf-8")
    chat.answers["evaluate", "get"] = [{"status": 200, "title": "New chat"}]
    chat.answers["evaluate", "rename"] = [{"ok": True}]
    with pytest.raises(TypeError, match="expected string or bytes-like object, got 'int'"):
        chat_delete.heal_titles(chat, path)
    assert chat.events == [("pool", "status", path), ("evaluate", "get", "id-1"),
                           ("evaluate", "rename", {"cid": "id-1", "title": TITLE}),
                           ("print", f"  [heal] gate-skipped p1: live title 'New chat' -> {TITLE!r}"),
                           ("pool", "requeue_gate_skipped", first["url"], path),
                           ("print", "         requeued for deletion (was title_gate_skipped)")]
    after = json.loads(path.read_text(encoding="utf-8"))
    assert after["title_gate_skipped"] == [second]
    assert after["retired"] == [{**first, "retired_at": "<now>",
                                 "reason": "requeued: live title healed back to the gated title"}]


def test_a_keyboard_interrupt_from_the_verifying_get_comes_out(chat: Any) -> None:
    to_api(chat, {"status": 200}, gets=(KeyboardInterrupt("stop"),))
    with pytest.raises(KeyboardInterrupt):
        chat_delete.delete_chat(chat, URL)
    assert chat.events == [*UNTIL_THE_API, HIDE, GET]


def test_a_keyboard_interrupt_from_a_patch_retry_comes_out(chat: Any) -> None:
    to_api(chat, {"status": 429}, KeyboardInterrupt("stop"))
    with pytest.raises(KeyboardInterrupt):
        chat_delete.delete_chat(chat, URL)
    assert chat.events == [*UNTIL_THE_API, HIDE, *patched_again(15)]


def test_the_patch_backoff_reads_its_waits_after_the_first_patch(chat: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def first_patch() -> dict[str, int]:
        monkeypatch.setattr(chat_delete, "RATE_LIMIT_WAITS_MS", (2000, 4000))
        return {"status": 429}

    to_api(chat, first_patch, {"status": 429})
    assert chat_delete.delete_chat(chat, URL) == {
        "ok": False, "note": "delete failed (ui selectors missed; api status 429)"}
    assert chat.events == [*UNTIL_THE_API, HIDE, *patched_again(2), *patched_again(4)]
