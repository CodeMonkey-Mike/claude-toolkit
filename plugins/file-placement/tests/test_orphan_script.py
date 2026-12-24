"""The orphan-script rule, pinned before it was split (roadmap D3, order T16, 2026-12-21): rule_orphan_script (which
scripts come out, with what time, and its calls outside Python in their order), head_texts (HEAD's text of the files
the text rules read, in one git call, and how git's answer is walked) and staged_orphans (the commit check's part: what
it asks git and reads, in what order, when it skips the scan, and which orphans block). The check is loaded as a module
(the `check` fixture) and run on the stand-in repo (conftest.py); how the other tests work:
test_check_file_placement.py's docstring. The orphans come out of a set, in an order that follows the hash seed, so
each test compares them as a set, sorted, or one at a time."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from file_placement_testkit import git, in_git_order, part_of, plant, reads, stat_and_read, trace_calls

LIMIT = 9000                     # max_text_bytes here: the first 8,192 bytes, and a little more, fit under it
DIFF = "git diff --cached --name-only -z --no-renames"
LS_TREE = "git ls-tree -r -z --name-only HEAD"
LS_FILES = "git ls-files -z"


def cat_file(asked: bytes) -> str:
    """The trace of head_texts' one git call, fed these lines."""
    return f"git cat-file --batch (bytes) <<{asked!r}"


def ctx_of(check: ModuleType, rules: Path, repo: Path, **scripts: Any) -> Any:
    cfg = check.load_rules(rules)
    cfg["scripts"].update(scripts)
    return check.Ctx(repo, cfg)


# ── rule_orphan_script ───────────────────────────────────────────────────────────────────────────────────────────────

USES: dict[str, bytes] = {
    "scripts/zz_entry.py": b"import zz_via_entry\n",                       # an entry point: used, and what it names
    "scripts/zz_via_entry.py": b"X = 1\n",
    "scripts/zz_entry_big.py": b"import zz_by_big_entry\n" + b"#" * LIMIT,  # an entry point too big to read
    "scripts/zz_by_big_entry.py": b"X = 1\n",
    "scripts/zz_self.py": b"# zz_self names itself only\n",
    "a/zz_twin.py": b"X = 1\n",                                            # two scripts, one stem: a mention keeps both
    "b/zz_twin.sh": b"echo\n",
    "playbooks/twin.md": b"Run `b/zz_twin.sh`.\n",
    "c/zz_pair.py": b"# see zz_pair\n",                                    # twins that only name each other
    "d/zz_pair.sh": b"# see zz_pair\n",
    "playbooks/chain.md": b"Start with zz_c1.\n",                          # a chain: each names the next
    "scripts/zz_c1.py": b"import zz_c2\n",
    "scripts/zz_c2.sh": b"python zz_c3.py\n",
    "scripts/zz_c3.py": b"X = 3\n",
    "kit/zz.template.sh": b"echo\n",                                       # a dotted stem: found anywhere in a text
    "playbooks/kit.md": b"Copy myzz.template.shell over.\n",
    "scripts/zz_upper.py": b"X = 1\n",                                     # any case
    "playbooks/upper.md": b"Run ZZ_UPPER by hand.\n",
    "scripts/test_zz_t.py": b"import zz_by_test\n",                        # a test: never judged; its mentions count
    "scripts/zz_by_test.py": b"X = 1\n",
    "scripts/conftest.py": b"X = 1\n",
    "playbooks/big.md": b"zz_by_big\n" + b"x" * LIMIT,                     # too big to read
    "scripts/zz_by_big.py": b"X = 1\n",
    "playbooks/pic.png": b"zz_by_png\n",                                   # binary, by its extension
    "scripts/zz_by_png.py": b"X = 1\n",
    "playbooks/has-zero.md": b"zz_by_nul\n\x00",                           # a NUL in its first 8,192 bytes
    "scripts/zz_by_nul.py": b"X = 1\n",
    "playbooks/late.md": b"zz_by_late\n" + b"x" * 8200 + b"\x00",          # a NUL after them: text
    "scripts/zz_by_late.py": b"X = 1\n",
    "playbooks/latin.md": b"caf\xe9 zz_by_latin\n",                        # not UTF-8: read, with replacements
    "scripts/zz_by_latin.py": b"X = 1\n",
    "video-creation/todo/PROJECT-LOG.md": b"ran zz_by_log\n",              # a history file
    "scripts/zz_by_log.py": b"X = 1\n",
    "video-creation/shorts/v1/notes.md": b"followed zz_by_note\n",         # a video folder's notes: a record, not a use
    "scripts/zz_by_note.py": b"X = 1\n",
    "video-creation/shorts/v1/fix.py": b"import zz_by_video_code\n",       # its code: a use, and never judged itself
    "scripts/zz_by_video_code.py": b"X = 1\n",
    "scripts/zz_by_untracked.py": b"X = 1\n",
}
UNTRACKED = {"playbooks/untracked.md": b"zz_by_untracked\n", "scripts/zz_untracked.py": b"X = 1\n"}
ORPHANS = ("scripts/zz_by_big_entry.py", "scripts/zz_self.py", "c/zz_pair.py", "d/zz_pair.sh", "scripts/zz_by_big.py",
           "scripts/zz_by_png.py", "scripts/zz_by_nul.py", "scripts/zz_by_log.py", "scripts/zz_by_note.py",
           "scripts/zz_by_untracked.py")


def test_which_scripts_are_orphans_and_each_ones_time(check: ModuleType, repo: Path, rules: Path,
                                                      monkeypatch: pytest.MonkeyPatch):
    plant(repo, USES)
    plant(repo, UNTRACKED, add=False)
    times = {p: 1e6 * (i + 1) for i, p in enumerate(ORPHANS)}
    for p, t in times.items():
        os.utime(repo / p, (t, t))
    ctx = ctx_of(check, rules, repo, max_text_bytes=LIMIT,
                 entry_points=["scripts/zz_entry.py", "scripts/zz_entry_big.py"])
    trace = trace_calls(monkeypatch, repo)
    found = check.rule_orphan_script(ctx)
    assert {f.path: f.mtime for f in found} == times and len(found) == len(times)
    assert {(f.why, f.rule) for f in found} == {("nothing uses it", "orphan-script")}
    tail = trace[max(i for i, e in enumerate(trace) if e.startswith("read ")) + 1:]
    assert tail == [f"stat {f.path}" for f in found], trace   # one stat per orphan, last, in the findings' order


def test_the_rule_lists_the_files_then_reads_each_text_once_then_stats_each_orphan(
        check: ModuleType, repo: Path, rules: Path, stand_in: tuple[str, ...], monkeypatch: pytest.MonkeyPatch):
    plant(repo, {"scripts/zz_lone.py": b"X = 1\n", "playbooks/big.md": b"x" * (LIMIT + 1),
                 "playbooks/pic.png": b"zz_lone\n", "video-creation/todo/PROJECT-LOG.md": b"zz_lone\n"})
    os.utime(repo / "scripts/zz_lone.py", (5e6, 5e6))
    ctx = ctx_of(check, rules, repo, max_text_bytes=LIMIT)
    trace = trace_calls(monkeypatch, repo)
    assert [tuple(f) for f in check.rule_orphan_script(ctx)] == [
        ("scripts/zz_lone.py", "nothing uses it", 5e6, "orphan-script")]
    texts = in_git_order(*stand_in, "scripts/zz_lone.py")
    assert trace == ([LS_FILES] + stat_and_read(*texts[:3]) + ["stat playbooks/big.md"] + stat_and_read(*texts[3:])
                     + ["stat scripts/zz_lone.py"]), trace
    del trace[:]
    assert len(check.rule_orphan_script(ctx)) == 1
    assert trace == ["stat scripts/zz_lone.py"]                       # git's list and the texts are kept on the run


def test_texts_another_rule_read_first_are_not_read_again(check: ModuleType, repo: Path, rules: Path,
                                                         monkeypatch: pytest.MonkeyPatch):
    plant(repo, {"scripts/zz_lone.py": b"X = 1\n"})
    ctx = check.Ctx(repo, check.load_rules(rules))
    assert "scripts/zz_lone.py" in ctx.texts
    trace = trace_calls(monkeypatch, repo)
    assert [f.path for f in check.rule_orphan_script(ctx)] == ["scripts/zz_lone.py"]
    assert trace == ["stat scripts/zz_lone.py"]


# ── head_texts ───────────────────────────────────────────────────────────────────────────────────────────────────────

def test_head_texts_asks_git_once_for_the_files_the_text_rules_read(check: ModuleType, repo: Path, rules: Path,
                                                                    monkeypatch: pytest.MonkeyPatch):
    plant(repo, {"playbooks/a.md": b"alpha\n", "playbooks/big.md": b"b" * (LIMIT + 1),
                 "playbooks/has-zero.md": b"n\x00", "playbooks/late.md": b"l" * 8192 + b"\x00",
                 "playbooks/latin.md": b"caf\xe9\n", "playbooks/pic.png": b"png",
                 "video-creation/todo/PROJECT-LOG.md": b"log\n", "playbooks/z.md": b"zulu\n"})
    git(repo, "commit", "-qm", "texts")
    ctx = ctx_of(check, rules, repo, max_text_bytes=LIMIT)
    head_texts = part_of(check, "head_texts")
    trace = trace_calls(monkeypatch, repo)
    got = head_texts(ctx, ["playbooks/a.md", "playbooks/pic.png", "playbooks/big.md", "playbooks/has-zero.md",
                           "playbooks/missing.md", "scripts", "video-creation/todo/PROJECT-LOG.md", "playbooks/late.md",
                           "playbooks/latin.md", "playbooks/z.md"])
    asked = (b"HEAD:playbooks/a.md\nHEAD:playbooks/big.md\nHEAD:playbooks/has-zero.md\nHEAD:playbooks/missing.md\n"
             b"HEAD:scripts\nHEAD:playbooks/late.md\nHEAD:playbooks/latin.md\nHEAD:playbooks/z.md\n")
    assert trace == [cat_file(asked)]                     # in the repo, in bytes, no environment of its own
    assert list(got.items()) == [("playbooks/a.md", "alpha\n"), ("playbooks/late.md", "l" * 8192 + "\x00"),
                                 ("playbooks/latin.md", "caf\ufffd\n"), ("playbooks/z.md", "zulu\n")]


def test_head_texts_asks_nothing_when_no_file_is_text(check: ModuleType, repo: Path, rules: Path,
                                                      monkeypatch: pytest.MonkeyPatch):
    ctx = check.Ctx(repo, check.load_rules(rules))
    head_texts = part_of(check, "head_texts")
    trace = trace_calls(monkeypatch, repo)
    assert head_texts(ctx, []) == {}
    assert head_texts(ctx, ["playbooks/pic.png", "video-creation/todo/PROJECT-LOG.md"]) == {}
    assert trace == []


def test_head_texts_walks_gits_answer_by_each_objects_size(check: ModuleType, repo: Path, rules: Path,
                                                           monkeypatch: pytest.MonkeyPatch):
    answer = (b"s1 blob 2\nhi\n"                  # kept
              b"HEAD:p2 missing\n"                # two fields: nothing follows
              b"s3 tree 4\nab\nc\n"               # not a blob: skipped by its size, a newline inside it or not
              b"s4 blob 3\na\x00b\n"              # a NUL: not kept
              b"s5 blob 9x\n"                     # no number last: nothing follows
              b"s6 blob 11\n0123456789A\n"        # over max_text_bytes: not kept, and skipped by its size
              b"s7 blob 1 more\n"                 # four fields: nothing follows
              b"s8 blob 2\nok")                   # kept, though no newline ends it
    calls: list[tuple[list[str], dict[str, Any]]] = []

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        calls.append((cmd, kwargs))
        return subprocess.CompletedProcess(cmd, 0, stdout=answer, stderr=b"")

    ctx = ctx_of(check, rules, repo, max_text_bytes=10)
    monkeypatch.setattr(subprocess, "run", run)
    paths = [f"p{i}" for i in range(1, 10)]
    assert part_of(check, "head_texts")(ctx, paths) == {"p1": "hi", "p8": "ok"}   # p9: the answer ran out
    assert calls == [(["git", "cat-file", "--batch"], {
        "cwd": ctx.root, "capture_output": True,
        "input": b"HEAD:p1\nHEAD:p2\nHEAD:p3\nHEAD:p4\nHEAD:p5\nHEAD:p6\nHEAD:p7\nHEAD:p8\nHEAD:p9\n"})]


# ── staged_orphans ───────────────────────────────────────────────────────────────────────────────────────────────────

def test_staged_orphans_with_nothing_staged_asks_git_once(check: ModuleType, repo: Path, rules: Path,
                                                          monkeypatch: pytest.MonkeyPatch):
    ctx = check.Ctx(repo, check.load_rules(rules))
    trace = trace_calls(monkeypatch, repo)
    assert check.staged_orphans(ctx) == ([], [])
    assert trace == [DIFF]


def test_a_commit_that_cannot_make_an_orphan_reads_only_what_it_changes(check: ModuleType, repo: Path, rules: Path,
                                                                        monkeypatch: pytest.MonkeyPatch):
    plant(repo, {"persona/persona.json": b'{"voice": "plain"}\n'})
    ctx = check.Ctx(repo, check.load_rules(rules))
    trace = trace_calls(monkeypatch, repo)
    assert check.staged_orphans(ctx) == ([], [])
    assert trace == [DIFF, LS_TREE, LS_FILES, cat_file(b"HEAD:persona/persona.json\n"),
                     "stat persona/persona.json", "read persona/persona.json"]


def test_a_commit_adding_a_script_reads_it_then_scans_every_text(check: ModuleType, repo: Path, rules: Path,
                                                                 stand_in: tuple[str, ...],
                                                                 monkeypatch: pytest.MonkeyPatch):
    plant(repo, {"scripts/zz_new.py": b"X = 1\n"})
    ctx = check.Ctx(repo, check.load_rules(rules))
    trace = trace_calls(monkeypatch, repo)
    made, older = check.staged_orphans(ctx)
    assert ([f.path for f in made], older) == (["scripts/zz_new.py"], [])
    assert trace == ([DIFF, LS_TREE, LS_FILES] + stat_and_read("scripts/zz_new.py")       # no file of it is in HEAD
                     + stat_and_read(*in_git_order(*stand_in, "scripts/zz_new.py")) + ["stat scripts/zz_new.py"])


def test_a_mention_taken_away_makes_an_old_orphan_block_and_a_rules_change_makes_them_all(check: ModuleType,
                                                                                         repo: Path, rules: Path):
    plant(repo, {"scripts/zz_o.py": b"X = 1\n", "scripts/zz_p.py": b"import zz_o\n"})   # both orphans already
    git(repo, "commit", "-qm", "two orphans")
    plant(repo, {"scripts/zz_p.py": b"X = 2\n"})
    made, older = check.staged_orphans(check.Ctx(repo, check.load_rules(rules)))
    assert ([f.path for f in made], [f.path for f in older]) == (["scripts/zz_o.py"], ["scripts/zz_p.py"])
    plant(repo, {".claude/file-placement.json": b"{}\n"})
    made, older = check.staged_orphans(check.Ctx(repo, check.load_rules(rules)))
    assert ([f.path for f in made], older) == (["scripts/zz_o.py", "scripts/zz_p.py"], [])


def test_a_video_folders_notes_never_count_but_its_code_does(check: ModuleType, repo: Path, rules: Path,
                                                             stand_in: tuple[str, ...],
                                                             monkeypatch: pytest.MonkeyPatch):
    notes, code = "video-creation/shorts/v1/notes.md", "video-creation/shorts/v1/fix.py"
    plant(repo, {notes: b"zz_tool\n", code: b"import zz_helper\n"})
    git(repo, "commit", "-qm", "a video folder")
    plant(repo, {notes: b"nothing\n"})
    trace = trace_calls(monkeypatch, repo)
    assert check.staged_orphans(check.Ctx(repo, check.load_rules(rules))) == ([], [])
    assert reads(trace) == [notes]                                   # a mention gone from the notes: no scan
    plant(repo, {code: b"X = 1\n"})
    del trace[:]
    assert check.staged_orphans(check.Ctx(repo, check.load_rules(rules))) == ([], [])
    assert reads(trace) == [code, notes] + in_git_order(*stand_in, code, notes)   # gone from its code: the scan


def test_a_renamed_script_is_one_deleted_and_one_added(check: ModuleType, repo: Path, rules: Path,
                                                       monkeypatch: pytest.MonkeyPatch):
    git(repo, "mv", "scripts/zz_helper.py", "scripts/zz_helper2.py")
    trace = trace_calls(monkeypatch, repo)
    made, older = check.staged_orphans(check.Ctx(repo, check.load_rules(rules)))
    assert ([f.path for f in made], older) == (["scripts/zz_helper2.py"], [])
    assert trace[:6] == [DIFF, LS_TREE, LS_FILES, cat_file(b"HEAD:scripts/zz_helper.py\n"),
                         "stat scripts/zz_helper2.py", "read scripts/zz_helper2.py"], trace
