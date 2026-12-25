"""Tests for what code_limits.py does with a rules file or a baseline of the wrong shape (a key that is missing or of
another type, an entry that is no text, no JSON, bytes that aren't UTF-8), and for the baseline as it writes it. Each
runs the script as a repo's check does and compares the exit code, stdout and stderr word for word: those are what the
other repos' checks and the Stop hook show.

Run:  python -m pytest -q -p no:cacheprovider plugins/code-limits/tests/test_rules_and_baseline_files.py
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from test_code_limits import LIMITS, cl, long_function, run, write

# ---------------------------------------------------------------- a rules file of the wrong shape


def rules_file(repo: Path, raw: bytes) -> None:
    (repo / cl.RULES).write_bytes(raw)


def rules_with(repo: Path, **changes: object) -> None:
    """The repo's rules file, with these keys changed or added."""
    rules = {"files": ["**/*.py"], "exclude": ["vendor/**"], "limits": LIMITS, **changes}
    rules_file(repo, json.dumps(rules).encode("utf-8"))


def rules_without(repo: Path, key: str) -> None:
    rules = {"files": ["**/*.py"], "exclude": ["vendor/**"], "limits": LIMITS}
    rules_file(repo, json.dumps({k: v for k, v in rules.items() if k != key}).encode("utf-8"))


def outcome(r: subprocess.CompletedProcess[str]) -> tuple[int, str, str]:
    return r.returncode, r.stdout, r.stderr


def crash(r: subprocess.CompletedProcess[str]) -> str:
    """The error Python itself ends the script with: exit 1, nothing on stdout, and a traceback with this last line."""
    assert r.returncode == 1 and r.stdout == "" and r.stderr.startswith("Traceback (most recent call last):")
    return r.stderr.splitlines()[-1]


OVER = f"CODE LIMITS: 1 over the limits (rules: {cl.RULES}):\n"
ADVICE = ("Split the function or the file so each part does one thing, and move shared pieces where they belong. "
          f"Never raise a limit or add to {cl.BASELINE} to pass: the baseline only shrinks.\n")
BIG = (1, OVER + "  - big.py: 31 lines (limit 30)\n" + ADVICE, "")
OK = (0, "", "")


@pytest.fixture
def big(tmp_path: Path) -> Path:
    """A stand-in repo with one file over the limit: a check that looked at nothing doesn't pass for a clean one."""
    root = tmp_path / "repo"
    (root / ".claude").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    rules_with(root)
    write(root, "ok.py", "def f(x):\n    return x\n")
    write(root, "big.py", "x = 1\n" * 31)
    return root


def test_a_rules_file_of_the_right_shape_is_the_sample_the_others_change(big: Path) -> None:
    rules_with(big, about="a note", other=[3])
    assert outcome(run(big)) == BIG
    assert outcome(run(big, "big.py")) == BIG
    assert outcome(run(big, "ok.py")) == OK


def test_no_rules_file_is_exit_2(big: Path) -> None:
    (big / cl.RULES).unlink()
    assert outcome(run(big)) == (2, "", f"CODE LIMITS: no rules file at {cl.RULES}\n")


@pytest.mark.parametrize(("raw", "problem"), [
    (b"", "Expecting value: line 1 column 1 (char 0)"),
    (b"files", "Expecting value: line 1 column 1 (char 0)"),
    (b'{"files": []} []', "Extra data: line 1 column 15 (char 14)"),
    (b"\xef\xbb\xbf{}", "Unexpected UTF-8 BOM (decode using utf-8-sig): line 1 column 1 (char 0)"),
    (b'{"files": "\xff"}', "'utf-8' codec can't decode byte 0xff in position 11: invalid start byte"),
])
def test_a_rules_file_that_cannot_be_read_is_exit_2(big: Path, raw: bytes, problem: str) -> None:
    rules_file(big, raw)
    assert outcome(run(big)) == (2, "", f"CODE LIMITS: {cl.RULES} can't be read: {problem}\n")


@pytest.mark.parametrize("raw", [b"[]", b"3", b'"files"', b"null", b"{}", b'{"files": null}', b'{"files": "**/*.py"}',
                                 b'{"files": {"**/*.py": 1}}', b'{"files": 3}'])
def test_a_rules_file_without_a_files_list_is_exit_2(big: Path, raw: bytes) -> None:
    rules_file(big, raw)
    assert outcome(run(big)) == (2, "", f'CODE LIMITS: {cl.RULES} needs a "files" list\n')


@pytest.mark.parametrize("limits", [None, [], 3, "500", {}, {**LIMITS, "nesting": None}, {**LIMITS, "nesting": "2"},
                                    {**LIMITS, "nesting": 2.0}, {**LIMITS, "nesting": [2]},
                                    {m: v for m, v in LIMITS.items() if m != "file_lines"}])
def test_limits_without_a_whole_number_for_each_measure_are_exit_2(big: Path, limits: object) -> None:
    said = (2, "", f'CODE LIMITS: {cl.RULES} needs "limits" with a whole number for each of: '
                   "file_lines, function_lines, complexity, nesting\n")
    rules_with(big, limits=limits)
    assert outcome(run(big)) == said
    if limits is None:
        rules_without(big, "limits")
        assert outcome(run(big)) == said


def test_a_true_counts_as_the_limit_1_and_any_other_key_is_no_limit(big: Path) -> None:
    rules_with(big, files=["ok.py"], limits={**LIMITS, "file_lines": True, "about": "a note"})
    assert outcome(run(big)) == (1, OVER + "  - ok.py: 2 lines (limit True)\n" + ADVICE, "")


# what Python says of an entry that is no text, when a file is held against it
NOT_TEXT = [(3, "TypeError: object of type 'int' has no len()"),
            (1.5, "TypeError: object of type 'float' has no len()"),
            (True, "TypeError: object of type 'bool' has no len()"),
            (None, "TypeError: object of type 'NoneType' has no len()"),
            (["big.py"], "AttributeError: 'list' object has no attribute 'startswith'"),
            ({"big.py": 1}, "AttributeError: 'dict' object has no attribute 'startswith'")]


@pytest.mark.parametrize(("entry", "error"), NOT_TEXT)
def test_a_glob_that_is_no_text_ends_the_script(big: Path, entry: object, error: str) -> None:
    rules_with(big, files=[entry])
    assert crash(run(big)) == error
    rules_with(big, exclude=[entry])
    assert crash(run(big)) == error


def test_what_is_no_text_does_no_harm_where_nothing_looks_at_it(big: Path) -> None:
    rules_with(big, files=["*.py", 3])  # big.py matches the first glob
    assert outcome(run(big, "big.py")) == BIG
    rules_with(big, exclude=["big.py", 3])
    assert outcome(run(big, "big.py")) == OK
    for exclude in ([3], None):
        rules_with(big, files=["*.ts"], exclude=exclude)  # no file matches `files`
        assert outcome(run(big)) == OK


@pytest.mark.parametrize("entry", ["", [], {}])
def test_an_empty_glob_matches_no_file(big: Path, entry: object) -> None:
    rules_with(big, files=[entry, "**/*.py"], exclude=[entry])
    assert outcome(run(big)) == BIG
    rules_with(big, files=[entry])
    assert outcome(run(big)) == OK


@pytest.mark.parametrize(("exclude", "error"), [
    (None, "TypeError: 'NoneType' object is not iterable"), (3, "TypeError: 'int' object is not iterable"),
    (1.5, "TypeError: 'float' object is not iterable"), (True, "TypeError: 'bool' object is not iterable")])
def test_an_exclude_that_holds_no_entries_ends_the_script(big: Path, exclude: object, error: str) -> None:
    rules_with(big, exclude=exclude)
    assert crash(run(big)) == error


def test_an_exclude_left_out_or_empty_excludes_nothing(big: Path) -> None:
    rules_without(big, "exclude")
    assert outcome(run(big)) == BIG
    for empty in ([], "", {}):
        rules_with(big, exclude=empty)
        assert outcome(run(big)) == BIG


def test_an_exclude_that_is_a_text_or_an_object_is_read_letter_by_letter_or_key_by_key(big: Path) -> None:
    rules_with(big, exclude="big.py")  # the globs b, i, g, ., p and y
    assert outcome(run(big)) == BIG
    rules_with(big, exclude="x*")  # the globs x and *
    assert outcome(run(big)) == OK
    rules_with(big, exclude={"big.py": 1})
    assert outcome(run(big)) == OK


# ---------------------------------------------------------------- the baseline: the file as written, and a broken one


def baseline_file(repo: Path, raw: bytes) -> None:
    (repo / cl.BASELINE).write_bytes(raw)


ABOUT = ("Written by claude-toolkit's code-limits plugin, never by hand: what was over a limit when the check started, "
         "at that size. It may only shrink.")


def test_the_baseline_is_written_with_its_note_and_each_measure_sorted(big: Path) -> None:
    write(big, "b.py", long_function("z", 12) + long_function("a", 11))
    r = run(big, "--record")
    assert outcome(r) == (0, f"code limits: recorded 3 item(s) over the limits in {cl.BASELINE}: 1 file_lines, "
                             "2 function_lines, 0 complexity, 0 nesting\n", "")
    recorded = (f'{{\n "_about": "{ABOUT}",\n "file_lines": {{\n  "big.py": 31\n }},\n '
                '"function_lines": {\n  "b.py::a": 11,\n  "b.py::z": 12\n },\n "complexity": {},\n "nesting": {}\n}\n')
    assert (big / cl.BASELINE).read_bytes() == recorded.encode("utf-8")
    write(big, "b.py", long_function("z", 11))
    r = run(big, "--shrink")
    assert outcome(r) == (0, "code limits: 1 item(s) dropped (gone, or within the limits now), "
                             "1 lowered to today's size\n", "")
    shrunk = recorded.replace('"b.py::a": 11,\n  "b.py::z": 12', '"b.py::z": 11')
    assert (big / cl.BASELINE).read_bytes() == shrunk.encode("utf-8")
    assert outcome(run(big)) == OK


def test_shrink_sorts_each_measure_of_the_baseline_it_was_given(big: Path) -> None:
    write(big, "a.py", "x = 1\n" * 32)
    branches = "    return a and a and a and a and a\n"
    deep = "    if a:\n        if a:\n            if a:\n                pass\n"
    write(big, "f.py", long_function("z", 12) + long_function("b", 11)
          + f"def y(a):\n{branches}def c(a):\n{branches}def x(a):\n{deep}def d(a):\n{deep}")
    unsorted = {"nesting": {"f.py::x": 3, "f.py::d": 3}, "complexity": {"f.py::y": 5, "f.py::c": 5},
                "function_lines": {"f.py::z": 12, "f.py::b": 11}, "file_lines": {"big.py": 31, "f.py": 37, "a.py": 32}}
    baseline_file(big, json.dumps(unsorted).encode("utf-8"))
    assert outcome(run(big, "--shrink")) == (0, "code limits: 0 item(s) dropped (gone, or within the limits now), "
                                                "0 lowered to today's size\n", "")
    written = json.loads((big / cl.BASELINE).read_text(encoding="utf-8"))
    assert [(m, list(sizes.items())) for m, sizes in written.items() if m != "_about"] == [
        ("file_lines", [("a.py", 32), ("big.py", 31), ("f.py", 37)]),
        ("function_lines", [("f.py::b", 11), ("f.py::z", 12)]),
        ("complexity", [("f.py::c", 5), ("f.py::y", 5)]),
        ("nesting", [("f.py::d", 3), ("f.py::x", 3)])]


def test_shrink_drops_a_function_that_is_now_exactly_at_the_limit_or_under_it(big: Path) -> None:
    baseline_file(big, b'{"function_lines": {"f.py::at": 12, "f.py::under": 12}}')
    write(big, "f.py", long_function("at", LIMITS["function_lines"]) + long_function("under", 9))
    assert outcome(run(big, "--shrink")) == (0, "code limits: 2 item(s) dropped (gone, or within the limits now), "
                                                "0 lowered to today's size\n", "")
    assert json.loads((big / cl.BASELINE).read_text(encoding="utf-8"))["function_lines"] == {}


def test_the_report_marks_what_the_baseline_holds(big: Path) -> None:
    baseline_file(big, b'{"file_lines": {"big.py": 31, "gone.py": 40}}')
    assert outcome(run(big, "--report")) == (0, """\
file_lines (limit 30, 2 recorded):
      31  big.py (recorded)
       2  ok.py
function_lines (limit 10, 0 recorded):
       2  ok.py::f
complexity (limit 4, 0 recorded):
       1  ok.py::f
nesting (limit 2, 0 recorded):
       0  ok.py::f
""", "")


@pytest.mark.parametrize(("raw", "problem"), [
    (b"", "Expecting value: line 1 column 1 (char 0)"),
    (b"baseline", "Expecting value: line 1 column 1 (char 0)"),
    (b"\xef\xbb\xbf{}", "Unexpected UTF-8 BOM (decode using utf-8-sig): line 1 column 1 (char 0)"),
    (b'{"nesting": "\xff"}', "'utf-8' codec can't decode byte 0xff in position 13: invalid start byte"),
])
def test_a_baseline_that_cannot_be_read_is_exit_2(big: Path, raw: bytes, problem: str) -> None:
    baseline_file(big, raw)
    assert outcome(run(big)) == (2, "", f"CODE LIMITS: {cl.BASELINE} can't be read: {problem}\n")


@pytest.mark.parametrize("raw", [b"{}", b'{"file_lines": null, "nesting": []}', b'{"file_lines": {"other.py": 31}}',
                                 b'{"file_lines": {"big.py": 30}, "about": 3}'])
def test_a_baseline_that_does_not_hold_the_file_lets_nothing_pass(big: Path, raw: bytes) -> None:
    baseline_file(big, raw)
    recorded = b'"big.py"' in raw
    line = "big.py: 31 lines (limit 30" + ("; recorded at 30, and it may not grow)" if recorded else ")")
    assert outcome(run(big)) == (1, f"{OVER}  - {line}\n{ADVICE}", "")


@pytest.mark.parametrize("size", [b"31", b'"31"', b"31.9"])
def test_a_size_written_as_text_or_with_a_fraction_is_read_as_a_whole_number(big: Path, size: bytes) -> None:
    baseline_file(big, b'{"file_lines": {"big.py": ' + size + b"}}")
    assert outcome(run(big)) == OK


@pytest.mark.parametrize(("raw", "error"), [
    (b"[]", "AttributeError: 'list' object has no attribute 'get'"),
    (b"null", "AttributeError: 'NoneType' object has no attribute 'get'"),
    (b"3", "AttributeError: 'int' object has no attribute 'get'"),
    (b'{"file_lines": ["big.py"]}', "AttributeError: 'list' object has no attribute 'items'"),
    (b'{"file_lines": 31}', "AttributeError: 'int' object has no attribute 'items'"),
    (b'{"file_lines": {"big.py": "many"}}', "ValueError: invalid literal for int() with base 10: 'many'"),
    (b'{"file_lines": {"big.py": null}}', "TypeError: int() argument must be a string, a bytes-like object or a real "
                                          "number, not 'NoneType'"),
])
def test_a_baseline_of_the_wrong_shape_ends_the_script(big: Path, raw: bytes, error: str) -> None:
    baseline_file(big, raw)
    assert crash(run(big)) == error
