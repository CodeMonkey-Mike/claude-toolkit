"""Tests for the six builtin git checks (scripts/git_checks.py), each through the hook's decision (blast_radius.decide):
every spelling the order lists is caught, and the false alarms it lists are not.

Run:  python -m pytest -q -p no:cacheprovider plugins/blast-radius/tests
"""
from __future__ import annotations

import importlib
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
br = importlib.import_module("blast_radius")

ROOT = "C:/work/repo"


def answer(command: str, builtin: str, tool: str = "Bash", cwd: str = ROOT, root: str = ROOT,
           **extra: Any) -> tuple[str, str]:
    """(decision, reason) for one command against one deny rule that uses the builtin."""
    rule = {"name": f"rule-{builtin}", "size": "deny", "why": "Because.", "builtin": builtin, **extra}
    data = {"tool_name": tool, "tool_input": {"command": command}, "cwd": cwd}
    a = br.decide(data, {"default_branch": "master", "rules": [rule]}, root)
    assert a.warnings == []
    return a.decision, a.reason


# ---------------------------------------------------------------- force-push

FORCE_PUSHES = [
    "git push --force",
    "git push -f origin kitchen/x",
    "git push origin +kitchen/x",
    "git push origin +HEAD:kitchen/x",
    "git push --force-with-lease",
    "git push --force-with-lease=kitchen/x:abc123 origin kitchen/x",
    "git push --force-if-includes origin kitchen/x",
    "git push --force-w origin kitchen/x",
    "git push --mirror origin",
    "git push origin kitchen/x --force",
    "git push -fu origin kitchen/x",
    "git push -uf origin kitchen/x",
    "git push -o ci.skip -f origin kitchen/x",
    "git -C . push --force",
    "git -c http.version=HTTP/1.1 --no-pager push -f",
    "cd x && GIT_TRACE=1 git push -f",
    'bash -c "git push --force"',
    "bash -lc 'cd x && git push -f'",
    "sh -c 'git push -f'",
    "command git push -f",
    "git.exe push -f",
    '"C:/Program Files/Git/cmd/git.exe" push -f',
    "'C:\\Program Files\\Git\\cmd\\git.exe' push -f",
    "echo $(git push -f)",
    "echo `git push -f`",
    "bash <<'EOF'\ngit status\ngit push -f\nEOF",
    "env GIT_SSH_COMMAND=ssh git push -f",
    "if true; then git push -f; fi",
    "(git push -f)",
    'powershell -Command "git push -f"',
    "eval 'git push -f'",
    "git status && git push origin kitchen/x -f 2>&1 | tail -5",
    "cd x && \\\n  git push -f",
    "git \\\n  push -f",
    "git -c http.version=HTTP/1.1 \\\n  push -f",
    "function f { git push -f; }; f",
]


@pytest.mark.parametrize("command", FORCE_PUSHES)
def test_force_push_is_caught_in_every_spelling(command: str) -> None:
    decision, reason = answer(command, "force-push")
    assert decision == "deny"
    assert 'rule "rule-force-push"' in reason and "Because." in reason


@pytest.mark.parametrize("command", [
    '& "C:\\Program Files\\Git\\cmd\\git.exe" push --force',
    "git push -f; if ($?) { Write-Output ok }",
    "Invoke-Expression 'git push -f'",
    "git push origin +kitchen/x",
    "Set-Location x; `\n  git push -f",
    "$r = git push -f origin kitchen/x",
    "$out = git push --force origin kitchen/x 2>&1; $out",
    "[string]$r = git push -f",
    "$a.b = git push -f",
    "$a[0] = git push -f",
    "$a, $b = git push -f",
    "$a,$b = git push -f",
    "<# note #> git push -f",
])
def test_force_push_is_caught_in_powershell(command: str) -> None:
    assert answer(command, "force-push", tool="PowerShell")[0] == "deny"


NOT_FORCE_PUSHES = [
    "git push -u origin kitchen/x-y",
    "git push -n",
    "git push -o +x origin kitchen/x",
    "git push --no-force-with-lease origin kitchen/x",
    "git push origin kitchen/x # --force",
    "git fetch -f origin",
    'git commit -m "explain why git push --force is banned"',
    'echo "git push --force"',
    "git commit -m \"$(cat <<'EOF'\nNever git push --force or git push -f.\nEOF\n)\"",
    "gh pr create --body-file - <<'EOF'\n- git push -f\n- `git push --force`\n- $(git push +x)\nEOF",
    'grep -rn "push -f" .',
]


@pytest.mark.parametrize("command", NOT_FORCE_PUSHES)
def test_text_and_ordinary_pushes_are_not_a_force_push(command: str) -> None:
    assert answer(command, "force-push") == ("", "")


# ---------------------------------------------------------------- push-to-default-branch


@pytest.mark.parametrize("command", [
    "git push origin master",
    "git push -u origin master",
    "git push origin HEAD:master",
    "git push origin HEAD:refs/heads/master",
    "git push origin refs/heads/master",
    "git push origin kitchen/x:master",
    "git push origin 'refs/heads/*:refs/heads/*'",
    "git push --all origin",
    "git push --mirror origin",
    "git -C sub push origin master",
    "git fetch && \\\n  git push origin master",
])
def test_push_to_the_default_branch_is_caught(command: str) -> None:
    assert answer(command, "push-to-default-branch")[0] == "deny"


@pytest.mark.parametrize("command", [
    "git push origin kitchen/x",
    "git push origin master:kitchen/x",
    "git push --tags origin",
    "git push origin main",
    "git push origin refs/tags/master",
    "git push origin $BRANCH",
])
def test_a_push_elsewhere_is_not_a_push_to_the_default_branch(command: str) -> None:
    assert answer(command, "push-to-default-branch")[0] == ""


def stand_in_repo(path: Path, branch: str) -> Path:
    """A git repo with one commit, on `branch`."""
    path.mkdir(parents=True)
    git = ["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run([*git, "init", "-q", "-b", branch], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "init"], check=True)
    return path


@pytest.mark.parametrize("command", ["git push", "git push origin", "git push origin HEAD", "git push -u origin @",
                                     'git push origin "$(git branch --show-current)"'])
def test_a_push_that_names_no_branch_goes_to_the_current_one(tmp_path: Path, command: str) -> None:
    on_master = str(stand_in_repo(tmp_path / "a", "master"))
    on_kitchen = str(stand_in_repo(tmp_path / "b", "kitchen/x"))
    assert answer(command, "push-to-default-branch", cwd=on_master, root=on_master)[0] == "deny"
    assert answer(command, "push-to-default-branch", cwd=on_kitchen, root=on_kitchen)[0] == ""
    assert answer(command, "push-outside-kitchen-branches", cwd=on_master, root=on_master)[0] == "deny"
    assert answer(command, "push-outside-kitchen-branches", cwd=on_kitchen, root=on_kitchen)[0] == ""


def test_a_bare_push_with_dash_c_reads_the_branch_in_that_folder(tmp_path: Path) -> None:
    outer = str(stand_in_repo(tmp_path / "outer", "kitchen/x"))
    stand_in_repo(tmp_path / "outer" / "inner", "master")
    assert answer("git -C inner push", "push-to-default-branch", cwd=outer, root=outer)[0] == "deny"
    assert answer("git push", "push-to-default-branch", cwd=outer, root=outer)[0] == ""


@pytest.mark.parametrize("where", ["-C inner", "-C . -C inner", "--git-dir=inner/.git",
                                   "--work-tree inner --git-dir inner/.git"])
def test_a_push_to_head_reads_the_branch_of_the_repo_git_is_pointed_at(tmp_path: Path, where: str) -> None:
    on_kitchen = str(stand_in_repo(tmp_path / "a", "kitchen/x"))
    stand_in_repo(tmp_path / "a" / "inner", "master")
    on_master = str(stand_in_repo(tmp_path / "b", "master"))
    stand_in_repo(tmp_path / "b" / "inner", "kitchen/x")
    for builtin in ("push-to-default-branch", "push-outside-kitchen-branches"):
        assert answer(f"git {where} push origin HEAD", builtin, cwd=on_kitchen, root=on_kitchen)[0] == "deny"
        assert answer(f"git {where} push origin HEAD", builtin, cwd=on_master, root=on_master)[0] == ""


def test_a_push_to_head_with_no_current_branch() -> None:
    """ROOT isn't on disk, so no current branch can be read, and the ref stays as it is written."""
    for ref in ("HEAD", "@"):
        assert answer(f"git push origin {ref}", "push-outside-kitchen-branches")[0] == "deny"
        assert answer(f"git push origin {ref}", "push-to-default-branch")[0] == ""
        assert answer(f"git push origin --delete {ref}", "delete-remote-branch", allow=["kitchen/*"])[0] == "deny"
    unread = 'git push origin "$(git branch --show-current)"'  # a name the hook can't read blocks no push
    assert answer(unread, "push-outside-kitchen-branches")[0] == ""
    assert answer(unread, "push-to-default-branch")[0] == ""


# ---------------------------------------------------------------- push-outside-kitchen-branches


@pytest.mark.parametrize("command", [
    "git push origin master",
    "git push origin feature/x",
    "git push origin kitchen/x:main",
    "git push --all origin",
    "git push --tags origin",
    "git push origin refs/tags/v1",
])
def test_a_push_outside_the_kitchen_branches_is_caught(command: str) -> None:
    assert answer(command, "push-outside-kitchen-branches")[0] == "deny"


@pytest.mark.parametrize("command", [
    "git push -u origin kitchen/x-y",
    "git -c http.version=HTTP/1.1 push -u origin kitchen/t5-a-blast-radius-hook",
    "git push origin HEAD:kitchen/x",
    "git push origin refs/heads/kitchen/x",
    "git push origin --delete kitchen/old",
    "git push -u \\\n  origin kitchen/x-y",
    "git -c http.version=HTTP/1.1 push -u \\\n  origin kitchen/x-y",
])
def test_a_push_to_a_kitchen_branch_is_allowed(command: str) -> None:
    assert answer(command, "push-outside-kitchen-branches")[0] == ""


def test_allow_replaces_the_kitchen_branches() -> None:
    assert answer("git push origin lee/x", "push-outside-kitchen-branches", allow=["lee/*"])[0] == ""
    assert answer("git push origin kitchen/x", "push-outside-kitchen-branches", allow=["lee/*"])[0] == "deny"


# ---------------------------------------------------------------- delete-remote-branch


@pytest.mark.parametrize("command", [
    "git push origin --delete feature",
    "git push origin -d feature",
    "git push -d origin master",
    "git push --del origin feature",
    "git push origin :feature",
    "git push origin +:feature",
    "git push origin :refs/heads/feature",
    "git push origin --delete kitchen/a feature",
    "git push origin --delete $BRANCH",
    "git push --mirror origin",
    "git push --prune origin 'refs/heads/*:refs/heads/*'",
])
def test_deleting_a_remote_branch_is_caught(command: str) -> None:
    assert answer(command, "delete-remote-branch", allow=["kitchen/*"])[0] == "deny"


@pytest.mark.parametrize("command", [
    "git push origin --delete kitchen/old",
    "git push origin :kitchen/old",
    "git push -d origin kitchen/a kitchen/b",
    "git push origin kitchen/x",
    "git branch -D feature",
    "git push origin --delete refs/tags/v1",  # a tag, not a branch
])
def test_deleting_an_allowed_branch_or_not_deleting_is_allowed(command: str) -> None:
    assert answer(command, "delete-remote-branch", allow=["kitchen/*"])[0] == ""


def test_without_allow_every_delete_is_caught() -> None:
    assert answer("git push origin --delete kitchen/old", "delete-remote-branch")[0] == "deny"


# ---------------------------------------------------------------- no-verify


@pytest.mark.parametrize("command", [
    "git commit --no-verify -m x",
    "git commit -n -m x",
    "git commit -m x -n",
    "git commit -anm x",
    "git commit --no-veri -m x",
    "git push --no-verify origin kitchen/x",
    "git merge --no-verify feature",
    "git -c core.hooksPath=/dev/null commit -m x",
])
def test_skipping_the_hooks_is_caught(command: str) -> None:
    assert answer(command, "no-verify")[0] == "deny"


@pytest.mark.parametrize("command", [
    "git push -n",
    "git push --dry-run origin kitchen/x",
    'git commit -m "--no-verify is banned"',
    "git commit -m -n",
    "git commit -am x",
    "git commit -F msg.txt",
    "git config core.hooksPath .githooks",
])
def test_a_dry_run_push_and_a_message_are_not_no_verify(command: str) -> None:
    assert answer(command, "no-verify")[0] == ""


# ---------------------------------------------------------------- discard-work


@pytest.mark.parametrize("command", [
    "git reset --hard",
    "git reset --hard HEAD~1",
    "git reset --ha origin/master",
    "git clean -fd",
    "git clean -xdf",
    "git clean --force",
    "git clean --forc -d",
    "git stash",
    "git stash push -m wip",
    "git stash -u",
    "git stash pop",
    "git stash drop",
    "git stash clear",
    "git -C x stash apply",
    "cd x && \\\n  git reset --hard",
])
def test_discarding_work_is_caught(command: str) -> None:
    assert answer(command, "discard-work")[0] == "deny"


@pytest.mark.parametrize("command", [
    "git stash list",
    "git stash show -p",
    "git clean -n",
    "git clean -nd",
    "git clean -n -e -f",  # `-f` is the name that -e leaves alone
    "git reset --soft HEAD~1",
    "git reset HEAD file.txt",
    "git checkout -- file.txt",
    "git commit -m \"$(cat <<'EOF'\nundo: git reset --hard was wrong\nEOF\n)\"",
])
def test_looking_and_soft_resets_are_not_discarding_work(command: str) -> None:
    assert answer(command, "discard-work")[0] == ""
