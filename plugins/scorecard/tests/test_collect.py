"""What `collect` puts in the log: tickets that ended, merged pull requests, and suspects."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

START = "one = 1\ntwo = 2\nthree = 3\n"
Run = Callable[..., tuple[int, str, str]]


def pairs(shop: Any) -> list[tuple[int, int, int]]:
    return [(s["pr"], s["fixed_by"], s["lines"]) for s in shop.rows("suspect")]


def test_a_fix_makes_a_suspect_of_the_merge_whose_line_it_changed(shop: Any, run: Run) -> None:
    shop.merge(1, "Add four", {"app.py": START + "four = 5\n"})
    shop.merge(2, "Add a page", {"page.py": "page = 1\n"})
    shop.merge(3, "Fix four", {"app.py": START + "four = 4\n"})
    assert run("collect", shop.results)[0] == 0
    assert pairs(shop) == [(1, 3, 1)]


@pytest.mark.parametrize("title, files", [
    ("Tidy four", {"app.py": START + "four = 4\n"}),                      # changes the line, isn't a fix
    ("Fix the page", {"page.py": "page = 1\n"}),                          # is a fix, changes nobody's line
    ("Fix the docs", {"notes.md": "four is 4\n"}),                        # not code
    ("Fix a test", {"tests/test_app.py": "assert True\n"}),               # a test, not the code
])
def test_what_makes_no_suspect(shop: Any, run: Run, title: str, files: dict[str, str]) -> None:
    shop.merge(1, "Add four", {"app.py": START + "four = 5\n", "notes.md": "four is 5\n",
                               "tests/test_app.py": "assert False\n"})
    shop.merge(2, title, files)
    assert run("collect", shop.results)[0] == 0
    assert pairs(shop) == []


def test_a_reindented_line_still_belongs_to_who_wrote_it(shop: Any, run: Run) -> None:
    shop.merge(1, "Add four", {"app.py": START + "four = 5\n"})
    shop.merge(2, "Put four under a condition", {"app.py": START + "if one:\n    four = 5\n"})
    shop.merge(3, "Fix four", {"app.py": START + "if one:\n    four = 4\n"})
    run("collect", shop.results)
    assert pairs(shop) == [(1, 3, 1)]


@pytest.mark.parametrize("extra", [
    {"title": "Four is right now", "body": "A bug: four was five."},
    {"title": "Revert four"},
    {"title": "Four", "branch": "fix/four"},
])
def test_how_a_fix_is_recognised(shop: Any, run: Run, extra: dict[str, str]) -> None:
    shop.merge(1, "Add four", {"app.py": START + "four = 5\n"})
    title = extra.pop("title")
    shop.merge(2, title, {"app.py": START + "four = 4\n"}, **extra)
    run("collect", shop.results)
    assert pairs(shop) == [(1, 2, 1)]


def test_a_ticket_of_a_bug_order_is_a_fix_whatever_its_title(shop: Any, run: Run) -> None:
    shop.merge(1, "Add four", {"app.py": START + "four = 5\n"})
    shop.merge(2, "Four (T18-T1)", {"app.py": START + "four = 4\n"}, branch="kitchen/t18-t1-four")
    shop.ledger([{"pr": "2"}], order="t18-found-bugs")
    run("collect", shop.results)
    assert pairs(shop) == [(1, 2, 1)]


def test_a_second_collect_adds_nothing_and_a_later_one_only_what_is_new(shop: Any, run: Run) -> None:
    shop.merge(1, "Add four", {"app.py": START + "four = 5\n"}, branch="kitchen/o1-t1")
    shop.merge(2, "Fix four", {"app.py": START + "four = 6\n"})
    shop.ledger([{"pr": "1"}, {"id": "T2", "state": "dropped", "history": ["2026-12-02 09:00:00Z dropped: no need"]}])
    run("collect", shop.results)
    log = (shop.results / "verdicts.jsonl").read_bytes()
    assert run("collect", shop.results)[1] == "shop: 0 tickets, 0 pull requests, 0 suspects added\n"
    assert (shop.results / "verdicts.jsonl").read_bytes() == log
    shop.merge(3, "Fix four again", {"app.py": START + "four = 4\n"})
    assert run("collect", shop.results)[1] == "shop: 0 tickets, 1 pull requests, 1 suspects added\n"
    assert (shop.results / "verdicts.jsonl").read_bytes().startswith(log)


def test_a_ticket_counts_as_merged_when_github_says_so(shop: Any, run: Run) -> None:
    """Where a person reviews, the ledger stops at blocked. A ticket whose pull request is still open isn't logged."""
    shop.merge(1, "Add four", {"app.py": START + "four = 4\n"}, branch="kitchen/o1-t1")
    shop.ledger([{"pr": "1", "state": "blocked", "counts": {"taster_fail": 2, "bot_round": 1}},
                 {"id": "T2", "pr": "9", "state": "at-the-pass"}, {"id": "T3", "state": "planned"}])
    run("collect", shop.results)
    assert [(t["ticket"], t["state"], t["pr"], t["taster_fail"], t["bot_round"], t["at"]) for t in shop.rows("ticket")] == [
        ("T1", "merged", 1, 2, 1, "2026-12-01T12:00:00Z")]
    assert [p["by"] for p in shop.rows("pr")] == ["kitchen"]


def test_a_restarted_order_is_one_ticket_with_the_highest_counts(shop: Any, run: Run) -> None:
    shop.merge(1, "Add four", {"app.py": START + "four = 4\n"}, branch="kitchen/o1-t1")
    shop.ledger([{"pr": "1", "counts": {"taster_fail": 3}}], name="ledger-2026-12-01-080000Z.json")
    shop.ledger([{"id": "T7", "pr": "1", "counts": {"taster_fail": 1}}])
    run("collect", shop.results)
    assert [(t["ticket"], t["taster_fail"]) for t in shop.rows("ticket")] == [("T7", 3)]


def test_how_many_ran_at_once(shop: Any, run: Run) -> None:
    """T1 works 9 to 12, T2 10 to 11, T3 11 to 13. Waiting at the pass isn't work, so T4 never overlaps."""
    def times(*lines: str) -> list[str]:
        return [f"2026-12-02 {line}" for line in lines]
    histories = {1: times("09:00:00Z cooking", "10:30:00Z tasting: round 1", "12:00:00Z at-the-pass", "18:00:00Z merged"),
                 2: times("10:00:00Z cooking", "11:00:00Z merged"), 3: times("11:00:00Z cooking", "13:00:00Z merged"),
                 4: times("14:00:00Z cooking", "15:00:00Z merged"), 5: []}
    for n in histories:
        shop.merge(n, f"Part {n}", {f"part{n}.py": "x = 1\n"}, branch=f"kitchen/o1-t{n}")
    shop.ledger([{"id": f"T{n}", "pr": str(n), "history": h} for n, h in histories.items()])
    run("collect", shop.results)
    assert {t["pr"]: t["at_once"] for t in shop.rows("ticket")} == {1: 2, 2: 2, 3: 2, 4: 1, 5: None}


def test_only_the_named_account_counts_where_someone_else_works_too(shop: Any, run: Run) -> None:
    shop.settings["repos"][0]["author"] = "me"
    shop.save_settings()
    shop.merge(1, "Mine", {"a.py": "a = 1\n"})
    shop.merge(2, "Theirs", {"b.py": "b = 1\n"}, author="lee")
    run("collect", shop.results)
    assert [p["pr"] for p in shop.rows("pr")] == [1]


def test_a_merge_not_fetched_yet_is_said_and_nothing_of_that_repo_is_saved(shop: Any, run: Run) -> None:
    shop.merge(1, "Add four", {"app.py": START + "four = 5\n"})
    shop.merge(2, "Fix four", {"app.py": START + "four = 4\n"})
    real = shop.github[1]["mergeCommit"]["oid"]
    shop.github[1]["mergeCommit"]["oid"] = "0" * 40
    code, out, _ = run("collect", shop.results)
    assert code == 1 and "shop: NOT READ" in out and "hasn't got the merge of #2 yet" in out
    assert shop.rows("pr") == []
    shop.github[1]["mergeCommit"]["oid"] = real
    assert run("collect", shop.results)[0] == 0
    assert pairs(shop) == [(1, 2, 1)]
