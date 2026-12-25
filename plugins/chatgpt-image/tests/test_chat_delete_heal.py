"""Pins what chat_delete.heal_titles does (roadmap D3, order T16, ticket T8a): which registry entries it may touch
(a recorded title that passes the gate, and a /c/ url), the live GET with no backoff, the rename back, the lines it
prints, the requeue of a healed gate-skipped chat, the tallies, and the stop at the first 429. For each registry and
each answer the page gives: every call on the page and into chat_pool in order, each line printed, the result or the
exception, and the registry file afterwards. The registry is a file in the test's temp folder; the page is
conftest's `chat` fake."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import chat_delete
import chat_pool

Event = tuple[object, ...]
TITLE = "b-roll: city"
DRIFTED = {"status": 200, "title": "New chat"}  # ChatGPT's auto-title wrote over ours
RENAMED = {"ok": True}


def entry(n: int, title: object = TITLE, **more: object) -> dict[str, object]:
    return {"url": f"https://chatgpt.com/c/id-{n}", "title": title, "purpose": f"p{n}", **more}


def registry(tmp_path: Path, **groups: object) -> Path:
    path = tmp_path / "reg.json"
    path.write_text(json.dumps(groups), encoding="utf-8")
    return path


def get(n: int) -> Event:
    return ("evaluate", "get", f"id-{n}")


def rename(n: int, title: str = TITLE) -> Event:
    return ("evaluate", "rename", {"cid": f"id-{n}", "title": title})


def healed(tag: str, n: int, live: str = "'New chat'", title: str = TITLE) -> Event:
    return ("print", f"  [heal] {tag} p{n}: live title {live} -> {title!r}")


def heal(chat: Any, path: Path | None) -> object:
    return chat_delete.heal_titles(chat, path)


def test_an_empty_or_missing_registry_heals_nothing(chat: Any, tmp_path: Path) -> None:
    for path in (registry(tmp_path), tmp_path / "none.json"):
        assert heal(chat, path) == {"healed": 0, "failed": 0}
    assert chat.events == [("pool", "status", tmp_path / "reg.json"), ("pool", "status", tmp_path / "none.json")]


def test_an_entry_without_provenance_or_a_chat_url_is_never_touched(chat: Any, tmp_path: Path) -> None:
    path = registry(tmp_path, chats=[entry(1, title=None), entry(2, title=""), entry(3, title="New chat"),
                                     {"url": "https://chatgpt.com/c/id-4"}, entry(5, title="Social", url=None),
                                     entry(6, url="https://chatgpt.com/g/g-6"), {"title": TITLE}, entry(7, title=0)])
    assert heal(chat, path) == {"healed": 0, "failed": 0}
    assert chat.events == [("pool", "status", path)]


@pytest.mark.parametrize(("bad", "error", "message"), [
    (entry(1, title=5), TypeError, "expected string or bytes-like object"),
    ("https://chatgpt.com/c/id-1", AttributeError, "'str' object has no attribute 'get'"),
])
def test_an_entry_that_is_not_a_chat_raises_out_of_it(chat: Any, tmp_path: Path, bad: object,
                                                      error: type[Exception], message: str) -> None:
    path = registry(tmp_path, chats=[bad, entry(2)])
    with pytest.raises(error, match=message):
        heal(chat, path)
    assert chat.events == [("pool", "status", path)]


def test_each_group_in_turn_and_a_drifted_title_is_renamed_back(chat: Any, tmp_path: Path) -> None:
    path = registry(tmp_path, chats=[entry(1)], retired=[entry(2, title="Social: post")],
                    title_gate_skipped=[entry(3, gate_skipped_at="t", gate_note="n")])
    chat.answers["evaluate", "get"] = [DRIFTED, {"status": 200, "title": None}, {"status": 200}]
    chat.answers["evaluate", "rename"] = [RENAMED]
    assert heal(chat, path) == {"healed": 3, "failed": 0}
    url = "https://chatgpt.com/c/id-3"
    assert chat.events == [("pool", "status", path),
                           get(1), rename(1), healed("active", 1),
                           get(2), rename(2, "Social: post"), healed("retired", 2, "''", "Social: post"),
                           get(3), rename(3), healed("gate-skipped", 3, "''"),
                           ("pool", "requeue_gate_skipped", url, path),
                           ("print", "         requeued for deletion (was title_gate_skipped)")]
    after = json.loads(path.read_text(encoding="utf-8"))
    assert after["title_gate_skipped"] == []
    assert after["retired"] == [entry(2, title="Social: post"),
                                {**entry(3), "retired_at": "<now>",
                                 "reason": "requeued: live title healed back to the gated title"}]


def test_the_loop_walks_the_registry_as_read_at_the_start(chat: Any, tmp_path: Path) -> None:
    """The requeue rewrites the file; the loop goes on through what it read, and reads it once."""
    first, again = entry(1), entry(1, purpose="again")
    path = registry(tmp_path, chats=None, title_gate_skipped=[first, again])
    chat.answers["evaluate", "get"] = [DRIFTED]
    chat.answers["evaluate", "rename"] = [RENAMED]
    assert heal(chat, path) == {"healed": 2, "failed": 0}
    url = "https://chatgpt.com/c/id-1"
    assert chat.events == [("pool", "status", path),
                           get(1), rename(1), healed("gate-skipped", 1), ("pool", "requeue_gate_skipped", url, path),
                           ("print", "         requeued for deletion (was title_gate_skipped)"),
                           get(1), rename(1), ("print", f"  [heal] gate-skipped again: live title 'New chat' -> "
                                                        f"{TITLE!r}"), ("pool", "requeue_gate_skipped", url, path)]


@pytest.mark.parametrize("live", [
    {"status": 200, "title": TITLE}, {"status": 200, "title": "SOCIAL x"}, {"status": 404}, {"status": 500},
    {"status": "200", "title": "New chat"}, {"status": 0, "note": "no access token"}, {}, None, [], "",
    RuntimeError("Target closed"),
])
def test_a_live_answer_with_nothing_to_heal_skips_the_entry(chat: Any, tmp_path: Path, live: object) -> None:
    path = registry(tmp_path, chats=[entry(1), entry(2)], title_gate_skipped=[entry(3)])
    chat.answers["evaluate", "get"] = [live]
    assert heal(chat, path) == {"healed": 0, "failed": 0}
    assert chat.events == [("pool", "status", path), get(1), get(2), get(3)]


def test_a_429_stops_at_once_with_what_was_done(chat: Any, tmp_path: Path) -> None:
    path = registry(tmp_path, chats=[entry(1), entry(2), entry(3), entry(4)])
    chat.answers["evaluate", "get"] = [DRIFTED, DRIFTED, {"status": 429}, DRIFTED]
    chat.answers["evaluate", "rename"] = [RENAMED, {"ok": False, "note": "rename did not stick"}]
    assert heal(chat, path) == {"healed": 1, "failed": 1, "deferred": True}
    assert chat.events == [("pool", "status", path), get(1), rename(1), healed("active", 1), get(2), rename(2),
                           ("print", "  [heal] FAILED active p2: https://chatgpt.com/c/id-2 - rename did not stick"),
                           get(3),
                           ("print", "  [heal] backend API 429: healing deferred to the next sweep (healed 1 so far)")]


@pytest.mark.parametrize(("answer", "shown"), [
    ({"ok": False, "note": "PATCH HTTP 500"}, "PATCH HTTP 500"), ({"ok": False}, "None"), (None, "None"),
    ({}, "{}"), ([], "[]"), ({"ok": 0, "note": "no access token"}, "no access token"),
    (RuntimeError("Target closed\nCall log"), "Target closed"),
])
def test_a_rename_that_fails_is_said_and_counted_and_never_requeued(chat: Any, tmp_path: Path, answer: object,
                                                                   shown: str) -> None:
    path = registry(tmp_path, title_gate_skipped=[entry(1, purpose="x")])
    chat.answers["evaluate", "get"] = [DRIFTED]
    chat.answers["evaluate", "rename"] = [answer]
    assert heal(chat, path) == {"healed": 0, "failed": 1}
    assert chat.events == [("pool", "status", path), get(1), rename(1),
                           ("print", f"  [heal] FAILED gate-skipped x: https://chatgpt.com/c/id-1 - {shown}")]


def test_a_rename_error_with_no_message_is_said_by_its_class_name_and_the_next_is_tried(chat: Any,
                                                                                        tmp_path: Path) -> None:
    path = registry(tmp_path, chats=[entry(1), entry(2)])
    chat.answers["evaluate", "get"] = [DRIFTED]
    chat.answers["evaluate", "rename"] = [RuntimeError(""), RENAMED]
    assert heal(chat, path) == {"healed": 1, "failed": 1}
    assert chat.events == [("pool", "status", path), get(1), rename(1),
                           ("print", "  [heal] FAILED active p1: https://chatgpt.com/c/id-1 - RuntimeError"),
                           get(2), rename(2), healed("active", 2)]


def test_a_purpose_missing_is_a_question_mark(chat: Any, tmp_path: Path) -> None:
    path = registry(tmp_path, chats=[{"url": "https://chatgpt.com/c/id-1", "title": TITLE}],
                    retired=[{"url": "https://chatgpt.com/c/id-2", "title": TITLE}])
    chat.answers["evaluate", "get"] = [DRIFTED]
    chat.answers["evaluate", "rename"] = [RENAMED, {"ok": False, "note": "no access token"}]
    assert heal(chat, path) == {"healed": 1, "failed": 1}
    assert chat.events[-4:] == [("print", f"  [heal] active ?: live title 'New chat' -> {TITLE!r}"), get(2),
                                rename(2),
                                ("print", "  [heal] FAILED retired ?: https://chatgpt.com/c/id-2 - no access token")]


@pytest.mark.parametrize(("key", "answers", "error"), [
    (("evaluate", "rename"), [[1]], AttributeError),
    (("evaluate", "rename"), [KeyboardInterrupt()], KeyboardInterrupt),
    (("evaluate", "get"), [KeyboardInterrupt()], KeyboardInterrupt), (("evaluate", "get"), [[1]], AttributeError),
])
def test_what_raises_out_of_it(chat: Any, tmp_path: Path, key: tuple[object, object], answers: list[object],
                               error: type[BaseException]) -> None:
    path = registry(tmp_path, chats=[entry(1), entry(2)])
    chat.answers["evaluate", "get"] = [DRIFTED]
    chat.answers[key] = answers
    with pytest.raises(error):
        heal(chat, path)
    assert chat.events[-1][:2] == key


def test_the_default_registry_is_chat_pools(chat: Any) -> None:
    chat_pool.REG.write_text(json.dumps({"title_gate_skipped": [entry(1)]}), encoding="utf-8")
    chat.answers["evaluate", "get"] = [DRIFTED]
    chat.answers["evaluate", "rename"] = [RENAMED]
    assert heal(chat, None) == {"healed": 1, "failed": 0}
    assert chat.events == [("pool", "status", None), get(1), rename(1), healed("gate-skipped", 1),
                           ("pool", "requeue_gate_skipped", "https://chatgpt.com/c/id-1", None),
                           ("print", "         requeued for deletion (was title_gate_skipped)")]
    assert json.loads(chat_pool.REG.read_text(encoding="utf-8"))["title_gate_skipped"] == []
