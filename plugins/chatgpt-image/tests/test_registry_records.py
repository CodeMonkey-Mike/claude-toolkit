"""Pins the records chat_pool writes into the chat registry and reads back (roadmap D6, order T19): a chat with the
fields that were set, a run with whatever journal_end was given, the last reconcile; a file from before a field existed
still loads. The files are compared as text, so a field's place counts too."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import chat_pool as pool

NOW = "2026-12-25T10:00:00.000Z"
URL = "https://chatgpt.com/c/id-1"
OTHER = "https://chatgpt.com/c/id-2"


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pool, "now_iso_z", lambda: NOW)
    monkeypatch.setattr(pool, "_warned", set[str]())


@pytest.fixture
def reg(tmp_path: Path) -> Path:
    return tmp_path / "reg.json"


def write(reg: Path, content: object) -> str:
    text = json.dumps(content, indent=2, ensure_ascii=False)
    reg.write_text(text, encoding="utf-8", newline="\n")
    return text


def holds(reg: Path, content: object) -> bool:
    """The file is this content, field for field in this order."""
    return reg.read_text(encoding="utf-8") == json.dumps(content, indent=2, ensure_ascii=False)


@pytest.mark.parametrize(("more", "written"), [
    ({}, {}), ({"batch": "b1"}, {"batch": "b1"}), ({"batch": "", "title": None}, {}),
    ({"title": "social: x", "batch": "b1"}, {"batch": "b1", "title": "social: x"})])
def test_a_new_chat_has_the_fields_that_were_given(reg: Path, more: dict[str, Any], written: dict[str, object]) -> None:
    pool.register_new_chat("x", URL, reg_path=reg, **more)
    chat = {"purpose": "x", "url": URL, "count": 0, "created_at": NOW, **written}
    assert holds(reg, {"cap": 25, "chats": [chat], "retired": []})
    pool.register_new_chat("x", OTHER, reg_path=reg)
    assert holds(reg, {"cap": 25, "chats": [{"purpose": "x", "url": OTHER, "count": 0, "created_at": NOW}],
                       "retired": [{**chat, "retired_at": NOW, "reason": "rotated: replaced by a fresh chat"}]})


def test_an_adopted_orphan_goes_straight_to_the_retired(reg: Path) -> None:
    assert pool.queue_orphan(URL, "x", "social: x", "found", reg)
    assert not pool.queue_orphan(URL, "x", "social: x", "found", reg)  # known by now
    assert holds(reg, {"cap": 25, "chats": [], "retired": [
        {"purpose": "x", "url": URL, "count": 0, "created_at": NOW, "title": "social: x", "adopted": True,
         "retired_at": NOW, "reason": "found"}]})


def test_a_chat_with_only_a_purpose_and_a_url_is_an_active_chat(reg: Path) -> None:
    text = write(reg, {"chats": [{"purpose": "x", "url": URL}]})
    assert (pool.get_active_url("x", reg), pool.count_for("x", reg), pool.count_for_url(URL, reg), pool.cap(reg)) == (
        URL, 0, 0, 25)
    assert pool.get_retired(reg) == [] and pool.run_windows(reg) == []
    assert reg.read_text(encoding="utf-8") == text  # looking writes nothing
    pool.record_image("x", reg)
    assert holds(reg, {"chats": [{"purpose": "x", "url": URL, "count": 1}], "retired": []})


@pytest.mark.parametrize("text", ["", "{", "[]", "5", "null", '"chats"'])
def test_a_registry_that_cannot_be_read_is_an_empty_one_and_that_is_said(reg: Path, text: str,
                                                                         capsys: pytest.CaptureFixture[str]) -> None:
    reg.write_text(text, encoding="utf-8")
    assert pool.load(reg) == {"cap": 25, "chats": [], "retired": []}
    assert capsys.readouterr().out.startswith(f"  [chat-pool] WARNING: could not read the chat registry {reg} (")


RUN = {"id": f"{NOW}|x", "purpose": "x", "batch": None, "started": NOW, "ended": None}


def test_a_run_is_journaled_from_its_start(reg: Path) -> None:
    write(reg, {"chats": [], "retired": []})
    assert pool.journal_start("x", reg_path=reg) == RUN["id"]
    assert holds(reg, {"chats": [], "retired": [], "runs": [RUN]})
    assert pool.run_windows(reg) == [(NOW, None, RUN)]


@pytest.mark.parametrize(("given", "written"), [
    ({}, {}), ({"ok": 2, "fail": 0, "born": URL}, {"ok": 2, "fail": 0, "born": URL}),
    ({"ok": 0, "fail": 1, "born": None}, {"ok": 0, "fail": 1}),
    ({"note": ["any", {"n": 1}], "ok": "", "why": None, "again": False},
     {"note": ["any", {"n": 1}], "ok": "", "again": False}),
    ({"purpose": "y", "ended": "never"}, {"purpose": "y", "ended": "never"})])
def test_a_run_ends_with_whatever_it_was_given(reg: Path, given: dict[str, Any], written: dict[str, object]) -> None:
    other = {"id": "other", "started": "2026-12-24T10:00:00.000Z"}
    write(reg, {"chats": [], "retired": [], "runs": [other, RUN, RUN]})
    pool.journal_end(RUN["id"], reg, **given)
    ended = {**RUN, "ended": NOW, **written}
    assert holds(reg, {"chats": [], "retired": [], "runs": [other, ended, RUN]})  # the first with its id
    assert pool.run_windows(reg)[1] == (NOW, ended["ended"], ended)


@pytest.mark.parametrize("rid", [None, "", "unknown"])
def test_a_run_nobody_started_ends_nothing(reg: Path, rid: str | None) -> None:
    text = write(reg, {"chats": [], "retired": [], "runs": [{"purpose": "x"}]})
    pool.journal_end(rid, reg, ok=1)
    assert reg.read_text(encoding="utf-8") == text
    assert pool.run_windows(reg) == []  # a run without a start is no window


@pytest.mark.parametrize(("runs", "error", "message"), [
    (None, TypeError, "'NoneType' object is not iterable"), (5, TypeError, "'int' object is not iterable"),
    (["x"], AttributeError, "'str' object has no attribute 'get'"),
    ([None], AttributeError, "'NoneType' object has no attribute 'get'")])
def test_a_journal_of_the_wrong_shape_raises(reg: Path, runs: object, error: type[Exception], message: str) -> None:
    text = write(reg, {"chats": [], "retired": [], "runs": runs})
    with pytest.raises(error, match=message):
        pool.journal_end("x", reg, ok=1)
    assert reg.read_text(encoding="utf-8") == text


def test_the_last_reconcile_is_the_summary_with_its_time_first(reg: Path) -> None:
    summary: Any = {"live": 3, "dead": 0, "review_list": [{"id": "a"}], "fixed": {"healed": 1}}
    write(reg, {"chats": [], "retired": [], "last_reconcile": {"at": "old", "gone": 1}})
    pool.set_last_reconcile(summary, reg)
    assert holds(reg, {"chats": [], "retired": [], "last_reconcile": {"at": NOW, **summary}})


CHAT = {"purpose": "x", "url": URL, "count": 2, "created_at": "2026-12-01T00:00:00.000Z", "title": "social: x",
        "retired_at": "2026-12-02T00:00:00.000Z", "reason": "rotated"}
HEALED = {"retired_at": NOW, "reason": "requeued: live title healed back to the gated title"}


def test_a_gated_chat_moves_aside_and_comes_back_without_its_gate_fields(reg: Path) -> None:
    write(reg, {"chats": [], "retired": [CHAT, {"url": OTHER}]})
    pool.record_gate_skip(pool.get_retired(reg)[0], "TITLE GATE: no", reg)
    skipped = {**CHAT, "gate_skipped_at": NOW, "gate_note": "TITLE GATE: no"}
    assert holds(reg, {"chats": [], "retired": [{"url": OTHER}], "title_gate_skipped": [skipped]})
    assert pool.requeue_gate_skipped(URL, reg)
    assert holds(reg, {"chats": [], "retired": [{"url": OTHER}, {**CHAT, **HEALED}], "title_gate_skipped": []})


@pytest.mark.parametrize(("skipped", "back"), [
    ({"url": URL}, {"url": URL}), ({"gate_note": None, "url": URL, "x": [1]}, {"url": URL, "x": [1]}),
    ({"gate_skipped_at": "t", "reason": "r", "url": URL}, {"reason": "r", "url": URL})])
def test_a_requeued_chat_keeps_its_other_fields_in_their_order(reg: Path, skipped: object,
                                                               back: dict[str, object]) -> None:
    write(reg, {"title_gate_skipped": [{"url": OTHER, "gate_note": "n"}, skipped, {"url": URL, "again": 1}]})
    assert pool.requeue_gate_skipped(URL, reg)
    assert holds(reg, {"title_gate_skipped": [{"url": OTHER, "gate_note": "n"}], "chats": [],
                       "retired": [{**back, **HEALED}]})


def test_a_requeued_chat_that_is_on_the_queue_is_not_put_there_twice(reg: Path) -> None:
    write(reg, {"chats": [], "retired": [{"url": URL}], "title_gate_skipped": [CHAT]})
    assert pool.requeue_gate_skipped(URL, reg)
    assert holds(reg, {"chats": [], "retired": [{"url": URL}], "title_gate_skipped": []})


def test_a_chat_that_was_not_skipped_is_not_requeued(reg: Path) -> None:
    for content in ({"chats": [], "retired": [CHAT]},
                    {"chats": [], "retired": [], "title_gate_skipped": [{"purpose": "x"}]}):
        text = write(reg, content)
        assert not pool.requeue_gate_skipped(URL, reg)
        assert reg.read_text(encoding="utf-8") == text


@pytest.mark.parametrize(("skipped", "error", "message"), [
    (None, TypeError, "'NoneType' object is not iterable"),
    (["x"], AttributeError, "'str' object has no attribute 'get'"),
    ([None], AttributeError, "'NoneType' object has no attribute 'get'")])
def test_skipped_chats_of_the_wrong_shape_raise(reg: Path, skipped: object, error: type[Exception],
                                                message: str) -> None:
    text = write(reg, {"chats": [], "retired": [], "title_gate_skipped": skipped})
    with pytest.raises(error, match=message):
        pool.requeue_gate_skipped(URL, reg)
    assert reg.read_text(encoding="utf-8") == text
