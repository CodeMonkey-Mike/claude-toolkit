"""Labels, and the month's page."""
from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest

import score_log
import score_report

START = "one = 1\ntwo = 2\nthree = 3\n"
Run = Callable[..., tuple[int, str, str]]


def ready(shop: Any, run: Run) -> None:
    shop.merge(1, "Add four", {"app.py": START + "four = 5\n"}, branch="kitchen/o1-t1")
    shop.merge(2, "Add five", {"five.py": "five = 5\n"}, branch="kitchen/o1-t2")
    shop.merge(20, "Fix four", {"app.py": START + "four = 4\n"})
    shop.ledger([{"id": "T1", "pr": "1", "counts": {"taster_fail": 1}, "history": ["2026-12-01 09:00:00Z cooking"]},
                 {"id": "T2", "pr": "2", "history": ["2026-12-01 10:00:00Z cooking"]},
                 {"id": "T3", "state": "dropped", "history": ["2026-12-02 09:00:00Z dropped"]}])
    assert run("collect", shop.results)[0] == 0


def page(shop: Any, today: date = date(2026, 12, 28), **outside: Any) -> str:
    return score_report.render(score_log.read_log(shop.results), "2026-12", today, score_report.Outside(**outside))


def test_unread_lists_a_suspect_until_it_is_labelled(shop: Any, run: Run) -> None:
    ready(shop, run)
    assert run("unread", shop.results)[1] == "shop #1 (Add four) <- 1 lines changed by #20 (Fix four)\n"
    assert run("label", shop.results, "shop", 1, 20, "older", "--reason", "it was five before")[0] == 0
    assert run("unread", shop.results)[1] == ""


def test_only_caused_counts_and_the_last_label_of_a_pair_wins(shop: Any, run: Run) -> None:
    ready(shop, run)
    assert "Not final: 1 suspects are still unread" in page(shop)
    run("label", shop.results, "shop", 1, 20, "older", "--reason", "first reading")
    assert "**Caused a later fix:** 0 of 2 (0%) of the kitchen's merges, and 0 of 1 (0%)" in page(shop)
    run("label", shop.results, "shop", 1, 20, "caused", "--reason", "it wrote five")
    text = page(shop)
    assert "**Caused a later fix:** 1 of 2 (50%) of the kitchen's merges, and 0 of 1 (0%)" in text
    assert "- **shop #1** (kitchen): Add four\n  - fixed by #20: it wrote five" in text
    assert "Pairs read: 1 caused, 0 an older bug, 0 not a fix. Unread: 0." in text
    assert "Not final" not in text and "first reading" not in text


def test_a_pair_the_script_did_not_find_can_be_labelled(shop: Any, run: Run) -> None:
    ready(shop, run)
    run("label", shop.results, "shop", 1, 20, "not-a-fix", "--reason", "a rename")
    run("label", shop.results, "shop", 2, 20, "caused", "--reason", "the fix only added a line")
    assert "**Caused a later fix:** 1 of 2 (50%)" in page(shop)


@pytest.mark.parametrize("args, says", [
    (("shop", 1, 99, "caused", "--reason", "x"), "no merged pull request shop #99"),
    (("bakery", 1, 20, "caused", "--reason", "x"), "no merged pull request bakery #1"),
    (("shop", 20, 1, "caused", "--reason", "x"), "#1 merged before #20"),
    (("shop", 1, 20, "caused", "--reason", "  "), "--reason is empty"),
])
def test_a_label_that_makes_no_sense_is_refused(shop: Any, run: Run, args: tuple[str | int, ...], says: str) -> None:
    ready(shop, run)
    code, _, err = run("label", shop.results, *args)
    assert code == 2 and says in err
    assert shop.rows("label") == []


def test_the_pages_tables(shop: Any, run: Run) -> None:
    """T1 was sent back once; both ran at once. #1 and #2 are over 14 days old on the 28th, #20 isn't."""
    ready(shop, run)
    run("label", shop.results, "shop", 1, 20, "caused", "--reason", "it wrote five")
    lines = page(shop, checks={"shop": 2, "bakery": 0},
                 stats={"shop": {"opened": 4, "merged": 3, "closed": 1, "reviewed": 3, "changes": 2, "fixed": 1}}).splitlines()
    for line in ("- **Right the first time:** 1 of 2 (50%) of the kitchen's merged tickets.",
                 "| 1 or 2 | 2 | 1 of 2 (50%) | 1 of 2 (50%) |",
                 "| 5 or more | 0 | none | none |",
                 "| shop | 1 of 2 (50%) | 1 | 0 | 1 | 1 of 2 (50%) | 0 of 1 (0%) |",
                 "| 14 days or older | 1 of 2 (50%) | none |",
                 "| younger | none | 0 of 1 (0%) |",
                 "Corrections that became a check, so far: **2** (shop 2).",
                 "| shop | 4 | 3 | 1 | 3 | 2 | 1 |"):
        assert line in lines, line


def test_a_ticket_the_reviewer_sent_back_was_not_right_the_first_time(shop: Any, run: Run) -> None:
    """And one whose ledger has no times is still counted, on a line of its own."""
    shop.say_merged(1, branch="kitchen/a")
    shop.ledger([{"pr": "1", "counts": {"bot_round": 1}}])
    run("collect", shop.results)
    lines = page(shop).splitlines()
    assert "| shop | 0 of 1 (0%) | 0 | 1 | 0 | 0 of 1 (0%) | none |" in lines
    assert "| not known | 1 | 0 of 1 (0%) | 0 of 1 (0%) |" in lines


def test_a_ticket_dropped_then_taken_up_again_is_only_merged(shop: Any, run: Run) -> None:
    shop.ledger([{"state": "dropped", "history": ["2026-12-02 09:00:00Z dropped"]}])
    run("collect", shop.results)
    assert "| shop | none | 0 | 0 | 1 | none | none |" in page(shop).splitlines()
    shop.say_merged(3, branch="kitchen/a")
    shop.ledger([{"pr": "3"}])
    run("collect", shop.results)
    assert "| shop | 1 of 1 (100%) | 0 | 0 | 0 | 0 of 1 (0%) | none |" in page(shop).splitlines()


def test_someone_elses_merge_is_in_no_count_but_its_fix_can_be_labelled(shop: Any, run: Run) -> None:
    shop.settings["author"] = "me"
    shop.save_settings()
    shop.say_merged(1)
    shop.say_merged(2, author="lee")
    run("collect", shop.results)
    assert run("label", shop.results, "shop", 1, 2, "caused", "--reason", "it lacked a line")[0] == 0
    assert "and 1 of 1 (100%) of the sessions' own" in page(shop)
    shop.say_merged(3)
    run("collect", shop.results)
    code, _, err = run("label", shop.results, "shop", 2, 3, "caused", "--reason", "x")
    assert code == 2 and "#2 is someone else's" in err


def test_a_title_with_an_odd_line_character_does_not_break_the_log(shop: Any, run: Run) -> None:
    shop.say_merged(1, "One\u2028two\u0085three")
    run("collect", shop.results)
    assert run("collect", shop.results)[1] == "shop: 0 tickets, 0 pull requests, 0 suspects added\n"


def test_a_repo_can_leave_out_its_pull_request_counts(shop: Any, run: Run, tmp_path: Path) -> None:
    (tmp_path / "counter.py").write_text("raise SystemExit('asked')", encoding="utf-8")
    shop.settings["pr_stats"] = "../counter.py"
    shop.save_settings()
    code, _, err = run("report", shop.results, "--month", "2026-12")
    assert code == 2 and "asked" in err
    shop.settings["repos"][0]["pr_stats"] = False
    shop.save_settings()
    assert run("report", shop.results, "--month", "2026-12")[0] == 0


def test_another_months_rows_stay_out(shop: Any, run: Run) -> None:
    ready(shop, run)
    text = score_report.render(score_log.read_log(shop.results), "2027-01", date(2027, 1, 5), score_report.Outside())
    assert "**Right the first time:** none" in text and "Add four" not in text and "Not final" not in text


def test_report_writes_the_page_with_what_the_other_scripts_print(shop: Any, run: Run, tmp_path: Path) -> None:
    """The counter is a stand-in; the check count comes from make-it-a-check's real script, on a repo with no log."""
    counter = tmp_path / "counter.py"
    counter.write_text("import json, sys\nassert sys.argv[1:] == ['--repo', 'someone/shop', '--json']\n"
                       "print(json.dumps({'months': {'2026-12': {'opened': 7}}}))\n", encoding="utf-8")
    shop.settings["pr_stats"] = "../counter.py"
    shop.save_settings()
    ready(shop, run)
    code, out, err = run("report", shop.results, "--month", "2026-12", "--shipped", "A page for Ünal ✓")
    assert (code, err) == (0, "") and "2026-12.md" in out
    text = (shop.results / "2026-12.md").read_text(encoding="utf-8")
    assert text.startswith("# Scorecard: December 2026\n")
    assert "| shop | 7 | 0 | 0 | 0 | 0 | 0 |" in text
    assert "so far: **0** (none yet)" in text and "**What shipped:** A page for Ünal ✓" in text
    run("report", shop.results, "--month", "2026-12")
    assert "A page for Ünal ✓" in (shop.results / "2026-12.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("line, says", [
    ("not json", "line 1 is not JSON"),
    (json.dumps({"type": "guess"}), "line 1 is not a row of the log"),
    (json.dumps({"type": "suspect", "repo": "shop", "pr": 1}), "line 1 has no fixed_by, lines"),
])
def test_a_broken_log_is_refused(shop: Any, run: Run, line: str, says: str) -> None:
    (shop.results / "verdicts.jsonl").write_text(line + "\n", encoding="utf-8")
    code, _, err = run("unread", shop.results)
    assert code == 2 and says in err


@pytest.mark.parametrize("change, says", [
    ({"since": "December"}, "since is not a date"),
    ({"repos": None}, "repos is not a JSON list"),
    ({"repos": [{"name": "shop"}]}, "folder is missing"),
])
def test_broken_settings_are_refused(shop: Any, run: Run, change: dict[str, Any], says: str) -> None:
    shop.settings |= change
    shop.save_settings()
    code, _, err = run("collect", shop.results)
    assert code == 2 and says in err


def test_a_month_that_is_none_is_refused(shop: Any, run: Run) -> None:
    code, _, err = run("report", shop.results, "--month", "2026-13")
    assert code == 2 and "--month is not a month" in err
    assert list(shop.results.glob("*.md")) == []


def test_unread_says_a_folder_without_settings(run: Run, tmp_path: Path) -> None:
    code, _, err = run("unread", tmp_path)
    assert code == 2 and "scorecard.json" in err
