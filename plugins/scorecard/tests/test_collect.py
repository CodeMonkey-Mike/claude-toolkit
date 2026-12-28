"""What `collect` puts in the log: tickets that ended, merged pull requests, and suspects."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

import score_suspects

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


def test_a_line_moved_to_another_file_still_belongs_to_who_wrote_it(shop: Any, run: Run) -> None:
    long = "".join(f"a_setting_with_a_long_name_{n} = 'and a long value, number {n}'\n" for n in range(6))
    shop.merge(1, "Add settings", {"app.py": START + long})
    shop.merge(2, "Move the settings", {"app.py": START, "settings.py": long})
    shop.merge(3, "Fix a setting", {"settings.py": long.replace("number 3", "number three")})
    run("collect", shop.results)
    assert pairs(shop) == [(1, 3, 1)]


def test_only_the_start_of_the_text_can_call_it_a_fix(shop: Any, run: Run) -> None:
    shop.merge(1, "Add four", {"app.py": START + "four = 5\n"})
    shop.merge(2, "Four", {"app.py": START + "four = 6\n"}, body="x" * 600 + " It fixes a bug.")
    run("collect", shop.results)
    assert pairs(shop) == []


def test_someone_elses_fix_of_ours_counts_and_ours_of_theirs_does_not(shop: Any, run: Run) -> None:
    shop.settings["author"] = "me"
    shop.save_settings()
    shop.merge(1, "Add four", {"app.py": START + "four = 5\n"})
    shop.merge(2, "Fix four", {"app.py": START + "four = 6\n"}, author="lee")
    shop.merge(3, "Fix four again", {"app.py": START + "four = 4\n"})
    run("collect", shop.results)
    assert pairs(shop) == [(1, 2, 1)]
    assert [p["by"] for p in shop.rows("pr")] == ["session", "other", "session"]


def test_a_deleted_line_that_looks_like_a_file_header_hides_nothing() -> None:
    diff = ("diff --git a/a.sql b/a.sql\n--- a/a.sql\n+++ b/a.sql\n@@ -1 +0,0 @@\n--- a comment\n@@ -5,2 +4 @@ x\n-one\n-two\n+1\n"
            "--- a/b.py\n+++ b/b.py\n@@ -7,0 +8 @@\n+new\n@@ -9 +10 @@\n-old\n+new\n")
    assert score_suspects.changed_lines(diff) == {"a.sql": [(1, 1), (5, 6)], "b.py": [(9, 9)]}


def test_a_fix_with_more_changes_than_one_command_can_name(shop: Any, run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(score_suspects, "AT_A_TIME", 2)
    shop.merge(1, "Add lines", {"many.py": "".join(f"a{n} = {n}\nb{n} = 0\n" for n in range(5))})
    shop.merge(2, "Fix every other line", {"many.py": "".join(f"a{n} = -{n}\nb{n} = 0\n" for n in range(5))})
    run("collect", shop.results)
    assert pairs(shop) == [(1, 2, 5)]


def test_a_folder_that_is_no_repo_is_said(shop: Any, run: Run) -> None:
    shop.settings["repos"][0]["folder"] = "../shoop"
    shop.save_settings()
    code, out, _ = run("collect", shop.results)
    assert code == 1 and "shop: NOT READ" in out and "is no git repo" in out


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


@pytest.mark.parametrize("branch, body, by", [
    ("kitchen/o1-t1", "", "kitchen"),
    ("task/o1-t1-four", "", "kitchen"),
    ("feat/o1-shop", "What it does.\n\nBuilt by the kitchen: o1, 2 tickets (chef, cooks, tasters).", "kitchen"),
    ("feat/by-hand", "What it does.", "session"),
])
def test_whose_pull_request_it_is(shop: Any, run: Run, branch: str, body: str, by: str) -> None:
    shop.merge(1, "Add four", {"app.py": START + "four = 4\n"}, branch=branch, body=body)
    assert run("collect", shop.results)[0] == 0
    assert [p["by"] for p in shop.rows("pr")] == [by]


@pytest.mark.parametrize("order, ticket", [("feat/o1", "task/o1-t1"), ("kitchen/o1-shop", "kitchen/o1-t1-six")])
def test_a_ticket_merged_into_its_orders_branch_takes_no_line_of_the_default_branch(
        shop: Any, run: Run, order: str, ticket: str) -> None:
    """The newest merge is a ticket's, into its order's branch. The line it fixes came straight onto main, from no pull request."""
    shop.git("commit", "-q", "--allow-empty", "-m", "before")
    shop.merge(1, "Add a page", {"page.py": "page = 1\n"})
    shop.git("branch", order)
    shop.commit({"app.py": START + "four = 5\n"}, "four, by hand")
    shop.merge(2, "Add five", {"five.py": "five = 5\n"})
    shop.merge(3, "Fix four", {"app.py": START + "four = 4\n"})
    shop.git("checkout", "-q", order)
    shop.git("checkout", "-q", "-b", ticket)
    shop.commit({"six.py": "six = 6\n"}, "six")
    shop.git("checkout", "-q", order)
    shop.git("merge", "-q", "--no-ff", "-m", "Merge #4", ticket)
    shop.say_merged(4, "Add six", branch=ticket, base=order)
    assert run("collect", shop.results)[0] == 0
    assert pairs(shop) == []
