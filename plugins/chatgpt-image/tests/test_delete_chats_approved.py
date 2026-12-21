"""Pins delete_chats.approved_deletes (roadmap D3, order T16, ticket T8b), the only path that deletes a chat the
registry never recorded: the approved file read first, the stamp read once from the clock, then for each item its chat
id, the pre-check, the rename to a gated title with its three re-reads, the delete, its record (or the queue for the
next sweep), the 2.5 s pace after each delete tried, the lines printed, the tallies, the registry file afterwards, and
what raises out of it. The page is conftest's `chat` fake; chat_delete.delete_chat stands in, logged as
("delete_chat", url) and answered from answers["delete_chat", url], except where a test lets the real one run."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

import chat_delete
import chat_pool
import delete_chats

Event = tuple[object, ...]
ID = "abc-1234"
URL = f"https://chatgpt.com/c/{ID}"
GATED = "social: approved-delete 2026-12-21"
NOTES = "Mike's notes"
LIVE = {"status": 200, "title": NOTES}
SHOWN = {"status": 200, "title": "b-roll: anything"}  # a re-read that finds a gated title
NOW: Event = ("now", timezone.utc)
GET: Event = ("evaluate", "get", ID)
RENAME: Event = ("evaluate", "rename", {"cid": ID, "title": GATED})
REREADS: list[Event] = [("wait", 3000), GET, ("wait", 6000), GET, ("wait", 10000), GET]
REAL_DELETE = chat_delete.delete_chat


class Clock:
    """delete_chats.datetime with a fixed now, a millisecond before midnight UTC: each read is logged as ("now", tz)."""

    fromisoformat = staticmethod(datetime.fromisoformat)

    def __init__(self, events: list[Event]) -> None:
        self.events = events

    def now(self, tz: object = None) -> datetime:
        self.events.append(("now", tz))
        return datetime(2026, 12, 21, 23, 59, 59, 999000, tzinfo=timezone.utc)


def deleting(page: Any, url: str) -> object:
    return page.act("delete_chat", url)


@pytest.fixture
def page(chat: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    """conftest's chat page, with the clock, record_manual_delete and queue_orphan logged on their way to the real
    ones, and delete_chat standing in (by default, a delete that worked)."""
    monkeypatch.setattr(delete_chats, "datetime", Clock(chat.events))
    for name in ("record_manual_delete", "queue_orphan"):
        monkeypatch.setattr(chat_pool, name, chat.passing(name, getattr(chat_pool, name)))
    monkeypatch.setattr(chat_delete, "delete_chat", deleting)
    chat.answers["delete_chat", URL] = [{"ok": True, "how": "api"}]
    return chat


@pytest.fixture
def reg(tmp_path: Path) -> Path:
    path = tmp_path / "reg.json"
    path.write_text(json.dumps({"chats": [], "retired": []}), encoding="utf-8")
    return path


def approved(tmp_path: Path, content: object) -> str:
    path = tmp_path / "approved.json"
    path.write_text(json.dumps(content), encoding="utf-8")
    return str(path)


def run(page: Any, tmp_path: Path, content: object, reg: Path | None) -> object:
    return delete_chats.approved_deletes(page, approved(tmp_path, content), reg)


def head(tmp_path: Path, n: int) -> Event:
    return ("print", f"\n[approved] {n} chat(s) approved by Mike ({tmp_path / 'approved.json'})")


def done(ok: int, fail: int) -> Event:
    return ("print", f"[approved] done: {ok} deleted, {fail} failed/skipped")


def deleted(reg: Path | None, title: str = NOTES, how: str = "api", url: str = URL) -> list[Event]:
    return [("delete_chat", url), ("pool", "record_manual_delete", url, title, reg),
            ("print", f"  deleted ({how}) \"{title}\": {url}"), ("wait", 2500)]


@pytest.mark.parametrize("content", [{"approved": []}, {"approved": None}, {}, {"other": [URL]}, [], None])
def test_nothing_approved(page: Any, tmp_path: Path, reg: Path, content: object) -> None:
    assert run(page, tmp_path, content, reg) == (0, 0)
    assert page.events == [NOW, head(tmp_path, 0), done(0, 0)]


def test_a_file_missing_or_not_json_raises_before_the_clock_is_read(page: Any, tmp_path: Path, reg: Path) -> None:
    with pytest.raises(FileNotFoundError):
        delete_chats.approved_deletes(page, str(tmp_path / "none.json"), reg)
    (tmp_path / "bad.json").write_text("{", encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        delete_chats.approved_deletes(page, str(tmp_path / "bad.json"), reg)
    assert page.events == []


@pytest.mark.parametrize(("content", "kind"), [(5, "int"), ({"approved": 5}, "int"), ({"approved": True}, "bool")])
def test_a_list_with_no_length_raises_after_the_clock(page: Any, tmp_path: Path, reg: Path, content: object,
                                                     kind: str) -> None:
    with pytest.raises(TypeError, match=f"object of type '{kind}' has no len"):
        run(page, tmp_path, content, reg)
    assert page.events == [NOW]


def test_what_is_not_a_chat_is_skipped_with_no_wait(page: Any, tmp_path: Path, reg: Path) -> None:
    items = ["abc", "ABCDEFGH", None, "", "https://chatgpt.com/g/g-123", 5, "abcdefg", "abc_defgh", [1]]
    assert run(page, tmp_path, items, reg) == (0, 9)
    shown = ["abc", "ABCDEFGH", "None", "", "https://chatgpt.com/g/g-123", "5", "abcdefg", "abc_defgh", "[1]"]
    assert page.events == [NOW, head(tmp_path, 9), *[("print", f"  SKIP not a chat url/id: {s}") for s in shown],
                           done(0, 9)]


def test_a_string_is_a_list_of_its_characters(page: Any, tmp_path: Path, reg: Path) -> None:
    assert run(page, tmp_path, {"approved": "ab"}, reg) == (0, 2)
    assert page.events == [NOW, head(tmp_path, 2), ("print", "  SKIP not a chat url/id: a"),
                           ("print", "  SKIP not a chat url/id: b"), done(0, 2)]


def test_each_form_of_chat_id(page: Any, tmp_path: Path, reg: Path) -> None:
    items = [URL, "https://chatgpt.com/c/ABC-99?x=1", "abcdef12", 12345678, "https://chatgpt.com/g/g-p-1/c/def-5678",
             {"url": URL}, "abc-1234-"]
    ids = [ID, "ABC-99", "abcdef12", "12345678", "def-5678", ID, "abc-1234-"]
    page.answers["evaluate", "get"] = [{"status": 404}]
    assert run(page, tmp_path, {"approved": items}, reg) == (7, 0)
    gone = [e for cid in ids for e in [("evaluate", "get", cid), ("print", f"  already gone: https://chatgpt.com/c/{cid}")]]
    assert page.events == [NOW, head(tmp_path, 7), *gone, done(7, 0)]


@pytest.mark.parametrize(("answer", "shown"), [
    ({"status": 500}, "500 "), ({"status": 0, "note": "no access token"}, "0 no access token"), ({}, "None "),
    ({"status": "200", "title": "b-roll: x"}, "200 "), ({"status": 403, "note": ""}, "403 "),
    (RuntimeError("Target closed\nCall log"), "0 Target closed"), ({"status": "404"}, "404 "),
])
def test_a_pre_check_that_is_not_200_fails_with_no_wait(page: Any, tmp_path: Path, reg: Path, answer: object,
                                                        shown: str) -> None:
    page.answers["evaluate", "get"] = [answer]
    assert run(page, tmp_path, [ID, ID], reg) == (0, 2)
    failed: Event = ("print", f"  FAILED pre-check HTTP {shown}: {URL}")
    assert page.events == [NOW, head(tmp_path, 2), GET, failed, GET, failed, done(0, 2)]


@pytest.mark.parametrize(("answer", "error"), [
    (None, AttributeError), ([], AttributeError), (RuntimeError(""), IndexError),
    (KeyboardInterrupt(), KeyboardInterrupt), ({"status": 200, "title": 5}, TypeError),
])
def test_what_raises_out_of_the_pre_check(page: Any, tmp_path: Path, reg: Path, answer: object,
                                          error: type[BaseException]) -> None:
    page.answers["evaluate", "get"] = [answer]
    with pytest.raises(error):
        run(page, tmp_path, [ID, ID], reg)
    assert page.events == [NOW, head(tmp_path, 2), GET]


def test_the_pre_check_waits_out_429s(page: Any, tmp_path: Path, reg: Path) -> None:
    page.answers["evaluate", "get"] = [{"status": 429}, {"status": 200, "title": "b-roll: city"}]
    assert run(page, tmp_path, [URL], reg) == (1, 0)
    assert page.events == [NOW, head(tmp_path, 1), GET, ("print", "   backend API 429 (rate limit) — waiting 15s"),
                           ("wait", 15000), GET, *deleted(reg, "b-roll: city"), done(1, 0)]


def test_a_gated_title_is_deleted_at_once_and_recorded_with_its_own_title(page: Any, tmp_path: Path,
                                                                          reg: Path) -> None:
    page.answers["evaluate", "get"] = [{"status": 200, "title": "SOCIAL: city"}]
    page.answers["delete_chat", URL] = [{"ok": True, "how": "ui", "note": "x"}]
    assert run(page, tmp_path, [URL], reg) == (1, 0)
    assert page.events == [NOW, head(tmp_path, 1), GET, *deleted(reg, "SOCIAL: city", "ui"), done(1, 0)]
    after = json.loads(reg.read_text(encoding="utf-8"))
    assert after == {"chats": [], "retired": [], "manual_deletes": [{"url": URL, "title": "SOCIAL: city",
                                                                     "at": "<now>"}]}


@pytest.mark.parametrize(("title", "recorded"), [(NOTES, NOTES), (None, ""), ("", ""), ("b-rolls", "b-rolls")])
def test_another_title_is_renamed_to_the_gated_one_first(page: Any, tmp_path: Path, reg: Path, title: object,
                                                         recorded: str) -> None:
    page.answers["evaluate", "get"] = [{"status": 200, "title": title}]
    page.answers["evaluate", "rename"] = [{"ok": True}]
    assert run(page, tmp_path, [URL], reg) == (1, 0)
    assert page.events == [NOW, head(tmp_path, 1), GET, RENAME, *deleted(reg, recorded), done(1, 0)]
    assert json.loads(reg.read_text(encoding="utf-8"))["manual_deletes"] == [{"url": URL, "title": recorded,
                                                                              "at": "<now>"}]


@pytest.mark.parametrize("found", [1, 2, 3])
def test_a_rename_that_did_not_stick_is_read_back_until_it_shows(page: Any, tmp_path: Path, reg: Path,
                                                                found: int) -> None:
    page.answers["evaluate", "get"] = [LIVE, *[LIVE, {"status": 404}][:found - 1], SHOWN, LIVE]
    page.answers["evaluate", "rename"] = [{"ok": False, "note": "rename did not stick"}]
    assert run(page, tmp_path, [URL], reg) == (1, 0)
    assert page.events == [NOW, head(tmp_path, 1), GET, RENAME, *REREADS[:2 * found], *deleted(reg), done(1, 0)]


@pytest.mark.parametrize(("answer", "note"), [
    ({"ok": False, "note": "PATCH HTTP 500"}, "PATCH HTTP 500"), ({"ok": False}, "None"), (None, "None"),
    ({}, "{}"), ([], "[]"), ("", ""), (0, "0"), ({"ok": 0, "note": "n"}, "n"),
    (RuntimeError("Target closed\nmore"), "Target closed"),
])
def test_a_rename_that_never_showed_leaves_the_chat_alive(page: Any, tmp_path: Path, reg: Path, answer: object,
                                                          note: str) -> None:
    page.answers["evaluate", "get"] = [LIVE, LIVE, {"status": 404}, {"status": "200", "title": GATED}, SHOWN]
    page.answers["evaluate", "rename"] = [answer]
    assert run(page, tmp_path, [URL, "x"], reg) == (0, 2)
    assert page.events == [NOW, head(tmp_path, 2), GET, RENAME, *REREADS,
                           ("print", f"  FAILED rename-before-delete ({note}): \"{NOTES}\" {URL} — left alive"),
                           ("print", "  SKIP not a chat url/id: x"), done(0, 2)]
    assert json.loads(reg.read_text(encoding="utf-8")) == {"chats": [], "retired": []}


@pytest.mark.parametrize(("key", "answers", "error", "rereads"), [
    (("evaluate", "rename"), [[1]], AttributeError, 0),
    (("evaluate", "rename"), [RuntimeError("")], IndexError, 0),
    (("evaluate", "rename"), [KeyboardInterrupt()], KeyboardInterrupt, 0),
    (("evaluate", "get"), [LIVE, None], AttributeError, 2),
    (("evaluate", "get"), [LIVE, []], AttributeError, 2),
    (("evaluate", "get"), [LIVE, LIVE, RuntimeError("Target closed")], RuntimeError, 4),
    (("evaluate", "get"), [LIVE, KeyboardInterrupt()], KeyboardInterrupt, 2),
    (("wait", 6000), [RuntimeError("Target closed")], RuntimeError, 3),
])
def test_what_raises_out_of_the_rename_or_its_re_reads(page: Any, tmp_path: Path, reg: Path, key: Event,
                                                       answers: list[object], error: type[BaseException],
                                                       rereads: int) -> None:
    """A raise there ends the whole run: no delete, no line, no next item."""
    page.answers["evaluate", "get"] = [LIVE]
    page.answers["evaluate", "rename"] = [{"ok": False}]
    page.answers[key] = answers
    with pytest.raises(error):
        run(page, tmp_path, [URL, URL], reg)
    assert page.events == [NOW, head(tmp_path, 2), GET, RENAME, *REREADS[:rereads]]


def test_a_re_read_waits_out_429s(page: Any, tmp_path: Path, reg: Path) -> None:
    page.answers["evaluate", "get"] = [LIVE, {"status": 429}, SHOWN]
    page.answers["evaluate", "rename"] = [None]
    assert run(page, tmp_path, [URL], reg) == (1, 0)
    assert page.events == [NOW, head(tmp_path, 1), GET, RENAME, ("wait", 3000), GET,
                           ("print", "   backend API 429 (rate limit) — waiting 15s"), ("wait", 15000), GET,
                           *deleted(reg), done(1, 0)]


@pytest.mark.parametrize(("title", "renamed"), [(NOTES, [RENAME]), ("b-roll: city", [])])
def test_a_delete_that_failed_is_queued_for_the_next_sweep(page: Any, tmp_path: Path, reg: Path, title: str,
                                                           renamed: list[Event]) -> None:
    page.answers["evaluate", "get"] = [{"status": 200, "title": title}]
    page.answers["evaluate", "rename"] = [{"ok": True}]
    page.answers["delete_chat", URL] = [{"ok": False, "note": "pre-check HTTP 500"}]
    reason = "approved by Mike 2026-12-21, delete failed once"
    assert run(page, tmp_path, [URL], reg) == (0, 1)
    assert page.events == [NOW, head(tmp_path, 1), GET, *renamed, ("delete_chat", URL),
                           ("pool", "queue_orphan", URL, "approved-delete", GATED, reason, reg),
                           ("print", f"  [chat-pool] orphan queued for deletion ({reason}): {URL}"),
                           ("print", f"  FAILED \"{title}\": {URL} - pre-check HTTP 500 (queued for the next sweep)"),
                           ("wait", 2500), done(0, 1)]
    assert json.loads(reg.read_text(encoding="utf-8"))["retired"] == [
        {"purpose": "approved-delete", "url": URL, "count": 0, "created_at": "<now>", "title": GATED, "adopted": True,
         "retired_at": "<now>", "reason": reason}]


def test_a_url_the_registry_knows_is_not_queued_again(page: Any, tmp_path: Path, reg: Path) -> None:
    reg.write_text(json.dumps({"chats": [{"url": URL}], "retired": []}), encoding="utf-8")
    page.answers["evaluate", "get"] = [{"status": 200, "title": "b-roll: city"}]
    page.answers["delete_chat", URL] = [{"ok": False}]
    assert run(page, tmp_path, [URL], reg) == (0, 1)
    assert page.events[-3:] == [("print", f"  FAILED \"b-roll: city\": {URL} - None (queued for the next sweep)"),
                                ("wait", 2500), done(0, 1)]
    assert json.loads(reg.read_text(encoding="utf-8")) == {"chats": [{"url": URL}], "retired": []}


@pytest.mark.parametrize(("key", "answers", "error", "steps"), [
    (("delete_chat", URL), [RuntimeError("Target closed")], RuntimeError, 1),
    (("delete_chat", URL), [None], AttributeError, 1),
    (("wait", 2500), [RuntimeError("Target closed")], RuntimeError, 4),
])
def test_what_raises_out_of_the_delete(page: Any, tmp_path: Path, reg: Path, key: Event, answers: list[object],
                                       error: type[BaseException], steps: int) -> None:
    page.answers["evaluate", "get"] = [LIVE]
    page.answers["evaluate", "rename"] = [{"ok": True}]
    page.answers[key] = answers
    with pytest.raises(error):
        run(page, tmp_path, [URL, URL], reg)
    assert page.events == [NOW, head(tmp_path, 2), GET, RENAME, *deleted(reg)[:steps]]


def test_the_tallies_and_the_waits_over_a_mixed_list(page: Any, tmp_path: Path, reg: Path) -> None:
    items = ["x", "gone0001", "fail0002", "stuck003", ID, "kept0004"]
    page.answers["evaluate", "get"] = [{"status": 404}, {"status": 500}, LIVE, LIVE, LIVE, LIVE, LIVE, LIVE]
    page.answers["evaluate", "rename"] = [{"ok": False, "note": "n"}, {"ok": True}]
    page.answers["delete_chat", "https://chatgpt.com/c/kept0004"] = [{"ok": False, "note": "no"}]
    assert run(page, tmp_path, items, reg) == (2, 4)
    stuck, kept = "https://chatgpt.com/c/stuck003", "https://chatgpt.com/c/kept0004"
    reason = "approved by Mike 2026-12-21, delete failed once"
    get_stuck: Event = ("evaluate", "get", "stuck003")
    assert page.events == [
        NOW, head(tmp_path, 6), ("print", "  SKIP not a chat url/id: x"), ("evaluate", "get", "gone0001"),
        ("print", "  already gone: https://chatgpt.com/c/gone0001"), ("evaluate", "get", "fail0002"),
        ("print", "  FAILED pre-check HTTP 500 : https://chatgpt.com/c/fail0002"), get_stuck,
        ("evaluate", "rename", {"cid": "stuck003", "title": GATED}), ("wait", 3000), get_stuck, ("wait", 6000),
        get_stuck, ("wait", 10000), get_stuck,
        ("print", f"  FAILED rename-before-delete (n): \"{NOTES}\" {stuck} — left alive"), GET, RENAME,
        *deleted(reg), ("evaluate", "get", "kept0004"), ("evaluate", "rename", {"cid": "kept0004", "title": GATED}),
        ("delete_chat", kept), ("pool", "queue_orphan", kept, "approved-delete", GATED, reason, reg),
        ("print", f"  [chat-pool] orphan queued for deletion ({reason}): {kept}"),
        ("print", f"  FAILED \"{NOTES}\": {kept} - no (queued for the next sweep)"), ("wait", 2500), done(2, 4)]


def test_the_real_delete_chat_runs_in_it(page: Any, tmp_path: Path, reg: Path,
                                         monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chat_delete, "delete_chat", REAL_DELETE)
    page.answers["evaluate", "get"] = [{"status": 200, "title": "b-roll: city"}, {"status": 404}]
    assert run(page, tmp_path, [URL], reg) == (1, 0)
    assert page.events == [NOW, head(tmp_path, 1), GET, GET, ("pool", "record_manual_delete", URL, "b-roll: city", reg),
                           ("print", f"  deleted (already-gone) \"b-roll: city\": {URL}"), ("wait", 2500), done(1, 0)]


def test_the_default_registry_is_chat_pools(page: Any, tmp_path: Path) -> None:
    chat_pool.REG.write_text(json.dumps({"chats": [], "retired": []}), encoding="utf-8")  # in tmp_path (conftest)
    page.answers["evaluate", "get"] = [{"status": 200, "title": "b-roll: city"}]
    path = approved(tmp_path, [URL])
    assert delete_chats.approved_deletes(page, path) == (1, 0)
    assert page.events == [NOW, head(tmp_path, 1), GET, *deleted(None, "b-roll: city"), done(1, 0)]
    after = json.loads(chat_pool.REG.read_text(encoding="utf-8"))
    assert after["manual_deletes"] == [{"url": URL, "title": "b-roll: city", "at": "<now>"}]
