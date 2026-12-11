"""Tests for scripts/check-claude-token.sh, with a local bare repo as "GitHub" and a fake `gh` for the runs.

What they pin:
- the result reported is the run of the commit just pushed, never an earlier check's run, which GitHub keeps;
- every path, good or bad, leaves no test branch (on "GitHub" or locally) and no worktree behind;
- what an interrupted earlier run left is cleared, but a branch that isn't the script's own is never touched.

The environment points gh at an empty config and a host that doesn't exist, so nothing can reach GitHub even if the
fake were missed. Run: python -m pytest -p no:cacheprovider plugins/pr-review/tests
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
CHECK_TOKEN = HERE.parent / "scripts" / "check-claude-token.sh"
TOOLKIT = HERE.parents[2]
FILE_CHECK = TOOLKIT / "plugins" / "file-placement" / "scripts" / "check_file_placement.py"
RULES_TEMPLATE = TOOLKIT / "plugins" / "file-placement" / "templates" / "file-placement.json"
BRANCH = "ci/token-check"
OURS = "Temporary token check (deleted after one run)"

FAKE_GH = r"""#!/usr/bin/env bash
# A stand-in for gh, for check-claude-token.sh. Run 111 is an earlier check's run, which a lookup without --commit
# would find. Run 222 belongs to whatever commit is now on the test branch in the fake origin; its conclusion comes
# from FAKE_CONCLUSION.
printf '%s\n' "$*" >> "$FAKE_GH_ARGS"
case "$1 $2" in
  "repo view") echo main ;;
  "run list")
    commit=""
    while [ $# -gt 0 ]; do [ "$1" = "--commit" ] && commit=$2; shift; done
    if [ -z "$commit" ]; then echo 111; exit 0; fi
    now=$(git --git-dir="$FAKE_ORIGIN" rev-parse -q --verify "refs/heads/ci/token-check" 2>/dev/null)
    [ -n "$now" ] && [ "$commit" = "$now" ] && echo 222
    exit 0 ;;
  "run view")
    case "$*" in
      *"--json status"*) echo completed ;;
      *"--json conclusion"*) if [ "$3" = 222 ]; then echo "${FAKE_CONCLUSION:-success}"; else echo success; fi ;;
      *"--log"*)
        # The last call before the cleanup: FAKE_AFTER_RUN makes something happen to "GitHub" at this point.
        case "${FAKE_AFTER_RUN:-}" in
          lose-origin) mv "$FAKE_ORIGIN" "$FAKE_ORIGIN.gone" ;;     # the network drops
          foreign-push)                                               # someone else pushes to the branch meanwhile
            git --git-dir="$FAKE_ORIGIN" update-ref refs/heads/ci/token-check \
              "$(git --git-dir="$FAKE_ORIGIN" rev-parse refs/heads/main)" ;;
        esac
        printf 'check\tAsk Claude for one word\t2026-12-11T00:00:00.0000000Z OK\n' ;;
    esac
    exit 0 ;;
esac
exit 3
"""


def bash() -> str:
    found = shutil.which("bash")
    if found is None:
        pytest.skip("bash is not installed")
    return found


def git(*args: str, cwd: Path | None = None) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          check=True).stdout.strip()


class Repos:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.origin = tmp_path / "origin.git"
        self.local = tmp_path / "local"
        git("init", "-q", "--bare", "-b", "main", str(self.origin))
        git("clone", "-q", str(self.origin), str(self.local))
        for key, value in (("user.email", "test@example.com"), ("user.name", "Test"), ("core.hooksPath", ".none")):
            git("config", key, value, cwd=self.local)
        (self.local / "README.md").write_text("test repo\n", encoding="utf-8")
        git("add", "README.md", cwd=self.local)
        git("commit", "-q", "-m", "init", cwd=self.local)
        git("push", "-q", "origin", "main", cwd=self.local)

        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        gh = bin_dir / "gh"
        gh.write_text(FAKE_GH, encoding="utf-8", newline="\n")
        gh.chmod(0o755)
        self.args = tmp_path / "gh-args.log"
        empty = tmp_path / "gh-config"
        empty.mkdir()
        self.env = dict(os.environ)
        self.env["PATH"] = str(bin_dir) + os.pathsep + self.env.get("PATH", "")
        self.env.update({"GH_CONFIG_DIR": str(empty), "GH_HOST": "gh-test.invalid", "GIT_TERMINAL_PROMPT": "0",
                         "FAKE_GH_ARGS": str(self.args), "FAKE_ORIGIN": self.origin.as_posix()})
        self.env.pop("GH_TOKEN", None)
        self.env.pop("GITHUB_TOKEN", None)

    def run(self, conclusion: str = "success", after_run: str = "") -> subprocess.CompletedProcess[str]:
        env = dict(self.env, FAKE_CONCLUSION=conclusion, FAKE_AFTER_RUN=after_run)
        return subprocess.run([bash(), str(CHECK_TOKEN), self.local.as_posix()], env=env, capture_output=True,
                              text=True, encoding="utf-8", timeout=120)

    def on_origin(self) -> bool:
        return bool(git("--git-dir", str(self.origin), "branch", "--list", BRANCH))

    def local_branch(self) -> bool:
        return bool(git("branch", "--list", BRANCH, cwd=self.local))

    def worktrees(self) -> int:
        return git("worktree", "list", "--porcelain", cwd=self.local).count("worktree ")

    def assert_nothing_left(self) -> None:
        assert not self.on_origin(), "the test branch is still on the origin"
        assert not self.local_branch(), "the local test branch is still there"
        assert self.worktrees() == 1, "a worktree was left behind"

    def leave_a_branch(self, message: str, keep_worktree: bool) -> None:
        """What an interrupted run leaves: the branch, pushed, with its worktree still there or deleted unpruned."""
        old = self.tmp / "old-run" / "token-check"                    # where the script puts its worktree
        git("worktree", "add", "-q", "-b", BRANCH, str(old), "origin/main", cwd=self.local)
        (old / "x.txt").write_text("x\n", encoding="utf-8")
        git("add", "x.txt", cwd=old)
        git("commit", "-q", "-m", message, cwd=old)
        git("push", "-q", "origin", BRANCH, cwd=old)
        if not keep_worktree:
            shutil.rmtree(old)


@pytest.fixture()
def repos(tmp_path: Path) -> Repos:
    return Repos(tmp_path)


def test_a_good_token_passes_and_nothing_is_left(repos: Repos) -> None:
    result = repos.run()
    assert result.returncode == 0, result.stdout + result.stderr
    assert "-> success" in result.stdout
    assert "OK" in result.stdout
    assert "test branch deleted" in result.stdout
    repos.assert_nothing_left()


def test_only_the_run_of_the_pushed_commit_counts(repos: Repos) -> None:
    # An earlier check's run (111) succeeded; this commit's run (222) fails. The script must report 222.
    result = repos.run(conclusion="failure")
    assert result.returncode == 1
    assert "run 222" in result.stdout and "-> failure" in result.stdout
    assert "run 111" not in result.stdout
    repos.assert_nothing_left()


@pytest.mark.parametrize("keep_worktree", [True, False], ids=["worktree-still-there", "worktree-folder-gone"])
def test_clears_what_an_interrupted_run_left(repos: Repos, keep_worktree: bool) -> None:
    repos.leave_a_branch(OURS, keep_worktree)
    result = repos.run()
    assert result.returncode == 0, result.stdout + result.stderr
    repos.assert_nothing_left()


def test_clears_a_run_stopped_before_it_committed(repos: Repos) -> None:
    # The branch and worktree exist and the workflow file is written, but nothing was committed or pushed yet:
    # the branch adds nothing to main, and its worktree holds only the script's file.
    old = repos.tmp / "old-run" / "token-check"
    git("worktree", "add", "-q", "-b", BRANCH, str(old), "origin/main", cwd=repos.local)
    (old / ".github" / "workflows").mkdir(parents=True)
    (old / ".github" / "workflows" / "token-check.yml").write_text("name: Token check (temporary)\n", encoding="utf-8")
    result = repos.run()
    assert result.returncode == 0, result.stdout + result.stderr
    repos.assert_nothing_left()


def test_never_touches_a_branch_that_isnt_its_own(repos: Repos) -> None:
    repos.leave_a_branch("Mike's own work", keep_worktree=False)
    result = repos.run()
    assert result.returncode == 1
    assert "isn't this script's" in result.stderr
    assert repos.on_origin(), "someone else's branch was deleted"
    assert repos.local_branch(), "someone else's local branch was deleted"


def test_never_deletes_someone_elses_branch_on_the_origin(repos: Repos) -> None:
    # Only the origin has it (pushed from elsewhere): the local check passes, so the origin check must hold.
    repos.leave_a_branch("Lee's work in progress", keep_worktree=False)
    git("worktree", "prune", cwd=repos.local)
    git("branch", "-q", "-D", BRANCH, cwd=repos.local)
    result = repos.run()
    assert result.returncode == 1
    assert "isn't this script's" in result.stderr
    assert repos.on_origin(), "someone else's branch on the origin was deleted"


@pytest.mark.parametrize("folder", ["tc", "token-check"])
def test_never_removes_a_worktree_with_someone_elses_edits(repos: Repos, folder: str) -> None:
    # A branch named like the script's, with nothing committed, but a worktree holding someone's unsaved work.
    work = repos.tmp / folder
    git("worktree", "add", "-q", "-b", BRANCH, str(work), "origin/main", cwd=repos.local)
    (work / "notes.md").write_text("unsaved work\n", encoding="utf-8")
    result = repos.run()
    assert result.returncode == 1
    assert (work / "notes.md").exists(), "someone's unsaved work was deleted"
    assert repos.local_branch()


def test_an_unreachable_github_is_never_reported_as_cleaned(repos: Repos) -> None:
    result = repos.run(after_run="lose-origin")
    assert result.returncode == 1
    assert "COULDN'T CHECK GitHub" in result.stderr
    assert "test branch deleted" not in result.stdout
    (repos.tmp / "origin.git.gone").rename(repos.origin)       # the network is back:
    assert repos.on_origin(), "the branch was there all along"   # it really was left behind


def test_only_deletes_the_commit_it_pushed(repos: Repos) -> None:
    result = repos.run(after_run="foreign-push")
    assert repos.on_origin(), "a branch someone else pushed to was deleted"
    assert "isn't this run's" in result.stderr
    assert not repos.local_branch()


def test_the_test_commit_passes_a_repos_file_check(repos: Repos) -> None:
    # The first real run (2026-12-11) was blocked in cryptorich-web: its commit hook runs the toolkit's file-placement
    # check, whose dead-pointer rule refuses a file naming a script the repo doesn't have, and the workflow's comment
    # named check-claude-token.sh. Same hook here, with the real check and only the rules that matter turned on.
    rules = json.loads(RULES_TEMPLATE.read_text(encoding="utf-8"))
    rules["modes"] = {mode: "off" for mode in rules["modes"]}
    rules["modes"].update({"root": "enforce", "dead-pointer": "enforce"})
    rules["root_allowed"] = [".claude", ".git", ".github", ".githooks", "README.md"]
    (repos.local / ".claude").mkdir()
    (repos.local / ".claude" / "file-placement.json").write_text(json.dumps(rules, indent=2), encoding="utf-8")
    hooks = repos.local / ".githooks"
    hooks.mkdir()
    py = Path(sys.executable).as_posix()
    (hooks / "pre-commit").write_text(f'#!/bin/sh\n"{py}" "{FILE_CHECK.as_posix()}" --staged || exit 1\n',
                                      encoding="utf-8", newline="\n")
    git("add", ".claude", ".githooks", cwd=repos.local)
    git("commit", "-q", "-m", "file check, as in cryptorich-web", cwd=repos.local)
    git("push", "-q", "origin", "main", cwd=repos.local)
    git("config", "core.hooksPath", ".githooks", cwd=repos.local)

    result = repos.run()
    assert "the test commit failed" not in result.stderr, result.stdout + result.stderr
    assert result.returncode == 0, result.stdout + result.stderr
    repos.assert_nothing_left()


def test_cleans_up_when_the_push_fails(repos: Repos) -> None:
    hook = repos.origin / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho 'rejected by the test'\nexit 1\n", encoding="utf-8", newline="\n")
    hook.chmod(0o755)
    result = repos.run()
    assert result.returncode == 1
    assert "the push failed" in result.stderr
    repos.assert_nothing_left()


def test_script_parses() -> None:
    result = subprocess.run([bash(), "-n", str(CHECK_TOKEN)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
