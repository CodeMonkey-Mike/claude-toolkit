"""load_rules, pinned before it was split (roadmap D3, order T16, 2026-12-20): each broken rules file's message, which
one wins when two things are wrong, the default a left-out setting gets, and the fix messages and footer it sets, only
once the whole file is good. The check is loaded as a module (the `check` fixture), the way social-media's test of its
own rules file calls load_rules. How the other tests work: test_check_file_placement.py's docstring."""

from __future__ import annotations

import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from file_placement_testkit import DEFAULT_FOOTER, REAL_RULES

RULES = ("root", "moved-out", "path-bug", "skills", "area-top", "log-place", "temp-folder", "library", "orphan-script",
         "dead-pointer")
MODES_WRONG = ("'modes' must give each of root, moved-out, path-bug, skills, area-top, log-place, temp-folder, library, "
               "orphan-script, dead-pointer exactly one of enforce / report / off")


def all_off(**more: Any) -> dict[str, Any]:
    return {"modes": {r: "off" for r in RULES}, **more}


def all_on() -> dict[str, Any]:
    """The frozen real rules, every rule enforced."""
    cfg = json.loads(REAL_RULES.read_text(encoding="utf-8"))
    cfg["modes"] = {r: "enforce" for r in RULES}
    return cfg


def write(path: Path, cfg: object) -> Path:
    path.write_text(json.dumps(cfg), encoding="utf-8")
    return path


def error_of(check: ModuleType, path: Path) -> BaseException:
    with pytest.raises(check.RulesError) as caught:
        check.load_rules(path)
    return caught.value


# ── the file itself ──────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_missing_or_unreadable_file_says_which(check: ModuleType, tmp_path: Path):
    missing = tmp_path / "nope.json"
    e = error_of(check, missing)
    assert str(e) == f"the rules file is missing: {missing}" and e.__suppress_context__ and e.__cause__ is None
    bad = tmp_path / "bad.json"
    bad.write_text("not json", encoding="utf-8")
    e = error_of(check, bad)
    assert str(e) == f"the rules file can't be read: {bad}: Expecting value: line 1 column 1 (char 0)"
    assert e.__suppress_context__ and e.__cause__ is None
    bad.write_bytes(b"\xff{}")
    assert str(error_of(check, bad)) == (f"the rules file can't be read: {bad}: 'utf-8' codec can't decode byte 0xff "
                                         "in position 0: invalid start byte")
    assert str(error_of(check, tmp_path)).startswith(f"the rules file can't be read: {tmp_path}: [Errno ")


def test_modes_must_give_every_rule_exactly_one_known_mode(check: ModuleType, tmp_path: Path):
    p = tmp_path / "rules.json"
    on = {r: "enforce" for r in RULES}
    for cfg in ([], "text", 3, None, {}, {"modes": []}, {"modes": {r: "off" for r in RULES[1:]}},
                {"modes": {**on, "extra": "off"}}, {"modes": {**on, "root": "sometimes"}}, {"modes": {**on, "root": None}},
                {"modes": {**on, "root": ["enforce"]}}):
        assert str(error_of(check, write(p, cfg))) == f"the rules file {p}: {MODES_WRONG}", cfg


# ── each setting, in SHAPE's order ───────────────────────────────────────────────────────────────────────────────────

def test_a_setting_that_is_missing_or_of_the_wrong_type_is_named_with_its_type(check: ModuleType, tmp_path: Path):
    p = tmp_path / "rules.json"
    cases: list[tuple[str, Any, str]] = [
        ("temp", {"folder": "tmp"}, "temp.names' (list)"),                     # a rule that is on needs it
        ("root_allowed", {}, "root_allowed' (list)"),
        ("moved_out", None, "moved_out' (dict)"),                              # null is "left out", and moved-out is on
        ("fix", [], "fix' (dict)"),
        ("fix_footer", 3, "fix_footer' (str)"),
        ("areas", [], "areas.docs_and_config' (list)"),                        # a section of the wrong type
        ("scripts", {**all_on()["scripts"], "max_text_bytes": True}, "scripts.max_text_bytes' (int)"),
        ("scripts", {**all_on()["scripts"], "max_text_bytes": "2"}, "scripts.max_text_bytes' (int)"),
        ("scripts", {**all_on()["scripts"], "max_text_bytes": 2.5}, "scripts.max_text_bytes' (int)"),
    ]
    for key, value, named in cases:
        cfg = all_on()
        cfg[key] = value
        assert str(error_of(check, write(p, cfg))) == f"the rules file {p} needs '{named}", (key, value)


def test_the_first_wrong_thing_wins(check: ModuleType, tmp_path: Path):
    p = tmp_path / "rules.json"
    everything_wrong = {**all_on(), "root_allowed": {}, "fix": {"rooot": "typo"}, "temp": {}}
    everything_wrong["modes"]["root"] = "sometimes"
    assert str(error_of(check, write(p, everything_wrong))) == f"the rules file {p}: {MODES_WRONG}"
    two_settings = {**all_on(), "root_allowed": {}, "temp": {}}                 # SHAPE's order: root_allowed first
    assert str(error_of(check, write(p, two_settings))) == f"the rules file {p} needs 'root_allowed' (list)"
    fix_then_skills = {**all_on(), "fix": [], "skills": {"allow": "x"}}        # fix comes before skills.allow
    assert str(error_of(check, write(p, fix_then_skills))) == f"the rules file {p} needs 'fix' (dict)"
    setting_and_fix = {**all_on(), "fix": {"rooot": "typo"}, "library": "assets"}   # every setting before the fixes
    assert str(error_of(check, write(p, setting_and_fix))) == f"the rules file {p} needs 'library.folders' (list)"


def test_fix_takes_rule_names_and_messages_only(check: ModuleType, tmp_path: Path):
    p = write(tmp_path / "rules.json", all_off(fix={"rooot": "typo", "root": "fine", "skills": 3, "area-top": None}))
    assert str(error_of(check, p)) == (f"the rules file {p}: 'fix' takes a rule name and a message; not rooot, skills, "
                                       "area-top")


# ── what a good file gives ───────────────────────────────────────────────────────────────────────────────────────────

def test_a_left_out_setting_gets_its_default_in_the_dict_that_was_read(check: ModuleType, tmp_path: Path):
    p = write(tmp_path / "rules.json", {"about": "kept", **all_off(), "temp": {"names": ["tmp"], "folder": None}})
    cfg = check.load_rules(p)
    assert cfg == {
        "about": "kept", "modes": {r: "off" for r in RULES},
        "temp": {"names": ["tmp"], "folder": "tmp", "per_area": {}, "also_allowed": []},
        "root_allowed": [], "moved_out": {}, "prune_paths": [], "fix": {}, "fix_footer": DEFAULT_FOOTER,
        "skills": {"allow": [], "artifact_ext": [], "work_dirs": []}, "areas": {"docs_and_config": [], "list": {}},
        "video_folders": {"globs": []}, "logs": {"allowed": []}, "library": {"folders": [], "own_folders": []},
        "scripts": {"ext": [], "not_orphans": [], "entry_points": [], "history": [], "no_pointer_check": [],
                    "pointer_ignore": [], "max_text_bytes": 2_000_000, "sibling_repos": []},
    }
    assert list(cfg) == ["about", "modes", "temp", "root_allowed", "moved_out", "prune_paths", "fix", "fix_footer",
                         "skills", "areas", "video_folders", "logs", "library", "scripts"]
    assert list(cfg["temp"]) == ["names", "folder", "per_area", "also_allowed"]
    assert cfg["root_allowed"] is not cfg["prune_paths"]                       # each default is its own list


def test_a_rule_that_is_on_keeps_what_the_file_gives(check: ModuleType, tmp_path: Path):
    given = all_on()
    cfg = check.load_rules(write(tmp_path / "rules.json", given))
    assert cfg["temp"] == given["temp"] and cfg["scripts"] == given["scripts"] and cfg["about"] == given["about"]
    assert cfg["fix"] == {} and cfg["fix_footer"] == DEFAULT_FOOTER


def test_the_fix_messages_and_footer_change_only_when_the_whole_file_is_good(check: ModuleType, tmp_path: Path):
    p = tmp_path / "rules.json"
    default_skills = check.FIX["skills"]
    check.load_rules(write(p, all_off(fix={"root": "Own root fix."}, fix_footer="Own footer.")))
    assert check.FIX["root"] == "Own root fix." and check.footer == "Own footer."
    for broken in (all_off(fix={"skills": "S", "rooot": "x"}, fix_footer="F2"),
                   all_off(fix={"skills": "S"}, fix_footer="F2", root_allowed="x"),
                   {"modes": {}, "fix": {"skills": "S"}, "fix_footer": "F2"}):
        error_of(check, write(p, broken))
        assert check.FIX["root"] == "Own root fix." and check.FIX["skills"] == default_skills, broken
        assert check.footer == "Own footer.", broken
    check.load_rules(write(p, all_off(fix={"skills": "S"})))
    assert check.FIX["root"] == "Own root fix." and check.FIX["skills"] == "S"    # added to, not replaced
    assert check.footer == DEFAULT_FOOTER                                         # the default, not the last file's


# ── added on pick-up (2026-12-21): a rule in report mode is on; a section of the wrong type, its rule off ─────────────

def test_a_rule_in_report_mode_needs_its_settings_like_one_that_enforces(check: ModuleType, tmp_path: Path):
    p = tmp_path / "rules.json"
    cfg = all_off()
    cfg["modes"]["root"] = "report"
    assert str(error_of(check, write(p, cfg))) == f"the rules file {p} needs 'root_allowed' (list)"
    cfg["modes"]["root"] = "off"
    assert check.load_rules(write(p, cfg))["root_allowed"] == []


def test_a_section_of_the_wrong_type_is_named_by_its_first_setting_even_with_its_rules_off(check: ModuleType,
                                                                                            tmp_path: Path):
    p = tmp_path / "rules.json"
    for section, value, named in (("skills", "x", "skills.allow' (list)"), ("skills", [], "skills.allow' (list)"),
                                  ("temp", True, "temp.folder' (str)"), ("scripts", 3, "scripts.ext' (list)")):
        assert str(error_of(check, write(p, all_off(**{section: value})))) == f"the rules file {p} needs '{named}", \
            section
