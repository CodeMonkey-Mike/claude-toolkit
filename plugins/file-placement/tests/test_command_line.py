"""main, pinned before it was split (roadmap D3, order T16, 2026-12-20): what each mode prints, on which stream, in what
order, and with what exit code; what a bad command line or a broken rules file stops, and before what; and that a file
name the console can't show never crashes the check. Every test runs the check as a command on the stand-in repo
(conftest.py); how the tests work: test_check_file_placement.py's docstring."""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from file_placement_testkit import CHECK, DEFAULT_FOOTER, git, put, run_apart, write_rules

UNKNOWN = "file placement: unknown argument {!r} (usage: the docstring of scripts/check-file-placement.py)\n"


def on(repo: Path, *args: str, stdin: str | None = None, env: dict[str, str] | None = None) -> tuple[int, str, str]:
    return run_apart("--root", str(repo), "--config", str(repo.parent / "rules.json"), *args, stdin=stdin, env=env)


# ── what stops the check before it looks at anything ─────────────────────────────────────────────────────────────────

def test_an_option_without_its_value_stops_the_check(repo: Path):
    assert run_apart("--root") == (2, "", "file placement: --root needs a value\n")
    assert run_apart("--root", str(repo), "--config") == (2, "", "file placement: --config needs a value\n")


def test_an_unknown_argument_stops_the_check_before_the_rules_file_is_read(repo: Path, rules: Path):
    rules.unlink()
    for arg in ("--stagged", "", "--hook", "--paths-x"):
        assert on(repo, arg) == (2, "", UNKNOWN.format(arg)), arg
    assert on(repo, "--hook", "start") == (2, "", UNKNOWN.format("--hook"))
    assert on(repo, "--hook", "stop", stdin='{"stop_hook_active": true}') == (0, "", "")   # the Stop hook's own way
    assert on(repo, "--hook", "stop", stdin="not json") == (0, "", "")


def test_a_broken_rules_file_stops_every_mode_with_its_message_on_stderr(repo: Path, rules: Path):
    rules.write_text("not json", encoding="utf-8")
    said = f"FILE PLACEMENT: the rules file can't be read: {rules.resolve()}: Expecting value: line 1 column 1 (char 0)"
    for args in ((), ("--staged",), ("--paths", "a.txt")):
        assert on(repo, *args) == (2, "", said + "\n"), args
    assert on(repo, "--hook", "stop", stdin="{}") == (2, "", said + ". The check can't run until that is fixed.\n")


# ── the full scan and --paths: stdout ────────────────────────────────────────────────────────────────────────────────

def test_the_full_scan_prints_findings_then_the_report_only_rules_in_their_own_words(repo: Path, rules: Path):
    write_rules(rules, {"area-top": "report"})
    cfg = json.loads(rules.read_text(encoding="utf-8"))
    cfg["fix"] = {"area-top": "Own words."}
    rules.write_text(json.dumps(cfg), encoding="utf-8")
    put(repo, "stray.txt")
    put(repo, "repurpose/zz_stray.py")
    assert on(repo) == (1, "1 item(s) out of place:\n  - stray.txt  (not allowed in the repo root)\n" + DEFAULT_FOOTER
                        + "\n\nNot enforced yet: 1 item(s), listed only; they never change the exit code (each "
                        "rule's mode is in .claude/file-placement.json).\n\n[area-top] 1. Own words.\n"
                        "  - repurpose/zz_stray.py  (code at the top of repurpose/)\n", "")


def test_paths_mode_never_lists_the_report_only_rules(repo: Path, rules: Path):
    write_rules(rules, {"area-top": "report"})
    put(repo, "repurpose/zz_stray.py")                    # on disk, and found by the full scan's second pass
    assert on(repo, "--paths", "repurpose/zz_new.py") == (0, "file placement: clean\n", "")
    code, out, err = on(repo)
    assert (code, err) == (0, "") and out.startswith("file placement: clean\n\nNot enforced yet: 1 item(s)"), out


# ── the commit check: stderr ─────────────────────────────────────────────────────────────────────────────────────────

def test_the_commit_check_prints_its_warnings_then_what_blocks_on_stderr(repo: Path):
    put(repo, "scripts/zz_old_orphan.py", "print(1)\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "an orphan from before")
    put(repo, "scripts/zz_new_orphan.py", "print(2)\n")
    put(repo, "x-reply-guy/run.log")                      # git ignores it: only a warning
    git(repo, "add", "scripts/zz_new_orphan.py")
    code, out, err = on(repo, "--staged")
    assert (code, out) == (1, ""), out
    older = err.index("these scripts were already orphans before it:\n  - scripts/zz_old_orphan.py  (nothing uses it)")
    loose = err.index("but they are out of place:\n  - x-reply-guy/run.log  (a log at the top of x-reply-guy/)")
    blocked = err.index("COMMIT BLOCKED: these files don't belong where they're being added, name a script that "
                        "doesn't exist, or leave a script nothing uses (rules: .claude/file-placement.json):\n"
                        "  - scripts/zz_new_orphan.py  (nothing uses it)")
    assert older < loose < blocked and err.endswith("\n"), err


def test_the_commit_check_skips_the_rules_that_are_not_enforced(repo: Path, rules: Path):
    write_rules(rules, {"dead-pointer": "report", "orphan-script": "report", "log-place": "off"})
    put(repo, "playbooks/new.md", "Run `python scripts/zz_gone.py`.\n")   # a dead pointer
    put(repo, "scripts/zz_new_orphan.py", "print(1)\n")                  # an orphan
    put(repo, "x-reply-guy/run.log")                                     # a log out of place
    git(repo, "add", "playbooks/new.md", "scripts/zz_new_orphan.py")
    assert on(repo, "--staged") == (0, "", "")


# ── output the console can't encode ──────────────────────────────────────────────────────────────────────────────────

def test_a_name_the_console_cannot_encode_is_replaced_not_a_crash(repo: Path):
    env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
    env.pop("PYTHONUTF8", None)
    name = "stray\u2603.txt"                              # a snowman: no cp1252 byte for it
    code, out, err = on(repo, "--paths", name, env=env)
    assert (code, err) == (1, "") and "  - stray?.txt  (not allowed in the repo root)" in out, out + err
    put(repo, name)
    git(repo, "add", name)
    code, out, err = on(repo, "--staged", env=env)
    assert (code, out) == (1, "") and "  - stray?.txt  (not allowed in the repo root)" in err, out + err


def test_it_runs_isolated_from_another_folder(repo: Path, rules: Path, tmp_path: Path):
    p = subprocess.run([sys.executable, "-I", str(CHECK), "--root", str(repo), "--config", str(rules)], cwd=tmp_path,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert (p.returncode, p.stdout, p.stderr) == (0, "file placement: clean\n", "")


# ── added on pick-up (2026-12-21): what follows a mode, the report's limits, the order inside the commit check ────────

def test_what_follows_a_mode_and_an_unknown_name_the_console_cannot_encode(repo: Path):
    assert on(repo, "--staged", "extra") == (0, "", "")                  # the commit check reads only its first word
    assert on(repo, "--paths") == (0, "file placement: clean\n", "")
    assert on(repo, "--hook", "stop", "extra", stdin='{"stop_hook_active": true}') == (0, "", "")
    env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
    env.pop("PYTHONUTF8", None)
    assert on(repo, "--st\u2603ged", env=env) == (2, "", UNKNOWN.format("--st?ged"))


def test_the_full_scan_lists_two_hundred_and_the_commit_check_fifteen(repo: Path):
    names = [f"stray{i:03}.txt" for i in range(201)]
    for name in names:
        put(repo, name)
    more = "  ... and 1 more (run: python scripts/check-file-placement.py)"
    code, out, err = on(repo)
    lines = out.split("\n")
    assert (code, err, lines[0]) == (1, "", "201 item(s) out of place:"), err
    assert sum(line.endswith("  (not allowed in the repo root)") for line in lines) == 200 and lines[201] == more, out
    git(repo, "add", *names[:16])
    code, out, err = on(repo, "--staged")
    assert (code, out) == (1, "") and err.startswith(
        "COMMIT BLOCKED: these files don't belong where they're being added, name a script that doesn't exist, or "
        "leave a script nothing uses (rules: .claude/file-placement.json):\n"
        + "".join(f"  - {name}  (not allowed in the repo root)\n" for name in names[:15]) + more + "\n"
        + DEFAULT_FOOTER + "\n"), err


def test_the_commit_check_blocks_on_placement_then_pointers_then_orphans(repo: Path):
    put(repo, "stray.txt")
    put(repo, "playbooks/new.md", "Run `python scripts/zz_gone.py`.\n")
    put(repo, "scripts/zz_new_orphan.py", "print(1)\n")
    git(repo, "add", "stray.txt", "playbooks/new.md", "scripts/zz_new_orphan.py")
    code, out, err = on(repo, "--staged")
    assert (code, out) == (1, "")
    blocked, fixes = err.split(DEFAULT_FOOTER + "\n")
    assert blocked == ("COMMIT BLOCKED: these files don't belong where they're being added, name a script that doesn't "
                       "exist, or leave a script nothing uses (rules: .claude/file-placement.json):\n"
                       "  - stray.txt  (not allowed in the repo root)\n"
                       "  - playbooks/new.md:1  (names scripts/zz_gone.py (line 1), which doesn't exist)\n"
                       "  - scripts/zz_new_orphan.py  (nothing uses it)\n"), err
    assert [line.split(":", 1)[0] for line in fixes.splitlines()] == ["orphan-script", "dead-pointer"], err


def test_the_commit_check_judges_where_files_are_added_or_renamed_to_not_edits(repo: Path):
    put(repo, "stray.txt")
    git(repo, "add", "stray.txt")
    git(repo, "commit", "-qm", "a stray from before")
    put(repo, "stray.txt", "edited\n")
    git(repo, "add", "stray.txt")
    assert on(repo, "--staged") == (0, "", "")
    git(repo, "commit", "-qm", "an edit")
    git(repo, "mv", "stray.txt", "stray2.txt")
    code, out, err = on(repo, "--staged")
    assert (code, out) == (1, "") and "\n  - stray2.txt  (not allowed in the repo root)\n" in err, err


# ── the order of main's calls outside Python and of its prints, run in this process ──────────────────────────────────

def trace_main(check: ModuleType, monkeypatch: pytest.MonkeyPatch, repo: Path, *args: str) -> tuple[int, list[str]]:
    """main() on the stand-in, in this process, and a trace of its git calls ("git <args>"), walks ("walk <rel>"),
    stats ("stat <rel>") and prints ("stdout: <first line>", "stderr: <first line>"), in the order they happen."""
    trace: list[str] = []
    real_run, real_walk, real_stat = subprocess.run, os.walk, pathlib.Path.stat
    cut = len(str(repo.resolve())) + 1

    def rel(p: object) -> str:
        return str(p)[cut:].replace("\\", "/") or "."

    def run(cmd: Any, *a: Any, **k: Any) -> Any:
        trace.append(" ".join(cmd))
        return real_run(cmd, *a, **k)

    def walk(top: Any, *a: Any, **k: Any) -> Any:
        trace.append(f"walk {rel(top)}")
        return real_walk(top, *a, **k)

    def stat(self: pathlib.Path, *, follow_symlinks: bool = True) -> os.stat_result:
        trace.append(f"stat {rel(self)}")
        return real_stat(self, follow_symlinks=follow_symlinks)

    class Stream:
        def __init__(self, name: str) -> None:
            self.name = name

        def write(self, s: str) -> int:
            if s.strip():
                trace.append(f"{self.name}: {s.strip().splitlines()[0]}")
            return len(s)

        def flush(self) -> None:
            pass

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(os, "walk", walk)
    monkeypatch.setattr(pathlib.Path, "stat", stat)
    monkeypatch.setattr(sys, "stdout", Stream("stdout"))
    monkeypatch.setattr(sys, "stderr", Stream("stderr"))
    monkeypatch.setattr(sys, "argv", [str(CHECK), "--root", str(repo), "--config", str(repo.parent / "rules.json"),
                                      *args])
    return check.main(), trace


def is_in_order(trace: list[str], wanted: list[str]) -> bool:
    it = iter(trace)
    return all(any(event == w for event in it) for w in wanted)


def test_the_commit_check_runs_git_and_prints_each_warning_in_its_order(check: ModuleType, repo: Path,
                                                                         monkeypatch: pytest.MonkeyPatch):
    put(repo, "scripts/zz_old_orphan.py", "print(1)\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "an orphan from before")
    put(repo, "scripts/zz_new_orphan.py", "print(2)\n")
    put(repo, "playbooks/new.md", "Run `python scripts/zz_gone.py`.\n")
    put(repo, "x-reply-guy/run.log")
    git(repo, "add", "scripts/zz_new_orphan.py", "playbooks/new.md")
    code, trace = trace_main(check, monkeypatch, repo, "--staged")
    older = "stderr: file placement, a warning (it does not block this commit): these scripts were already orphans " \
            "before it:"
    loose = "stderr: file placement, a warning (it does not block this commit): git ignores these, so no commit " \
            "shows them, but they are out of place:"
    blocked = "stderr: COMMIT BLOCKED: these files don't belong where they're being added, name a script that " \
              "doesn't exist, or leave a script nothing uses (rules: .claude/file-placement.json):"
    assert code == 1
    assert [e for e in trace if not e.startswith("stat ")][:3] == [   # the stats before: resolving --root and --config
        "git diff --cached --name-only --diff-filter=ACR -z", "walk .",
        "git diff --cached --name-only --diff-filter=ACMR -z"], trace
    assert is_in_order(trace, ["git diff --cached --name-status -z --diff-filter=DR",
                               "git diff --cached --name-only -z --no-renames", "git ls-tree -r -z --name-only HEAD",
                               older, "walk .", "git check-ignore --stdin -z", loose, blocked]), trace
    assert [e for e in trace[trace.index(older):] if e.startswith("git ")] == ["git check-ignore --stdin -z"], trace
    assert trace[-1] == blocked, trace


def test_the_full_scan_prints_its_findings_before_the_report_only_scan(check: ModuleType, repo: Path, rules: Path,
                                                                       monkeypatch: pytest.MonkeyPatch):
    write_rules(rules, {"area-top": "report"})
    put(repo, "stray.txt")
    put(repo, "repurpose/zz_stray.py")
    code, trace = trace_main(check, monkeypatch, repo)
    found = trace.index("stdout: 1 item(s) out of place:")
    listed = trace.index("stdout: Not enforced yet: 1 item(s), listed only; they never change the exit code (each "
                         "rule's mode is in .claude/file-placement.json).")
    between = trace[found + 1:listed]
    assert code == 1 and listed == len(trace) - 1 and "git ls-files -z" in trace[:found], trace
    assert between and all(e.startswith("stat ") for e in between) and "stat repurpose/zz_stray.py" in between, trace
