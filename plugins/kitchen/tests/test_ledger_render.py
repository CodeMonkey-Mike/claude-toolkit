"""Pins the page ledger.py's render returns: whole, byte for byte, for ledgers made here.

Every kitchen reads this page (ledger.md, and `show`), so how render builds it may change and the page may not. Each
test compares render's whole page with one written out below. The pages hold the order line's middle dot (·): keep
this file UTF-8.
"""
import importlib.util
from pathlib import Path
from typing import Any

import pytest

_spec = importlib.util.spec_from_file_location("ledger", Path(__file__).resolve().parent.parent / "scripts" / "ledger.py")
assert _spec is not None and _spec.loader is not None
ledger: Any = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ledger)


def a_ledger(**changes: Any) -> dict[str, Any]:
    """A ledger as `init` writes it, with the given keys changed."""
    led: dict[str, Any] = {
        "title": "S1 pilot", "order": ".kitchen/orders/s1.md", "started": "2026-12-01 09:00:00Z",
        "updated": "2026-12-01 09:00:00Z", "finished": "", "waiting": "", "tickets": [], "decisions": [], "found": [],
        "timeline": ["2026-12-01 09:00:00Z ledger started for .kitchen/orders/s1.md"], "summary": "",
    }
    return led | changes


def a_ticket(tid: str, title: str, state: str, **changes: Any) -> dict[str, Any]:
    """A ticket as `add` writes it, with the given keys changed."""
    t: dict[str, Any] = {"id": tid, "title": title, "state": state, "branch": "", "pr": "", "after": [], "note": "",
                         "counts": rounds(0, 0, 0), "history": []}
    return t | changes


def rounds(cook: int, taster_fails: int, review: int) -> dict[str, int]:
    return {"cook_round": cook, "taster_fail": taster_fails, "bot_round": review}


JUST_STARTED = """\
# Kitchen ledger: S1 pilot

Order: `.kitchen/orders/s1.md` · started 2026-12-01 09:00:00Z · updated 2026-12-01 09:00:00Z

**Waiting on Mike:** nothing

**0 of 0 merged**

| Ticket | Title | State | Branch | PR | Cook rounds | Taster fails | Review rounds | Note |
|---|---|---|---|---|---|---|---|---|

## Timeline

- 2026-12-01 09:00:00Z ledger started for .kitchen/orders/s1.md
"""


def test_a_ledger_just_started_has_an_empty_table_and_waits_on_nothing() -> None:
    assert ledger.render(a_ledger()) == JUST_STARTED


IN_THE_MIDDLE = """\
# Kitchen ledger: S1 pilot

Order: `.kitchen/orders/s1.md` · started 2026-12-01 09:00:00Z · updated 2026-12-02 14:20:00Z

**Waiting on Mike:** Mike: may T5 change the grader's exit code?

**1 of 5 merged**, 1 blocked

| Ticket | Title | State | Branch | PR | Cook rounds | Taster fails | Review rounds | Note |
|---|---|---|---|---|---|---|---|---|
| T1 | persona-lint fails on an em dash | merged | `kitchen/s1-T1` | #14 | 1 | 0 | 2 |  |
| T2 | grader reads a file | tasting | `kitchen/s1-T2` |  | 2 | 1 | 0 | taster: green with the rule off / sent back |
| T3 | README: the new flag | at-the-pass |  | #15 | 1 | 0 | 1 |  |
| T4 | split a / b | planned |  |  | 0 | 0 | 0 |  |
| T5 | grader exit code | blocked | `kitchen/s1-T5` |  | 1 | 0 | 0 | needs Mike's OK |

## Decisions

- 2026-12-01 10:00:00Z Kept `a | b` as the separator

## Found along the way

- T2's taster: utils.py:40 swallows every error

## Timeline

- 2026-12-01 09:00:00Z ledger started for .kitchen/orders/s1.md
- 2026-12-01 09:05:00Z T1 planned: persona-lint fails on an em dash
- 2026-12-02 14:20:00Z T5 blocked: needs Mike's OK
"""


def test_an_order_in_the_middle_shows_each_ticket_and_what_was_found() -> None:
    led = a_ledger(
        updated="2026-12-02 14:20:00Z",
        waiting="Mike: may T5 change the grader's exit code?",
        tickets=[
            a_ticket("T1", "persona-lint fails on an em dash", "merged", branch="kitchen/s1-T1", pr="14",
                     counts=rounds(1, 0, 2)),
            a_ticket("T2", "grader reads a file", "tasting", branch="kitchen/s1-T2", counts=rounds(2, 1, 0),
                     note="taster: green with the rule off | sent back"),
            a_ticket("T3", "README: the new flag", "at-the-pass", pr="15", counts=rounds(1, 0, 1)),
            a_ticket("T4", "split a | b", "planned"),
            a_ticket("T5", "grader exit code", "blocked", branch="kitchen/s1-T5", counts=rounds(1, 0, 0),
                     note="needs Mike's OK"),
        ],
        decisions=["2026-12-01 10:00:00Z Kept `a | b` as the separator"],
        found=["T2's taster: utils.py:40 swallows every error"],
        timeline=["2026-12-01 09:00:00Z ledger started for .kitchen/orders/s1.md",
                  "2026-12-01 09:05:00Z T1 planned: persona-lint fails on an em dash",
                  "2026-12-02 14:20:00Z T5 blocked: needs Mike's OK"],
    )
    assert ledger.render(led) == IN_THE_MIDDLE


FINISHED_BEFORE_FOUND = """\
# Kitchen ledger: S1 pilot

Order: `.kitchen/orders/s1.md` · started 2026-12-01 09:00:00Z · updated 2026-12-03 16:00:00Z · **finished 2026-12-03 16:00:00Z**

**Waiting on Mike:** nothing

**1 of 3 merged**, 1 blocked, 1 dropped

| Ticket | Title | State | Branch | PR | Cook rounds | Taster fails | Review rounds | Note |
|---|---|---|---|---|---|---|---|---|
| T1 | persona-lint fails on an em dash | merged | `kitchen/s1-T1` | #14 | 1 | 0 | 1 |  |
| T2 | grader exit code | blocked |  |  | 0 | 0 | 0 | the grader can't be fed a file |
| T3 | old README note | dropped |  |  | 0 | 0 | 0 | T1 covers it |

## Summary

1 of 3 merged; T2 blocked, T3 dropped

## Timeline

- 2026-12-01 09:00:00Z ledger started for .kitchen/orders/s1.md
- 2026-12-03 16:00:00Z order finished
"""


def test_a_finished_order_from_before_found_shows_its_summary() -> None:
    led = a_ledger(
        updated="2026-12-03 16:00:00Z",
        finished="2026-12-03 16:00:00Z",
        tickets=[
            a_ticket("T1", "persona-lint fails on an em dash", "merged", branch="kitchen/s1-T1", pr="14",
                     counts=rounds(1, 0, 1)),
            a_ticket("T2", "grader exit code", "blocked", note="the grader can't be fed a file"),
            a_ticket("T3", "old README note", "dropped", note="T1 covers it"),
        ],
        summary="1 of 3 merged; T2 blocked, T3 dropped",
        timeline=["2026-12-01 09:00:00Z ledger started for .kitchen/orders/s1.md",
                  "2026-12-03 16:00:00Z order finished"],
    )
    del led["found"]  # a ledger written before `found` existed has no such key
    assert ledger.render(led) == FINISHED_BEFORE_FOUND


FINISHED_WITH_A_DROP = """\
# Kitchen ledger: S2 grader

Order: `.kitchen/orders/s2.md` · started 2026-12-04 08:00:00Z · updated 2026-12-04 12:00:00Z · **finished 2026-12-04 12:00:00Z**

**Waiting on Mike:** nothing

**2 of 3 merged**, 1 dropped

| Ticket | Title | State | Branch | PR | Cook rounds | Taster fails | Review rounds | Note |
|---|---|---|---|---|---|---|---|---|
| T1 | grader reads a file | merged | `kitchen/s2-T1` | #20 | 1 | 0 | 1 |  |
| T2 | grader exit code | merged | `kitchen/s2-T2` | #21 | 2 | 1 | 1 |  |
| T3 | a second grader | dropped |  |  | 0 | 0 | 0 |  |

## Decisions

- 2026-12-04 09:00:00Z One grader is enough

## Summary

2 of 3 merged; T3 dropped

## Timeline

- 2026-12-04 08:00:00Z ledger started for .kitchen/orders/s2.md
"""


def test_a_finished_order_with_nothing_found_shows_its_decisions_and_summary() -> None:
    led = a_ledger(
        title="S2 grader", order=".kitchen/orders/s2.md", started="2026-12-04 08:00:00Z",
        updated="2026-12-04 12:00:00Z", finished="2026-12-04 12:00:00Z",
        tickets=[
            a_ticket("T1", "grader reads a file", "merged", branch="kitchen/s2-T1", pr="20", counts=rounds(1, 0, 1)),
            a_ticket("T2", "grader exit code", "merged", branch="kitchen/s2-T2", pr="21", counts=rounds(2, 1, 1)),
            a_ticket("T3", "a second grader", "dropped"),
        ],
        decisions=["2026-12-04 09:00:00Z One grader is enough"],
        found=[],
        summary="2 of 3 merged; T3 dropped",
        timeline=["2026-12-04 08:00:00Z ledger started for .kitchen/orders/s2.md"],
    )
    assert ledger.render(led) == FINISHED_WITH_A_DROP


# A ledger with a field missing or of another type: what render does today, pinned before the ledger got its types
# (order T19). A crash here is what the script does, not what it should do.
def test_the_fields_a_page_can_do_without() -> None:
    led = a_ledger()
    for key in ("finished", "found", "summary"):
        del led[key]
    assert ledger.render(led) == JUST_STARTED


@pytest.mark.parametrize("key", ["title", "order", "started", "updated", "waiting", "tickets", "decisions", "timeline"])
def test_a_page_needs_every_other_field(key: str) -> None:
    led = a_ledger()
    del led[key]
    with pytest.raises(KeyError, match=key):
        ledger.render(led)


@pytest.mark.parametrize("key", ["id", "title", "state", "branch", "pr", "note", "counts"])
def test_a_row_needs_every_field_it_shows(key: str) -> None:
    t = a_ticket("T1", "x", "planned")
    del t[key]
    with pytest.raises(KeyError, match=key):
        ledger.render(a_ledger(tickets=[t]))


def test_a_row_needs_no_history_and_no_dependencies_but_every_counter() -> None:
    t = a_ticket("T1", "x", "planned")
    del t["history"], t["after"]
    assert "| T1 | x | planned |  |  | 0 | 0 | 0 |  |\n" in ledger.render(a_ledger(tickets=[t]))
    del t["counts"]["bot_round"]
    with pytest.raises(KeyError, match="bot_round"):
        ledger.render(a_ledger(tickets=[t]))


def test_values_of_another_type_are_printed_where_the_page_only_prints_them() -> None:
    t = a_ticket("T1", "x", "cooked", branch=5, pr=14, counts={"cook_round": "2", "taster_fail": None, "bot_round": 1.5})
    page = ledger.render(a_ledger(title=7, order=None, waiting=None, tickets=[t], decisions=[3], timeline="ab"))
    assert "# Kitchen ledger: 7\n" in page and "Order: `None` · started" in page
    assert "**Waiting on Mike:** nothing" in page
    assert "**0 of 1 merged**\n" in page  # a state the script doesn't know counts as a ticket, and nowhere else
    assert "| T1 | x | cooked | `5` | #14 | 2 | None | 1.5 |  |\n" in page
    assert "## Decisions\n\n- 3\n" in page and page.endswith("## Timeline\n\n- a\n- b\n")


@pytest.mark.parametrize(("changes", "error"), [
    ({"tickets": None}, TypeError),
    ({"tickets": ["T1"]}, TypeError),
    ({"tickets": [a_ticket("T1", "x", "planned", note=None)]}, AttributeError),
    ({"tickets": [a_ticket("T1", "x", "planned", id=1)]}, AttributeError),
    ({"tickets": [a_ticket("T1", "x", "planned", counts=None)]}, TypeError),
    ({"summary": ["a list"]}, TypeError),
    ({"decisions": 3}, TypeError),
    ({"timeline": None}, TypeError),
])
def test_a_value_the_page_cannot_use_stops_it(changes: dict[str, object], error: type[Exception]) -> None:
    with pytest.raises(error):
        ledger.render(a_ledger(**changes))
