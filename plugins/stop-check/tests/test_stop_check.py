"""Tests for stop_check.py: the hook runs as Claude Code runs it (JSON on stdin), and every path is seen to block once.

Run:  python -m pytest plugins/stop-check/tests -q
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parents[1]
HOOK = PLUGIN / "scripts" / "stop_check.py"
sys.path.insert(0, str(PLUGIN / "scripts"))
import stop_check as sc  # noqa: E402

# A check that fails when any file it is given contains the word "bad", and names the file.
FAIL_ON_BAD = ["python", "-c", "import sys\nbad=[f for f in sys.argv[1:] if 'bad' in open(f).read()]\n"
               "print('found bad in', *bad)\nsys.exit(1 if bad else 0)", "{files}"]


def run_hook(mode: str, data: dict[str, object], state: Path) -> subprocess.CompletedProcess[str]:
    env = {**__import__("os").environ, "STOP_CHECK_STATE_DIR": str(state)}
    return subprocess.run([sys.executable, str(HOOK), mode], input=json.dumps(data), capture_output=True, text=True,
                          encoding="utf-8", env=env, timeout=120)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A git repo with a rules file whose one check runs on Python files."""
    root = tmp_path / "repo"
    (root / ".claude").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    rules = {"checks": [{"name": "no bad", "files": ["**/*.py"], "exclude": ["skip/**"], "run": FAIL_ON_BAD}]}
    (root / ".claude" / "stop-check.json").write_text(json.dumps(rules), encoding="utf-8")
    return root


@pytest.fixture
def state(tmp_path: Path) -> Path:
    return tmp_path / "state"


def edit(path: Path, text: str, state: Path, agent: str | None = None, session: str = "s1") -> None:
    """Write the file, then tell the hook, as Claude Code does after an Edit or a Write."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    data: dict[str, object] = {"session_id": session, "hook_event_name": "PostToolUse", "tool_name": "Write",
                               "tool_input": {"file_path": str(path), "content": text}}
    if agent:
        data["agent_id"] = agent
    assert run_hook("record", data, state).returncode == 0


def stop(state: Path, agent: str | None = None, active: bool = False, session: str = "s1"
         ) -> subprocess.CompletedProcess[str]:
    data: dict[str, object] = {"session_id": session, "hook_event_name": "SubagentStop" if agent else "Stop",
                               "stop_hook_active": active}
    if agent:
        data["agent_id"] = agent
    return run_hook("stop", data, state)


# ---------------------------------------------------------------- globs


@pytest.mark.parametrize("glob, path, expected", [
    ("**/*.py", "a.py", True),
    ("**/*.py", "x/y/a.py", True),
    ("*.py", "x/a.py", False),
    ("src/**/*.{ts,tsx}", "src/a/b.tsx", True),
    ("src/**/*.{ts,tsx}", "src/b.ts", True),
    ("src/**/*.{ts,tsx}", "lib/b.ts", False),
    ("src/*.py", "src/a.py", True),
    ("src/*.py", "src/x/a.py", False),
])
def test_glob(glob: str, path: str, expected: bool) -> None:
    assert sc.matches(path, [glob]) is expected


# ---------------------------------------------------------------- the main session


def test_no_edits_passes_without_running_anything(repo: Path, state: Path) -> None:
    r = stop(state)
    assert r.returncode == 0 and r.stderr == ""


def test_clean_edit_passes_and_clears_the_list(repo: Path, state: Path) -> None:
    edit(repo / "a.py", "x = 1\n", state)
    assert stop(state).returncode == 0
    assert not list(state.glob("*.txt"))


def test_failing_check_blocks_and_names_the_file(repo: Path, state: Path) -> None:
    edit(repo / "pkg" / "a.py", "bad = 1\n", state)
    r = stop(state)
    assert r.returncode == 2
    assert "STOP CHECK: 1 check(s) failed" in r.stderr
    assert "== no bad" in r.stderr and "pkg/a.py" in r.stderr


def test_fixed_file_passes_on_the_next_try(repo: Path, state: Path) -> None:
    edit(repo / "a.py", "bad = 1\n", state)
    assert stop(state).returncode == 2
    (repo / "a.py").write_text("good = 1\n", encoding="utf-8")  # fixed, even by a Bash command the hook never saw
    assert stop(state, active=True).returncode == 0


def test_only_matching_files_are_checked(repo: Path, state: Path) -> None:
    edit(repo / "notes.md", "bad\n", state)  # not a .py file
    edit(repo / "skip" / "a.py", "bad\n", state)  # excluded
    assert stop(state).returncode == 0


def test_gives_up_after_max_blocks_and_warns_the_person(repo: Path, state: Path) -> None:
    edit(repo / "a.py", "bad\n", state)
    assert stop(state).returncode == 2
    assert stop(state, active=True).returncode == 2
    assert stop(state, active=True).returncode == 2
    r = stop(state, active=True)  # the fourth try in a row
    assert r.returncode == 0
    assert "still failed after 3 tries" in json.loads(r.stdout)["systemMessage"]
    assert stop(state).returncode == 2  # the next turn checks the same file again


def test_a_fresh_stop_resets_the_count(repo: Path, state: Path) -> None:
    edit(repo / "a.py", "bad\n", state)
    assert stop(state).returncode == 2
    assert stop(state, active=True).returncode == 2
    assert stop(state).returncode == 2  # a new turn, not a retry
    assert stop(state, active=True).returncode == 2
    assert stop(state, active=True).returncode == 2


def test_max_blocks_comes_from_the_rules_file(repo: Path, state: Path) -> None:
    rules = json.loads((repo / ".claude" / "stop-check.json").read_text(encoding="utf-8"))
    rules["max_blocks"] = 1
    (repo / ".claude" / "stop-check.json").write_text(json.dumps(rules), encoding="utf-8")
    edit(repo / "a.py", "bad\n", state)
    assert stop(state).returncode == 2
    assert stop(state, active=True).returncode == 0


# ---------------------------------------------------------------- agents kept apart


def test_a_cooks_edits_are_checked_at_its_own_stop_only(repo: Path, state: Path) -> None:
    edit(repo / "cook.py", "bad\n", state, agent="cook1")
    assert stop(state).returncode == 0  # the main session didn't edit it
    assert stop(state, agent="cook2").returncode == 0  # nor did another cook
    r = stop(state, agent="cook1")
    assert r.returncode == 2 and "cook.py" in r.stderr


def test_sessions_are_kept_apart(repo: Path, state: Path) -> None:
    edit(repo / "a.py", "bad\n", state, session="other")
    assert stop(state, session="s1").returncode == 0


# ---------------------------------------------------------------- what can't be checked


def test_deleted_and_outside_git_files_are_skipped(repo: Path, state: Path, tmp_path: Path) -> None:
    edit(repo / "gone.py", "bad\n", state)
    (repo / "gone.py").unlink()
    edit(tmp_path / "nogit" / "a.py", "bad\n", state)
    assert stop(state).returncode == 0


def test_repo_without_rules_is_skipped(tmp_path: Path, state: Path) -> None:
    root = tmp_path / "plain"
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    edit(root / "a.py", "bad\n", state)
    assert stop(state).returncode == 0


def test_broken_rules_file_blocks(repo: Path, state: Path) -> None:
    (repo / ".claude" / "stop-check.json").write_text("{not json", encoding="utf-8")
    edit(repo / "a.py", "x\n", state)
    r = stop(state)
    assert r.returncode == 2 and "can't be read" in r.stderr


def test_missing_program_fails_rather_than_passing(repo: Path, state: Path) -> None:
    rules = {"checks": [{"name": "ghost", "files": ["**/*.py"], "run": ["no-such-program-xyz", "{files}"]}]}
    (repo / ".claude" / "stop-check.json").write_text(json.dumps(rules), encoding="utf-8")
    edit(repo / "a.py", "x\n", state)
    r = stop(state)
    assert r.returncode == 2 and "isn't on PATH" in r.stderr


def test_command_without_files_runs_once_on_the_repo(repo: Path, state: Path) -> None:
    marker = "import pathlib, sys; sys.exit(1 if pathlib.Path('STOP').exists() else 0)"
    rules = {"checks": [{"name": "whole repo", "files": ["**/*.py"], "run": ["python", "-c", marker]}]}
    (repo / ".claude" / "stop-check.json").write_text(json.dumps(rules), encoding="utf-8")
    edit(repo / "a.py", "x\n", state)
    assert stop(state).returncode == 0
    (repo / "STOP").write_text("", encoding="utf-8")
    edit(repo / "a.py", "y\n", state)
    assert stop(state).returncode == 2


def test_timeout_fails(repo: Path, state: Path) -> None:
    rules = {"checks": [{"name": "slow", "files": ["**/*.py"], "timeout": 1,
                         "run": ["python", "-c", "import time; time.sleep(5)"]}]}
    (repo / ".claude" / "stop-check.json").write_text(json.dumps(rules), encoding="utf-8")
    edit(repo / "a.py", "x\n", state)
    r = stop(state)
    assert r.returncode == 2 and "longer than 1 s" in r.stderr


def test_broken_input_never_breaks_the_session(state: Path) -> None:
    env_state = {"STOP_CHECK_STATE_DIR": str(state)}
    p = subprocess.run([sys.executable, str(HOOK), "stop"], input="{oops", capture_output=True, text=True,
                       env={**__import__("os").environ, **env_state}, timeout=60)
    assert p.returncode == 0 and "the hook itself failed" in p.stderr


def test_record_ignores_a_tool_without_a_file(state: Path) -> None:
    assert run_hook("record", {"session_id": "s1", "tool_input": {"command": "ls"}}, state).returncode == 0
    assert not state.exists() or not list(state.glob("*.txt"))
