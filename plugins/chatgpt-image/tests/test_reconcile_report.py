"""Pins reconcile_chats.run_reconcile (roadmap D3, order T16, ticket T8c) without --fix: the registry read, the two
listings, the FATAL path, each active entry against the live account (DEAD, DRIFTED), each live chat no list knows
(ORPHAN, REVIEW), every line in its order and on its stream, the summary returned and recorded, and where a malformed
input raises. The review file is test_reconcile_review_file.py's, the repairs test_reconcile_fix.py's. The page is
conftest's `chat` fake; chat_pool's calls are logged on their way to the real ones; chat_delete.api_get_chat stands in,
logged as ("api_get_chat", id) and answered from answers["api_get_chat", id]."""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

import chat_delete
import chat_pool
import reconcile_chats

Event = tuple[object, ...]
LIST = getattr(reconcile_chats, "_LIST_JS")
RUN = {"started": "2026-12-20T10:00:00.000Z", "ended": "2026-12-20T10:30:00.000Z", "purpose": "city", "batch": "B-1"}
OPEN_RUN = {"started": "2026-12-20T10:00:00.000Z", "ended": None}
IN_RUN = "2026-12-20T10:10:00.123456+00:00"
WHY = "created during run city/B-1 started 2026-12-20T10:00Z"
BEFORE = "2026-01-02T03:04:05.678901+00:00"  # outside every run window
RECONCILED = "RECONCILED ✓ — no dead entries, no title drift, no orphans, nothing to review."
REPORT_ONLY = "\n(report only — re-run with --fix to apply the safe repairs)"
NONE_FOUND: dict[str, object] = {"live": 0, "dead": 0, "drifted": 0, "orphans": 0, "review": 0, "queued": 0,
                                 "review_list": [], "orphan_list": []}


def url(n: int) -> str:
    return f"https://chatgpt.com/c/id-{n}"


def entry(n: int, title: object = "b-roll: city") -> dict[str, object]:
    """A registry entry."""
    return {"purpose": f"p{n}", "url": url(n), "title": title}


def live(n: int, title: object = "b-roll: city", created: object = BEFORE) -> dict[str, object]:
    """A chat as the listing gives it."""
    return {"id": f"id-{n}", "title": title, "created": created, "updated": created, "archived": False}


def listing(page: Any, *visible: object, archived: object = ()) -> None:
    page.answers["evaluate", LIST] = [{"items": list(visible)}, {"items": archived}]


def registry(path: Path, **lists: object) -> Path:
    path.write_text(json.dumps({"chats": [], "retired": [], **lists}), encoding="utf-8")
    return path


@pytest.fixture
def page(chat: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    def api_get_chat(given: object, *args: object) -> object:
        assert given is chat
        return chat.act("api_get_chat", *args)

    monkeypatch.setattr(chat_delete, "api_get_chat", api_get_chat)
    for name in ("run_windows", "set_last_reconcile"):
        monkeypatch.setattr(chat_pool, name, chat.passing(name, getattr(chat_pool, name)))
    return chat


@pytest.fixture
def reg(tmp_path: Path) -> Path:
    return registry(tmp_path / "reg.json")


def printed(*lines: str) -> list[Event]:
    return [("print", line) for line in lines]


def opened(reg: Path | None, active: int = 0, retired: int = 0, skipped: int = 0, runs: int = 0,
           limit: int = 0) -> list[Event]:
    """The registry read and its line, then the two listings."""
    return [("pool", "status", reg),
            *printed(f"registry: {active} active · {retired} retired (delete-queued) · {skipped} gate-skipped · "
                     f"{runs} journaled run(s)"),
            ("evaluate", LIST, {"limit": limit, "archived": False}),
            ("evaluate", LIST, {"limit": limit, "archived": True})]


def listed(n: int, tail: str = "") -> Event:
    return ("print", f"live: {n} conversation(s) listed (visible + archived){tail}")


def found(reg: Path | None, *lines: str) -> list[Event]:
    """The run windows read, then the report: an empty line, and a line for each thing found."""
    return [("pool", "run_windows", reg), *printed("", *lines)]


def machine(live: int = 0, dead: int = 0, drifted: int = 0, orphans: int = 0, review: int = 0,
            queued: int = 0) -> Event:
    return ("print", f"RECONCILE live={live} dead={dead} drifted={drifted} orphans={orphans} review={review} "
                     f"queued={queued}")


def recorded(result: object, reg: Path | None) -> Event:
    return ("pool", "set_last_reconcile", result, reg)


def note(n: int) -> str:
    return (f"        ^ {n} unregistered chat(s) our automation may have created. NOT deleted: Mike approves per URL\n"
            "          (delete_chats.py --approved-file <json>, in the chatgpt-image plugin).")


def queued(n: int) -> str:
    return (f"QUEUED  {n} retired chat(s) awaiting the delete sweep (normal; the sweep runs at the end of every gen "
            "run and in cleanup)")


def test_a_reconciled_account(page: Any, reg: Path) -> None:
    registry(reg, chats=[entry(1)], runs=[RUN])
    listing(page, live(1), archived=[live(2, "Mike's notes")])
    result = reconcile_chats.run_reconcile(page, reg)
    assert result == {**NONE_FOUND, "live": 2}
    assert page.events == [*opened(reg, active=1, runs=1), listed(2), *found(reg, RECONCILED), machine(live=2),
                           recorded(result, reg)]
    assert page.events[-1][2] is result  # one object: what is recorded is what is returned


def test_an_empty_account_and_a_registry_with_no_lists(page: Any) -> None:
    chat_pool.REG.write_text('{"chats": null, "retired": null, "title_gate_skipped": null}', encoding="utf-8")
    listing(page, archived=None)
    result = reconcile_chats.run_reconcile(page)
    assert result == NONE_FOUND
    assert page.events == [*opened(None), listed(0), *found(None, RECONCILED), machine(), recorded(result, None)]


def test_everything_found_in_one_run(page: Any, reg: Path) -> None:
    lists: dict[str, object] = {"chats": [entry(1), entry(2, "b-roll: sky"), entry(3), {"purpose": "no url"}],
                                "retired": [entry(4)], "title_gate_skipped": [entry(5)], "runs": [RUN]}
    registry(reg, **lists)
    listing(page, live(2, "Blue sky"), live(3), live(4), live(5, "Renamed"), live(6, "social: sea"),
            live(8, "Old notes", "2026-12-20T10:05:00Z"), live(9, "New notes", IN_RUN), live(10, "Mike's notes"),
            archived=[live(7, "B-ROLL sea"), live(3)])
    page.answers["api_get_chat", "id-1"] = [{"status": 404}]
    result = reconcile_chats.run_reconcile(page, reg)
    expected = {"live": 9, "dead": 1, "drifted": 1, "orphans": 2, "review": 2, "queued": 1,
                "review_list": [{"id": "id-9", "title": "New notes", "created": "2026-12-20T10:10:00", "why": WHY},
                                {"id": "id-8", "title": "Old notes", "created": "2026-12-20T10:05:00", "why": WHY}],
                "orphan_list": [{"id": "id-6", "title": "social: sea", "created": "2026-01-02T03:04:05"},
                                {"id": "id-7", "title": "B-ROLL sea", "created": "2026-01-02T03:04:05"}]}
    assert result == expected
    assert page.events == [
        *opened(reg, 4, 1, 1, 1), listed(9), ("api_get_chat", "id-1"),
        *found(reg, f"DEAD    p1: {url(1)} (live 404)", "DRIFTED p2: recorded 'b-roll: sky' vs live 'Blue sky'",
               f"ORPHAN  live \"social: sea\" {url(6)} (created 2026-01-02)",
               f"ORPHAN  live \"B-ROLL sea\" {url(7)} (created 2026-01-02)",
               f"REVIEW  \"New notes\" {url(9)} (created 2026-12-20; {WHY})",
               f"REVIEW  \"Old notes\" {url(8)} (created 2026-12-20; {WHY})", note(2), queued(1)),
        machine(9, 1, 1, 2, 2, 1), *printed(REPORT_ONLY), recorded(result, reg)]
    after = {**lists, "last_reconcile": {"at": "<now>", **expected}}
    assert reg.read_text(encoding="utf-8") == json.dumps(after, indent=2, ensure_ascii=False)


@pytest.mark.parametrize(("answers", "error"), [
    ([{"error": "no access token"}, {"error": "HTTP 500", "items": []}], "no access token"),
    ([{"items": []}, {"error": "HTTP 429", "items": None}], "HTTP 429"),
])
def test_an_account_that_cannot_be_listed_is_fatal_and_not_recorded(page: Any, reg: Path, answers: list[object],
                                                                    error: str) -> None:
    registry(reg, chats=[entry(1)], retired=[entry(2)])
    before = reg.read_bytes()
    page.answers["evaluate", LIST] = answers
    assert reconcile_chats.run_reconcile(page, reg, fix=True) == {"error": error}
    line = f"FATAL: could not list conversations ({error}) — is the chatgpt profile signed in?"
    assert page.events == [*opened(reg, 1, 1), ("print", line, {"file": sys.stderr})]
    assert reg.read_bytes() == before


@pytest.mark.parametrize(("first", "second", "tail"), [
    ("HTTP 500", None, "HTTP 500"), (None, "HTTP 429", "HTTP 429"), ("HTTP 500", "HTTP 429", "HTTP 500; HTTP 429"),
])
def test_a_partial_read_is_said_and_goes_on(page: Any, reg: Path, first: object, second: object, tail: str) -> None:
    page.answers["evaluate", LIST] = [{"items": [live(1, "Notes")], "error": first}, {"error": second}]
    result = reconcile_chats.run_reconcile(page, reg, 5)
    assert page.events == [*opened(reg, limit=5), listed(1, f" — partial read: {tail}"), *found(reg, RECONCILED),
                           machine(live=1), recorded(result, reg)]


SKY = "DRIFTED p1: recorded 'b-roll: city' vs live 'Blue sky'"
EMPTY = "DRIFTED p1: recorded 'b-roll: city' vs live ''"


@pytest.mark.parametrize(("title", "shown", "line"), [
    ("b-roll: city", {"title": "b-roll: city"}, None), ("b-roll: city", {"title": "Blue sky"}, SKY),
    ("b-roll: city", {"title": "B-roll: city"}, "DRIFTED p1: recorded 'b-roll: city' vs live 'B-roll: city'"),
    ("b-roll: city", {"title": ""}, EMPTY), ("b-roll: city", {"title": None}, EMPTY), ("b-roll: city", {}, EMPTY),
    ("", {"title": "Blue sky"}, None), (None, {"title": "Blue sky"}, None),
    (5, {"title": "5"}, "DRIFTED p1: recorded 5 vs live '5'"),
])
def test_a_listed_entry_drifted_when_its_title_is_not_the_recorded_one(page: Any, reg: Path, title: object,
                                                                       shown: dict[str, object],
                                                                       line: str | None) -> None:
    registry(reg, chats=[entry(1, title)])
    listing(page, {"id": "id-1", "created": BEFORE, **shown})
    result: Any = reconcile_chats.run_reconcile(page, reg)
    assert page.events == [*opened(reg, 1), listed(1), *found(reg, line or RECONCILED),
                           machine(live=1, drifted=1 if line else 0), *printed(*[REPORT_ONLY] if line else []),
                           recorded(result, reg)]


@pytest.mark.parametrize(("answer", "line", "counts"), [
    ({"status": 404}, f"DEAD    p1: {url(1)} (live 404)", (1, 0)), ({"status": 200, "title": "Blue sky"}, SKY, (0, 1)),
    ({"status": 200, "title": "b-roll: city"}, None, (0, 0)), ({"status": 200, "title": None}, EMPTY, (0, 1)),
    ({"status": 200}, EMPTY, (0, 1)), ({"status": 500, "title": "Blue sky"}, None, (0, 0)),
    ({"status": 0, "note": "no access token"}, None, (0, 0)), ({}, None, (0, 0)), ({"status": "404"}, None, (0, 0)),
])
def test_an_entry_not_in_the_listing_is_asked_for_on_its_own(page: Any, reg: Path, answer: object, line: str | None,
                                                             counts: tuple[int, int]) -> None:
    registry(reg, chats=[entry(1)])
    listing(page)
    page.answers["api_get_chat", "id-1"] = [answer]
    result = reconcile_chats.run_reconcile(page, reg)
    assert page.events == [*opened(reg, 1), listed(0), ("api_get_chat", "id-1"), *found(reg, line or RECONCILED),
                           machine(0, *counts), *printed(*[REPORT_ONLY] if line else []), recorded(result, reg)]


def test_an_entry_with_no_purpose_no_title_or_no_chat_url(page: Any, reg: Path) -> None:
    """No purpose shows as ?; no title never drifts, however the chat was found; no /c/ url is never looked at."""
    registry(reg, chats=[{"url": url(1)}, {"url": url(2), "title": "b-roll: x"}, {"url": url(3)}, {"url": url(4)}, {},
                         {"url": None}, {"url": 5}, {"url": "https://chatgpt.com/"}])
    listing(page, live(2, "Blue sky"), live(3, "Blue sky"))
    page.answers["api_get_chat", "id-1"] = [{"status": 404}]
    page.answers["api_get_chat", "id-4"] = [{"status": 200, "title": "Blue sky"}]
    result = reconcile_chats.run_reconcile(page, reg)
    assert page.events == [*opened(reg, 8), listed(2), ("api_get_chat", "id-1"), ("api_get_chat", "id-4"),
                           *found(reg, f"DEAD    ?: {url(1)} (live 404)",
                                  "DRIFTED ?: recorded 'b-roll: x' vs live 'Blue sky'"),
                           machine(2, 1, 1), *printed(REPORT_ONLY), recorded(result, reg)]


@pytest.mark.parametrize(("answer", "error"), [(None, AttributeError), (RuntimeError("Target closed"), RuntimeError),
                                               (KeyboardInterrupt(), KeyboardInterrupt)])
def test_a_get_that_raises_stops_before_the_next_one(page: Any, reg: Path, answer: object,
                                                     error: type[BaseException]) -> None:
    registry(reg, chats=[entry(1), entry(2), entry(3)])
    before = reg.read_bytes()
    listing(page)
    page.answers["api_get_chat", "id-1"] = [{"status": 404}]
    page.answers["api_get_chat", "id-2"] = [answer]
    with pytest.raises(error):
        reconcile_chats.run_reconcile(page, reg)
    assert page.events == [*opened(reg, 3), listed(0), ("api_get_chat", "id-1"), ("api_get_chat", "id-2")]
    assert reg.read_bytes() == before


@pytest.mark.parametrize(("run", "created", "since", "why"), [
    (RUN, "2026-12-20T09:58:00Z", None, WHY), (RUN, "2026-12-20T09:57:59Z", None, None),
    (RUN, "2026-12-20T10:32:00Z", None, WHY), (RUN, "2026-12-20T10:32:01Z", None, None),
    (OPEN_RUN, "2026-12-20T16:02:00", None, "created during run ? started 2026-12-20T10:00Z"),
    (OPEN_RUN, "2026-12-20T16:02:01", None, None), ({"started": "soon"}, IN_RUN, None, None),
    (RUN, "2026-12-21T00:00:00Z", "2026-12-21", "created on/after --since 2026-12-21"),
    (RUN, "2026-12-20T23:59:59Z", "2026-12-21", None), (RUN, IN_RUN, "2026-12-01", WHY), (RUN, "", "2026-12-01", None),
    (RUN, "2026-12-23T00:00:00Z", "2026-12-21", "created on/after --since 2026-12-21"),
    (RUN, "2026-12-21T11:59:59Z", "2026-12-21T12:00:00", None),
    # A run with no batch (journal_start writes null), one with no purpose, and an end that can't be read: still open.
    ({**RUN, "batch": None}, IN_RUN, None, "created during run city started 2026-12-20T10:00Z"),
    ({**RUN, "purpose": None}, IN_RUN, None, "created during run ?/B-1 started 2026-12-20T10:00Z"),
    ({**RUN, "purpose": "", "batch": ""}, IN_RUN, None, "created during run ? started 2026-12-20T10:00Z"),
    ({**RUN, "ended": "soon"}, "2026-12-20T16:02:00Z", None, WHY),
])
def test_a_chat_goes_on_review_by_a_run_window_or_since(page: Any, reg: Path, run: object, created: str,
                                                        since: str | None, why: str | None) -> None:
    registry(reg, runs=[run])
    listing(page, live(1, "Notes", created))
    after = datetime.fromisoformat(since).replace(tzinfo=timezone.utc) if since else None
    result: Any = reconcile_chats.run_reconcile(page, reg, since=after)
    lines = [f"REVIEW  \"Notes\" {url(1)} (created {created[:10]}; {why})", note(1)] if why else [RECONCILED]
    assert page.events == [*opened(reg, runs=1), listed(1), *found(reg, *lines), machine(1, review=1 if why else 0),
                           recorded(result, reg)]  # REVIEW alone has no repair to offer
    assert result["review_list"] == ([{"id": "id-1", "title": "Notes", "created": created[:19], "why": why}]
                                     if why else [])


@pytest.mark.parametrize("dated", [{}, {"created": None}, {"created": "soon"}])
def test_a_chat_whose_date_is_missing_or_unreadable_is_not_on_review(page: Any, reg: Path,
                                                                     dated: dict[str, object]) -> None:
    """Neither a run window nor --since puts it there."""
    registry(reg, runs=[RUN])
    listing(page, {"id": "id-1", "title": "Notes", **dated})
    result = reconcile_chats.run_reconcile(page, reg, since=datetime(2026, 1, 1, tzinfo=timezone.utc))
    assert page.events == [*opened(reg, runs=1), listed(1), *found(reg, RECONCILED), machine(1), recorded(result, reg)]


def test_the_first_window_that_fits_names_the_run_past_one_unreadable_and_one_over(page: Any, reg: Path) -> None:
    over = {"started": "2026-12-19T10:00:00.000Z", "ended": "2026-12-19T10:30:00.000Z", "purpose": "sea"}
    registry(reg, runs=[{"started": "soon"}, over, RUN, {**RUN, "purpose": "sky"}])
    listing(page, live(1, "Notes", IN_RUN))
    result: Any = reconcile_chats.run_reconcile(page, reg)
    assert [c["why"] for c in result["review_list"]] == [WHY]


def test_review_is_newest_first_and_keeps_the_listing_order_of_a_tie(page: Any, reg: Path) -> None:
    registry(reg, runs=[RUN])
    listing(page, *[live(n, "Notes", f"2026-12-20T10:{minute}:00Z") for n, minute in [(1, 10), (2, 20), (3, 10)]],
            archived=[live(4, "Notes", "2026-12-20T10:20:00Z")])
    result: Any = reconcile_chats.run_reconcile(page, reg)
    assert [c["id"] for c in result["review_list"]] == ["id-2", "id-4", "id-1", "id-3"]
    assert [str(e[1]).split()[2] for e in page.events[7:11]] == [url(2), url(4), url(1), url(3)]


def test_the_lists_recorded_are_cut_and_their_counts_are_not(page: Any, reg: Path) -> None:
    registry(reg, runs=[RUN])
    listing(page, *[live(n, "Notes", IN_RUN) for n in range(203)],
            archived=[live(n, "social: x") for n in range(300, 402)])
    result: Any = reconcile_chats.run_reconcile(page, reg)
    assert (result["review"], result["orphans"], page.events[-3]) == (203, 102, machine(305, orphans=102, review=203))
    assert [c["id"] for c in result["review_list"]] == [f"id-{n}" for n in range(200)]
    assert [c["id"] for c in result["orphan_list"]] == [f"id-{n}" for n in range(300, 400)]
    assert len([e for e in page.events if str(e[1]).startswith(("REVIEW", "ORPHAN"))]) == 305


@pytest.mark.parametrize(("lists", "error"), [
    ({"chats": ["x"]}, "'str' object has no attribute 'get'"), ({"retired": [None]}, "'NoneType' object has no"),
    ({"title_gate_skipped": {"a": 1}}, "can only concatenate list"), ({"runs": 5}, "object of type 'int' has no len"),
])
def test_a_malformed_registry_raises_before_anything_is_printed(page: Any, reg: Path, lists: dict[str, object],
                                                                error: str) -> None:
    registry(reg, **lists)
    with pytest.raises((AttributeError, TypeError), match=error):
        reconcile_chats.run_reconcile(page, reg)
    assert page.events == [("pool", "status", reg)]


def test_a_title_that_is_not_text_raises_before_the_run_windows_are_read(page: Any, reg: Path) -> None:
    registry(reg, chats=[entry(1)])
    listing(page, live(2, "b-roll: x"), live(3, 5))
    page.answers["api_get_chat", "id-1"] = [{"status": 404}]
    with pytest.raises(TypeError, match="expected string or bytes-like object, got 'int'"):
        reconcile_chats.run_reconcile(page, reg)
    assert page.events == [*opened(reg, 1), listed(2), ("api_get_chat", "id-1")]


@pytest.mark.parametrize(("bad", "error", "shown"), [
    ({"id": "id-3", "title": "b-roll: y"}, "KeyError('created')", 2),
    ({"id": "id-3", "title": "b-roll: y", "created": None}, "TypeError(\"'NoneType' object is not subscriptable\")", 2),
    ({"id": "id-3", "created": IN_RUN}, "KeyError('title')", 2),
    ({"id": "id-3", "title": None, "created": IN_RUN}, None, 4),
])
def test_a_live_chat_with_no_created_or_title_raises_at_its_own_line(page: Any, reg: Path, bad: object,
                                                                     error: str | None, shown: int) -> None:
    """The lines before it are out; the machine line is not, and nothing is recorded. A title of null does not raise."""
    registry(reg, chats=[entry(1)], runs=[RUN])
    listing(page, live(2, "b-roll: x"), bad)
    page.answers["api_get_chat", "id-1"] = [{"status": 404}]
    raised = None
    try:
        reconcile_chats.run_reconcile(page, reg)
    except (KeyError, TypeError) as e:
        raised = repr(e)
    lines = [f"DEAD    p1: {url(1)} (live 404)", f"ORPHAN  live \"b-roll: x\" {url(2)} (created 2026-01-02)",
             f"REVIEW  \"None\" {url(3)} (created 2026-12-20; {WHY})", note(1)]
    assert raised == error
    assert page.events[:len(page.events) if error else -3] == [
        *opened(reg, 1, runs=1), listed(2), ("api_get_chat", "id-1"), *found(reg, *lines[:shown])]


def test_each_name_is_looked_up_when_it_is_called(page: Any, reg: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A patch on the module (as delete_chats' tests and this kitchen's do) reaches run_reconcile."""
    since = datetime(2026, 12, 1, tzinfo=timezone.utc)

    def list_live(given: object, limit: int) -> object:
        assert given is page
        page.act("list_live", limit)
        return [live(1, "mine: a"), live(2, "Notes", ""), live(3, "Notes")], ["partly"]

    def cid_of(given: object) -> object:
        return page.act("cid_of", given)

    def review_reason(created: object, *args: object) -> object:
        return page.act("review_reason", created, *args)

    monkeypatch.setattr(reconcile_chats, "list_live", list_live)
    monkeypatch.setattr(reconcile_chats, "cid_of", cid_of)
    monkeypatch.setattr(reconcile_chats, "review_reason", review_reason)
    monkeypatch.setattr(chat_pool, "TITLE_GATE_RE", re.compile("mine"))
    page.answers.update({("cid_of", url(1)): ["id-9"], ("api_get_chat", "id-9"): [{"status": 404}],
                         ("review_reason", ""): ["because"]})
    registry(reg, chats=[entry(1)], runs=[RUN])
    result = reconcile_chats.run_reconcile(page, reg, 7, since=since)
    windows = [(RUN["started"], RUN["ended"], RUN)]
    assert page.events == [
        ("pool", "status", reg), ("cid_of", url(1)),
        *printed("registry: 1 active · 0 retired (delete-queued) · 0 gate-skipped · 1 journaled run(s)"),
        ("list_live", 7), listed(3, " — partial read: partly"), ("cid_of", url(1)), ("api_get_chat", "id-9"),
        ("pool", "run_windows", reg), ("review_reason", "", windows, since),
        ("review_reason", BEFORE, windows, since),
        *printed("", f"DEAD    p1: {url(1)} (live 404)", f"ORPHAN  live \"mine: a\" {url(1)} (created 2026-01-02)",
                 f"REVIEW  \"Notes\" {url(2)} (created ; because)", note(1)),
        machine(3, 1, 0, 1, 1), *printed(REPORT_ONLY), recorded(result, reg)]


def test_a_listed_chat_with_no_id_raises_before_the_live_line(page: Any, reg: Path,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    """In list_live itself, once both listings are read; and in run_reconcile when list_live let one through."""
    listing(page, {"title": "Notes"})
    with pytest.raises(KeyError, match="id"):
        reconcile_chats.run_reconcile(page, reg)
    assert page.events == opened(reg)
    page.events.clear()

    def list_live(*_: object) -> object:
        return [{"title": "Notes"}], []

    monkeypatch.setattr(reconcile_chats, "list_live", list_live)
    with pytest.raises(KeyError, match="id"):
        reconcile_chats.run_reconcile(page, reg)
    assert page.events == opened(reg)[:2]


def test_a_summary_that_cannot_be_recorded_raises_after_everything_is_printed(
        page: Any, reg: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(chat_pool, "set_last_reconcile", refuse)
    listing(page)
    with pytest.raises(OSError, match="disk full"):
        reconcile_chats.run_reconcile(page, reg)
    assert page.events == [*opened(reg), listed(0), *found(reg, RECONCILED), machine()]
