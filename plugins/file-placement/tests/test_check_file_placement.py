"""Tests for the file-placement plugin's check: a small clean stand-in repo per test, one planted file per rule, and
the check must catch it (never run against a real repo: a test that plants files must not touch real folders). The
stand-in is shaped like social-media, the repo the check was built in, and its rules are a frozen copy of
social-media's (fixtures/rules-social-media.json); a repo's own rules file is tested in that repo.

Run, from the claude-toolkit root: python -m pytest -p no:cacheprovider plugins/file-placement/tests
(-p no:cacheprovider: without it pytest leaves a .pytest_cache folder in the repo root, which the root rule flags.)
"""

from __future__ import annotations

from pathlib import Path

from file_placement_testkit import git, put, run, write_rules


def test_the_clean_stand_in_passes(repo: Path):
    code, out = run(repo)
    assert code == 0, out
    assert "file placement: clean" in out and "Not enforced yet" not in out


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


def test_a_note_in_a_video_folder_does_not_keep_a_script_but_a_one_off_there_does(repo: Path):
    put(repo, "scripts/zz_slides.py", "print(1)\n")
    put(repo, "repurpose/output/downtober-visual-qa.md", "Follow the plotting pattern in scripts/zz_slides.py.\n")
    put(repo, "scripts/zz_shared.py", "X = 1\n")
    put(repo, "video-creation/shorts/evaa-ath/zz_fix_frame.py", "import zz_shared\n")
    git(repo, "add", "-A")
    _, out = run(repo)
    assert "scripts/zz_slides.py  (nothing uses it)" in out
    assert "zz_shared.py" not in out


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


def test_a_dotted_name_that_does_not_exist_is_a_dead_pointer(repo: Path):
    put(repo, "video-creation/ai-engineering/CLAUDE.md", "Copy `zz.vertical.sh` into the project.\n")
    git(repo, "add", "-A")
    code, out = run(repo)
    assert code == 1 and "names zz.vertical.sh" in out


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
