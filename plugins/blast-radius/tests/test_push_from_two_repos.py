"""Tests for one command that pushes from more than one repo (scripts/git_checks.py, GitContext), each through the
hook's decision (blast_radius.decide): each repo's current branch is read, once per repo, in a bounded time.

Run:  python -m pytest -q -p no:cacheprovider plugins/blast-radius/tests
"""
from __future__ import annotations

import importlib
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))
br = importlib.import_module("blast_radius")
gc = importlib.import_module("git_checks")

DEFAULT = "push-to-default-branch"
OUTSIDE = "push-outside-kitchen-branches"


def answer(command: str, root: Path, *builtins: str) -> tuple[str, str]:
    """(decision, reason) for one command run in `root`, against one deny rule for each builtin."""
    rules = [{"name": f"rule-{b}", "size": "deny", "why": "Because.", "builtin": b} for b in builtins]
    data = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(root)}
    a = br.decide(data, {"default_branch": "master", "rules": rules}, str(root))
    assert a.warnings == []
    return a.decision, a.reason


def stand_in_repo(path: Path, branch: str) -> Path:
    """A git repo with one commit, on `branch`."""
    path.mkdir(parents=True)
    git = ["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run([*git, "init", "-q", "-b", branch], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "init"], check=True)
    return path


def outer_and_inner(tmp_path: Path, outer: str, inner: str) -> Path:
    """A repo on the branch `outer` that holds another, `inner`, on the branch `inner`."""
    root = stand_in_repo(tmp_path / "outer", outer)
    stand_in_repo(root / "inner", inner)
    return root


# ---------------------------------------------------------------- the answers


@pytest.mark.parametrize("builtin", [DEFAULT, OUTSIDE])
@pytest.mark.parametrize("first, between, second", [
    ("git push", " && ", "git -C inner push"),
    ("git push", "; ", "git -C inner push"),
    ("git push", "\n", "git -C inner push"),
    ("git push", " && ", "git -C inner push origin"),
    ("git push", " && ", "git --git-dir=inner/.git --work-tree=inner push"),
    ("git push", " && ", "git --work-tree inner --git-dir inner/.git push"),
    ("git push && git -C third push", " && ", "git -C inner push"),
])
def test_a_bare_push_from_a_second_repo_on_master_is_refused(tmp_path: Path, first: str, between: str, second: str,
                                                            builtin: str) -> None:
    root = outer_and_inner(tmp_path, "kitchen/x", "master")
    stand_in_repo(root / "third", "kitchen/z")
    decision, reason = answer(first + between + second, root, builtin)
    assert decision == "deny"
    assert reason.endswith(f"It matched: {second}")


@pytest.mark.parametrize("ref", ["HEAD", "@", '"$(git branch --show-current)"'])
def test_a_push_to_head_from_a_second_repo_reads_that_repos_branch(tmp_path: Path, ref: str) -> None:
    command = f"git push && git -C inner push origin {ref}"
    on_master = outer_and_inner(tmp_path / "a", "kitchen/x", "master")
    on_kitchen = outer_and_inner(tmp_path / "b", "kitchen/x", "kitchen/y")
    assert answer(command, on_master, DEFAULT)[0] == "deny"
    assert answer(command, on_master, OUTSIDE)[0] == "deny"
    assert answer(command, on_kitchen, DEFAULT, OUTSIDE) == ("", "")


@pytest.mark.parametrize("outer, inner, command", [
    ("kitchen/x", "kitchen/y", "git push && git -C inner push"),
    ("kitchen/x", "kitchen/y", "git -C inner push; git push origin"),
    ("kitchen/x", "master", "git -C inner push origin kitchen/y && git push"),
    ("kitchen/x", "master", "git push && git -C inner push origin HEAD:kitchen/y"),
    ("master", "kitchen/y", "git push origin kitchen/x && git -C inner push"),
    ("kitchen/x", "master", "git push && git -C inner fetch origin"),
    ("kitchen/x", "master", 'git push && echo "git -C inner push"'),
])
def test_pushes_to_kitchen_branches_from_two_repos_pass(tmp_path: Path, outer: str, inner: str, command: str) -> None:
    root = outer_and_inner(tmp_path, outer, inner)
    assert answer(command, root, DEFAULT, OUTSIDE) == ("", "")


# ---------------------------------------------------------------- what it costs


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """The -C, --git-dir and --work-tree words of each git call the hook makes, in order."""
    real = gc.run_git_branch
    seen: list[list[str]] = []

    def watched(cwd: str, where: list[str], *rest: Any) -> str | None:
        seen.append(where)
        return real(cwd, where, *rest)

    monkeypatch.setattr(gc, "run_git_branch", watched)
    return seen


def test_each_repo_is_asked_once_however_many_pushes_and_rules_name_it(tmp_path: Path, asked: list[list[str]]) -> None:
    root = outer_and_inner(tmp_path, "kitchen/x", "kitchen/y")
    command = "git push && git -C inner push; git push origin; git -C inner push origin HEAD; git push origin @"
    assert answer(command, root, DEFAULT, OUTSIDE) == ("", "")
    assert asked == [[], ["-C", "inner"]]


def test_a_repo_with_no_branch_to_read_is_asked_once_too(tmp_path: Path, asked: list[list[str]]) -> None:
    root = outer_and_inner(tmp_path, "kitchen/x", "kitchen/y")
    assert answer("git -C gone push; git -C gone push origin; git push", root, DEFAULT, OUTSIDE) == ("", "")
    assert asked == [["-C", "gone"], []]


def test_pushes_that_name_their_branch_make_no_git_call(tmp_path: Path, asked: list[list[str]]) -> None:
    command = "git push origin kitchen/x && git -C inner push origin HEAD:kitchen/y && git -C inner push --tags"
    assert answer(command, tmp_path, DEFAULT) == ("", "")
    assert asked == []


@pytest.mark.parametrize("on_master, decision, waits", [
    ("r1", "deny", [5.0]),
    ("r2", "deny", [5.0, 3.0]),
    ("r3", "", [5.0, 3.0, 1.0]),  # git is stopped before it answers: r3's branch is unknown
    ("r4", "", [5.0, 3.0, 1.0]),  # no time is left: r4 isn't asked
])
def test_all_git_calls_of_one_run_share_five_seconds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, on_master: str,
                                                     decision: str, waits: list[float]) -> None:
    """A stand-in git that takes 2 s for each repo, on a stand-in clock."""
    now = [100.0]
    waited: list[float] = []

    def slow_git(argv: list[str], *, timeout: float, **_: Any) -> subprocess.CompletedProcess[str]:
        waited.append(timeout)
        now[0] += min(2.0, timeout)
        if timeout < 2.0:
            raise subprocess.TimeoutExpired(argv, timeout)
        folder = argv[argv.index("branch") - 1]
        return subprocess.CompletedProcess(argv, 0, "master\n" if folder == on_master else "kitchen/x\n", "")

    monkeypatch.setattr(subprocess, "run", slow_git)
    monkeypatch.setattr(gc, "time", SimpleNamespace(monotonic=lambda: now[0]), raising=False)
    command = "; ".join(f"git -C {r} push" for r in ("r1", "r2", "r3", "r4"))
    assert answer(command, tmp_path, DEFAULT)[0] == decision
    assert waited == waits


def test_the_git_calls_leave_half_of_the_hooks_time_for_the_rest() -> None:
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    [hook] = hooks["hooks"]["PreToolUse"][0]["hooks"]
    assert gc.GIT_SECONDS <= hook["timeout"] / 2
