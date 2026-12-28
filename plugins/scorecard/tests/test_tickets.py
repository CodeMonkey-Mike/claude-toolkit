"""The kitchen's tickets in the log: which ended, what sent them back, and how many ran at once."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

Run = Callable[..., tuple[int, str, str]]
OLD = "ledger-2026-12-01-080000Z.json"      # an earlier order's ledger, moved aside


def logged(shop: Any, run: Run, *fields: str) -> list[tuple[Any, ...]]:
    assert run("collect", shop.results)[0] == 0
    return [tuple(t[f] for f in fields) for t in shop.rows("ticket")]


def cooked(start: str, end: str) -> list[str]:
    return [f"2026-12-02 {start}:00Z cooking", f"2026-12-02 {end}:00Z merged"]


def test_a_ticket_counts_as_merged_when_github_says_so(shop: Any, run: Run) -> None:
    """Where a person reviews, the ledger stops at blocked. A ticket whose pull request is still open isn't logged."""
    shop.say_merged(1, branch="kitchen/o1-t1")
    shop.ledger([{"pr": "1", "state": "blocked", "counts": {"taster_fail": 2, "bot_round": 1}},
                 {"id": "T2", "pr": "9", "state": "at-the-pass"}, {"id": "T3", "state": "planned"}])
    assert logged(shop, run, "ticket", "state", "pr", "taster_fail", "bot_round", "at") == [
        ("T1", "merged", 1, 2, 1, "2026-12-01T12:00:00Z")]
    assert [p["by"] for p in shop.rows("pr")] == ["kitchen"]


def test_an_older_copy_of_a_stopped_order_adds_its_counts_times_and_pull_request(shop: Any, run: Run) -> None:
    shop.say_merged(1)
    shop.say_merged(2)
    shop.ledger([{"pr": "1", "counts": {"taster_fail": 3, "bot_round": 1}, "history": cooked("09:00", "11:00")}], name=OLD)
    shop.ledger([{"pr": "", "counts": {"taster_fail": 1}, "history": cooked("14:00", "15:00")},
                 {"id": "T2", "pr": "2", "history": cooked("10:00", "10:30")}])
    assert logged(shop, run, "ticket", "pr", "taster_fail", "bot_round", "at_once") == [("T1", 1, 3, 1, 2), ("T2", 2, 0, 0, 2)]


def test_work_blocked_in_one_order_and_finished_in_another_keeps_its_fails(shop: Any, run: Run) -> None:
    shop.say_merged(1, branch="kitchen/o1-a")
    shop.ledger([{"id": "A", "state": "blocked", "branch": "kitchen/o1-a", "counts": {"taster_fail": 3}}], name=OLD)
    shop.ledger([{"id": "B", "pr": "1", "branch": "kitchen/o1-a"}], order="o2-finish")
    assert logged(shop, run, "order", "ticket", "taster_fail") == [("o2-finish", "B", 3)]


def test_two_tickets_in_one_pull_request_are_two(shop: Any, run: Run) -> None:
    shop.say_merged(1)
    shop.ledger([{"id": "T1", "pr": "1", "branch": "kitchen/a", "history": cooked("09:00", "11:00")},
                 {"id": "T2", "pr": "1", "branch": "kitchen/b", "history": cooked("10:00", "12:00")}])
    assert logged(shop, run, "ticket", "at_once") == [("T1", 2), ("T2", 2)]


def test_an_id_used_again_for_another_pull_request_is_another_ticket(shop: Any, run: Run) -> None:
    shop.say_merged(1)
    shop.say_merged(2)
    shop.ledger([{"pr": "1", "counts": {"taster_fail": 2}}], name=OLD)
    shop.ledger([{"pr": "2"}])
    assert logged(shop, run, "pr", "taster_fail") == [(1, 2), (2, 0)]


def test_each_dropped_ticket_is_logged_once(shop: Any, run: Run) -> None:
    """Also when another of the same order, or the same id of another order, was logged before."""
    gone = {"state": "dropped", "history": ["2026-12-02 09:00:00Z dropped"]}
    shop.ledger([gone], name=OLD)
    assert logged(shop, run, "order", "ticket", "state") == [("o1-shop", "T1", "dropped")]
    shop.ledger([gone, {**gone, "id": "T2"}], name=OLD)
    shop.ledger([gone], order="o2")
    assert logged(shop, run, "order", "ticket") == [("o1-shop", "T1"), ("o1-shop", "T2"), ("o2", "T1")]


def test_how_many_ran_at_once(shop: Any, run: Run) -> None:
    """T1 works 9 to 12, T2 10 to 11, T3 11 to 13. Waiting at the pass isn't work, so T4 never overlaps."""
    histories = {1: ["2026-12-02 09:00:00Z cooking", "2026-12-02 10:30:00Z tasting: round 1",
                     "2026-12-02 12:00:00Z at-the-pass", "2026-12-02 18:00:00Z merged"],
                 2: cooked("10:00", "11:00"), 3: cooked("11:00", "13:00"), 4: cooked("14:00", "15:00"), 5: []}
    for n in histories:
        shop.say_merged(n)
    shop.ledger([{"id": f"T{n}", "pr": str(n), "history": h} for n, h in histories.items()])
    assert dict(logged(shop, run, "pr", "at_once")) == {1: 2, 2: 2, 3: 2, 4: 1, 5: None}
