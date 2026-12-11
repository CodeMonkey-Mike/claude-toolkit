"""Tests for scripts/set-claude-token.sh, run against a fake `gh` that records what it was given.

The script handles a real secret, so the tests check what matters most: the token reaches every repo exactly as
pasted (even when the terminal wrapped it onto two lines), nothing is saved when the token looks wrong or a repo is
unreachable, and the token never appears in the script's output.

Run: python -m pytest -p no:cacheprovider plugins/pr-review/tests
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
SET_TOKEN = SCRIPTS / "set-claude-token.sh"
CHECK_TOKEN = SCRIPTS / "check-claude-token.sh"

# A made-up token of the real shape: the prefix, then 95 more characters, 108 in all.
TOKEN = "sk-ant-oat01-" + "Ab3_-" * 19
assert len(TOKEN) == 108

FAKE_GH = r"""#!/usr/bin/env bash
# A stand-in for gh. "repo view" fails for any repo named *missing*; "secret set" records the repo and stdin;
# "secret list" prints one line like the real one.
log="$FAKE_GH_LOG"
case "$1 $2" in
  "repo view")
    case "$3" in *missing*) exit 1 ;; esac
    exit 0 ;;
  "secret set")
    repo=""
    while [ $# -gt 0 ]; do [ "$1" = "--repo" ] && repo=$2; shift; done
    body=$(cat)
    printf '%s\t%s\n' "$repo" "$body" >> "$log"
    exit 0 ;;
  "secret list")
    printf 'CLAUDE_CODE_OAUTH_TOKEN\t2026-12-11T00:00:00Z\n'
    exit 0 ;;
esac
exit 3
"""


def _bash() -> str:
    found = shutil.which("bash")
    if found is None:
        pytest.skip("bash is not installed")
    return found


@pytest.fixture()
def fake_gh(tmp_path: Path) -> tuple[dict[str, str], Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(FAKE_GH, encoding="utf-8", newline="\n")
    gh.chmod(0o755)
    log = tmp_path / "gh.log"
    env = dict(os.environ)
    env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")
    env["FAKE_GH_LOG"] = str(log)
    return env, log


def _run(env: dict[str, str], stdin: str, *repos: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([_bash(), str(SET_TOKEN), *repos], input=stdin, env=env, capture_output=True,
                          text=True, encoding="utf-8", timeout=60)


def _saved(log: Path) -> list[tuple[str, str]]:
    if not log.exists():
        return []
    return [tuple(line.split("\t", 1)) for line in log.read_text(encoding="utf-8").splitlines()]  # type: ignore[misc]


def _assert_never_shown(result: subprocess.CompletedProcess[str]) -> None:
    shown = result.stdout + result.stderr
    # The prefix is printed on purpose ("starting with sk-ant-oat01-"); the secret part never is.
    assert TOKEN not in shown
    assert TOKEN[13:40] not in shown


def test_saves_the_token_to_every_repo(fake_gh: tuple[dict[str, str], Path]) -> None:
    env, log = fake_gh
    result = _run(env, TOKEN + "\n", "me/one", "me/two")
    assert result.returncode == 0, result.stderr
    assert _saved(log) == [("me/one", TOKEN), ("me/two", TOKEN)]
    assert "saved in me/one" in result.stdout and "saved in me/two" in result.stdout
    _assert_never_shown(result)


def test_joins_a_token_the_terminal_wrapped(fake_gh: tuple[dict[str, str], Path]) -> None:
    env, log = fake_gh
    wrapped = TOKEN[:79] + "\r\n  " + TOKEN[79:] + "\n"  # Git Bash wraps at 80 columns; a copy can keep the break
    result = _run(env, wrapped, "me/one")
    assert result.returncode == 0, result.stderr
    assert _saved(log) == [("me/one", TOKEN)]
    _assert_never_shown(result)


def test_a_stray_enter_before_the_paste_is_ignored(fake_gh: tuple[dict[str, str], Path]) -> None:
    env, log = fake_gh
    result = _run(env, "\n" + TOKEN + "\n", "me/one")
    assert result.returncode == 0, result.stderr
    assert _saved(log) == [("me/one", TOKEN)]


def test_the_last_piece_counts_without_a_final_newline(fake_gh: tuple[dict[str, str], Path]) -> None:
    env, log = fake_gh
    result = _run(env, TOKEN, "me/one")
    assert result.returncode == 0, result.stderr
    assert _saved(log) == [("me/one", TOKEN)]


@pytest.mark.parametrize("pasted", [
    "sk-ant-api03-" + TOKEN[13:],      # an API key, not an OAuth token
    TOKEN[:-1],                         # one character short: part of the copy was lost
    TOKEN + "x",                        # one too many: the copy took in more than the token
    TOKEN[:79] + "\n\n",                # only the first line of a wrapped token
])
def test_saves_nothing_when_the_token_looks_wrong(fake_gh: tuple[dict[str, str], Path], pasted: str) -> None:
    env, log = fake_gh
    result = _run(env, pasted + "\n", "me/one")
    assert result.returncode == 1
    assert _saved(log) == []
    assert "Nothing was saved" in result.stderr
    _assert_never_shown(result)


def test_checks_every_repo_before_asking_for_the_token(fake_gh: tuple[dict[str, str], Path]) -> None:
    env, log = fake_gh
    result = _run(env, TOKEN + "\n", "me/one", "me/missing")
    assert result.returncode == 1
    assert _saved(log) == []
    assert "me/missing" in result.stderr
    assert "Paste the token" not in result.stdout


def test_needs_at_least_one_repo(fake_gh: tuple[dict[str, str], Path]) -> None:
    env, log = fake_gh
    result = _run(env, TOKEN + "\n")
    assert result.returncode == 2
    assert _saved(log) == []


@pytest.mark.parametrize("script", [SET_TOKEN, CHECK_TOKEN], ids=lambda p: p.name)
def test_scripts_parse(script: Path) -> None:
    result = subprocess.run([_bash(), "-n", str(script)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
