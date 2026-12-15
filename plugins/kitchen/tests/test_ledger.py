"""Tests for the kitchen ledger (scripts/ledger.py), each in its own temp folder."""
import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

_spec = importlib.util.spec_from_file_location("ledger", Path(__file__).resolve().parent.parent / "scripts" / "ledger.py")
assert _spec is not None and _spec.loader is not None
ledger: Any = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ledger)


def run(*args: str | Path) -> int:
    return ledger.main([str(a) for a in args])


def state(d: Path) -> dict[str, Any]:
    return json.loads((d / "ledger.json").read_text(encoding="utf-8"))


def md(d: Path) -> str:
    return (d / "ledger.md").read_text(encoding="utf-8")


@pytest.fixture
def d(tmp_path: Path) -> Path:
    k = tmp_path / ".kitchen"
    assert run("init", k, "--order", ".kitchen/orders/s1.md", "--title", "S1 pilot") == 0
    return k


def test_init_writes_both_files_and_nothing_waits(d: Path) -> None:
    led = state(d)
    assert led["title"] == "S1 pilot" and led["tickets"] == [] and led["waiting"] == ""
    assert "**Waiting on Mike:** nothing" in md(d)
    assert "**0 of 0 merged**" in md(d)


def test_a_ticket_moves_through_the_states_and_the_count_follows(d: Path) -> None:
    assert run("add", d, "T1", "persona-lint fails on an em dash") == 0
    assert run("set", d, "T1", "cooking", "--branch", "kitchen/s1-T1") == 0
    assert run("set", d, "T1", "tasting") == 0
    assert run("set", d, "T1", "at-the-pass", "--pr", "#14") == 0
    assert run("set", d, "T1", "merged") == 0
    t = state(d)["tickets"][0]
    assert t["state"] == "merged" and t["branch"] == "kitchen/s1-T1" and t["pr"] == "14"
    assert [h.split(" ", 2)[2] for h in t["history"]] == ["planned", "cooking", "tasting", "at-the-pass", "merged"]
    assert "**1 of 1 merged**" in md(d)
    assert "| T1 | persona-lint fails on an em dash | merged | `kitchen/s1-T1` | #14 |" in md(d)


def test_cook_rounds_count_each_return_to_cooking(d: Path) -> None:
    run("add", d, "T1", "x")
    run("set", d, "T1", "cooking")
    run("set", d, "T1", "tasting")
    run("bump", d, "T1", "taster_fail")
    run("set", d, "T1", "cooking", "--note", "taster: the test passes with the rule off")
    run("set", d, "T1", "cooking")  # still cooking: not a new round
    counts = state(d)["tickets"][0]["counts"]
    assert counts == {"cook_round": 2, "taster_fail": 1, "bot_round": 0}


def test_waiting_line_is_set_shown_first_and_cleared(d: Path) -> None:
    assert run("waiting", d, "Mike: may T3 change the grader's exit code?") == 0
    text = md(d)
    assert "**Waiting on Mike:** Mike: may T3 change the grader's exit code?" in text
    assert text.index("Waiting on Mike") < text.index("| Ticket |")
    assert run("waiting", d, "--clear") == 0
    assert "**Waiting on Mike:** nothing" in md(d)


def test_bad_input_is_refused_and_changes_nothing(d: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run("add", d, "T1", "x")
    before = (d / "ledger.json").read_text(encoding="utf-8")
    assert run("set", d, "T1", "cooked") == 1  # not a state
    assert run("set", d, "T9", "cooking") == 1  # no such ticket
    assert run("bump", d, "T1", "taste_fail") == 1  # not a counter
    assert run("add", d, "T1", "again") == 1  # duplicate id
    assert run("add", d, "T2", "y", "--after", "T7") == 1  # unknown dependency
    assert run("waiting", d) == 1  # neither text nor --clear
    assert (d / "ledger.json").read_text(encoding="utf-8") == before
    assert "LEDGER:" in capsys.readouterr().err


def test_done_needs_every_ticket_settled(d: Path) -> None:
    run("add", d, "T1", "x")
    run("add", d, "T2", "y", "--after", "T1")
    run("set", d, "T1", "merged")
    assert run("done", d, "--summary", "early") == 1
    run("set", d, "T2", "blocked", "--note", "the grader can't be fed a file")
    assert run("done", d, "--summary", "1 of 2 merged; T2 blocked") == 0
    led = state(d)
    assert led["finished"] and led["summary"] == "1 of 2 merged; T2 blocked"
    assert "## Summary" in md(d) and "1 blocked" in md(d)
    assert led["tickets"][1]["after"] == ["T1"]


def test_a_new_init_moves_the_old_ledger_aside(d: Path) -> None:
    run("add", d, "T1", "x")
    run("decision", d, "kept the old exit codes")
    assert run("init", d, "--order", "o2.md", "--title", "second order") == 0
    olds = sorted(p.name for p in d.glob("ledger-*"))
    assert len(olds) == 2 and {p.rsplit(".", 1)[1] for p in olds} == {"json", "md"}
    assert state(d)["title"] == "second order" and state(d)["tickets"] == []
    old_json = next(p for p in d.glob("ledger-*.json"))
    assert json.loads(old_json.read_text(encoding="utf-8"))["decisions"][0].endswith("kept the old exit codes")


def test_a_pipe_in_a_title_does_not_break_the_table(d: Path) -> None:
    run("add", d, "T1", "a | b")
    row = next(line for line in md(d).splitlines() if line.startswith("| T1 "))
    assert row.count("|") == 10  # 9 cells


def test_an_unfinished_order_is_picked_up_not_started_again(d: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run("add", d, "T1", "x")
    run("set", d, "T1", "merged")
    run("add", d, "T2", "y")
    before = (d / "ledger.json").read_text(encoding="utf-8")
    assert run("init", d, "--order", "./.kitchen/orders/s1.md", "--title", "S1 again") == 1  # the same order file
    assert (d / "ledger.json").read_text(encoding="utf-8") == before and not list(d.glob("ledger-*"))
    assert "1 of 2 merged" in capsys.readouterr().err
    assert run("init", d, "--order", ".kitchen/orders/s1.md", "--title", "S1 over", "--fresh") == 0
    assert state(d)["title"] == "S1 over" and len(list(d.glob("ledger-*"))) == 2


def test_a_finished_order_may_start_again(d: Path) -> None:
    run("add", d, "T1", "x")
    run("set", d, "T1", "merged")
    run("done", d, "--summary", "1 of 1 merged")
    assert run("init", d, "--order", ".kitchen/orders/s1.md", "--title", "S1 again") == 0
    assert state(d)["tickets"] == [] and not state(d)["finished"]


def test_found_lists_what_the_tasters_saw_outside_the_tickets(d: Path) -> None:
    assert "Found along the way" not in md(d)
    assert run("found", d, "T2's taster: utils.py:40 swallows every error") == 0
    text = md(d)
    assert "## Found along the way\n\n- T2's taster: utils.py:40 swallows every error\n" in text
    assert text.index("## Found along the way") < text.index("## Timeline")
    assert state(d)["found"] == ["T2's taster: utils.py:40 swallows every error"]


def test_found_works_on_a_ledger_written_before_it_existed(d: Path) -> None:
    led = state(d)
    del led["found"]
    (d / "ledger.json").write_text(json.dumps(led), encoding="utf-8")
    assert run("found", d, "a note") == 0
    assert state(d)["found"] == ["a note"]
