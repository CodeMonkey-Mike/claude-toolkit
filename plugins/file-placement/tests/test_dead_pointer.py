"""The dead-pointer rule, pinned before it was split (roadmap D3, order T16, 2026-12-21): dead_pointers (which names are
dead, the lines each finding gives, the order of the findings, the files it reads with `sources` and the names it asks
about with `only`), Known (where a name is looked for and in what order, what it asks git and the sibling repos, and
which answers it keeps) and staged_dead_pointers (the commit check's two passes). The check is loaded as a module (the
`check` fixture) and run on the stand-in repo (conftest.py), here with a sibling repo beside it; how the other tests
work: test_check_file_placement.py's docstring."""

from __future__ import annotations

import os
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from file_placement_testkit import git, in_git_order, part_of, plant, reads, stat_and_read, trace_calls, \
    write_rules

LIMIT = 1000                                         # max_text_bytes here
REV_PARSE = "git rev-parse --path-format=absolute --git-common-dir"
LS_FILES = "git ls-files -z"
GONE = "git diff --cached --name-status -z --diff-filter=DR"

KINDS = (b"bare zz_bare.py\n"                                                # 1: in a doc, a bare name counts
         b"back scripts\\zz_back.py\n"                                       # 2: backslashes
         b"abs C:\\nowhere\\zz_abs.py\n"                                     # 3: a Windows absolute path
         b"dots ./zz_dot.py ../zz_dotdot.py .../zz_dots.py\n"                # 4: leading dots, none of them there
         b"url https://example.dev/zz_url.py then scripts/zz_after_url.py\n"   # 5: a URL is blanked, not removed
         b"ignored foo.py whisper/transcribe.py\n"                           # 6: pointer_ignore
         b"sibling tools/zz_sib.py\n"                                        # 7: only in the sibling repo
         b"dotted zz.missing.sh\n"                                           # 8
         b"on disk scripts/zz_untracked.py\n"                                # 9: not tracked, but on disk
         b"found ../scripts/zz_tool.py .../scripts/zz_tool.py scripts/zz_writer.py\n")   # 10: beside it, by tail
MANY = (b"# many\n"
        b"Run `python scripts/zz_gone.py`.\n"
        b"Also x/zz_other.py.\n"
        b"Again scripts/zz_gone.py\n"
        b"and scripts/zz_gone.py\n"
        b"and scripts/zz_gone.py\n")
CODE = b'A = "scripts/zz_code_gone.py"\nB = "zz_code_bare.py"\nC = "./zz_helper.py"\n'
NOT_READ = {
    "scripts/test_zz_pointer.py": b"scripts/zz_test_gone.py\n",             # no_pointer_check
    "video-creation/shorts/v1/notes.md": b"scripts/zz_video_gone.py\n",     # a video folder
    "video-creation/todo/PROJECT-LOG.md": b"scripts/zz_log_gone.py\n",      # a history file
    "playbooks/pic.png": b"scripts/zz_png_gone.py\n",                       # binary, by its extension
    "playbooks/has-zero.md": b"scripts/zz_zero_gone.py\n\x00",              # a NUL in its first 8,192 bytes
    "playbooks/big.md": b"scripts/zz_big_gone.py\n" + b"x" * LIMIT,         # too big
}
WHY = "names {} (line {}), which doesn't exist"


def ctx_of(check: ModuleType, rules: Path, repo: Path, *siblings: str) -> Any:
    write_rules(rules, sibling_repos=list(siblings))
    cfg = check.load_rules(rules)
    cfg["scripts"]["max_text_bytes"] = LIMIT
    return check.Ctx(repo, cfg)


def sibling(tmp_path: Path, name: str, files: dict[str, bytes]) -> None:
    s = tmp_path / name
    s.mkdir()
    git(s, "init", "-q")
    plant(s, files)


def plant_pointers(repo: Path, tmp_path: Path) -> None:
    sibling(tmp_path, "other-repo", {"tools/zz_sib.py": b"X = 1\n"})
    plant(repo, {"playbooks/kinds.md": KINDS, "playbooks/many.md": MANY, "scripts/zz_code.py": CODE,
                 "playbooks/latin.md": b"caf\xe9 scripts/zz_latin_gone.py\n", **NOT_READ})
    plant(repo, {"scripts/zz_untracked.py": b"X = 1\n", "playbooks/untracked.md": b"scripts/zz_untracked_gone.py\n"},
          add=False)
    for i, rel in enumerate(("playbooks/kinds.md", "playbooks/latin.md", "playbooks/many.md", "scripts/zz_code.py")):
        os.utime(repo / rel, (1e6 * (i + 1), 1e6 * (i + 1)))


# ── dead_pointers ────────────────────────────────────────────────────────────────────────────────────────────────────

def test_every_dead_name_once_per_file_with_its_first_lines(check: ModuleType, repo: Path, rules: Path, tmp_path: Path):
    plant_pointers(repo, tmp_path)
    found = part_of(check, "dead_pointers")(ctx_of(check, rules, repo, "other-repo"))
    assert [tuple(f) for f in found] == [
        ("playbooks/kinds.md:1", WHY.format("zz_bare.py", 1), 1e6, "dead-pointer"),
        ("playbooks/kinds.md:2", WHY.format("scripts/zz_back.py", 2), 1e6, "dead-pointer"),
        ("playbooks/kinds.md:3", WHY.format("C:/nowhere/zz_abs.py", 3), 1e6, "dead-pointer"),
        ("playbooks/kinds.md:4", WHY.format("./zz_dot.py", 4), 1e6, "dead-pointer"),
        ("playbooks/kinds.md:4", WHY.format("../zz_dotdot.py", 4), 1e6, "dead-pointer"),
        ("playbooks/kinds.md:4", WHY.format(".../zz_dots.py", 4), 1e6, "dead-pointer"),
        ("playbooks/kinds.md:5", WHY.format("scripts/zz_after_url.py", 5), 1e6, "dead-pointer"),
        ("playbooks/kinds.md:8", WHY.format("zz.missing.sh", 8), 1e6, "dead-pointer"),
        ("playbooks/latin.md:1", WHY.format("scripts/zz_latin_gone.py", 1), 2e6, "dead-pointer"),
        ("playbooks/many.md:2", WHY.format("scripts/zz_gone.py", "2, 4, 5, ..."), 3e6, "dead-pointer"),
        ("playbooks/many.md:3", WHY.format("x/zz_other.py", 3), 3e6, "dead-pointer"),
        ("scripts/zz_code.py:1", WHY.format("scripts/zz_code_gone.py", 1), 4e6, "dead-pointer"),
    ]
    assert part_of(check, "dead_pointers")(ctx_of(check, rules, repo, "other-repo"), only=set()) == []


def test_sources_reads_only_those_files_before_it_asks_git_anything(check: ModuleType, repo: Path, rules: Path,
                                                                    tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    plant_pointers(repo, tmp_path)
    ctx = ctx_of(check, rules, repo, "other-repo")
    trace = trace_calls(monkeypatch, repo)
    found = part_of(check, "dead_pointers")(ctx, ["playbooks/many.md", "playbooks/pic.png", "scripts/zz_code.py"])
    assert [f.path for f in found] == ["playbooks/many.md:2", "playbooks/many.md:3", "scripts/zz_code.py:1"]
    assert trace[:7] == stat_and_read("playbooks/many.md", "scripts/zz_code.py") + [
        REV_PARSE, "stat ../other-repo/.git", LS_FILES], trace
    assert reads(trace) == ["playbooks/many.md", "scripts/zz_code.py"] and trace.count(REV_PARSE) == 1, trace
    sources = [i for i, e in enumerate(trace) if e in ("stat playbooks/many.md", "stat scripts/zz_code.py")]
    assert [trace[i] for i in sources] == ["stat playbooks/many.md", "stat scripts/zz_code.py",   # their sizes, then
                                           "stat playbooks/many.md", "stat playbooks/many.md",    # one time a finding
                                           "stat scripts/zz_code.py"], trace
    assert sources[3] < trace.index("stat scripts/scripts/zz_code_gone.py") and sources[4] == len(trace) - 1, trace


def test_only_asks_about_those_file_names_and_never_a_bare_name_in_code(check: ModuleType, repo: Path, rules: Path,
                                                                        tmp_path: Path):
    plant_pointers(repo, tmp_path)
    dead_pointers = part_of(check, "dead_pointers")
    ctx = ctx_of(check, rules, repo, "other-repo")
    found = dead_pointers(ctx, only={"zz_gone.py", "zz_code_bare.py", "zz_bare.py", "zz_dots.py"})
    assert [(f.path, f.why) for f in found] == [
        ("playbooks/kinds.md:1", WHY.format("zz_bare.py", 1)),
        ("playbooks/kinds.md:4", WHY.format(".../zz_dots.py", 4)),
        ("playbooks/many.md:2", WHY.format("scripts/zz_gone.py", "2, 4, 5, ..."))]
    assert [f.path for f in dead_pointers(ctx, ["playbooks/many.md"], {"zz_other.py"})] == ["playbooks/many.md:3"]


def test_no_text_to_judge_asks_git_nothing_but_any_text_makes_one_known(check: ModuleType, repo: Path, rules: Path,
                                                                        tmp_path: Path,
                                                                        monkeypatch: pytest.MonkeyPatch):
    plant_pointers(repo, tmp_path)
    ctx = ctx_of(check, rules, repo, "other-repo")
    dead_pointers = part_of(check, "dead_pointers")
    trace = trace_calls(monkeypatch, repo)
    assert dead_pointers(ctx, ["playbooks/pic.png", "scripts/test_zz_pointer.py",
                               "video-creation/shorts/v1/notes.md"]) == []
    assert trace == stat_and_read("scripts/test_zz_pointer.py",
                                  "video-creation/shorts/v1/notes.md")   # read, then left out by their paths: no Known
    del trace[:]
    assert dead_pointers(ctx, ["persona/persona.json"]) == []
    assert trace == stat_and_read("persona/persona.json") + [REV_PARSE, "stat ../other-repo/.git", LS_FILES]


def test_a_name_is_asked_about_once_per_file_that_gives_it(check: ModuleType, repo: Path, rules: Path,
                                                           monkeypatch: pytest.MonkeyPatch):
    plant(repo, {"playbooks/a.md": b"x/zz_one.py x/zz_one.py\n", "playbooks/b.md": b"x/zz_one.py\n"})
    ctx = check.Ctx(repo, check.load_rules(rules))
    trace = trace_calls(monkeypatch, repo)
    found = part_of(check, "dead_pointers")(ctx, ["playbooks/a.md", "playbooks/b.md"])
    assert [(f.path, f.why) for f in found] == [("playbooks/a.md:1", WHY.format("x/zz_one.py", "1, 1")),
                                                ("playbooks/b.md:1", WHY.format("x/zz_one.py", 1))]
    assert [e for e in trace if "zz_one" in e] == [
        "stat playbooks/x/zz_one.py", "stat x/zz_one.py",   # beside a.md, then from the root (no sibling repos here)
        "stat playbooks/x/zz_one.py"], trace                # beside b.md; the rest is kept for the name


# ── Known ────────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_known_looks_beside_the_file_then_from_the_root_then_by_tail_here_then_in_the_siblings(
        check: ModuleType, repo: Path, rules: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    sibling(tmp_path, "sib-a", {"tools/zz_a.py": b"X = 1\n"})
    sibling(tmp_path, "sib-b", {"tools/zz_b.py": b"X = 1\n"})
    ctx = ctx_of(check, rules, repo, "sib-b", "sib-none", "sib-a")
    trace = trace_calls(monkeypatch, repo)
    known = part_of(check, "Known")(ctx)
    assert trace == [REV_PARSE, "stat ../sib-b/.git", "stat ../sib-none/.git", "stat ../sib-a/.git", LS_FILES]
    asks = [("scripts/zz_tool.py", "CLAUDE.md", ["stat scripts/zz_tool.py"]),          # beside the file: not kept
            ("scripts/zz_writer.py", "CLAUDE.md",                                       # by tail, here: no sibling
             ["stat scripts/zz_writer.py", "stat scripts/zz_writer.py", "stat ../scripts/zz_writer.py"]),
            ("tools/zz_a.py", "playbooks/repurpose.md",                                 # each sibling, once, in order
             ["stat playbooks/tools/zz_a.py", "stat tools/zz_a.py", "stat ../tools/zz_a.py",
              "stat ../sib-b", "stat .", "git ls-files -z @../sib-b +env",
              "stat ../sib-a", "stat .", "git ls-files -z @../sib-a +env"]),
            ("tools/zz_b.py", "playbooks/repurpose.md",                                 # their lists are kept
             ["stat playbooks/tools/zz_b.py", "stat tools/zz_b.py", "stat ../tools/zz_b.py"]),
            ("tools/zz_a.py", "CLAUDE.md", ["stat tools/zz_a.py"]),                     # the answer is kept
            ("tools/zz_none.py", "CLAUDE.md", ["stat tools/zz_none.py", "stat tools/zz_none.py",
                                               "stat ../tools/zz_none.py"])]
    for name, src, calls in asks:
        del trace[:]
        assert known.exists(name, src) is (name != "tools/zz_none.py"), name
        assert trace == calls, name


def test_a_name_of_dots_only_has_no_tail_to_look_for(check: ModuleType, repo: Path, rules: Path, tmp_path: Path,
                                                     monkeypatch: pytest.MonkeyPatch):
    sibling(tmp_path, "sib-a", {"tools/zz_a.py": b"X = 1\n"})
    ctx = ctx_of(check, rules, repo, "sib-a")
    known = part_of(check, "Known")(ctx)
    real_stat = Path.stat

    def stat(self: Path, *, follow_symlinks: bool = True) -> os.stat_result:
        if self.name == "...":                          # not on disk (Windows may take it for a folder it has)
            raise FileNotFoundError(2, "no", str(self))
        return real_stat(self, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(Path, "stat", stat)
    trace = trace_calls(monkeypatch, repo)
    assert known.exists("...", "CLAUDE.md") is False
    assert trace == ["stat ...", "stat ...", "stat ../..."], trace   # and no git call: the siblings aren't asked


@pytest.mark.skipif(os.name != "nt", reason="a Windows absolute path")
def test_a_windows_absolute_path_is_looked_at_on_disk_each_time(check: ModuleType, repo: Path, rules: Path,
                                                                monkeypatch: pytest.MonkeyPatch):
    known = part_of(check, "Known")(check.Ctx(repo, check.load_rules(rules)))
    trace = trace_calls(monkeypatch, repo)
    there, gone = str(repo / "CLAUDE.md").replace("\\", "/"), str(repo / "zz_gone.py").replace("\\", "/")
    assert [known.exists(there, "x.md"), known.exists(there, "x.md"), known.exists(gone, "x.md")] == [True, True, False]
    assert trace == ["stat CLAUDE.md", "stat CLAUDE.md", "stat zz_gone.py"]


def test_a_disk_error_says_no_and_only_the_names_own_answer_is_kept(check: ModuleType, repo: Path, rules: Path,
                                                                    monkeypatch: pytest.MonkeyPatch):
    known = part_of(check, "Known")(check.Ctx(repo, check.load_rules(rules)))
    real_stat = Path.stat
    failing: set[str] = set()

    def stat(self: Path, *, follow_symlinks: bool = True) -> os.stat_result:
        if str(self) in failing:
            raise PermissionError(13, "denied", str(self))
        return real_stat(self, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(Path, "stat", stat)
    failing.add(str(repo / "playbooks" / "../scripts/zz_tool.py"))
    assert known.exists("../scripts/zz_tool.py", "playbooks/x.md") is False   # beside the naming file: not kept
    failing.clear()
    assert known.exists("../scripts/zz_tool.py", "playbooks/x.md") is True
    failing.add(str(repo / "scripts/zz_tool.py"))
    assert known.exists("scripts/zz_tool.py", "playbooks/x.md") is False      # from the root: kept for the name
    failing.clear()
    assert known.exists("scripts/zz_tool.py", "playbooks/x.md") is False
    assert known.exists("scripts/zz_tool.py", "CLAUDE.md") is True            # beside CLAUDE.md it is there


# ── staged_dead_pointers ─────────────────────────────────────────────────────────────────────────────────────────────

def test_the_commit_check_judges_its_files_then_every_file_that_names_a_script_it_removes(
        check: ModuleType, repo: Path, rules: Path, stand_in: tuple[str, ...], monkeypatch: pytest.MonkeyPatch):
    plant(repo, {"playbooks/new.md": b"Run scripts/zz_new_gone.py.\n"})
    git(repo, "rm", "-q", "repurpose/scripts/zz_writer.py")
    ctx = check.Ctx(repo, check.load_rules(rules))
    trace = trace_calls(monkeypatch, repo)
    found = check.staged_dead_pointers(ctx, ["playbooks/new.md"])
    assert [(f.path, f.why) for f in found] == [
        ("playbooks/new.md:1", WHY.format("scripts/zz_new_gone.py", 1)),
        ("playbooks/repurpose.md:1", WHY.format("repurpose/scripts/zz_writer.py", 1))]
    tracked = in_git_order(*(set(stand_in) - {"repurpose/scripts/zz_writer.py"}), "playbooks/new.md")
    assert [e for e in trace if not e.startswith("stat ")] == [
        "read playbooks/new.md", REV_PARSE, LS_FILES, GONE, *(f"read {p}" for p in tracked), REV_PARSE], trace
    del trace[:]
    assert "CLAUDE.md" in ctx.texts_of(["CLAUDE.md"]) and trace == []   # the second pass filled the run's texts


def test_a_finding_both_passes_make_is_listed_once(check: ModuleType, repo: Path, rules: Path):
    git(repo, "rm", "-q", "repurpose/scripts/zz_writer.py")
    found = check.staged_dead_pointers(check.Ctx(repo, check.load_rules(rules)), ["playbooks/repurpose.md"])
    assert [f.path for f in found] == ["playbooks/repurpose.md:1"]


def test_removing_a_file_that_is_not_a_script_asks_nothing_more(check: ModuleType, repo: Path, rules: Path,
                                                                monkeypatch: pytest.MonkeyPatch):
    git(repo, "rm", "-q", "persona/persona.json")
    ctx = check.Ctx(repo, check.load_rules(rules))
    trace = trace_calls(monkeypatch, repo)
    assert check.staged_dead_pointers(ctx, []) == []
    assert trace == [GONE]
    assert "CLAUDE.md" in ctx.texts_of(["CLAUDE.md"]) and trace == [GONE, *stat_and_read("CLAUDE.md")]   # not filled


def test_a_renamed_script_counts_by_its_old_name(check: ModuleType, repo: Path, rules: Path,
                                                 monkeypatch: pytest.MonkeyPatch):
    git(repo, "mv", "repurpose/scripts/zz_writer.py", "repurpose/scripts/zz_writer2.py")
    ctx = check.Ctx(repo, check.load_rules(rules))
    trace = trace_calls(monkeypatch, repo)
    found = check.staged_dead_pointers(ctx, ["repurpose/scripts/zz_writer2.py"])
    assert [f.path for f in found] == ["playbooks/repurpose.md:1"]
    assert [e for e in trace if e.startswith("git ")] == [REV_PARSE, LS_FILES, GONE, REV_PARSE]
