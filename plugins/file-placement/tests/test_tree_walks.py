"""The walks of the tree, pinned before they were split (roadmap D3, order T16, 2026-12-20): Ctx.loose (the one walk for
the log, temp and library rules), scan_old (the first four rules) and rule_temp_folder. What each finds, what it never
enters, the order of its findings, and the order of its calls outside Python (walks, stat, git): a file that vanishes
mid-walk must raise where it did. The check is loaded as a module (the `check` fixture) and run on the stand-in repo.
Every walk's order is the file system's, so each test plants its items where that order can't decide theirs: one
under the other, never side by side."""

from __future__ import annotations

import os
import pathlib
import subprocess
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from file_placement_testkit import git, put


def ctx_of(check: ModuleType, repo: Path, rules: Path) -> Any:
    return check.Ctx(repo, check.load_rules(rules))


def touch_at(repo: Path, stamps: dict[str, float]) -> None:
    """Set these paths' modification times (after every file is written: a new file changes its folder's time)."""
    for rel, t in stamps.items():
        os.utime(repo / rel, (t, t))


def is_in_order(trace: list[str], wanted: list[str]) -> bool:
    """True when the wanted events happen in this order (others may come between)."""
    it = iter(trace)
    return all(any(event == w for event in it) for w in wanted)


def record_outside_calls(monkeypatch: pytest.MonkeyPatch, repo: Path) -> list[str]:
    """Record each os.walk, Path.stat and git call, in order: "walk <rel>", "stat <rel>", "git <subcommand>"."""
    trace: list[str] = []
    real_walk, real_stat, real_run = os.walk, pathlib.Path.stat, subprocess.run
    cut = len(str(repo)) + 1

    def rel(p: object) -> str:
        return str(p)[cut:].replace("\\", "/") or "."

    def walk(top: Any, *args: Any, **kwargs: Any) -> Any:
        trace.append(f"walk {rel(top)}")
        return real_walk(top, *args, **kwargs)

    def stat(self: pathlib.Path, *, follow_symlinks: bool = True) -> os.stat_result:
        trace.append(f"stat {rel(self)}")
        return real_stat(self, follow_symlinks=follow_symlinks)

    def run(cmd: Any, *args: Any, **kwargs: Any) -> Any:
        trace.append(f"git {cmd[1]}")
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(os, "walk", walk)
    monkeypatch.setattr(pathlib.Path, "stat", stat)
    monkeypatch.setattr(subprocess, "run", run)
    return trace


# ── Ctx.loose ────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_loose_lists_logs_temp_folders_and_library_work_folders_in_walk_order(check: ModuleType, repo: Path,
                                                                                rules: Path):
    for rel in ("x-reply-guy/a.log", "x-reply-guy/sub/b.log", "x-reply-guy/sub/deeper/c.log",
                "x-reply-guy/tmp-x/keep.txt", "x-reply-guy/sub/tmp-a/keep.txt", "x-reply-guy/sub/deeper/debug/keep.txt",
                "video-creation/assets/sfx/_qa/a.png", "video-creation/assets/sfx/deep/_tmp/a.png",
                "video-creation/assets/sfx/_source/a.wav"):
        put(repo, rel)
    assert ctx_of(check, repo, rules).loose == (
        ["x-reply-guy/a.log", "x-reply-guy/sub/b.log", "x-reply-guy/sub/deeper/c.log"],
        ["x-reply-guy/tmp-x", "x-reply-guy/sub/tmp-a", "x-reply-guy/sub/deeper/debug"],
        ["video-creation/assets/sfx/_qa", "video-creation/assets/sfx/deep/_tmp"],   # the library's test comes first
    )


def test_loose_never_enters_these_folders(check: ModuleType, repo: Path, rules: Path):
    for rel in ("x-reply-guy/marker.log", "root.log",                          # the root's own files: the root rule's
                "x-reply-guy/node_modules/tmp/n.log", "x-reply-guy/__pycache__/tmp/p.log",
                "x-reply-guy/skills/tmp/s.log", "x-reply-guy/UsersMeAppDataLocal/tmp/u.log",
                ".claude/worktrees/w1/tmp/w.log", "video-creation/shorts/v1/tmp/v.log",
                "video-creation/livestream-repurpose/graph/data/tmp/g.log", "x-reply-guy/tmp/tmp/t.log",
                "video-creation/cache/tmp/c.log", "scratch/tmp/s.log", "x-reply-guy/tmp-x/debug/i.log",
                "video-creation/assets/sfx/_qa/tmp/q.log"):
        put(repo, rel)
    cfg = check.load_rules(rules)
    cfg["temp"]["also_allowed"] = ["scratch/**"]
    assert check.Ctx(repo, cfg).loose == (["x-reply-guy/marker.log"], ["x-reply-guy/tmp-x"],
                                          ["video-creation/assets/sfx/_qa"])


def test_loose_walks_once_per_run(check: ModuleType, repo: Path, rules: Path):
    ctx = ctx_of(check, repo, rules)
    first = ctx.loose
    put(repo, "x-reply-guy/late.log")
    assert ctx.loose is first and first[0] == []
    assert ctx_of(check, repo, rules).loose[0] == ["x-reply-guy/late.log"]


# ── scan_old: the first four rules ───────────────────────────────────────────────────────────────────────────────────

FOUR = ("moved-out", "root", "path-bug", "skills")
PATH_BUG_WHY = "'Users...AppData...' folder (a path that lost its backslashes)"


def plant_one_of_each(repo: Path) -> None:
    for rel in ("video-creation/remotion/src/a.tsx", "stray.txt", "x-reply-guy/UsersMeAppData/Default/x",
                "video-creation/skills/envato-broll/item.png"):
        put(repo, rel)
    touch_at(repo, {"video-creation/remotion/src/a.tsx": 3e6, "video-creation/remotion/src": 2e6,
                    "video-creation/remotion": 1e6, "stray.txt": 4e6, "x-reply-guy/UsersMeAppData": 5e6,
                    "video-creation/skills/envato-broll/item.png": 6e6})


def test_scan_old_runs_its_rules_in_order_moved_out_root_path_bug_skills(check: ModuleType, repo: Path, rules: Path):
    plant_one_of_each(repo)
    ctx = ctx_of(check, repo, rules)
    moved_why = ctx.cfg["moved_out"]["video-creation/remotion"]
    assert [tuple(f) for f in check.scan_old(ctx, set(FOUR))] == [
        ("video-creation/remotion", moved_why, 2e6, "moved-out"),   # its newest folder's time; a file's doesn't count
        ("stray.txt", "not allowed in the repo root", 4e6, "root"),
        ("x-reply-guy/UsersMeAppData", PATH_BUG_WHY, 5e6, "path-bug"),
        ("video-creation/skills/envato-broll/item.png", "media / log file inside a skill folder", 6e6, "skills"),
    ]
    assert check.scan_old(ctx, {"path-bug"}) == [check.scan_old(ctx, set(FOUR))[2]]
    assert check.scan_old(ctx, set()) == []


def test_scan_old_calls_outside_python_in_its_order(check: ModuleType, repo: Path, rules: Path,
                                                    monkeypatch: pytest.MonkeyPatch):
    plant_one_of_each(repo)
    ctx = ctx_of(check, repo, rules)
    trace = record_outside_calls(monkeypatch, repo)
    check.scan_old(ctx, set(FOUR))
    assert is_in_order(trace, ["stat video-creation/remotion", "walk video-creation/remotion",
                               "stat video-creation/remotion/src", "stat stray.txt", "walk .",
                               "stat x-reply-guy/UsersMeAppData", "walk .", "walk video-creation/skills",
                               "stat video-creation/skills/envato-broll/item.png"]), trace
    assert sum(e.startswith("walk") for e in trace) == 4, trace       # skill_roots walks once, before the skills walk


def test_scan_old_moved_out_follows_the_rules_files_order(check: ModuleType, repo: Path, rules: Path):
    put(repo, "video-creation/remotion/src/a.tsx")
    put(repo, "persona/old/a.txt")
    touch_at(repo, {"video-creation/remotion": 1e6, "video-creation/remotion/src": 2e6, "persona/old": 5e6})
    cfg = check.load_rules(rules)
    cfg["moved_out"] = {"video-creation/remotion": "R", "gone/away": "G", "persona/old": "P"}
    assert [tuple(f) for f in check.scan_old(check.Ctx(repo, cfg), {"moved-out"})] == [
        ("video-creation/remotion", "R", 2e6, "moved-out"), ("persona/old", "P", 5e6, "moved-out")]


def test_scan_old_path_bug_skips_pruned_folders_and_stops_six_deep(check: ModuleType, repo: Path, rules: Path):
    for rel in ("x-reply-guy/UsersAAppData/UsersBAppData/x",            # not entered once found
                "x-reply-guy/d2/d3/d4/d5/UsersCAppData/x",              # six deep: found
                "x-reply-guy/e2/e3/e4/e5/e6/UsersDAppData/x",           # seven deep: not looked at
                "x-reply-guy/media/UsersEAppData/x", "x-reply-guy/cache/UsersFAppData/x",
                ".claude/worktrees/w1/UsersGAppData/x"):
        put(repo, rel)
    found = check.scan_old(ctx_of(check, repo, rules), {"path-bug"})
    assert [(f.path, f.why, f.rule) for f in found] == [
        ("x-reply-guy/UsersAAppData", PATH_BUG_WHY, "path-bug"),
        ("x-reply-guy/d2/d3/d4/d5/UsersCAppData", PATH_BUG_WHY, "path-bug")]


def test_scan_old_skills_lists_work_folders_before_files_and_never_enters_them(check: ModuleType, repo: Path,
                                                                                rules: Path):
    for rel in ("video-creation/skills/envato-broll/_debug/x.png", "video-creation/skills/envato-broll/a.png",
                "video-creation/skills/envato-broll/sub/b.log", "video-creation/skills/envato-broll/node_modules/c.png",
                "video-creation/skills/envato-broll/UsersMeAppData/d.png",
                "video-creation/skills/envato-broll/notes.md",
                "video-creation/skills/run-queue/state/_debug/e.png", "video-creation/skills/run-queue/state/f.png"):
        put(repo, rel)
    found = check.scan_old(ctx_of(check, repo, rules), {"skills"})
    assert [(f.path, f.why) for f in found] == [
        ("video-creation/skills/envato-broll/_debug", "working folder inside a skill folder"),
        ("video-creation/skills/envato-broll/a.png", "media / log file inside a skill folder"),
        ("video-creation/skills/envato-broll/sub/b.log", "media / log file inside a skill folder")]


def test_scan_old_raises_when_a_found_item_vanishes_before_its_stat(check: ModuleType, repo: Path, rules: Path,
                                                                     monkeypatch: pytest.MonkeyPatch):
    plant_one_of_each(repo)
    ctx = ctx_of(check, repo, rules)
    real_stat = pathlib.Path.stat
    for rule, name in (("moved-out", "src"), ("root", "stray.txt"), ("path-bug", "UsersMeAppData"),
                       ("skills", "item.png")):
        def stat(self: pathlib.Path, *, follow_symlinks: bool = True, gone: str = name) -> os.stat_result:
            if self.name == gone:
                raise FileNotFoundError(2, "gone", str(self))
            return real_stat(self, follow_symlinks=follow_symlinks)
        monkeypatch.setattr(pathlib.Path, "stat", stat)
        with pytest.raises(FileNotFoundError):
            check.scan_old(ctx, {rule})


# ── rule_temp_folder ─────────────────────────────────────────────────────────────────────────────────────────────────

def plant_temp_folders(repo: Path) -> None:
    for rel in ("x-reply-guy/tmp-x/a.txt", "x-reply-guy/tmp-x/sub/tmp/f.txt", "x-reply-guy/sub/temp/k.txt",
                "persona/tmp/d.txt", "x-reply-guy/tmp/e.txt", "video-creation/shorts/v1/tmp/g.txt",
                "video-creation/skills/foo/tmp/h.txt"):
        put(repo, rel)
    git(repo, "add", "-f", "x-reply-guy/tmp-x", "persona/tmp", "x-reply-guy/tmp", "video-creation/shorts",
        "video-creation/skills")
    touch_at(repo, {"x-reply-guy/tmp-x": 1e6, "x-reply-guy/sub/temp": 2e6, "persona/tmp": 3e6, "x-reply-guy/tmp": 4e6})


def test_temp_folder_findings_come_in_the_order_their_first_reason_was_found(check: ModuleType, repo: Path,
                                                                              rules: Path):
    plant_temp_folders(repo)
    assert [tuple(f) for f in check.rule_temp_folder(ctx_of(check, repo, rules))] == [
        ("x-reply-guy/tmp-x", "a temp folder outside x-reply-guy/tmp/; git tracks 2 files in it", 1e6, "temp-folder"),
        ("x-reply-guy/sub/temp", "a temp folder outside x-reply-guy/tmp/", 2e6, "temp-folder"),
        ("persona/tmp", "git doesn't ignore it; git tracks 1 file in it", 3e6, "temp-folder"),
        ("x-reply-guy/tmp", "git tracks 1 file in it", 4e6, "temp-folder"),
    ]


def test_temp_folder_calls_outside_python_in_its_order(check: ModuleType, repo: Path, rules: Path,
                                                       monkeypatch: pytest.MonkeyPatch):
    plant_temp_folders(repo)
    ctx = ctx_of(check, repo, rules)
    trace = record_outside_calls(monkeypatch, repo)
    check.rule_temp_folder(ctx)
    assert trace[0] == "walk ." and trace.count("git check-ignore") == 1, trace
    assert all(e.startswith("stat ") for e in trace[1:trace.index("git check-ignore")]), trace   # the is_dir tests
    assert trace[trace.index("git check-ignore"):] == [
        "git check-ignore", "git ls-files", "stat x-reply-guy/tmp-x", "stat x-reply-guy/sub/temp", "stat persona/tmp",
        "stat x-reply-guy/tmp"]


def test_temp_folder_names_the_areas_own_temp_folder(check: ModuleType, repo: Path, rules: Path):
    for rel in ("scripts/tmp-y/a.txt", "video-creation/tmp/b.txt", "x-reply-guy/gone-debug/z.txt"):
        put(repo, rel)
    git(repo, "add", "x-reply-guy/gone-debug")
    (repo / "x-reply-guy/gone-debug/z.txt").unlink()
    (repo / "x-reply-guy/gone-debug").rmdir()
    touch_at(repo, {"scripts/tmp-y": 1e6, "video-creation/tmp": 2e6})
    found = {f.path: (f.why, f.mtime) for f in check.rule_temp_folder(ctx_of(check, repo, rules))}
    assert found == {
        "scripts/tmp-y": ("a temp folder outside its area's temp folder", 1e6),
        "video-creation/tmp": ("a temp folder outside video-creation/cache/", 2e6),
        "x-reply-guy/gone-debug": ("git tracks 1 file in it", 0.0),           # gone from the disk: no time
    }


# ── added on pick-up (2026-12-21): which test on a folder comes first in Ctx.loose; no area temp folder, no git call ──

def test_loose_tries_skip_dirs_and_the_fine_places_before_the_librarys_test(check: ModuleType, repo: Path, rules: Path):
    for rel in ("video-creation/assets/sfx/__pycache__/x.log",          # SKIP_DIRS, though its name starts with _
                "video-creation/assets/sfx/_qa/a.log",                  # a fine place, though a working folder's name
                "video-creation/assets/sfx/_mine/b.log", "x-reply-guy/RUN.LOG"):
        put(repo, rel)
    cfg = check.load_rules(rules)
    cfg["temp"]["also_allowed"] = ["video-creation/assets/sfx/_qa/**"]
    assert check.Ctx(repo, cfg).loose == (["x-reply-guy/RUN.LOG"], [], ["video-creation/assets/sfx/_mine"])


def test_temp_folder_asks_git_nothing_when_no_area_has_its_temp_folder(check: ModuleType, repo: Path, rules: Path,
                                                                       monkeypatch: pytest.MonkeyPatch):
    cfg = check.load_rules(rules)
    cfg["areas"]["list"] = {"persona": ["persona.json"]}                     # the stand-in has no persona/tmp
    ctx = check.Ctx(repo, cfg)
    trace = record_outside_calls(monkeypatch, repo)
    assert check.rule_temp_folder(ctx) == []
    assert "git check-ignore" not in trace and trace.count("git ls-files") == 1 and "stat persona/tmp" in trace, trace
