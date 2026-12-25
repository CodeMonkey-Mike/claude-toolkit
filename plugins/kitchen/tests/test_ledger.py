"""Tests for the kitchen ledger (scripts/ledger.py), each in its own temp folder."""
import importlib.util
import json
import subprocess
import sys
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


# What the file holds, and what the script does when it is old or broken. Written before the ledger got its types
# (order T19), against the untouched script: a crash pinned here is what the script does today, not what it should do.
AT = "2026-12-25 10:00:00Z"

WHOLE_FILE = """\
{
 "title": "S1: the café order",
 "order": ".kitchen/orders/s1.md",
 "started": "2026-12-25 10:00:00Z",
 "updated": "2026-12-25 10:00:00Z",
 "finished": "2026-12-25 10:00:00Z",
 "waiting": "Mike: may T2 go?",
 "tickets": [
  {
   "id": "T1",
   "title": "first",
   "state": "merged",
   "branch": "kitchen/s1-T1",
   "pr": "14",
   "after": [],
   "note": "clean",
   "counts": {
    "cook_round": 1,
    "taster_fail": 0,
    "bot_round": 0
   },
   "history": [
    "2026-12-25 10:00:00Z planned",
    "2026-12-25 10:00:00Z cooking",
    "2026-12-25 10:00:00Z merged: clean"
   ]
  },
  {
   "id": "T2",
   "title": "second",
   "state": "dropped",
   "branch": "",
   "pr": "",
   "after": [
    "T1"
   ],
   "note": "",
   "counts": {
    "cook_round": 0,
    "taster_fail": 1,
    "bot_round": 0
   },
   "history": [
    "2026-12-25 10:00:00Z planned",
    "2026-12-25 10:00:00Z dropped"
   ]
  }
 ],
 "decisions": [
  "2026-12-25 10:00:00Z kept it"
 ],
 "found": [
  "utils.py:40"
 ],
 "timeline": [
  "2026-12-25 10:00:00Z ledger started for .kitchen/orders/s1.md",
  "2026-12-25 10:00:00Z T1 planned: first",
  "2026-12-25 10:00:00Z T2 planned: second (after T1)",
  "2026-12-25 10:00:00Z T1 cooking",
  "2026-12-25 10:00:00Z T1 merged (PR #14): clean",
  "2026-12-25 10:00:00Z T2 taster_fail -> 1",
  "2026-12-25 10:00:00Z waiting on Mike: Mike: may T2 go?",
  "2026-12-25 10:00:00Z decision: kept it",
  "2026-12-25 10:00:00Z found: utils.py:40",
  "2026-12-25 10:00:00Z T2 dropped",
  "2026-12-25 10:00:00Z order finished"
 ],
 "summary": "1 of 2 merged"
}
"""


def test_the_whole_file_keeps_its_keys_and_layout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ledger, "now", lambda: AT)
    k = tmp_path / "k"
    for name, *rest in [
        ["init", "--order", ".kitchen/orders/s1.md", "--title", "S1: the café order"],
        ["add", "T1", "first"],
        ["add", "T2", "second", "--after", "T1"],
        ["set", "T1", "cooking", "--branch", "kitchen/s1-T1"],
        ["set", "T1", "merged", "--pr", "#14", "--note", "clean"],
        ["bump", "T2", "taster_fail"],
        ["waiting", "Mike: may T2 go?"],
        ["decision", "kept it"],
        ["found", "utils.py:40"],
        ["set", "T2", "dropped"],
        ["done", "--summary", "1 of 2 merged"],
    ]:
        assert run(name, k, *rest) == 0
    assert (k / "ledger.json").read_text(encoding="utf-8") == WHOLE_FILE


# A ledger as the script's first version (0.1.0) wrote it: no `found`.
OLD_KEYS = ["title", "order", "started", "updated", "finished", "waiting", "tickets", "decisions", "timeline", "summary"]
OLD_FILE = """\
{"title": "S0", "order": "orders/s0.md", "started": "2026-12-10 09:00:00Z", "updated": "2026-12-10 09:30:00Z",
 "finished": "", "waiting": "", "tickets": [{"id": "T1", "title": "first", "state": "merged", "branch": "", "pr": "3",
 "after": [], "note": "", "counts": {"cook_round": 1, "taster_fail": 0, "bot_round": 0},
 "history": ["2026-12-10 09:00:00Z planned"]}], "decisions": [], "timeline": ["2026-12-10 09:00:00Z ledger started"],
 "summary": ""}
"""


@pytest.fixture
def old(tmp_path: Path) -> Path:
    k = tmp_path / "old"
    k.mkdir()
    (k / "ledger.json").write_text(OLD_FILE, encoding="utf-8")
    return k


def test_a_ledger_from_before_found_is_shown(old: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run("show", old) == 0
    page = capsys.readouterr().out
    assert "**1 of 1 merged**" in page and "| T1 | first | merged |  | #3 | 1 | 0 | 0 |  |" in page
    assert "Found along the way" not in page
    assert (old / "ledger.json").read_text(encoding="utf-8") == OLD_FILE


@pytest.mark.parametrize(("command", "last_event"), [
    (["add", "T2", "second"], "T2 planned: second"),
    (["set", "T1", "tasting"], "T1 tasting"),
    (["bump", "T1", "bot_round"], "T1 bot_round -> 1"),
    (["waiting", "Mike: go?"], "waiting on Mike: Mike: go?"),
    (["decision", "kept it"], "decision: kept it"),
    (["done", "--summary", "all in"], "order finished"),
])
def test_a_ledger_from_before_found_still_takes_every_command(old: Path, command: list[str], last_event: str) -> None:
    assert run(command[0], old, *command[1:]) == 0
    led = state(old)
    assert led["timeline"][-1].split(" ", 2)[2] == last_event
    assert list(led) == OLD_KEYS  # the field it lacks isn't made up for it


COMMANDS = [["show"], ["add", "T9", "x"], ["set", "T1", "tasting"], ["bump", "T1", "bot_round"], ["waiting", "x"],
            ["decision", "x"], ["done", "--summary", "x"]]


@pytest.mark.parametrize("command", COMMANDS, ids=lambda c: c[0])
@pytest.mark.parametrize(("text", "error"), [
    ("", json.JSONDecodeError), ("{not json", json.JSONDecodeError),
    ("[]", TypeError), ("null", TypeError), ('"text"', TypeError), ("5", TypeError), ("{}", KeyError),
])
def test_a_broken_ledger_stops_the_command_and_stays_as_it_was(
    d: Path, text: str, error: type[Exception], command: list[str], capsys: pytest.CaptureFixture[str],
) -> None:
    page = md(d)
    capsys.readouterr()
    (d / "ledger.json").write_text(text, encoding="utf-8")
    with pytest.raises(error):
        run(command[0], d, *command[1:])
    assert (d / "ledger.json").read_text(encoding="utf-8") == text and md(d) == page
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(("text", "error"), [
    ("", json.JSONDecodeError), ("{not json", json.JSONDecodeError), ("[]", AttributeError), ("null", AttributeError),
    ("{}", KeyError), ('{"found": "text"}', AttributeError),
])
def test_found_on_a_broken_ledger_stops_too(d: Path, text: str, error: type[Exception]) -> None:
    (d / "ledger.json").write_text(text, encoding="utf-8")
    with pytest.raises(error):
        run("found", d, "x")
    assert (d / "ledger.json").read_text(encoding="utf-8") == text


@pytest.mark.parametrize(("text", "last_line"), [
    ("{not json", "json.decoder.JSONDecodeError: Expecting property name enclosed in double quotes: line 1 column 2 (char 1)"),
    ("[]", "TypeError: list indices must be integers or slices, not str"),
])
def test_a_broken_ledger_ends_the_process_with_1_and_prints_nothing(tmp_path: Path, text: str, last_line: str) -> None:
    (tmp_path / "ledger.json").write_text(text, encoding="utf-8")
    p = subprocess.run([sys.executable, ledger.__file__, "show", str(tmp_path)], capture_output=True, text=True, check=False)
    assert (p.returncode, p.stdout, p.stderr.splitlines()[-1]) == (1, "", last_line)


def test_no_ledger_yet_is_said_not_crashed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run("show", tmp_path) == 1
    assert capsys.readouterr().err == f"LEDGER: no ledger in {tmp_path}: start one with `init`\n"


def test_an_unknown_ticket_is_refused_with_the_ones_there_are(d: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run("set", d, "T9", "cooking") == 1
    assert capsys.readouterr().err == "LEDGER: no ticket T9 in this ledger (it has: none)\n"
    run("add", d, "T1", "x")
    run("add", d, "T2", "y")
    assert run("bump", d, "T9", "bot_round") == 1
    assert capsys.readouterr().err == "LEDGER: no ticket T9 in this ledger (it has: T1, T2)\n"


def test_a_ledger_whose_page_cannot_be_built_is_saved_without_it(d: Path) -> None:
    page = md(d)
    led = state(d)
    del led["decisions"]
    (d / "ledger.json").write_text(json.dumps(led), encoding="utf-8")
    with pytest.raises(KeyError):
        run("waiting", d, "Mike: go?")
    assert state(d)["waiting"] == "Mike: go?" and md(d) == page  # ledger.json is written first, then the page


@pytest.mark.parametrize("fresh", [[], ["--fresh"]], ids=["plain", "fresh"])
@pytest.mark.parametrize(("text", "error"), [
    ("", json.JSONDecodeError), ("{not json", json.JSONDecodeError), ("[]", AttributeError), ("null", AttributeError),
    ('{"started": 5}', AttributeError),
])
def test_init_over_a_broken_ledger_stops_and_moves_nothing(
    d: Path, text: str, error: type[Exception], fresh: list[str],
) -> None:
    (d / "ledger.json").write_text(text, encoding="utf-8")
    with pytest.raises(error):
        run("init", d, "--order", "o2.md", "--title", "second", *fresh)
    assert (d / "ledger.json").read_text(encoding="utf-8") == text and not list(d.glob("ledger-*"))


@pytest.mark.parametrize("text", [
    "{}", '{"order": null, "finished": null}', '{"order": 5, "tickets": "text"}', '{"title": "“S1”"}',
])
def test_init_over_a_ledger_without_order_or_start_moves_it_aside_as_old(
    d: Path, text: str, capsys: pytest.CaptureFixture[str],
) -> None:
    (d / "ledger.json").write_text(text, encoding="utf-8")
    capsys.readouterr()
    assert run("init", d, "--order", "o2.md", "--title", "second") == 0
    assert capsys.readouterr().out == f"ledger: ledger started in {d} (the earlier ledger is now ledger-old.*)\n"
    assert (d / "ledger-old.json").read_text(encoding="utf-8") == text and (d / "ledger-old.md").is_file()
    assert state(d)["title"] == "second"


def test_a_ledger_that_does_not_say_finished_is_unfinished(old: Path, capsys: pytest.CaptureFixture[str]) -> None:
    led = json.loads(OLD_FILE)
    del led["finished"]
    (old / "ledger.json").write_text(json.dumps(led), encoding="utf-8")
    assert run("init", old, "--order", "orders/s0.md", "--title", "again") == 1
    assert capsys.readouterr().err == (
        "LEDGER: this order's ledger is unfinished (1 of 1 merged). Pick it up: `show`, then carry on from each open "
        "ticket. To start the order over: `init --fresh`.\n")
    del led["tickets"]
    (old / "ledger.json").write_text(json.dumps(led), encoding="utf-8")
    with pytest.raises(KeyError):
        run("init", old, "--order", "orders/s0.md", "--title", "again")
    assert not list(old.glob("ledger-*"))
