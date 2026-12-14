"""Tests for the file-placement plugin's check: a small clean stand-in repo per test, one planted file per rule, and
the check must catch it (never run against a real repo: a test that plants files must not touch real folders). The
stand-in is shaped like social-media, the repo the check was built in, and its rules are a frozen copy of
social-media's (fixtures/rules-social-media.json); a repo's own rules file is tested in that repo.

Run, from the claude-toolkit root: python -m pytest -p no:cacheprovider plugins/file-placement/tests
(-p no:cacheprovider: without it pytest leaves a .pytest_cache folder in the repo root, which the root rule flags.)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
CHECK = HERE.parent / "scripts" / "check_file_placement.py"
REAL_RULES = HERE / "fixtures" / "rules-social-media.json"   # a real repo's rules, frozen for these tests


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", *args], cwd=repo,
                   check=True, capture_output=True)


def put(repo: Path, rel: str, text: str = "x\n") -> Path:
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def write_rules(path: Path, modes: dict[str, str] | None = None, **scripts: list[str]) -> None:
    """The REAL rules file, with every rule set to enforce unless `modes` says otherwise."""
    cfg = json.loads(REAL_RULES.read_text(encoding="utf-8"))
    cfg["modes"] = {r: "enforce" for r in cfg["modes"]}
    cfg["modes"].update(modes or {})
    cfg["scripts"]["sibling_repos"] = []      # a stand-in has no repos beside it
    cfg["scripts"].update(scripts)
    path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


@pytest.fixture
def rules(tmp_path: Path) -> Path:
    p = tmp_path / "rules.json"               # outside the stand-in, so the rules file's own text isn't scanned
    write_rules(p)
    return p


@pytest.fixture
def repo(tmp_path: Path, rules: Path) -> Path:
    """A small, clean stand-in for social-media."""
    r = tmp_path / "social-media"
    r.mkdir()
    git(r, "init", "-q")
    put(r, ".gitignore", "*.log\n__pycache__/\nschedule-tweets/tmp/\nx-reply-guy/tmp/\n")
    put(r, "video-creation/.gitignore", "cache/*\n!cache/README.md\n")
    put(r, "CLAUDE.md", "Run `python scripts/zz_tool.py` for the thing.\n")
    put(r, "scripts/zz_tool.py", "import zz_helper\n")
    put(r, "scripts/zz_helper.py", "X = 1\n")
    put(r, "repurpose/README.md", "# repurpose\n")
    put(r, "repurpose/scripts/zz_writer.py", "print('the playbook runs me')\n")
    put(r, "playbooks/repurpose.md", "Step 1: `python repurpose/scripts/zz_writer.py`.\n")
    put(r, "x-reply-guy/requirements.txt", "playwright\n")
    put(r, "schedule-tweets/index.html", "<html></html>\n")
    put(r, "persona/persona.json", "{}\n")
    put(r, "video-creation/SKILL.md", "# video\n")
    put(r, "video-creation/cache/README.md", "the shared tool cache\n")
    git(r, "add", "-A")
    git(r, "commit", "-qm", "clean")
    return r


def run(repo: Path, *args: str, stdin: str | None = None) -> tuple[int, str]:
    p = subprocess.run([sys.executable, str(CHECK), "--root", str(repo), "--config", str(repo.parent / "rules.json"),
                        *args], capture_output=True, text=True, encoding="utf-8", errors="replace", input=stdin)
    return p.returncode, p.stdout + p.stderr


def test_the_clean_stand_in_passes(repo: Path):
    code, out = run(repo)
    assert code == 0, out
    assert "file placement: clean" in out and "Not enforced yet" not in out


# ── area-top ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_code_at_the_top_of_an_area_is_caught(repo: Path):
    put(repo, "repurpose/zz_stray.py")
    code, out = run(repo)
    assert code == 1 and "repurpose/zz_stray.py  (code at the top of repurpose/)" in out
    assert "area-top: The top of an area holds docs" in out          # the message names the fix


def test_a_stray_file_at_the_top_of_an_area_is_caught(repo: Path):
    put(repo, "video-creation/NoteGPT_TRANSCRIPT.txt")
    code, out = run(repo)
    assert code == 1 and "video-creation/NoteGPT_TRANSCRIPT.txt  (not docs or a listed config file" in out


def test_docs_and_listed_config_may_sit_at_the_top(repo: Path):
    put(repo, "x-reply-guy/notes.md")
    put(repo, "schedule-tweets/evals.html")
    put(repo, "video-creation/Chunk Possibilities.md")
    code, out = run(repo)
    assert code == 0, out


# ── log-place ────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_log_at_the_top_of_an_area_is_caught(repo: Path):
    put(repo, "x-reply-guy/_run_15a_autoscan.log")      # git ignores *.log: only the walk can see it
    code, out = run(repo)
    assert code == 1 and "x-reply-guy/_run_15a_autoscan.log  (a log at the top of x-reply-guy/)" in out


def test_a_log_in_a_shared_folder_is_caught(repo: Path):
    put(repo, "schedule-tweets/data/dashboard-server.log")
    code, out = run(repo)
    assert code == 1 and "schedule-tweets/data/dashboard-server.log  (a log outside a log folder)" in out


def test_logs_where_they_belong_pass(repo: Path):
    put(repo, "video-creation/shorts/evaa-ath/clip-1/_qa/build/render.log")
    put(repo, "video-creation/livestream-repurpose/graph/data/batch-evaa.log")
    put(repo, "schedule-tweets/tmp/run-0924/post.log")
    put(repo, "video-creation/cache/envato-broll/run.log")
    put(repo, "video-creation/skills/run-queue/state/logs/run-1.log")
    code, out = run(repo)
    assert code == 0, out


def test_a_log_git_tracks_is_caught_even_in_its_video_folder(repo: Path):
    put(repo, "video-creation/shorts/evaa-ath/clip-1/render.log")
    git(repo, "add", "-f", "video-creation/shorts/evaa-ath/clip-1/render.log")
    code, out = run(repo)
    assert code == 1 and "video-creation/shorts/evaa-ath/clip-1/render.log  (git tracks it)" in out


# ── temp-folder ──────────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_temp_folder_outside_the_area_tmp_is_caught(repo: Path):
    put(repo, "x-reply-guy/tmp-gif-debug/composer.png")
    code, out = run(repo)
    assert code == 1 and "x-reply-guy/tmp-gif-debug  (a temp folder outside x-reply-guy/tmp/)" in out


def test_files_git_tracks_in_a_temp_folder_are_counted(repo: Path):
    put(repo, "x-reply-guy/tmp-image-debug/a.txt")
    put(repo, "x-reply-guy/tmp-image-debug/b.txt")
    git(repo, "add", "x-reply-guy/tmp-image-debug")
    code, out = run(repo)
    assert code == 1 and "x-reply-guy/tmp-image-debug  (a temp folder outside x-reply-guy/tmp/; git tracks 2 files" in out


def test_an_area_tmp_git_does_not_ignore_is_caught(repo: Path):
    put(repo, "persona/tmp/scratch.txt")
    code, out = run(repo)
    assert code == 1 and "persona/tmp  (git doesn't ignore it)" in out


def test_temp_output_where_it_belongs_passes(repo: Path):
    put(repo, "schedule-tweets/tmp/fb-debug/after.png")
    put(repo, "video-creation/cache/envato-broll/shots/a.png")
    put(repo, "video-creation/shorts/evaa-ath/clip-1/_debug/frame.png")
    code, out = run(repo)
    assert code == 0, out


# ── orphan-script ────────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_script_nothing_names_is_an_orphan(repo: Path):
    put(repo, "scripts/zz_unused_tool.py", "print(1)\n")
    git(repo, "add", "-A")
    code, out = run(repo)
    assert code == 1 and "scripts/zz_unused_tool.py  (nothing uses it)" in out


def test_scripts_only_orphans_name_are_orphans_too(repo: Path):
    put(repo, "scripts/zz_fork_a.py", "# copied from zz_fork_b\n")
    put(repo, "scripts/zz_fork_b.py", "print(1)\n")
    git(repo, "add", "-A")
    _, out = run(repo)
    assert "scripts/zz_fork_a.py  (nothing uses it)" in out
    assert "scripts/zz_fork_b.py  (nothing uses it)" in out


def test_a_mention_in_a_history_file_does_not_keep_a_script(repo: Path):
    put(repo, "video-creation/todo/PROJECT-LOG.md", "2026-05-24: ran zz_ran_once.py\n")
    put(repo, "video-creation/scripts/zz_ran_once.py", "print(1)\n")
    git(repo, "add", "-A")
    _, out = run(repo)
    assert "video-creation/scripts/zz_ran_once.py  (nothing uses it)" in out


def test_a_dotted_name_a_doc_mentions_is_used(repo: Path):
    put(repo, "video-creation/ai-engineering/skills/build/zz.template.sh", "echo\n")
    put(repo, "video-creation/ai-engineering/CLAUDE.md", "Copy `zz.template.sh` into the project.\n")
    git(repo, "add", "-A")
    code, out = run(repo)
    assert code == 0, out


def test_tests_entry_points_and_one_offs_in_a_video_folder_are_not_orphans(repo: Path, rules: Path):
    put(repo, "scripts/test_zz_helper.py", "import zz_helper\n")
    put(repo, "scripts/zz_by_hand.py", "print(1)\n")
    put(repo, "video-creation/shorts/evaa-ath/zz_fix_one_frame.py", "print(1)\n")
    git(repo, "add", "-A")
    write_rules(rules, entry_points=["scripts/zz_by_hand.py"])
    code, out = run(repo)
    assert code == 0, out


# ── dead-pointer ─────────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_doc_naming_a_missing_script_is_caught(repo: Path):
    put(repo, "playbooks/reply-guy.md", "Intro\n\nRun `python x-reply-guy/zz_poster.py --dry-run`.\n")
    git(repo, "add", "-A")
    code, out = run(repo)
    assert code == 1
    assert "playbooks/reply-guy.md:3  (names x-reply-guy/zz_poster.py (line 3), which doesn't exist)" in out


def test_a_path_in_code_to_a_missing_script_is_caught(repo: Path):
    put(repo, "playbooks/repurpose.md", "Step 1: `python repurpose/scripts/zz_writer.py`. Then `scripts/zz_cut_all.py`.\n")
    put(repo, "scripts/zz_cut_all.py", 'SCRIPT = r"C:\\Users\\nobody\\video-creation\\zz-cut-silences.py"\n')
    git(repo, "add", "-A")
    code, out = run(repo)
    assert code == 1 and "names C:/Users/nobody/video-creation/zz-cut-silences.py" in out


def test_a_pointer_by_folder_tail_or_shorthand_resolves(repo: Path):
    put(repo, "video-creation/livestream-repurpose/scripts/zz_cutter.py", "print(1)\n")
    put(repo, "video-creation/livestream-repurpose/skills/clip/SKILL.md",
        "Validate with `scripts/zz_cutter.py::validate_plan` (also `.../livestream-repurpose/scripts/zz_cutter.py`).\n")
    git(repo, "add", "-A")
    code, out = run(repo)
    assert code == 0, out


def test_placeholders_plans_history_and_bare_names_in_code_are_not_pointers(repo: Path):
    put(repo, "playbooks/video.md", "One per batch: `zz_fork_<batch>.py`, or `{name}.py`. See https://x.dev/tool.py "
                                    "and `scripts/foo.py`. Keeps -gen.cmd.txt.\n")
    put(repo, "video-creation/todo/IDEA.md", "Later: write video-creation/chunk_transcript.py\n")
    put(repo, "video-creation/todo/PROJECT-LOG.md", "2026-05-24: deleted old_tool.py\n")
    put(repo, "scripts/zz_tool.py", 'import zz_helper\nTMP = "recycle.ps1"\nprint(args.cmd)\n')
    git(repo, "add", "-A")
    code, out = run(repo)
    assert code == 0, out


# ── modes, the commit hook and the Stop hook ─────────────────────────────────────────────────────────────────────────

def test_report_mode_lists_but_never_blocks(repo: Path, rules: Path):
    write_rules(rules, {"area-top": "report"})
    put(repo, "repurpose/zz_stray.py")
    code, out = run(repo)
    assert code == 0, out
    assert "file placement: clean" in out and "Not enforced yet: 1 item(s)" in out
    assert "repurpose/zz_stray.py  (code at the top of repurpose/)" in out


def test_the_first_four_rules_still_block(repo: Path):
    put(repo, "stray.txt")
    put(repo, "video-creation/skills/envato-broll/item-debug.png")
    put(repo, "x-reply-guy/UsersmnedeAppDataLocalGoogleChrome/Default/x")
    put(repo, "video-creation/remotion/src/a.tsx")
    code, out = run(repo)
    assert code == 1
    for p in ("stray.txt  (not allowed in the repo root)",
              "video-creation/skills/envato-broll/item-debug.png  (media / log file inside a skill folder)",
              "x-reply-guy/UsersmnedeAppDataLocalGoogleChrome  ('Users...AppData...' folder",
              "video-creation/remotion  (the Remotion project moved"):
        assert p in out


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


# ── a broken rules file fails loudly, never passes ───────────────────────────────────────────────────────────────────

def test_a_missing_rules_file_fails_loudly(repo: Path, rules: Path):
    rules.unlink()
    for args in ((), ("--staged",), ("--paths", "a.txt")):
        code, out = run(repo, *args)
        assert code == 2 and "the rules file is missing" in out, args
    code, out = run(repo, "--hook", "stop", stdin="{}")
    assert code == 2 and "the rules file is missing" in out


def test_a_bad_mode_or_a_missing_key_fails_loudly(repo: Path, rules: Path):
    write_rules(rules, {"orphan-script": "sometimes"})
    code, out = run(repo)
    assert code == 2 and "'modes' must give each of" in out
    write_rules(rules)                                # valid modes again; a setting temp-folder needs goes missing
    cfg = json.loads(rules.read_text(encoding="utf-8"))
    del cfg["temp"]["names"]
    rules.write_text(json.dumps(cfg), encoding="utf-8")
    code, out = run(repo)
    assert code == 2 and "needs 'temp.names'" in out


def test_an_unknown_argument_is_an_error_not_a_full_scan(repo: Path):
    code, out = run(repo, "--stagged")
    assert code == 2 and "unknown argument" in out


def test_a_dotted_name_that_does_not_exist_is_a_dead_pointer(repo: Path):
    put(repo, "video-creation/ai-engineering/CLAUDE.md", "Copy `zz.vertical.sh` into the project.\n")
    git(repo, "add", "-A")
    code, out = run(repo)
    assert code == 1 and "names zz.vertical.sh" in out


def test_a_note_in_a_video_folder_does_not_keep_a_script_but_a_one_off_there_does(repo: Path):
    put(repo, "scripts/zz_slides.py", "print(1)\n")
    put(repo, "repurpose/output/downtober-visual-qa.md", "Follow the plotting pattern in scripts/zz_slides.py.\n")
    put(repo, "scripts/zz_shared.py", "X = 1\n")
    put(repo, "video-creation/shorts/evaa-ath/zz_fix_frame.py", "import zz_shared\n")
    git(repo, "add", "-A")
    _, out = run(repo)
    assert "scripts/zz_slides.py  (nothing uses it)" in out
    assert "zz_shared.py" not in out


# ── library ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_working_folder_in_the_shared_library_is_caught_once(repo: Path):
    put(repo, "video-creation/assets/transitions/_qa/melt/_tmp/frame.png")
    put(repo, "video-creation/assets/transitions/browse/SCARY/Stinger/_blend-ab/a.mp4")
    code, out = run(repo)
    assert code == 1
    assert "video-creation/assets/transitions/_qa  (a working folder in the shared library)" in out
    assert "video-creation/assets/transitions/browse/SCARY/Stinger/_blend-ab  (a working folder" in out
    assert "_qa/melt/_tmp" not in out                 # the _qa folder is the finding, not each folder inside it


def test_the_librarys_own_kinds_of_folder_pass(repo: Path):
    put(repo, "video-creation/assets/sfx/braams/_source/a.wav")
    put(repo, "video-creation/assets/music/Common High Speeds/_waveforms/a.png")
    put(repo, "video-creation/assets/effects/_demo/gallery.html")
    code, out = run(repo)
    assert code == 0, out


def test_a_commit_into_a_working_folder_of_the_library_is_blocked(repo: Path):
    put(repo, "video-creation/assets/transitions/lib/_test/a.json")
    git(repo, "add", "-f", "video-creation/assets/transitions/lib/_test/a.json")
    code, out = run(repo, "--staged")
    assert code == 1 and "inside a working folder of the shared library" in out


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


# ── the plugin (2026-12-10): rules a repo switches off, its own fix messages, the repo it runs in ─────────────────────

def without(rules: Path, *sections: str, modes: dict[str, str] | None = None) -> None:
    """The rules with these top-level sections removed and these modes set."""
    cfg = json.loads(rules.read_text(encoding="utf-8"))
    for name in sections:
        cfg.pop(name, None)
    cfg["modes"].update(modes or {})
    rules.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def test_a_rule_that_is_off_never_runs_and_its_settings_may_be_left_out(repo: Path, rules: Path):
    without(rules, "library", modes={"library": "off"})
    put(repo, "video-creation/assets/sfx/_qa/a.png")      # a working folder in the library
    git(repo, "add", "-f", "video-creation/assets/sfx/_qa/a.png")
    code, out = run(repo)
    assert code == 0, out
    assert "library" not in out                       # not listed either: off is not report


def test_a_rule_that_is_on_still_needs_its_settings(repo: Path, rules: Path):
    without(rules, "library")
    code, out = run(repo)
    assert code == 2 and "needs 'library.folders'" in out


def test_a_setting_of_the_wrong_type_fails_even_when_its_rule_is_off(repo: Path, rules: Path):
    cfg = json.loads(rules.read_text(encoding="utf-8"))
    cfg["modes"]["library"] = "off"
    cfg["library"] = "assets"
    rules.write_text(json.dumps(cfg), encoding="utf-8")
    code, out = run(repo)
    assert code == 2 and "needs 'library.folders'" in out


def test_the_rules_file_can_replace_a_fix_message_and_the_footer(repo: Path, rules: Path):
    cfg = json.loads(rules.read_text(encoding="utf-8"))
    cfg["fix"] = {"area-top": "Code goes in src/, the way this repo does it."}
    cfg["fix_footer"] = "Ask the repo owner before moving anything."
    rules.write_text(json.dumps(cfg), encoding="utf-8")
    put(repo, "repurpose/zz_stray.py")
    put(repo, "stray.txt")
    code, out = run(repo)
    assert code == 1 and "area-top: Code goes in src/, the way this repo does it." in out
    assert "Ask the repo owner before moving anything." in out


def test_the_default_messages_name_no_one_repo(repo: Path):
    put(repo, "repurpose/zz_stray.py")
    put(repo, "stray.txt")
    code, out = run(repo)
    assert code == 1 and "video-creation" not in out.split("out of place:", 1)[1].split("  - ")[-1].split("\n", 1)[1]
    assert "Mike" not in out


def test_a_fix_for_a_rule_that_does_not_exist_fails_loudly(repo: Path, rules: Path):
    cfg = json.loads(rules.read_text(encoding="utf-8"))
    cfg["fix"] = {"rooot": "typo"}
    rules.write_text(json.dumps(cfg), encoding="utf-8")
    code, out = run(repo)
    assert code == 2 and "rooot" in out


def test_without_root_it_checks_the_repo_it_is_run_in(repo: Path, rules: Path):
    put(repo, "stray.txt")
    p = subprocess.run([sys.executable, str(CHECK), "--config", str(rules)], cwd=repo / "video-creation",
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert p.returncode == 1 and "stray.txt" in p.stdout + p.stderr


def test_the_starter_rules_file_loads_and_is_clean_on_a_small_repo(tmp_path: Path):
    starter = HERE.parent / "templates" / "file-placement.json"
    r = tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-q")
    put(r, "README.md", "# a repo\n")
    put(r, ".gitignore", "tmp/\n")
    put(r, "scripts/tool.py", "print(1)\n")
    put(r, "docs/usage.md", "Run `python scripts/tool.py`.\n")
    git(r, "add", "-A")
    p = subprocess.run([sys.executable, str(CHECK), "--root", str(r), "--config", str(starter)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert p.returncode == 0, p.stdout + p.stderr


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


def test_a_commit_that_edits_a_doc_to_name_a_missing_script_is_blocked(repo: Path):
    """The edit, not a new file: the commit check used to read only the files a commit adds."""
    put(repo, "CLAUDE.md", "Run `python scripts/zz_tool.py` for the thing.\nThen `python scripts/zz_not_there.py`.\n")
    git(repo, "add", "CLAUDE.md")
    code, out = run(repo, "--staged")
    assert code == 1 and "CLAUDE.md:2  (names scripts/zz_not_there.py (line 2), which doesn't exist)" in out
