"""Tests for away_check.py: what holds where a check leaves a key out, and what its command is given.

Run:  python -m pytest -p no:cacheprovider plugins/away-check/tests -q
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

# test_away_check puts the plugin's scripts folder on the path, so `ac` comes from it
from test_away_check import COOKIE, PRINTS, PY, ac, check_one, cookie_result, expiry_check, make_repo, run_script

# ---- how long a sign-in must last


def test_a_login_without_min_hours_must_last_24(tmp_path: Path) -> None:
    short, enough = expiry_check(23), expiry_check(25)
    del short["min_hours"], enough["min_hours"]
    result = check_one(tmp_path / "short", short)
    assert result.status == "FAIL" and "it must have 24 hours left" in result.detail
    assert check_one(tmp_path / "enough", enough).status == "PASS"


def test_a_cookie_without_min_hours_must_last_12(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    spec = {key: value for key, value in COOKIE.items() if key != "min_hours"}
    short = cookie_result(tmp_path / "short", monkeypatch, [("site.com", "session-token", 11)], spec)
    assert short.status == "FAIL" and "ends in 11 hours" in short.detail
    assert cookie_result(tmp_path / "enough", monkeypatch, [("site.com", "session-token", 13)], spec).status == "PASS"


def test_min_hours_can_be_part_of_an_hour(tmp_path: Path) -> None:
    result = check_one(tmp_path, {**expiry_check(99.2), "min_hours": 99.5})
    assert result.status == "FAIL" and "ends in 99 hours" in result.detail


# ---- what a command is given, and how its output is read


@pytest.mark.parametrize("file_wide, own, seconds", [
    ({}, {}, 60),
    ({"timeout": 5}, {}, 5),
    ({"timeout": 5}, {"timeout": 3}, 3),
])
def test_a_command_gets_its_time_limit_and_the_repo_as_its_folder(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, file_wide: dict[str, object], own: dict[str, object],
        seconds: int) -> None:
    calls: list[tuple[object, object]] = []

    def run(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append((kwargs["cwd"], kwargs["timeout"]))
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(ac.subprocess, "run", run)
    root = make_repo(tmp_path, [{"run": PRINTS, **own}], **file_wide)
    assert [result.status for result in ac.run_all(root / ".claude" / "away-check.json")] == ["PASS"]
    assert calls == [(root, seconds)]


def test_a_command_does_not_read_what_the_program_is_sent(tmp_path: Path) -> None:
    count = "import sys; print('characters read:', len(sys.stdin.read()))"
    root = make_repo(tmp_path, [{"name": "reader", "run": [PY, "-c", count], "pass_if": "read: 0"}])
    done = run_script(["run", "--repo", str(root)], "sent to away_check.py")
    assert (done.returncode, done.stderr) == (0, "") and "all 1 sign-ins pass (reader)" in done.stdout


def test_output_that_is_not_utf8_is_read_all_the_same(tmp_path: Path) -> None:
    say = "import sys; sys.stdout.buffer.write(b'signed out \\xff')"
    result = check_one(tmp_path, {"run": [PY, "-c", say], "fail_if": "signed out"})
    assert result.detail == "the output matches `signed out`: signed out \ufffd"


@pytest.mark.parametrize("pattern, detail", [("pass_if", ""), ("fail_if", "the output matches `SIGNED IN`: signed in")])
def test_a_pattern_matches_in_any_case(tmp_path: Path, pattern: str, detail: str) -> None:
    assert check_one(tmp_path, {"run": PRINTS, pattern: "SIGNED IN"}).detail == detail
