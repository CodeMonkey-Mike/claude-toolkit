"""Tests for away_check.py: the hook runs as Claude Code runs it (JSON on stdin) in a stand-in repo, and every way a
sign-in can be missing is seen to FAIL once.

Run:  python -m pytest -p no:cacheprovider plugins/away-check/tests -q
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

PLUGIN = Path(__file__).resolve().parents[1]
HOOK = PLUGIN / "scripts" / "away_check.py"
sys.path.insert(0, str(PLUGIN / "scripts"))
import away_check as ac  # noqa: E402

PY = sys.executable
OK = {"name": "always in", "run": [PY, "-c", "print('signed in, 12 credits')"], "pass_if": "credits"}
OUT = {"name": "signed out", "run": [PY, "-c", "print('Session expired')"], "fail_if": "Session expired",
       "fix": "tool auth login"}


def make_repo(tmp_path: Path, checks: list[dict[str, Any]], **more: Any) -> Path:
    root = tmp_path / "repo"
    (root / ".claude").mkdir(parents=True)
    (root / ".git").mkdir()
    (root / "deep" / "er").mkdir(parents=True)
    (root / ".claude" / "away-check.json").write_text(json.dumps({"checks": checks, **more}), encoding="utf-8")
    return root


def run_script(args: list[str], stdin: str = "", env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    # PYTHONIOENCODING is dropped and PYTHONUTF8 is off, so the script meets a pipe the way Windows gives it: cp1252
    base = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    return subprocess.run([PY, str(HOOK), *args], input=stdin, capture_output=True, text=True, encoding="utf-8",
                          env={**base, **(env or {})}, timeout=120)


def run_hook(prompt: str, cwd: Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return run_script(["hook"], json.dumps({"prompt": prompt, "cwd": str(cwd), "session_id": "s"}), env)


def make_cookies(chrome: Path, profile: str, rows: list[tuple[str, str, float | None]]) -> None:
    """A Chrome cookie file with (host, name, hours until it expires; None = a session cookie)."""
    folder = chrome / profile / "Default" / "Network"
    folder.mkdir(parents=True)
    con = sqlite3.connect(folder / "Cookies")
    con.execute("create table cookies (host_key text, name text, expires_utc integer)")
    for host, name, hours in rows:
        stamp = 0 if hours is None else int((time.time() + hours * 3600 + ac.CHROME_EPOCH_OFFSET_S) * 1e6)
        con.execute("insert into cookies values (?, ?, ?)", (host, name, stamp))
    con.commit()
    con.close()


# ---- which messages say the person is leaving

@pytest.mark.parametrize("prompt", [
    "i am going to bed. in an effort to save time, continue to the final render",
    "I'm going to sleep",
    "Good night, see you tomorrow",
    "I\u2019m stepping out for lunch",
    "I'm going to step out for a bit",
    "be back in an hour",
    "brb",
    "When I wake up, I can review the final render",
    "I'll be away until 5",
])
def test_leaving_messages_match(prompt: str) -> None:
    assert ac.is_leaving(prompt, [])


@pytest.mark.parametrize("prompt", [
    "what is the status?",
    "start the dashboard",
    "the test goes to sleep for 5 seconds, is that right?",
    "roll back the last commit",
    "",
])
def test_ordinary_messages_do_not_match(prompt: str) -> None:
    assert not ac.is_leaving(prompt, [])


def test_long_message_never_matches() -> None:
    assert not ac.is_leaving("I'm going to bed. " + "x" * ac.MAX_PROMPT_CHARS, [])


def test_repo_phrase_is_added() -> None:
    assert not ac.is_leaving("going for a run", [])
    assert ac.is_leaving("going for a run", [r"\bgoing for a run\b"])


# ---- the hook, as Claude Code runs it

def test_hook_reports_fail_and_fix_when_leaving(tmp_path: Path) -> None:
    root = make_repo(tmp_path, [OK, OUT])
    done = run_hook("I'm going to bed", root / "deep" / "er")
    assert done.returncode == 0
    assert "1 of 2 sign-ins FAIL" in done.stdout
    assert "FAIL  signed out" in done.stdout and "fix: tool auth login" in done.stdout
    assert "PASS  always in" in done.stdout
    assert "Open your reply with every FAIL" in done.stdout


def test_hook_says_all_pass_in_one_line(tmp_path: Path) -> None:
    root = make_repo(tmp_path, [OK])
    done = run_hook("good night", root)
    assert "all 1 sign-ins pass (always in)" in done.stdout
    assert "FAIL  " not in done.stdout


def test_hook_reads_and_writes_utf8(tmp_path: Path) -> None:
    """A curly apostrophe and a letter cp1252 can't decode in the prompt, and a tick in a command's output."""
    tick = {"name": "ticked out", "run": [PY, "-c", "import sys; sys.stdout.buffer.write('\u2713 no session'.encode())"],
            "fail_if": "no session", "fix": "sign in"}
    root = make_repo(tmp_path, [tick])
    done = run_hook("\u00c1 I\u2019ll be away until 5", root)
    assert done.returncode == 0 and done.stderr == ""
    assert "FAIL  ticked out" in done.stdout and "\u2713 no session" in done.stdout


def test_hook_is_silent_on_an_ordinary_message(tmp_path: Path) -> None:
    root = make_repo(tmp_path, [OUT])
    done = run_hook("what is the status?", root)
    assert done.returncode == 0 and done.stdout == ""


def test_hook_is_silent_without_a_rules_file(tmp_path: Path) -> None:
    bare = tmp_path / "bare"
    (bare / ".git").mkdir(parents=True)
    done = run_hook("I'm going to bed", bare)
    assert done.returncode == 0 and done.stdout == ""


def test_hook_does_not_use_a_rules_file_above_the_repo(tmp_path: Path) -> None:
    make_repo(tmp_path, [OUT])
    inner = tmp_path / "repo" / "deep" / "inner-repo"
    (inner / ".git").mkdir(parents=True)
    assert ac.find_rules(inner) is None


def test_broken_rules_file_never_breaks_the_session(tmp_path: Path) -> None:
    root = make_repo(tmp_path, [OK])
    (root / ".claude" / "away-check.json").write_text("{not json", encoding="utf-8")
    done = run_hook("I'm going to bed", root)
    assert done.returncode == 0 and done.stdout == ""
    assert "away-check:" in done.stderr


# ---- run checks

def check_one(tmp_path: Path, check: dict[str, Any]) -> ac.Result:
    root = make_repo(tmp_path, [check])
    return ac.run_all(root / ".claude" / "away-check.json")[0]


def test_nonzero_exit_fails(tmp_path: Path) -> None:
    result = check_one(tmp_path, {"name": "x", "run": [PY, "-c", "import sys; print('nope'); sys.exit(3)"]})
    assert result.status == "FAIL" and "exited 3" in result.detail and "nope" in result.detail


def test_missing_program_fails(tmp_path: Path) -> None:
    result = check_one(tmp_path, {"name": "x", "run": ["no-such-program-away-check"]})
    assert result.status == "FAIL" and "could not start" in result.detail


def test_pass_if_must_match(tmp_path: Path) -> None:
    result = check_one(tmp_path, {"name": "x", "run": [PY, "-c", "print('hello')"], "pass_if": "credits"})
    assert result.status == "FAIL" and "does not match" in result.detail


def test_timeout_fails(tmp_path: Path) -> None:
    result = check_one(tmp_path, {"name": "x", "run": [PY, "-c", "import time; time.sleep(30)"], "timeout": 1})
    assert result.status == "FAIL" and "time limit" in result.detail


def expiry_check(hours: float) -> dict[str, Any]:
    stamp = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=hours)).isoformat().replace("+00:00", "Z")
    body = json.dumps({"loggedIn": True, "loginExpiresAt": stamp})
    return {"name": "x", "run": [PY, "-c", f"print({body!r})"], "expires_field": "loginExpiresAt", "min_hours": 24}


def test_login_that_ends_soon_fails(tmp_path: Path) -> None:
    result = check_one(tmp_path, expiry_check(5))
    assert result.status == "FAIL" and "ends in 5 hours" in result.detail


def test_login_with_days_left_passes(tmp_path: Path) -> None:
    assert check_one(tmp_path, expiry_check(100)).status == "PASS"


def test_expiry_field_missing_fails(tmp_path: Path) -> None:
    check = {"name": "x", "run": [PY, "-c", "print('{}')"], "expires_field": "loginExpiresAt"}
    assert check_one(tmp_path, check).status == "FAIL"


def test_busy_profile_is_not_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ac, "chrome_command_lines", lambda: ['chrome.exe --user-data-dir="C:/x/envato-profile"'])
    busy = check_one(tmp_path / "a", {**OUT, "busy_if_chrome_profile": "envato-profile"})
    assert busy.status == "BUSY"
    free = check_one(tmp_path / "b", {**OUT, "busy_if_chrome_profile": "other-profile"})
    assert free.status == "FAIL"


def test_check_with_neither_kind_fails(tmp_path: Path) -> None:
    assert check_one(tmp_path, {"name": "x"}).status == "FAIL"


# ---- cookie checks

COOKIE = {"chrome_profile": "site-profile", "host": "site.com", "name": "session-token", "min_hours": 12}


def cookie_result(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rows: list[tuple[str, str, float | None]] | None,
                  spec: dict[str, Any] | None = None) -> ac.Result:
    chrome = tmp_path / "chrome"
    if rows is not None:
        make_cookies(chrome, "site-profile", rows)
    monkeypatch.setenv("AWAY_CHECK_CHROME_ROOT", str(chrome))
    return check_one(tmp_path, {"name": "site", "cookie": spec or COOKIE, "fix": "sign in"})


def test_live_cookie_passes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result = cookie_result(tmp_path, monkeypatch, [(".site.com", "session-token.0", 24 * 30), ("site.com", "other", 1)])
    assert result.status == "PASS"


def test_no_session_cookie_is_signed_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result = cookie_result(tmp_path, monkeypatch, [("site.com", "consent", 24 * 30)])
    assert result.status == "FAIL" and "signed out" in result.detail


def test_cookie_on_another_host_does_not_count(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result = cookie_result(tmp_path, monkeypatch, [("notsite.com", "session-token", 24 * 30)])
    assert result.status == "FAIL"


def test_cookie_about_to_expire_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result = cookie_result(tmp_path, monkeypatch, [("app.site.com", "session-token", 2)])
    assert result.status == "FAIL" and "ends in 2 hours" in result.detail


def test_expired_cookie_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result = cookie_result(tmp_path, monkeypatch, [("site.com", "session-token", -5)])
    assert result.status == "FAIL" and "ends in 0 hours" in result.detail


def test_session_cookie_counts_as_live(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert cookie_result(tmp_path, monkeypatch, [("site.com", "session-token", None)]).status == "PASS"


def test_missing_profile_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result = cookie_result(tmp_path, monkeypatch, None)
    assert result.status == "FAIL" and "no cookie file" in result.detail


def test_cookie_check_missing_a_key_fails_not_crashes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result = cookie_result(tmp_path, monkeypatch, [("site.com", "session-token", 99)], {"chrome_profile": "site-profile"})
    assert result.status == "FAIL" and "written wrong" in result.detail


# ---- run, by hand

def test_run_exits_1_on_a_fail_and_0_on_all_pass(tmp_path: Path) -> None:
    bad = make_repo(tmp_path / "bad", [OK, OUT])
    done = run_script(["run", "--repo", str(bad)])
    assert done.returncode == 1 and "FAIL  signed out" in done.stdout
    good = make_repo(tmp_path / "good", [OK])
    assert run_script(["run", "--repo", str(good)]).returncode == 0


def test_run_exits_2_without_a_rules_file(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    assert run_script(["run", "--repo", str(tmp_path)]).returncode == 2


# ---- reading the rules file

def write_rules(tmp_path: Path, text: str) -> Path:
    rules = tmp_path / "away-check.json"
    rules.write_text(text, encoding="utf-8")
    return rules


@pytest.mark.parametrize("text", [
    '["checks"]', '"checks"', "12", "null",  # not a JSON object
    "{}", '{"timeout": 5}', '{"checks": null}', '{"checks": {"name": "x"}}',  # an object with no `checks` list
])
def test_a_rules_file_without_a_checks_list_is_refused(tmp_path: Path, text: str) -> None:
    with pytest.raises(ValueError) as refused:
        ac.load_rules(write_rules(tmp_path, text))
    assert str(refused.value) == "it needs a `checks` list"


def test_a_valid_rules_file_comes_back_whole(tmp_path: Path) -> None:
    """Every key, also one away_check.py doesn't know, and `checks` as written: run_all drops what isn't a check."""
    text = '{"checks": [{"name": "Caf\u00e9"}, "stray"], "phrases": ["\\\\bciao\\\\b"], "timeout": 5, "note": {"by": null}}'
    assert ac.load_rules(write_rules(tmp_path, text)) == {
        "checks": [{"name": "Caf\u00e9"}, "stray"], "phrases": [r"\bciao\b"], "timeout": 5, "note": {"by": None}}


def test_the_template_is_a_valid_rules_file() -> None:
    data = ac.load_rules(PLUGIN / "templates" / "away-check.json")
    for check in data["checks"]:
        assert check["name"] and check["fix"] and ("run" in check or "cookie" in check)
