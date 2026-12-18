"""Tests for mistakes.py's add, count and repeats, run in this process on a log in pytest's temp folder (always with
--root, so no test writes into a real repo). test_cli.py runs it as a real command.

Every expected row, file and line is written out as literal text: no test runs the script's own formatting to build
what it expects.

Run:  python -m pytest -q -p no:cacheprovider plugins/make-it-a-check/tests
"""
from __future__ import annotations

import errno
import importlib.util
import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any, NamedTuple

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "mistakes.py"
_spec = importlib.util.spec_from_file_location("mistakes", SCRIPT)
assert _spec is not None and _spec.loader is not None
mistakes: Any = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mistakes)

HEAD = ("| # | Date | What happened | Fix | Check, or why no check | Same as |\n"
        "| --- | --- | --- | --- | --- | --- |\n")
NEW_LOG = ("# Agent mistakes\n"
           "\n"
           "One row per mistake an agent was corrected on, with the check that now catches it, or for `prose` why no "
           "check can. The make-it-a-check plugin writes the rows: add one with its `add` command, never by hand.\n"
           "\n" + HEAD)
NO_REPEATS = "no repeats: no mistake logged twice or more is still only prose\n"
# Each command, for a refusal of the log or its config, which all three make.
EVERY_COMMAND = (("add", "--what", "x", "--kind", "prose", "--reason", "r", "--same-as", "2"), ("count",), ("repeats",))


class Done(NamedTuple):
    code: int
    out: str
    err: str


Run = Callable[..., Done]


@pytest.fixture
def run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Run:
    """mistakes.py's main() with these arguments and --root <tmp_path>: (exit code, stdout, stderr)."""
    def go(*args: str) -> Done:
        code = mistakes.main([*args, "--root", str(tmp_path)])
        got = capsys.readouterr()
        return Done(int(code), got.out, got.err)
    return go


def log_file(root: Path) -> Path:
    return root / "docs" / "agent-mistakes.md"


def write_log(root: Path, text: str) -> Path:
    path = log_file(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def all_files(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))


# ---------------------------------------------------------------- add


def test_add_into_a_repo_with_no_log_creates_the_file_and_its_header(tmp_path: Path, run: Run) -> None:
    done = run("add", "--what", "Pushed straight to master", "--kind", "hook", "--check", ".githooks/pre-push",
               "--date", "2026-12-17")
    row = "| 1 | 2026-12-17 | Pushed straight to master | hook | .githooks/pre-push | |\n"
    assert done == (0, row, "")
    assert log_file(tmp_path).read_bytes() == (NEW_LOG + row).encode("utf-8")


def test_add_into_an_existing_log_keeps_the_earlier_rows(tmp_path: Path, run: Run) -> None:
    """Its own title and intro, a compact --- line and two rows: every byte stays, and the new row is number 3."""
    old = ("# What our agents got wrong\n\nKept since the spring.\n\n"
           "|#|Date|What happened|Fix|Check, or why no check|Same as|\n"
           "|---|---|---|---|---|---|\n"
           "| 1 | 2026-11-02 | Left a print() in a hook | lint | ruff.toml | |\n"
           "| 2 | 2026-11-20 | Said done before the tests ran | prose | judgement: when is it done | |\n")
    path = write_log(tmp_path, old)
    done = run("add", "--what", "Left a print() in a script", "--kind", "lint", "--check", "ruff.toml",
               "--same-as", "1", "--date", "2026-12-17")
    row = "| 3 | 2026-12-17 | Left a print() in a script | lint | ruff.toml | 1 |\n"
    assert done == (0, row, "")
    assert path.read_bytes() == (old + row).encode("utf-8")


def test_add_puts_the_row_under_the_table_and_keeps_what_follows_it(tmp_path: Path, run: Run) -> None:
    old = "# Mistakes\n\n" + HEAD + "| 1 | 2026-11-02 | Wrote to D: | hook | hooks/no_d.py | |\n\nNotes below.\n"
    path = write_log(tmp_path, old)
    assert run("add", "--what", "Skipped the tests", "--kind", "test", "--date", "2026-12-17").code == 0
    assert path.read_text(encoding="utf-8") == (
        "# Mistakes\n\n" + HEAD + "| 1 | 2026-11-02 | Wrote to D: | hook | hooks/no_d.py | |\n"
        "| 2 | 2026-12-17 | Skipped the tests | test | | |\n\nNotes below.\n")


def test_add_after_a_last_line_with_no_newline(tmp_path: Path, run: Run) -> None:
    path = write_log(tmp_path, HEAD + "| 1 | 2026-11-02 | Wrote to D: | hook | hooks/no_d.py | |")
    assert run("add", "--what", "Skipped the tests", "--kind", "test", "--date", "2026-12-17").code == 0
    assert path.read_text(encoding="utf-8") == (
        HEAD + "| 1 | 2026-11-02 | Wrote to D: | hook | hooks/no_d.py | |\n| 2 | 2026-12-17 | Skipped the tests | test | | |\n")


def test_add_keeps_a_file_with_crlf_line_ends_as_it_was(tmp_path: Path, run: Run) -> None:
    old = HEAD.replace("\n", "\r\n") + "| 1 | 2026-11-02 | Wrote to D: | hook | hooks/no_d.py | |\r\n"
    path = write_log(tmp_path, old)
    assert run("add", "--what", "Skipped the tests", "--kind", "test", "--date", "2026-12-17").code == 0
    assert path.read_bytes() == (old + "| 2 | 2026-12-17 | Skipped the tests | test | | |\r\n").encode("utf-8")


def test_an_empty_log_file_gets_the_header(tmp_path: Path, run: Run) -> None:
    path = write_log(tmp_path, "\n")
    assert run("add", "--what", "Skipped the tests", "--kind", "test", "--date", "2026-12-17").code == 0
    assert path.read_text(encoding="utf-8") == NEW_LOG + "| 1 | 2026-12-17 | Skipped the tests | test | | |\n"


def test_pipes_and_line_breaks_stay_inside_their_cells(tmp_path: Path, run: Run) -> None:
    """A pipe is escaped and a line break folded on the way in; reading back splits only on unescaped pipes."""
    first = run("add", "--what", "Piped a | b\ninto  sort", "--kind", "prose", "--reason", "a | pipe\r\nis taste",
                "--date", "2026-12-01")
    assert first == (0, "| 1 | 2026-12-01 | Piped a \\| b into sort | prose | a \\| pipe is taste | |\n", "")
    second = run("add", "--what", "Piped again", "--kind", "prose", "--reason", "taste", "--same-as", "1",
                 "--date", "2026-12-02")
    assert second.code == 0, second.err
    assert run("repeats") == (0, "rows 1, 2: Piped a | b into sort\n", "")
    assert run("add", "--what", "w", "--kind", "lint", "--check", "lint|x.py", "--date", "2026-12-03") == (
        0, "| 3 | 2026-12-03 | w | lint | lint\\|x.py | |\n", "")
    assert run("count") == (0, "1\n", "")
    assert log_file(tmp_path).read_text(encoding="utf-8").count("\n") == NEW_LOG.count("\n") + 3


def test_add_without_a_date_writes_today(tmp_path: Path, run: Run) -> None:
    """The day is read before and after the run, so a run across midnight writes one of the two."""
    before = date.today().isoformat()
    done = run("add", "--what", "Skipped the tests", "--kind", "test")
    after = date.today().isoformat()
    assert (done.code, done.err) == (0, "")
    assert done.out in {f"| 1 | {day} | Skipped the tests | test | | |\n" for day in (before, after)}


@pytest.mark.parametrize(("args", "err"), [
    (["--kind", "prose"], "mistakes: a prose row needs --reason: why no check can catch this mistake\n"),
    (["--kind", "prose", "--reason", " \n "], "mistakes: a prose row needs --reason: why no check can catch this mistake\n"),
    (["--kind", "prose", "--reason", "taste", "--check", "x.py"],
     "mistakes: a prose row has no check, so --check doesn't fit: give --reason instead\n"),
    (["--kind", "lint", "--reason", "taste"],
     "mistakes: --reason is for a prose row; a lint row names its check's file with --check\n"),
    (["--kind", "test", "--date", "2026-02-30"],
     "mistakes: --date '2026-02-30' is not a date: write it as YYYY-MM-DD, such as 2026-12-17\n"),
    (["--kind", "test", "--date", "17/12/2026"],
     "mistakes: --date '17/12/2026' is not a date: write it as YYYY-MM-DD, such as 2026-12-17\n"),
    (["--kind", "test", "--date", "20261217"],
     "mistakes: --date '20261217' is not a date: write it as YYYY-MM-DD, such as 2026-12-17\n"),
    (["--kind", "test", "--same-as", "1"], "mistakes: --same-as 1: docs/agent-mistakes.md has no row 1\n"),
])
def test_bad_input_writes_nothing(tmp_path: Path, run: Run, args: list[str], err: str) -> None:
    assert run("add", "--what", "Something", *args) == (2, "", err)
    assert all_files(tmp_path) == []


def test_an_empty_what_is_refused(tmp_path: Path, run: Run) -> None:
    assert run("add", "--what", " \n\t", "--kind", "test") == (
        2, "", "mistakes: --what is empty: say in one line what happened\n")
    assert all_files(tmp_path) == []


def test_same_as_must_name_a_row_that_exists(tmp_path: Path, run: Run) -> None:
    old = HEAD + "| 1 | 2026-11-02 | Wrote to D: | hook | hooks/no_d.py | |\n| 2 | 2026-11-03 | x | test | | |\n"
    path = write_log(tmp_path, old)
    for missing in ("3", "0"):
        done = run("add", "--what", "Wrote to D: again", "--kind", "hook", "--same-as", missing)
        assert done == (2, "", f"mistakes: --same-as {missing}: docs/agent-mistakes.md has no row {missing}\n")
    assert path.read_bytes() == old.encode("utf-8")


# ---------------------------------------------------------------- count


def test_count_leaves_out_prose_rows(tmp_path: Path, run: Run) -> None:
    write_log(tmp_path, HEAD + "| 1 | 2026-11-01 | a | type | pyrightconfig.json | |\n"
                               "| 2 | 2026-11-02 | b | prose | taste | |\n"
                               "| 3 | 2026-11-03 | c | lint | ruff.toml | |\n"
                               "| 4 | 2026-11-04 | d | prose | taste | 2 |\n"
                               "| 5 | 2026-11-05 | e | test | tests/test_e.py | |\n"
                               "| 6 | 2026-11-06 | f | check | scripts/check.py | |\n"
                               "| 7 | 2026-11-07 | g | hook | | |\n")
    assert run("count") == (0, "5\n", "")


def test_count_with_no_log_is_0_and_writes_nothing(tmp_path: Path, run: Run) -> None:
    assert run("count") == (0, "0\n", "")
    assert all_files(tmp_path) == []


# ---------------------------------------------------------------- repeats


def test_repeats_are_found_through_same_as_never_by_text(tmp_path: Path, run: Run) -> None:
    """Row 4 has row 1's words but no --same-as: it is another mistake, logged once."""
    write_log(tmp_path, HEAD + "| 1 | 2026-11-01 | Used an em dash | prose | style | |\n"
                               "| 2 | 2026-11-02 | Left a print() | lint | ruff.toml | |\n"
                               "| 3 | 2026-11-03 | An em dash again | prose | style | 1 |\n"
                               "| 4 | 2026-11-04 | Used an em dash | prose | style | |\n")
    assert run("repeats") == (0, "rows 1, 3: Used an em dash\n", "")


def test_repeats_join_chains_and_list_each_mistake_once(tmp_path: Path, run: Run) -> None:
    write_log(tmp_path, HEAD + "| 1 | 2026-11-01 | Used an em dash | prose | style | |\n"
                               "| 2 | 2026-11-02 | Said done too early | prose | judgement | |\n"
                               "| 3 | 2026-11-03 | An em dash again | prose | style | 1 |\n"
                               "| 4 | 2026-11-04 | Done too early again | prose | judgement | 2 |\n"
                               "| 5 | 2026-11-05 | A third em dash | prose | style | 3 |\n")
    assert run("repeats") == (0, "rows 1, 3, 5: Used an em dash\nrows 2, 4: Said done too early\n", "")


def test_a_repeat_with_one_check_in_it_is_no_longer_a_repeat(tmp_path: Path, run: Run) -> None:
    write_log(tmp_path, HEAD + "| 1 | 2026-11-01 | Used an em dash | prose | style | |\n"
                               "| 2 | 2026-11-02 | An em dash again | prose | style | 1 |\n"
                               "| 3 | 2026-11-03 | Third em dash: now a lint | lint | lint_dash.py | 2 |\n")
    assert run("repeats") == (0, NO_REPEATS, "")


def test_repeats_with_no_log_says_so(tmp_path: Path, run: Run) -> None:
    assert run("repeats") == (0, NO_REPEATS, "")
    assert all_files(tmp_path) == []


# ---------------------------------------------------------------- the log's place, and logs it refuses


def test_a_custom_log_path_from_the_config(tmp_path: Path, run: Run) -> None:
    """Its missing folders are made; the default place is never touched."""
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "make-it-a-check.json").write_text(json.dumps({"log": "notes/agents/log.md"}),
                                                                encoding="utf-8")
    done = run("add", "--what", "Wrote to D:", "--kind", "hook", "--date", "2026-12-17")
    assert done == (0, "| 1 | 2026-12-17 | Wrote to D: | hook | | |\n", "")
    assert all_files(tmp_path) == [".claude", ".claude/make-it-a-check.json", "notes", "notes/agents",
                                   "notes/agents/log.md"]
    log = tmp_path / "notes" / "agents" / "log.md"
    assert log.read_text(encoding="utf-8") == NEW_LOG + "| 1 | 2026-12-17 | Wrote to D: | hook | | |\n"
    assert run("count") == (0, "1\n", "")
    done = run("add", "--what", "x", "--kind", "test", "--same-as", "2")
    assert done.err == "mistakes: --same-as 2: notes/agents/log.md has no row 2\n"


def test_a_config_without_a_log_uses_the_default(tmp_path: Path, run: Run) -> None:
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "make-it-a-check.json").write_text("{}", encoding="utf-8")
    assert run("add", "--what", "Wrote to D:", "--kind", "hook", "--date", "2026-12-17").code == 0
    assert log_file(tmp_path).is_file()


CONFIG = ".claude/make-it-a-check.json"


@pytest.mark.parametrize(("config", "err"), [
    ('{"log": "docs/a.md"', f"mistakes: {CONFIG} is not a JSON file this script can read: Expecting ',' delimiter: "
                            "line 1 column 20 (char 19)\n"),
    ('["docs/a.md"]', f'mistakes: {CONFIG} must hold one JSON object, such as {{"log": "docs/agent-mistakes.md"}}\n'),
    ('{"log": 5}', f'mistakes: {CONFIG}: "log" must be text: a path from the repo root, such as '
                   '"docs/agent-mistakes.md"\n'),
    ('{"log": ""}', f'mistakes: {CONFIG}: "log" must be text: a path from the repo root, such as '
                    '"docs/agent-mistakes.md"\n'),
    ('{"log": "C:/logs/a.md"}', f"mistakes: {CONFIG}: \"log\" is 'C:/logs/a.md', an absolute path: give a path "
                                "from the repo root\n"),
    ('{"log": "/logs/a.md"}', f"mistakes: {CONFIG}: \"log\" is '/logs/a.md', an absolute path: give a path from "
                              "the repo root\n"),
    ('{"log": "../a.md"}', f"mistakes: {CONFIG}: \"log\" is '../a.md', which leaves the repo root: give a path "
                           "inside it\n"),
    ('{"log": "docs/../../a.md"}', f"mistakes: {CONFIG}: \"log\" is 'docs/../../a.md', which leaves the repo root: "
                                   "give a path inside it\n"),
])
def test_a_config_it_cannot_use_writes_nothing(tmp_path: Path, run: Run, config: str, err: str) -> None:
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "make-it-a-check.json").write_text(config, encoding="utf-8")
    for args in (("add", "--what", "x", "--kind", "test"), ("count",), ("repeats",)):
        assert run(*args) == (2, "", err)
    assert all_files(tmp_path) == [".claude", ".claude/make-it-a-check.json"]
    assert not (tmp_path.parent / "a.md").exists()


@pytest.mark.parametrize(("config", "err"), [
    (b'{"log": "caf\xe9.md"}', "'utf-8' codec can't decode byte 0xe9"),
    (None, "[Errno "),
], ids=["not UTF-8", "a folder"])
def test_a_config_it_cannot_read_writes_nothing(tmp_path: Path, run: Run, config: bytes | None, err: str) -> None:
    """A config that isn't UTF-8 (cp1252's é), or a folder by its name. The OS's own words after "[Errno " differ
    (Windows: Permission denied; Linux: Is a directory), so only the message's start is checked, and its one line."""
    path = tmp_path / ".claude" / "make-it-a-check.json"
    path.parent.mkdir()
    if config is None:
        path.mkdir()
    else:
        path.write_bytes(config)
    for args in EVERY_COMMAND:
        done = run(*args)
        assert (done.code, done.out, done.err.count("\n")) == (2, "", 1)
        assert done.err.startswith(f"mistakes: {CONFIG} is not a JSON file this script can read: {err}")
    assert all_files(tmp_path) == [".claude", ".claude/make-it-a-check.json"]
    assert path.is_dir() if config is None else path.read_bytes() == config


def test_a_log_with_no_table_is_refused_and_left_alone(tmp_path: Path, run: Run) -> None:
    old = "# Our notes\n\n| Name | Value |\n|---|---|\n| a | b |\n"
    path = write_log(tmp_path, old)
    err = ("mistakes: docs/agent-mistakes.md holds no mistake table (no line | # | Date | What happened | Fix | "
           "Check, or why no check | Same as | with its --- line under it): it may be another file, so it is left as "
           "it is; name another log in .claude/make-it-a-check.json\n")
    for args in (("add", "--what", "x", "--kind", "test"), ("count",), ("repeats",)):
        assert run(*args) == (2, "", err)
    assert path.read_bytes() == old.encode("utf-8")


NOT_A_ROW = ("line 3 is not a mistake row: it needs a row number, a kind (type, lint, test, check, hook, prose) and, "
             "in the last cell, a row number or nothing")


@pytest.mark.parametrize(("table", "err"), [
    ("| 1 | 2026-11-01 | a | lint | ruff.toml | |\n| 2 | 2026-11-02 | b | lint |\n",
     "line 4 has 4 cells, not 6: it is not a mistake row"),
    ("| 1 | 2026-11-01 | a | docs | x | |\n", NOT_A_ROW),
    ("| x | 2026-12-01 | a | prose | r | |\n", NOT_A_ROW),
    ("| 1 | 2026-12-01 | a | prose | r | abc |\n", NOT_A_ROW),
], ids=["four cells", "a kind that is no kind", "a number that is no number", "a same as that is no number"])
def test_a_row_that_is_not_a_mistake_row_is_refused(tmp_path: Path, run: Run, table: str, err: str) -> None:
    old = HEAD + table
    path = write_log(tmp_path, old)
    for args in EVERY_COMMAND:
        assert run(*args) == (2, "", f"mistakes: docs/agent-mistakes.md: {err}; fix it by hand\n")
    assert path.read_bytes() == old.encode("utf-8")


def test_two_rows_with_one_number_are_refused(tmp_path: Path, run: Run) -> None:
    """Two branches that each added row 2, merged with both rows kept: rows 2 and 3 are two mistakes, not one."""
    old = HEAD + ("| 1 | 2026-12-01 | a | lint | x | |\n"
                  "| 2 | 2026-12-02 | b | prose | r | |\n"
                  "| 2 | 2026-12-03 | c | prose | r | |\n")
    path = write_log(tmp_path, old)
    err = ("mistakes: docs/agent-mistakes.md: line 5 is row 2, as line 4 is: two rows can't share a number (as when "
           "two branches that each added a row are merged); fix it by hand: give the later row the next free number, "
           "and fix any \"same as\" that pointed at it\n")
    for args in EVERY_COMMAND:
        assert run(*args) == (2, "", err)
    assert path.read_bytes() == old.encode("utf-8")


@pytest.mark.parametrize(("table", "err"), [
    ("| 1 | 2026-12-01 | a | lint | x | |\n"
     "2 | 2026-12-02 | b | lint | y | |\n"
     "| 3 | 2026-12-03 | c | lint | z | |\n",
     "line 4 doesn't start with |: it is not a mistake row, and the table runs to its first blank line"),
    ("| 1 | 2026-12-01 | a | lint | x | |\n"
     "Notes below, with no blank line before them.\n",
     "line 4 doesn't start with |: it is not a mistake row, and the table runs to its first blank line"),
], ids=["a row's leading pipe deleted", "text right under the table"])
def test_a_line_in_the_table_that_is_not_a_row_is_refused(tmp_path: Path, run: Run, table: str, err: str) -> None:
    """Markdown ends a table only at a blank line: a line before it that isn't a row is a broken table, not its end."""
    old = HEAD + table
    path = write_log(tmp_path, old)
    for args in EVERY_COMMAND:
        assert run(*args) == (2, "", f"mistakes: docs/agent-mistakes.md: {err}; fix it by hand\n")
    assert path.read_bytes() == old.encode("utf-8")


def test_the_table_ends_at_its_first_blank_line(tmp_path: Path, run: Run) -> None:
    """A blank line of spaces ends it too; a row-like line after it is the repo's own text, kept and never counted."""
    old = HEAD + "| 1 | 2026-12-01 | a | lint | x | |\n  \n| 2 | 2026-12-02 | b | lint | y | |\n"
    path = write_log(tmp_path, old)
    assert run("count") == (0, "1\n", "")
    assert run("add", "--what", "c", "--kind", "test", "--date", "2026-12-17") == (
        0, "| 2 | 2026-12-17 | c | test | | |\n", "")
    assert path.read_text(encoding="utf-8") == (
        HEAD + "| 1 | 2026-12-01 | a | lint | x | |\n| 2 | 2026-12-17 | c | test | | |\n  \n"
        "| 2 | 2026-12-02 | b | lint | y | |\n")


@pytest.mark.parametrize(("table", "err"), [
    ("| 1 | 2026-12-01 | a | prose | r | |\n"
     "| 2 | 2026-12-02 | b | prose | r | |\n"
     "| 4 | 2026-12-04 | d | prose | r | 3 |\n", "line 5 is row 4, whose \"same as\" is 3"),
    ("| 1 | 2026-12-01 | a | prose | r | |\n"
     "| 2 | 2026-12-02 | b | prose | r | 2 |\n", "line 4 is row 2, whose \"same as\" is 2"),
    ("| 1 | 2026-12-01 | a | prose | r | 2 |\n"
     "| 2 | 2026-12-02 | b | prose | r | |\n", "line 3 is row 1, whose \"same as\" is 2"),
], ids=["a row not in the table", "the row itself", "a later row"])
def test_a_same_as_that_names_no_earlier_row_is_refused(tmp_path: Path, run: Run, table: str, err: str) -> None:
    """A row that isn't in the table, the row itself, or a later row: only a hand edit makes one.

    The row not in the table is row 3, deleted by hand while row 4 still names it. Its number is lower than 4, so only
    the "not in the table" half of the check refuses it; and row 2 is there, so EVERY_COMMAND's add would write."""
    old = HEAD + table
    path = write_log(tmp_path, old)
    for args in EVERY_COMMAND:
        assert run(*args) == (2, "", f"mistakes: docs/agent-mistakes.md: {err}: not an earlier row of the table; fix "
                                     "it by hand\n")
    assert path.read_bytes() == old.encode("utf-8")


def test_a_log_that_is_not_utf8_or_is_a_folder_is_refused(tmp_path: Path, run: Run) -> None:
    path = log_file(tmp_path)
    path.parent.mkdir()
    path.write_bytes((HEAD + "| 1 | 2026-11-01 | caf\xe9 | lint | ruff.toml | |\n").encode("cp1252"))
    assert run("count") == (2, "", "mistakes: docs/agent-mistakes.md is not UTF-8 text: it may be another file, so "
                                   "it is left as it is\n")
    path.unlink()
    path.mkdir()
    assert run("add", "--what", "x", "--kind", "test") == (
        2, "", "mistakes: docs/agent-mistakes.md is a folder, not a mistake log\n")


def test_a_log_it_cannot_write_is_refused(tmp_path: Path, run: Run) -> None:
    """docs is a file, so docs/agent-mistakes.md can't be made. Only add writes. The OS's own words after the message's
    start differ (Windows: Cannot create a file when that file already exists; Linux: File exists)."""
    docs = tmp_path / "docs"
    docs.write_bytes(b"a file, not a folder\n")
    done = run("add", "--what", "x", "--kind", "test")
    assert (done.code, done.out, done.err.count("\n")) == (2, "", 1)
    assert done.err.startswith("mistakes: can't write docs/agent-mistakes.md: ")
    assert all_files(tmp_path) == ["docs"]
    assert docs.read_bytes() == b"a file, not a folder\n"


def test_a_log_it_cannot_read_is_refused(tmp_path: Path, run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    """A log that is there but can't be read, as one another program holds locked: reading its bytes fails."""
    old = HEAD + "| 1 | 2026-11-01 | a | prose | r | |\n| 2 | 2026-11-02 | b | prose | r | |\n"
    path = write_log(tmp_path, old)

    def refuse(_: Path) -> bytes:
        raise OSError(errno.EACCES, "Permission denied")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", refuse)
        for args in EVERY_COMMAND:
            assert run(*args) == (2, "", "mistakes: can't read docs/agent-mistakes.md: Permission denied\n")
    assert path.read_bytes() == old.encode("utf-8")


def test_a_root_that_is_no_folder(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    missing = tmp_path / "missing"
    assert mistakes.main(["count", "--root", str(missing)]) == 2
    assert capsys.readouterr().err == f"mistakes: --root {missing} is not a folder\n"
