"""path_reason, pinned before it was split (roadmap D3, order T16, 2026-12-20): the commit check (--staged) and --paths
judge each path about to be added by eight rules, tried in a fixed order, and the first one it breaks is the one
reported. Each rule's message, which rule wins for a path that breaks two, and what a rule that is off leaves to the
next. path_reason reads no file, so these run on the rules alone (the check loaded as a module, the `check` fixture);
how the other tests work: test_check_file_placement.py's docstring."""

from __future__ import annotations

from pathlib import Path
from types import ModuleType

from file_placement_testkit import run_apart

ALL = {"root", "moved-out", "path-bug", "skills", "area-top", "log-place", "temp-folder", "library", "orphan-script",
       "dead-pointer"}
SKILL_ROOTS = ["video-creation/skills"]
PATH_BUG_WHY = "'Users...AppData...' folder (a path that lost its backslashes)"
SKILL_MEDIA = "media / log file inside a skill folder"
LOG = "a log: git must not track it"
LIBRARY = "inside a working folder of the shared library"
TEMP = "inside a temp folder: git must not track temp output"


def reasons(check: ModuleType, rules: Path, paths: list[str], on: set[str]) -> dict[str, object]:
    ctx = check.Ctx(rules.parent, check.load_rules(rules))
    return {p: check.path_reason(ctx, p, on, SKILL_ROOTS) for p in paths}


def test_each_rule_gives_its_own_reason(check: ModuleType, rules: Path):
    moved = check.load_rules(rules)["moved_out"]["video-creation/remotion"]
    assert reasons(check, rules, [
        "video-creation/remotion", "video-creation/remotion/src/a.tsx", "video-creation/remotionx/a.tsx",
        "stray.txt", "x-reply-guy/UsersMeAppData/Default/x", "x-reply-guy/a/UsersMeAppData.txt",
        "video-creation/skills/envato-broll/item.png", "video-creation/skills/envato-broll/_debug/a.md",
        "video-creation/skills/run-queue/state/a.png", "repurpose/zz.py", "repurpose/notes.txt", "repurpose/README.md",
        "x-reply-guy/requirements.txt", "schedule-tweets/evals.html", "x-reply-guy/scripts/run.log",
        "video-creation/assets/sfx/_qa/a.png", "video-creation/assets/sfx/_source/a.wav", "x-reply-guy/tmp/a.png",
        "x-reply-guy/x/build-debug/a.png", "video-creation/shorts/v1/tmp/a.png", "video-creation/skills/foo/tmp/a.md",
        "scripts/zz_tool.py",
    ], ALL) == {
        "video-creation/remotion": ("moved-out", moved),
        "video-creation/remotion/src/a.tsx": ("moved-out", moved),
        "video-creation/remotionx/a.tsx": None,
        "stray.txt": ("root", "not allowed in the repo root"),
        "x-reply-guy/UsersMeAppData/Default/x": ("path-bug", PATH_BUG_WHY),
        "x-reply-guy/a/UsersMeAppData.txt": ("path-bug", PATH_BUG_WHY),           # a file's name counts too
        "video-creation/skills/envato-broll/item.png": ("skills", SKILL_MEDIA),
        "video-creation/skills/envato-broll/_debug/a.md": ("skills", "working folder inside a skill folder"),
        "video-creation/skills/run-queue/state/a.png": None,                     # skills.allow
        "repurpose/zz.py": ("area-top", "code at the top of repurpose/"),
        "repurpose/notes.txt": ("area-top", "not docs or a listed config file, at the top of repurpose/"),
        "repurpose/README.md": None,
        "x-reply-guy/requirements.txt": None,                                    # the area's own config
        "schedule-tweets/evals.html": None,
        "x-reply-guy/scripts/run.log": ("log-place", LOG),
        "video-creation/assets/sfx/_qa/a.png": ("library", LIBRARY),
        "video-creation/assets/sfx/_source/a.wav": None,
        "x-reply-guy/tmp/a.png": ("temp-folder", TEMP),
        "x-reply-guy/x/build-debug/a.png": ("temp-folder", TEMP),
        "video-creation/shorts/v1/tmp/a.png": None,                              # a video folder's own
        "video-creation/skills/foo/tmp/a.md": None,                              # the skills rule's business
        "scripts/zz_tool.py": None,
    }


def test_a_path_that_breaks_two_rules_gets_the_first(check: ModuleType, rules: Path):
    assert reasons(check, rules, [
        "video-creation/remotion/UsersMeAppData/x",       # moved-out before path-bug
        "UsersMeAppData/x.txt",                           # root before path-bug
        "video-creation/skills/UsersMeAppData/a.png",     # path-bug before skills
        "video-creation/skills/foo/run.log",              # skills before log-place
        "repurpose/run.log",                              # not area-top (a log at the top is log-place's)
        "video-creation/assets/_qa/run.log",              # log-place before library
        "x-reply-guy/tmp/run.log",                        # log-place before temp-folder
        "video-creation/assets/x/_tmp/a.png",             # library before temp-folder
    ], ALL) == {
        "video-creation/remotion/UsersMeAppData/x": ("moved-out", check.load_rules(rules)["moved_out"][
            "video-creation/remotion"]),
        "UsersMeAppData/x.txt": ("root", "not allowed in the repo root"),
        "video-creation/skills/UsersMeAppData/a.png": ("path-bug", PATH_BUG_WHY),
        "video-creation/skills/foo/run.log": ("skills", SKILL_MEDIA),
        "repurpose/run.log": ("log-place", LOG),
        "video-creation/assets/_qa/run.log": ("log-place", LOG),
        "x-reply-guy/tmp/run.log": ("log-place", LOG),
        "video-creation/assets/x/_tmp/a.png": ("library", LIBRARY),
    }


def test_a_rule_that_is_off_leaves_the_path_to_the_next(check: ModuleType, rules: Path):
    paths = ["UsersMeAppData/x.txt", "video-creation/skills/foo/run.log", "x-reply-guy/tmp/run.log",
             "video-creation/assets/x/_tmp/a.png", "repurpose/zz.py"]
    assert reasons(check, rules, paths, ALL - {"root", "skills", "log-place", "library", "area-top"}) == {
        "UsersMeAppData/x.txt": ("path-bug", PATH_BUG_WHY),
        "video-creation/skills/foo/run.log": None,          # nothing after skills judges a log in a skills folder
        "x-reply-guy/tmp/run.log": ("temp-folder", TEMP),
        "video-creation/assets/x/_tmp/a.png": ("temp-folder", TEMP),
        "repurpose/zz.py": None,
    }
    assert reasons(check, rules, paths, set()) == dict.fromkeys(paths)


def test_paths_mode_prints_each_reason_on_stdout_in_the_order_given(repo: Path, rules: Path):
    code, out, err = run_apart("--root", str(repo), "--config", str(rules), "--paths", "x-reply-guy\\tmp\\run.log",
                               "/stray.txt/", "", "repurpose/README.md")
    assert (code, err) == (1, ""), err
    assert out.startswith("2 item(s) out of place:\n  - x-reply-guy/tmp/run.log  (a log: git must not track it)\n"
                          "  - stray.txt  (not allowed in the repo root)\n"), out


# ── added on pick-up (2026-12-21): the first moved-out folder listed wins; case; a file's own name ────────────────────

def test_the_first_moved_out_folder_listed_wins(check: ModuleType, rules: Path):
    cfg = check.load_rules(rules)
    for moved_out, wanted in (({"x-reply-guy/old/inner": "INNER", "x-reply-guy/old": "OLD"}, "INNER"),
                              ({"x-reply-guy/old": "OLD", "x-reply-guy/old/inner": "INNER"}, "OLD")):
        cfg["moved_out"] = moved_out
        ctx = check.Ctx(rules.parent, cfg)
        assert check.path_reason(ctx, "x-reply-guy/old/inner/a.txt", ALL, SKILL_ROOTS) == ("moved-out", wanted)


def test_case_and_a_files_own_name(check: ModuleType, rules: Path):
    assert reasons(check, rules, [
        "repurpose/ZZ.PY", "repurpose/RUN.LOG", "video-creation/assets/sfx/_file.png", "x-reply-guy/scripts/debug",
        "x-reply-guy/scripts/tmp-notes.txt",
    ], ALL) == {
        "repurpose/ZZ.PY": ("area-top", "code at the top of repurpose/"),
        "repurpose/RUN.LOG": ("log-place", LOG),
        "video-creation/assets/sfx/_file.png": None,                             # only folders are working folders
        "x-reply-guy/scripts/debug": None,                                       # only folders are temp folders
        "x-reply-guy/scripts/tmp-notes.txt": None,
    }
