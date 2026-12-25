"""Tests for one command that pushes from more than one repo (scripts/git_checks.py, GitContext), each through the
hook's decision (blast_radius.decide): each repo's current branch is read, once per repo, in a bounded time.

Run:  python -m pytest -q -p no:cacheprovider plugins/blast-radius/tests
"""
from __future__ import annotations

import functools
import importlib
import json
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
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
DELETE = "delete-remote-branch"


def answer(command: str, root: Path, *builtins: str, tool: str = "Bash", **extra: Any) -> tuple[str, str]:
    """(decision, reason) for one command run in `root`, against one deny rule for each builtin."""
    rules = [{"name": f"rule-{b}", "size": "deny", "why": "Because.", "builtin": b, **extra} for b in builtins]
    data = {"tool_name": tool, "tool_input": {"command": command}, "cwd": str(root)}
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


@pytest.fixture(scope="module")
def pair(tmp_path_factory: pytest.TempPathFactory) -> Callable[[str, str], Path]:
    """outer_and_inner, with each pair of branches built once: no test that uses it changes a repo."""
    @functools.cache
    def build(outer: str, inner: str) -> Path:
        return outer_and_inner(tmp_path_factory.mktemp("pair"), outer, inner)

    return build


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


@pytest.mark.parametrize("ref", ["HEAD", "@"])
def test_a_push_to_head_from_a_second_repo_reads_that_repos_branch(tmp_path: Path, ref: str) -> None:
    command = f"git push && git -C inner push origin {ref}"
    on_master = outer_and_inner(tmp_path / "a", "kitchen/x", "master")
    on_kitchen = outer_and_inner(tmp_path / "b", "kitchen/x", "kitchen/y")
    assert answer(command, on_master, DEFAULT)[0] == "deny"
    assert answer(command, on_master, OUTSIDE)[0] == "deny"
    assert answer(command, on_kitchen, DEFAULT, OUTSIDE) == ("", "")


@pytest.mark.parametrize("outer, inner, decision", [("session/w", "kitchen/y", ""), ("kitchen/x", "session/w", "deny")])
def test_a_delete_of_head_in_a_second_repo_reads_that_repos_branch(pair: Callable[[str, str], Path], outer: str,
                                                                   inner: str, decision: str) -> None:
    command = "git push && git -C inner push origin --delete HEAD"
    assert answer(command, pair(outer, inner), DELETE, allow=["kitchen/*"])[0] == decision


# The shell runs a $(...) before git starts, in the call's own folder, whatever repo -C names.
READ_BY_THE_SHELL = ['"$(git branch --show-current)"', '"`git branch --show-current`"',
                     "$(git rev-parse --abbrev-ref HEAD)", '"HEAD:$(git branch --show-current)"']


@pytest.mark.parametrize("ref", READ_BY_THE_SHELL)
def test_a_branch_the_shell_reads_is_the_calls_own_after_another_push(pair: Callable[[str, str], Path],
                                                                      ref: str) -> None:
    command = f"git push && git -C inner push origin {ref}"
    assert answer(command, pair("kitchen/x", "master"), DEFAULT, OUTSIDE) == ("", "")


@pytest.mark.parametrize("ref", READ_BY_THE_SHELL)
def test_a_branch_the_shell_reads_is_the_calls_own_in_a_push_that_stands_alone(pair: Callable[[str, str], Path],
                                                                               ref: str) -> None:
    command = f"git -C inner push origin {ref}"
    assert answer(command, pair("kitchen/x", "master"), DEFAULT, OUTSIDE) == ("", "")
    assert answer(command, pair("master", "kitchen/y"), DEFAULT)[0] == "deny"
    assert answer(command, pair("master", "kitchen/y"), OUTSIDE)[0] == "deny"


@pytest.mark.parametrize("outer, inner, decision", [
    ("session/w", "kitchen/y", "deny"),
    ("master", "kitchen/y", "deny"),
    ("kitchen/x", "session/w", ""),
])
@pytest.mark.parametrize("command, tool", [
    ('git push && git -C inner push origin --delete "$(git branch --show-current)"', "Bash"),
    ('git push && git -C inner push origin -d "$(git branch --show-current)"', "Bash"),
    ('git push && git -C inner push origin --delete "`git branch --show-current`"', "Bash"),
    ('git push && git -C inner push origin ":$(git branch --show-current)"', "Bash"),
    ('git push; git -C inner push origin --delete "$(git branch --show-current)"', "PowerShell"),
    ('git -C inner push origin --delete "$(git branch --show-current)"', "Bash"),
])
def test_a_delete_of_a_branch_the_shell_reads_is_of_the_calls_own(pair: Callable[[str, str], Path], outer: str,
                                                                  inner: str, command: str, tool: str,
                                                                  decision: str) -> None:
    assert answer(command, pair(outer, inner), DELETE, tool=tool, allow=["kitchen/*"])[0] == decision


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


def test_a_branch_with_a_letter_beyond_ascii_is_read(tmp_path: Path) -> None:
    root = stand_in_repo(tmp_path / "a", "session/caf\u00e9")
    assert answer("git push", root, OUTSIDE)[0] == "deny"
    assert answer("git push", root, OUTSIDE, allow=["session/caf\u00e9"]) == ("", "")  # by its exact name


def test_with_no_git_on_the_path_the_other_rules_still_answer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    assert answer("git push; git push -f", tmp_path, DEFAULT, "force-push")[0] == "deny"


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


@pytest.mark.parametrize("on_master, decision, waits, stopped", [
    ("r1", "deny", [5.0], []),
    ("r2", "deny", [5.0, 3.0], []),
    ("r3", "", [5.0, 3.0, 1.0], ["r3"]),  # git is stopped before it answers: r3's branch is unknown
    ("r4", "", [5.0, 3.0, 1.0], ["r3"]),  # no time is left: r4 isn't asked
])
def test_all_git_calls_of_one_run_share_five_seconds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, on_master: str,
                                                     decision: str, waits: list[float], stopped: list[str]) -> None:
    """A stand-in git that takes 2 s for each repo, on a stand-in clock."""
    now = [100.0]
    waited: list[float] = []
    killed: list[str] = []

    def slow_git(argv: list[str], **_: Any) -> SimpleNamespace:
        folder = argv[argv.index("branch") - 1]

        def communicate(*, timeout: float) -> tuple[str, None]:
            waited.append(timeout)
            now[0] += min(2.0, timeout)
            if timeout < 2.0:
                raise subprocess.TimeoutExpired(argv, timeout)
            return "master\n" if folder == on_master else "kitchen/x\n", None

        return SimpleNamespace(communicate=communicate, kill=lambda: killed.append(folder), returncode=0)

    monkeypatch.setattr(subprocess, "Popen", slow_git)
    monkeypatch.setattr(gc, "time", SimpleNamespace(monotonic=lambda: now[0]), raising=False)
    command = "; ".join(f"git -C {r} push" for r in ("r1", "r2", "r3", "r4"))
    assert answer(command, tmp_path, DEFAULT)[0] == decision
    assert waited == waits
    assert killed == stopped


HUNG_GIT = """
import subprocess, sys, time
from pathlib import Path

here = Path(__file__).parent
if sys.argv[1:] != ["child"]:  # a wrapper, as Git/cmd/git.exe is: it starts the real git and waits for it
    sys.exit(subprocess.call([sys.executable, __file__, "child"], stdout=sys.stdout))
(here / "holding").touch()  # the child has the wrapper's stdout, and writes nothing to it
for _ in range(100):
    if (here / "stop").exists():
        break
    time.sleep(0.1)
(here / "ended").touch()
"""


def wait_for(file: Path) -> None:
    for _ in range(600):
        if file.exists():
            return
        time.sleep(0.05)
    raise AssertionError(f"{file.name} didn't appear in 30 s")


@pytest.fixture
def git_child_ended(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """git is a stand-in that hangs: a wrapper whose child keeps its stdout open, for 10 s or until the test is over.
    The file is there once that child has ended."""
    script = tmp_path / "git.py"
    script.write_text(HUNG_GIT, encoding="utf-8")
    start = subprocess.Popen

    def hung_git(argv: list[str], **options: Any) -> subprocess.Popen[str]:
        process = start([sys.executable, str(script), *argv[1:]], **options)
        wait_for(tmp_path / "holding")
        return process

    monkeypatch.setattr(subprocess, "Popen", hung_git)
    yield tmp_path / "ended"
    (tmp_path / "stop").touch()
    wait_for(tmp_path / "ended")


@pytest.mark.parametrize("command, decision", [("git -C hung push", ""), ("git push -f; git -C hung push", "deny")])
def test_a_git_whose_child_keeps_the_pipe_open_is_not_waited_for(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                 git_child_ended: Path, command: str,
                                                                 decision: str) -> None:
    monkeypatch.setattr(br, "GitContext", functools.partial(gc.GitContext, seconds_left=1.0))
    assert answer(command, tmp_path, "force-push", DEFAULT)[0] == decision
    assert not git_child_ended.exists()  # the hook answered first


def test_gits_own_words_stay_off_the_hooks_stderr(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    """A git left behind holds what it was given: with the hook's stderr, the hook's output would stay open."""
    assert answer("git -C gone push", tmp_path, DEFAULT) == ("", "")
    assert capfd.readouterr().err == ""


def test_the_git_calls_leave_half_of_the_hooks_time_for_the_rest() -> None:
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    [hook] = hooks["hooks"]["PreToolUse"][0]["hooks"]
    assert gc.GIT_SECONDS <= hook["timeout"] / 2
