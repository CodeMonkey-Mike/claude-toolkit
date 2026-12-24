"""Three pins the taster of the first split (load_rules, scan_old and main; roadmap D3, order T16) found open, added
before the second split (2026-12-21): the rules file is filled in and checked in ONE pass, so a wrong setting early in
SHAPE's order is named before a null section later on is reached; the commit check asks git for the edited files only
when dead-pointer is enforced; and the path-bug walk prunes a folder prune_paths lists before it tests the folder's
name. Run on the stand-in repo (conftest.py); how the other tests work: test_check_file_placement.py's docstring."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

from file_placement_testkit import CHECK, plant, put, run_apart, trace_calls, write_rules


def test_a_wrong_setting_is_named_before_a_null_section_after_it_is_reached(repo: Path, rules: Path):
    write_rules(rules, {"skills": "off"})
    cfg = json.loads(rules.read_text(encoding="utf-8"))
    cfg["skills"], cfg["root_allowed"] = None, {}         # skills comes after root_allowed in SHAPE's order
    rules.write_text(json.dumps(cfg), encoding="utf-8")
    assert run_apart("--root", str(repo), "--config", str(rules)) == (
        2, "", f"FILE PLACEMENT: the rules file {rules.resolve()} needs 'root_allowed' (list)\n")


def git_calls(check: ModuleType, repo: Path, rules: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[int, list[str]]:
    """main --staged on the stand-in, in this process: its exit code and the git commands it ran, in order."""
    monkeypatch.setattr(sys, "argv", [str(CHECK), "--root", str(repo), "--config", str(rules), "--staged"])
    trace = trace_calls(monkeypatch, repo)
    code = check.main()
    return code, [e for e in trace if e.startswith("git ")]


def test_the_commit_check_asks_git_for_edits_only_when_dead_pointer_is_enforced(check: ModuleType, repo: Path,
                                                                                 rules: Path,
                                                                                 monkeypatch: pytest.MonkeyPatch):
    plant(repo, {"playbooks/new.md": b"Run `python scripts/zz_gone.py`.\n"})
    write_rules(rules, {"dead-pointer": "report"})
    assert git_calls(check, repo, rules, monkeypatch) == (0, [
        "git diff --cached --name-only --diff-filter=ACR -z", "git diff --cached --name-only -z --no-renames",
        "git ls-tree -r -z --name-only HEAD", "git ls-files -z",
        "git check-ignore --stdin -z <<'video-creation/cache/probe\\x00'"])   # the warnings' temp-folder rule
    monkeypatch.undo()
    write_rules(rules)
    code, calls = git_calls(check, repo, rules, monkeypatch)
    assert code == 1 and calls[:2] == ["git diff --cached --name-only --diff-filter=ACR -z",
                                       "git diff --cached --name-only --diff-filter=ACMR -z"], calls


def test_the_path_bug_walk_prunes_a_listed_folder_before_it_looks_at_its_name(check: ModuleType, repo: Path,
                                                                             rules: Path):
    put(repo, "x-reply-guy/UsersPrunedAppData/x")
    put(repo, "x-reply-guy/UsersFoundAppData/x")
    cfg = check.load_rules(rules)
    cfg["prune_paths"] = ["x-reply-guy/UsersPruned*"]
    found = check.scan_old(check.Ctx(repo, cfg), {"path-bug"})
    assert [f.path for f in found] == ["x-reply-guy/UsersFoundAppData"]
