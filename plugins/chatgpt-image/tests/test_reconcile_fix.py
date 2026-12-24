"""Pins the repairs of reconcile_chats.run_reconcile (roadmap D3, order T16, ticket T8c), as delete_chats runs it with
--fix: after the machine line, each dead slot cleared, each orphan queued for deletion (only those of fix_ids, when it
is given), the drifted titles healed once, what was done counted and recorded, and what raises out of each. The page is
conftest's `chat` fake; chat_pool's calls are logged on their way to the real ones; chat_delete's two stand in, logged
as ("api_get_chat", id) and ("heal_titles", registry) and answered from `answers`."""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import chat_delete
import chat_pool
import reconcile_chats

Event = tuple[object, ...]
LIST = getattr(reconcile_chats, "_LIST_JS")
CREATED = "2026-01-02T03:04:05.678901+00:00"
REASON = "orphan adopted by reconcile (created 2026-01-02)"
APPLYING: Event = ("print", "\napplying --fix repairs...")
NOTHING: Event = ("print", "  nothing to repair")
HEALING: Event = ("print", "  healing drifted titles (provenance-backed only)...")
REPORT_ONLY: Event = ("print", "\n(report only — re-run with --fix to apply the safe repairs)")
# The registry: id-1 and id-2 are dead (not in the listing, 404), id-3 drifted.
DEAD = [{"purpose": "city", "url": "https://chatgpt.com/c/id-1", "title": "b-roll: city"},
        {"purpose": "sea", "url": "https://chatgpt.com/c/id-2"}]
DRIFTED = {"purpose": "sky", "url": "https://chatgpt.com/c/id-3", "title": "b-roll: sky"}
SHOWN = {"id": "id-3", "title": "Blue sky", "created": CREATED}
ORPHANS = [{"id": "id-4", "title": "B-Roll : pier at dawn", "created": CREATED},
           {"id": "id-5", "title": "Social notes", "created": CREATED}]  # gate-titled, with no purpose in the title
RUN = {"started": CREATED, "ended": CREATED, "purpose": "city"}
PERSONAL = {"id": "id-6", "title": "Notes", "created": CREATED}


@pytest.fixture
def page(chat: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    def stand_in(name: str) -> Callable[..., object]:
        def call(given: object, *args: object) -> object:
            assert given is chat
            return chat.act(name, *args)
        return call

    for name in ("api_get_chat", "heal_titles"):
        monkeypatch.setattr(chat_delete, name, stand_in(name))
    for name in ("mark_dead", "queue_orphan", "set_last_reconcile"):
        monkeypatch.setattr(chat_pool, name, chat.passing(name, getattr(chat_pool, name)))
    for cid in ("id-1", "id-2"):
        chat.answers["api_get_chat", cid] = [{"status": 404}]
    return chat


@pytest.fixture
def reg(tmp_path: Path, page: Any) -> Path:
    path = tmp_path / "reg.json"
    page.answers["heal_titles", path] = [{"healed": 1, "failed": 0}]
    return path


def account(page: Any, reg: Path, chats: list[Any], live: list[Any], **lists: object) -> None:
    reg.write_text(json.dumps({"chats": chats, "retired": [], **lists}), encoding="utf-8")
    page.answers["evaluate", LIST] = [{"items": live}, {}]


def after_report(page: Any) -> list[Event]:
    """What happens after the machine line."""
    lines = [i for i, e in enumerate(page.events) if str(e[1]).startswith("RECONCILE live=")]
    assert len(lines) == 1
    return page.events[lines[0] + 1:]


def cleared(purpose: str, reg: Path) -> list[Event]:
    return [("pool", "mark_dead", purpose, reg), ("print", f"  [chat-pool] retired dead {purpose} chat"),
            ("print", f"  cleared dead active slot: {purpose}")]


def adopted(cid: str, purpose: str, title: str, reg: Path) -> list[Event]:
    url = f"https://chatgpt.com/c/{cid}"
    return [("pool", "queue_orphan", url, purpose, title, REASON, reg),
            ("print", f"  [chat-pool] orphan queued for deletion ({REASON}): {url}")]


PIER = ("id-4", "pier", "B-Roll : pier at dawn")
NOTES = ("id-5", "orphan", "Social notes")


def recorded(result: object, reg: Path) -> Event:
    return ("pool", "set_last_reconcile", result, reg)


def fixed(dead: int = 0, orphans: int = 0, healed: object = 0) -> dict[str, object]:
    return {"cleared_dead": dead, "queued_orphans": orphans, "healed": healed}


def test_every_repair_in_its_order(page: Any, reg: Path) -> None:
    account(page, reg, [*DEAD, DRIFTED], [SHOWN, *ORPHANS, PERSONAL], runs=[RUN])
    result: Any = reconcile_chats.run_reconcile(page, reg, fix=True)
    assert after_report(page) == [
        APPLYING, *cleared("city", reg), *cleared("sea", reg), *adopted(*PIER, reg), *adopted(*NOTES, reg), HEALING,
        ("heal_titles", reg), recorded(result, reg)]
    summary = {"live": 4, "dead": 2, "drifted": 1, "orphans": 2, "review": 1, "queued": 0,
               "review_list": [{"id": "id-6", "title": "Notes", "created": CREATED[:19],
                                "why": "created during run city started 2026-01-02T03:04Z"}],
               "orphan_list": [{**o, "created": CREATED[:19]} for o in ORPHANS], "fixed": fixed(2, 2, 1)}
    assert json.dumps(result) == json.dumps(summary)
    dead = {"retired_at": "<now>", "reason": "dead: unreachable in the UI"}
    orphan = {"count": 0, "created_at": "<now>"}
    queued = {"adopted": True, "retired_at": "<now>", "reason": REASON}
    after = {"chats": [DRIFTED], "retired": [
        *[{**c, **dead} for c in DEAD],
        {"purpose": "pier", "url": "https://chatgpt.com/c/id-4", **orphan, "title": "B-Roll : pier at dawn", **queued},
        {"purpose": "orphan", "url": "https://chatgpt.com/c/id-5", **orphan, "title": "Social notes", **queued}],
        "runs": [RUN], "last_reconcile": {"at": "<now>", **summary}}
    assert reg.read_text(encoding="utf-8") == json.dumps(after, indent=2, ensure_ascii=False)


@pytest.mark.parametrize("live", [[], [PERSONAL]])
def test_nothing_to_repair(page: Any, reg: Path, live: list[Any]) -> None:
    """A chat on REVIEW is never touched: it is not a repair."""
    account(page, reg, [], live, runs=[RUN])
    result: Any = reconcile_chats.run_reconcile(page, reg, fix=True)
    assert (result["review"], result["fixed"]) == (len(live), fixed())
    assert after_report(page) == [APPLYING, NOTHING, recorded(result, reg)]


@pytest.mark.parametrize(("answer", "healed", "said"), [
    ({"healed": 2, "failed": 1}, 2, []), ({"healed": 0, "failed": 3}, 0, [NOTHING]), ({}, 0, [NOTHING]),
    ({"healed": None}, None, [NOTHING]),
])
def test_drifted_titles_are_healed_once_and_counted(page: Any, reg: Path, answer: object, healed: object,
                                                    said: list[Event]) -> None:
    account(page, reg, [DRIFTED, {**DRIFTED, "purpose": "sky-2"}], [SHOWN])
    page.answers["heal_titles", reg] = [answer]
    result: Any = reconcile_chats.run_reconcile(page, reg, fix=True)
    assert (result["drifted"], result["fixed"]) == (2, fixed(healed=healed))
    assert after_report(page) == [APPLYING, HEALING, ("heal_titles", reg), *said, recorded(result, reg)]


@pytest.mark.parametrize(("fix_ids", "taken"), [
    (None, [PIER, NOTES]), ({"id-4", "id-5"}, [PIER, NOTES]), ({"id-5"}, [NOTES]), (["id-4", "x"], [PIER]),
    (set[str](), []), ({"id-1"}, []),
])
def test_fix_ids_says_which_orphans_may_be_queued(page: Any, reg: Path, fix_ids: Any,
                                                  taken: list[tuple[str, str, str]]) -> None:
    account(page, reg, [], ORPHANS)
    result: Any = reconcile_chats.run_reconcile(page, reg, fix=True, fix_ids=fix_ids)
    assert (result["orphans"], result["fixed"]) == (2, fixed(orphans=len(taken)))
    assert after_report(page) == [APPLYING, *[e for one in taken for e in adopted(*one, reg)],
                                  *([] if taken else [NOTHING]), recorded(result, reg)]


def test_fix_ids_does_not_hold_back_the_other_repairs(page: Any, reg: Path) -> None:
    account(page, reg, [DEAD[0], DRIFTED], [SHOWN, *ORPHANS])
    result: Any = reconcile_chats.run_reconcile(page, reg, fix=True, fix_ids=())
    assert result["fixed"] == fixed(1, 0, 1)
    assert after_report(page) == [APPLYING, *cleared("city", reg), HEALING, ("heal_titles", reg),
                                  recorded(result, reg)]


@pytest.mark.parametrize(("answers", "count"), [([True, False], 1), ([False, None], 0), ([1, "yes"], 2)])
def test_an_orphan_counts_when_it_was_queued(page: Any, reg: Path, monkeypatch: pytest.MonkeyPatch,
                                             answers: list[object], count: int) -> None:
    def queue_orphan(*args: object) -> object:
        return page.act("queue_orphan", "?", *args)

    monkeypatch.setattr(chat_pool, "queue_orphan", queue_orphan)
    page.answers["queue_orphan", "?"] = answers
    account(page, reg, [], ORPHANS)
    result: Any = reconcile_chats.run_reconcile(page, reg, fix=True)
    assert result["fixed"] == fixed(orphans=count)
    assert after_report(page) == [
        APPLYING, *[("queue_orphan", "?", f"https://chatgpt.com/c/{cid}", purpose, title, REASON, reg)
                    for cid, purpose, title in (PIER, NOTES)], *([] if count else [NOTHING]), recorded(result, reg)]


def test_two_dead_entries_of_one_purpose_both_count(page: Any, reg: Path) -> None:
    """As it is: the first mark_dead retires both, the second finds none, and two are counted."""
    account(page, reg, [DEAD[0], {**DEAD[1], "purpose": "city"}], [])
    result: Any = reconcile_chats.run_reconcile(page, reg, fix=True)
    assert result["fixed"] == fixed(2)
    again = cleared("city", reg)
    assert after_report(page) == [APPLYING, *again, again[0], again[2], recorded(result, reg)]


def test_a_dead_entry_with_no_purpose_raises_before_its_repair(page: Any, reg: Path) -> None:
    """As it is: its DEAD line says ?, and the repair needs the purpose. The entries before it are cleared already."""
    account(page, reg, [DEAD[0], {"url": DEAD[1]["url"]}], ORPHANS)
    with pytest.raises(KeyError, match="purpose"):
        reconcile_chats.run_reconcile(page, reg, fix=True)
    assert ("print", f"DEAD    ?: {DEAD[1]['url']} (live 404)") in page.events
    assert after_report(page) == [APPLYING, *cleared("city", reg)]
    assert "last_reconcile" not in json.loads(reg.read_text(encoding="utf-8"))


@pytest.mark.parametrize(("name", "steps"), [("mark_dead", 1), ("queue_orphan", 4), ("heal_titles", 9)])
@pytest.mark.parametrize("error", [RuntimeError("Target closed"), KeyboardInterrupt()])
def test_a_repair_that_raises_ends_the_run_unrecorded(page: Any, reg: Path, monkeypatch: pytest.MonkeyPatch,
                                                      name: str, steps: int, error: BaseException) -> None:
    def raising(*_: object) -> None:
        raise error

    account(page, reg, [DEAD[0], DRIFTED], [SHOWN, *ORPHANS])
    monkeypatch.setattr(chat_delete if name == "heal_titles" else chat_pool, name, raising)
    with pytest.raises(type(error)):
        reconcile_chats.run_reconcile(page, reg, fix=True)
    whole = [APPLYING, *cleared("city", reg), *adopted(*PIER, reg), *adopted(*NOTES, reg), HEALING]
    assert after_report(page) == whole[:steps]
    assert "last_reconcile" not in json.loads(reg.read_text(encoding="utf-8"))


def test_a_heal_with_no_answer_raises(page: Any, reg: Path) -> None:
    account(page, reg, [DRIFTED], [SHOWN])
    page.answers["heal_titles", reg] = [None]
    with pytest.raises(AttributeError):
        reconcile_chats.run_reconcile(page, reg, fix=True)
    assert after_report(page) == [APPLYING, HEALING, ("heal_titles", reg)]


@pytest.mark.parametrize(("chats", "live", "offered"), [
    ([], [], False), ([], [PERSONAL], False), ([DEAD[0]], [], True), ([DRIFTED], [SHOWN], True), ([], ORPHANS, True),
])
def test_report_only_offers_the_repairs_when_there_is_one(page: Any, reg: Path, chats: list[Any], live: list[Any],
                                                          offered: bool) -> None:
    account(page, reg, chats, live, runs=[RUN])
    result: Any = reconcile_chats.run_reconcile(page, reg)
    assert "fixed" not in result
    assert after_report(page) == [*([REPORT_ONLY] if offered else []), recorded(result, reg)]


def test_the_purpose_pattern_is_looked_up_when_it_is_used(page: Any, reg: Path,
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reconcile_chats, "PURPOSE_RE", re.compile(r"Social (\w+)"))
    account(page, reg, [], ORPHANS)
    result: Any = reconcile_chats.run_reconcile(page, reg, fix=True)
    assert after_report(page) == [APPLYING, *adopted("id-4", "orphan", PIER[2], reg),
                                  *adopted("id-5", "notes", NOTES[2], reg), recorded(result, reg)]
