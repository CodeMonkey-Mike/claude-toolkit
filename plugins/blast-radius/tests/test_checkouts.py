"""Tests for every checkout of the repo (scripts/checkouts.py and path_match.py): a relative rule matches the same path
in the main checkout and in each worktree, with the call's own rules; a path belongs to the nearest checkout; a path
outside all of them meets only the absolute rules. A stand-in repo with real `git worktree add` worktrees in pytest's
temp folder, and the hook run as Claude Code runs it (JSON on stdin). Every path in another checkout is given in full:
the hook reads a relative path from the call's own folder and follows no `cd`.

Run:  python -m pytest -q -p no:cacheprovider plugins/blast-radius/tests
"""
from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
HOOK = SCRIPTS / "blast_radius.py"
sys.path.insert(0, str(SCRIPTS))
co = importlib.import_module("checkouts")

PROMPTS_OFF = "bypassPermissions"  # what --dangerously-skip-permissions sends, as the kitchen runs its agents
RULES: list[dict[str, Any]] = [
    {"name": "check-files", "size": "ask", "why": "They define the checks.",
     "paths": [".claude/blast-radius.json", ".claude/settings.json"]},
    {"name": "app-code", "size": "ask", "why": "Members use it.", "paths": ["src/**"]},
    {"name": "worktree-notes", "size": "ask", "why": "A glob on the main checkout's own folder.",
     "paths": [".claude/worktrees/*/NOTES.md"]},
    {"name": "no-d-drive", "size": "deny", "why": "Nothing is written to D:.", "paths": ["D:/**"]},
]


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                   check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, Path, Path]:
    """(the main checkout, a worktree inside it as the kitchen makes them, a worktree beside it)."""
    main = tmp_path / "main"
    (main / ".claude").mkdir(parents=True)
    (main / "src").mkdir()
    (main / ".claude" / "blast-radius.json").write_text(json.dumps({"rules": RULES}), encoding="utf-8")
    (main / "src" / "app.ts").write_text("export const a = 1;\n", encoding="utf-8")
    (main / ".gitignore").write_text(".claude/worktrees/\n", encoding="utf-8")
    git(main, "init", "-q", "-b", "master")
    git(main, "add", "-A")
    git(main, "commit", "-q", "-m", "init")
    inside = main / ".claude" / "worktrees" / "wt"
    beside = tmp_path / "beside"
    git(main, "worktree", "add", "-q", "-b", "kitchen/wt", str(inside))
    git(main, "worktree", "add", "-q", "-b", "kitchen/beside", str(beside))
    return main, inside, beside


def run_hook(data: dict[str, Any], cwd: Path) -> tuple[str, str]:
    """(decision, the rule's name) from the hook run as Claude Code runs it."""
    r = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(data), capture_output=True, text=True,
                       encoding="utf-8", cwd=cwd, env=dict(os.environ), timeout=60)
    assert r.returncode == 0 and r.stderr == "", r.stderr
    if not r.stdout.strip():
        return "", ""
    out = json.loads(r.stdout)["hookSpecificOutput"]
    return out["permissionDecision"], out["permissionDecisionReason"].split('"')[1]


def bash(command: str, cwd: Path) -> tuple[str, str]:
    return run_hook({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd),
                     "agent_type": "kitchen:cook"}, cwd)


def tool(name: str, path: Path, cwd: Path, mode: str | None = None) -> tuple[str, str]:
    data: dict[str, Any] = {"tool_name": name, "tool_input": {"file_path": str(path)}, "cwd": str(cwd),
                            "agent_type": "kitchen:cook"}
    if mode is not None:
        data["permission_mode"] = mode
    return run_hook(data, cwd)


def keys(paths: list[str]) -> set[str]:
    return {os.path.normcase(os.path.normpath(p)) for p in paths}


# ---------------------------------------------------------------- finding them


def test_every_checkout_is_found_from_any_of_them(repo: tuple[Path, Path, Path]) -> None:
    main, inside, beside = repo
    every = keys([str(main), str(inside), str(beside)])
    for root in (main, inside, beside):
        found = co.checkouts(str(root))
        assert found[0] == str(root)  # the call's own root first
        assert keys(found) == every


def test_they_are_found_with_no_git_call(repo: tuple[Path, Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    """From what git wrote on disk: any program started while they are found fails the test."""
    main, inside, beside = repo

    def no_program(*args: object, **kwargs: object) -> None:
        raise AssertionError(f"a program was started: {args}")

    monkeypatch.setattr(subprocess, "Popen", no_program)
    monkeypatch.setattr(os, "system", no_program)
    assert keys(co.checkouts(str(inside))) == keys([str(main), str(inside), str(beside)])


def test_a_root_that_isnt_on_disk_has_only_itself() -> None:
    assert co.checkouts("C:/work/repo") == ["C:/work/repo"]


def test_relative_gitdirs_and_a_bare_repo(tmp_path: Path) -> None:
    """Written by hand, as `worktree.useRelativePaths` and a bare repo write them."""
    bare = tmp_path / "project.git"
    (bare / "worktrees" / "w").mkdir(parents=True)
    w = tmp_path / "w"
    w.mkdir()
    (w / ".git").write_text("gitdir: ../project.git/worktrees/w\n", encoding="utf-8")
    (bare / "worktrees" / "w" / "gitdir").write_text("../../../w/.git\n", encoding="utf-8")
    assert keys(co.checkouts(str(w))) == keys([str(w)])  # a bare repo has no checkout of its own
    (bare / "worktrees" / "v").mkdir()
    v = tmp_path / "v"
    v.mkdir()
    (v / ".git").write_text(f"gitdir: {bare / 'worktrees' / 'v'}\n", encoding="utf-8")
    (bare / "worktrees" / "v" / "gitdir").write_text(str(v / ".git"), encoding="utf-8")
    assert keys(co.checkouts(str(w))) == keys([str(w), str(v)])


@pytest.mark.parametrize("dot_git", ["gitdir: elsewhere\n", "gitdir: ../.git/modules/sub\n", "not a gitdir line\n",
                                     ""])
def test_what_cant_be_read_leaves_only_the_own_root(tmp_path: Path, dot_git: str) -> None:
    (tmp_path / ".git" / "modules" / "sub").mkdir(parents=True)  # a submodule's git folder: not a worktree's
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / ".git").write_text(dot_git, encoding="utf-8")
    assert co.checkouts(str(sub)) == [str(sub)]


def test_a_stale_or_empty_entry_is_skipped(repo: tuple[Path, Path, Path]) -> None:
    main, inside, beside = repo
    gone = main / ".git" / "worktrees" / "gone"
    gone.mkdir()
    (gone / "gitdir").write_text(str(main.parent / "gone" / ".git"), encoding="utf-8")  # its folder was removed
    empty = main / ".git" / "worktrees" / "empty"
    empty.mkdir()
    (empty / "gitdir").write_text("", encoding="utf-8")
    (main / ".git" / "worktrees" / "no-file").mkdir()
    assert keys(co.checkouts(str(main))) == keys([str(main), str(inside), str(beside)])
    assert bash("echo x > src/b.ts", main) == ("ask", "app-code")  # and the hook still answers, with no warning


# ---------------------------------------------------------------- matching across them


def test_from_a_worktree_the_main_checkouts_rules_file_is_guarded(repo: tuple[Path, Path, Path]) -> None:
    main, inside, beside = repo
    assert tool("Edit", main / ".claude" / "blast-radius.json", inside) == ("ask", "check-files")
    assert tool("Edit", main / ".claude" / "blast-radius.json", inside, PROMPTS_OFF) == ("deny", "check-files")
    assert tool("Write", main / ".claude" / "settings.json", beside) == ("ask", "check-files")
    assert bash(f"echo x > '{main / '.claude' / 'blast-radius.json'}'", inside) == ("ask", "check-files")
    assert bash(f"echo x > {main.as_posix()}/.claude/blast-radius.json", beside) == ("ask", "check-files")
    assert tool("Read", main / ".claude" / "blast-radius.json", inside) == ("", "")  # "on": "write"


def test_from_the_main_checkout_a_worktrees_files_are_guarded(repo: tuple[Path, Path, Path]) -> None:
    main, inside, beside = repo
    assert bash("echo x > .claude/worktrees/wt/.claude/blast-radius.json", main) == ("ask", "check-files")
    assert tool("Write", inside / ".claude" / "blast-radius.json", main) == ("ask", "check-files")
    assert tool("Edit", beside / "src" / "app.ts", main) == ("ask", "app-code")
    assert bash(f"sed -i s/1/2/ '{beside / 'src' / 'app.ts'}'", main) == ("ask", "app-code")


def test_a_path_belongs_to_the_nearest_checkout(repo: tuple[Path, Path, Path]) -> None:
    """The worktree inside the main checkout holds its own paths: `src/**` matches them from the worktree's root, and
    a glob on the main checkout's `.claude/worktrees/` folder doesn't reach into the worktree."""
    main, inside, _ = repo
    assert bash("echo x > .claude/worktrees/wt/src/new.ts", main) == ("ask", "app-code")
    assert tool("Write", inside / "src" / "new.ts", main) == ("ask", "app-code")
    assert bash("echo x > .claude/worktrees/wt/NOTES.md", main) == ("", "")
    assert bash("echo x > .claude/worktrees/other/NOTES.md", main) == ("ask", "worktree-notes")  # not a worktree


def test_deleting_a_folder_reaches_into_every_checkout(repo: tuple[Path, Path, Path]) -> None:
    main, inside, _ = repo
    assert bash("rm -rf .claude/worktrees/wt", main) == ("ask", "check-files")  # a whole worktree
    assert bash(f"rm -rf '{main / '.claude'}'", inside) == ("ask", "check-files")
    assert bash(f"rm -rf '{main / 'src'}'", inside) == ("ask", "app-code")


def test_outside_every_checkout_only_an_absolute_rule_matches(repo: tuple[Path, Path, Path], tmp_path: Path) -> None:
    main, inside, _ = repo
    loose = tmp_path / "loose"
    assert bash(f"echo x > '{loose / '.claude' / 'blast-radius.json'}'", inside) == ("", "")
    assert bash(f"echo x > '{loose / 'src' / 'app.ts'}'", main) == ("", "")
    assert tool("Write", Path("D:/x.txt"), inside) == ("deny", "no-d-drive")
    assert bash("echo x > /d/x.txt", main) == ("deny", "no-d-drive")
