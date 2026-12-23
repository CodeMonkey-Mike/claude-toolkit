"""The file-placement check's modes (a rule in report mode is listed, never blocks), the commit check
(--staged) and the Stop hook (--hook stop), on the stand-in repo (conftest.py). How the tests work:
test_check_file_placement.py's docstring."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from file_placement_testkit import CHECK, git, put, run, write_rules


# ── modes, the commit hook and the Stop hook ─────────────────────────────────────────────────────────────────────────

def test_report_mode_lists_but_never_blocks(repo: Path, rules: Path):
    write_rules(rules, {"area-top": "report"})
    put(repo, "repurpose/zz_stray.py")
    code, out = run(repo)
    assert code == 0, out
    assert "file placement: clean" in out and "Not enforced yet: 1 item(s)" in out
    assert "repurpose/zz_stray.py  (code at the top of repurpose/)" in out


def test_a_commit_is_blocked_by_an_enforced_rule(repo: Path):
    put(repo, "repurpose/zz_stray.py")
    put(repo, "x-reply-guy/post-step09.log")
    put(repo, "schedule-tweets/tmp/fb-debug/a.png")
    git(repo, "add", "-f", "repurpose/zz_stray.py", "x-reply-guy/post-step09.log", "schedule-tweets/tmp/fb-debug/a.png")
    code, out = run(repo, "--staged")
    assert code == 1 and "COMMIT BLOCKED" in out
    for p in ("repurpose/zz_stray.py  (code at the top of repurpose/)", "x-reply-guy/post-step09.log  (a log: git must",
              "schedule-tweets/tmp/fb-debug/a.png  (inside a temp folder"):
        assert p in out


def test_a_commit_is_not_blocked_by_a_report_only_rule(repo: Path, rules: Path):
    write_rules(rules, {"area-top": "report", "orphan-script": "report"})   # the stray script names nothing
    put(repo, "repurpose/zz_stray.py")
    git(repo, "add", "repurpose/zz_stray.py")
    code, out = run(repo, "--staged")
    assert code == 0, out


def test_the_stop_hook_reports_new_items_once_per_turn(repo: Path):
    put(repo, "stray.txt")
    code, out = run(repo, "--hook", "stop", stdin="{}")
    assert code == 2 and "stray.txt" in out
    code, out = run(repo, "--hook", "stop", stdin='{"stop_hook_active": true}')
    assert code == 0 and out == ""


def test_the_stop_hook_ignores_report_only_rules(repo: Path, rules: Path):
    write_rules(rules, {r: "report" for r in ("area-top", "log-place", "temp-folder", "library", "orphan-script",
                                              "dead-pointer")})
    put(repo, "repurpose/zz_stray.py")
    code, out = run(repo, "--hook", "stop", stdin="{}")
    assert code == 0 and out == ""


# ── Phase E (2026-12-10): dead-pointer at commit time and in the Stop hook, and the commit's warning ─────────────────

def test_a_commit_naming_a_missing_script_is_blocked(repo: Path):
    put(repo, "playbooks/reply-guy.md", "Run `python x-reply-guy/scripts/zz_poster.py`.\n")
    git(repo, "add", "playbooks/reply-guy.md")
    code, out = run(repo, "--staged")
    assert code == 1 and "COMMIT BLOCKED" in out
    assert "playbooks/reply-guy.md:1  (names x-reply-guy/scripts/zz_poster.py (line 1), which doesn't exist)" in out


def test_a_commit_that_moves_a_script_is_blocked_while_a_file_names_the_old_path(repo: Path):
    (repo / "scripts" / "tools").mkdir()
    git(repo, "mv", "scripts/zz_tool.py", "scripts/tools/zz_tool.py")     # CLAUDE.md, not in the commit, names it
    code, out = run(repo, "--staged")
    assert code == 1 and "CLAUDE.md:1  (names scripts/zz_tool.py (line 1), which doesn't exist)" in out
    put(repo, "CLAUDE.md", "Run `python scripts/tools/zz_tool.py` for the thing.\n")
    git(repo, "add", "CLAUDE.md")
    code, out = run(repo, "--staged")
    assert code == 0, out


def test_a_commit_that_deletes_a_script_still_named_somewhere_is_blocked(repo: Path):
    git(repo, "rm", "-q", "repurpose/scripts/zz_writer.py")
    code, out = run(repo, "--staged")
    assert code == 1
    assert "playbooks/repurpose.md:1  (names repurpose/scripts/zz_writer.py (line 1), which doesn't exist)" in out


def test_the_stop_hook_leaves_pointers_to_the_commit_check(repo: Path):
    put(repo, "playbooks/new.md", "Run `python scripts/zz_gone.py`.\n")
    git(repo, "add", "playbooks/new.md")
    code, out = run(repo, "--hook", "stop", stdin="{}")
    assert code == 0 and out == "", out              # a pointer matters once committed; ~0.6 s a turn saved
    code, out = run(repo, "--staged")
    assert code == 1 and "playbooks/new.md:1  (names scripts/zz_gone.py (line 1), which doesn't exist)" in out


def test_a_commit_warns_about_an_ignored_log_but_is_not_blocked(repo: Path):
    put(repo, "x-reply-guy/run.log")                 # *.log is git-ignored: no commit will ever stage it
    put(repo, "playbooks/posting.md", "# posting\n")
    git(repo, "add", "playbooks/posting.md")
    code, out = run(repo, "--staged")
    assert code == 0, out
    assert "a warning (it does not block this commit)" in out
    assert "x-reply-guy/run.log  (a log at the top of x-reply-guy/)" in out


def test_a_commit_that_edits_a_doc_to_name_a_missing_script_is_blocked(repo: Path):
    """The edit, not a new file: the commit check used to read only the files a commit adds."""
    put(repo, "CLAUDE.md", "Run `python scripts/zz_tool.py` for the thing.\nThen `python scripts/zz_not_there.py`.\n")
    git(repo, "add", "CLAUDE.md")
    code, out = run(repo, "--staged")
    assert code == 1 and "CLAUDE.md:2  (names scripts/zz_not_there.py (line 2), which doesn't exist)" in out


def test_a_commit_hook_naming_a_sibling_repos_script_is_not_blocked(tmp_path: Path, rules: Path):
    """A commit hook runs with GIT_DIR and GIT_INDEX_FILE set; the lookup in a sibling repo must not inherit them."""
    sib = tmp_path / "other-repo"
    sib.mkdir()
    git(sib, "init", "-q")
    put(sib, "tools/zz_sib_tool.py", "print(1)\n")
    git(sib, "add", "-A")
    r = tmp_path / "social-media-2"
    r.mkdir()
    git(r, "init", "-q")
    put(r, "CLAUDE.md", "The other repo has `tools/zz_sib_tool.py`.\n")
    git(r, "add", "CLAUDE.md")
    write_rules(rules, sibling_repos=["other-repo"])
    env = {**os.environ, "GIT_DIR": str(r / ".git"), "GIT_INDEX_FILE": str(r / ".git" / "index")}
    p = subprocess.run([sys.executable, str(CHECK), "--root", str(r), "--config", str(rules), "--staged"], cwd=r,
                       env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert p.returncode == 0, p.stdout + p.stderr


# ── Phase G (2026-12-10): orphan-script at commit time ───────────────────────────────────────────────────────────────

def commit_an_old_orphan(repo: Path) -> None:
    put(repo, "scripts/zz_old_orphan.py", "print(1)\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "an orphan from before")


def test_a_commit_adding_a_script_nothing_names_is_blocked_until_a_doc_names_it(repo: Path):
    put(repo, "scripts/zz_new_tool.py", "print(1)\n")
    git(repo, "add", "scripts/zz_new_tool.py")
    code, out = run(repo, "--staged")
    assert code == 1 and "COMMIT BLOCKED" in out and "scripts/zz_new_tool.py  (nothing uses it)" in out
    put(repo, "playbooks/repurpose.md", "Step 1: `python repurpose/scripts/zz_writer.py`.\n"
                                        "Step 2: `python scripts/zz_new_tool.py`.\n")
    git(repo, "add", "playbooks/repurpose.md")
    code, out = run(repo, "--staged")
    assert code == 0, out


def test_a_commit_taking_away_the_only_mention_of_a_script_is_blocked(repo: Path):
    put(repo, "playbooks/repurpose.md", "Step 1: done by hand now.\n")      # the only file naming zz_writer.py
    git(repo, "add", "playbooks/repurpose.md")
    code, out = run(repo, "--staged")
    assert code == 1 and "repurpose/scripts/zz_writer.py  (nothing uses it)" in out


def test_a_commit_deleting_the_only_file_that_names_a_script_is_blocked(repo: Path):
    git(repo, "rm", "-q", "playbooks/repurpose.md")
    code, out = run(repo, "--staged")
    assert code == 1 and "repurpose/scripts/zz_writer.py  (nothing uses it)" in out


def test_an_orphan_from_before_the_commit_only_warns(repo: Path):
    commit_an_old_orphan(repo)
    put(repo, "scripts/zz_new_tool.py", "print(2)\n")                     # a new script: the scan runs
    put(repo, "CLAUDE.md", "Run `python scripts/zz_tool.py`, then `python scripts/zz_new_tool.py`.\n")
    git(repo, "add", "-A")
    code, out = run(repo, "--staged")
    assert code == 0, out
    assert "already orphans before it" in out and "scripts/zz_old_orphan.py  (nothing uses it)" in out


def test_a_commit_that_cannot_make_an_orphan_skips_the_scan(repo: Path):
    commit_an_old_orphan(repo)
    put(repo, "persona/persona.json", '{"voice": "plain"}\n')             # no script added, no mention taken away
    git(repo, "add", "persona/persona.json")
    code, out = run(repo, "--staged")
    assert code == 0 and out == "", out                                    # no scan, so no warning either


def test_a_commit_that_changes_the_rules_must_leave_no_orphan(repo: Path):
    commit_an_old_orphan(repo)
    put(repo, ".claude/file-placement.json", "{}\n")                       # stands for an entry point dropped
    git(repo, "add", ".claude/file-placement.json")
    code, out = run(repo, "--staged")
    assert code == 1 and "scripts/zz_old_orphan.py  (nothing uses it)" in out


def test_the_stop_hook_leaves_orphans_to_the_commit_check(repo: Path):
    put(repo, "scripts/zz_new_tool.py", "print(1)\n")
    git(repo, "add", "scripts/zz_new_tool.py")
    code, out = run(repo, "--hook", "stop", stdin="{}")
    assert code == 0 and out == "", out                                    # ~3 s a turn saved; the commit catches it


def test_the_commit_check_lists_its_orphans_in_the_same_order_every_run(repo: Path):
    """The orphans come out of a set: without sorting, their order changed with Python's hash seed, run to run."""
    for name in ("zz_b_tool.py", "zz_a_tool.py", "zz_c_tool.py"):
        put(repo, f"scripts/{name}", "print(1)" + chr(10))
    git(repo, "add", "-A")
    outs = set()
    for seed in ("1", "2", "3", "4", "5"):
        p = subprocess.run([sys.executable, str(CHECK), "--root", str(repo), "--config", str(repo.parent / "rules.json"),
                            "--staged"], env={**os.environ, "PYTHONHASHSEED": seed}, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        outs.add(p.stdout + p.stderr)
    assert len(outs) == 1, outs
    out = outs.pop()
    assert out.index("zz_a_tool.py") < out.index("zz_b_tool.py") < out.index("zz_c_tool.py")
