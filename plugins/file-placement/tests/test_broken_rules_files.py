"""What the check does today with a rules file of the wrong shape, at each level it reads, pinned before its loose types
went (roadmap D6, order T19, 2026-12-25): the same words and exit code in all four modes, every setting of the wrong type
or null, and what is let through or ends in a traceback. The last two are pinned as they are, not as they should be.
test_load_rules.py has load_rules' other answers; how the tests work: test_check_file_placement.py's docstring."""

from __future__ import annotations

import json
from pathlib import Path
from types import ModuleType

import pytest

from file_placement_testkit import DEFAULT_FOOTER, put, run_apart, write_rules

EVERY_MODE = ((), ("--staged",), ("--paths", "a.txt"), ("--hook", "stop"))
MODES_WRONG = ("'modes' must give each of root, moved-out, path-bug, skills, area-top, log-place, temp-folder, library, "
               "orphan-script, dead-pointer exactly one of enforce / report / off")
NULL_SECTION = "'NoneType' object does not support item assignment"

# every setting the check reads: its name, the type the message gives it, and what it is when it is left out
SETTINGS: tuple[tuple[str, str, object], ...] = (
    ("root_allowed", "list", []), ("moved_out", "dict", {}), ("prune_paths", "list", []), ("fix", "dict", {}),
    ("fix_footer", "str", DEFAULT_FOOTER), ("skills.allow", "list", []), ("skills.artifact_ext", "list", []),
    ("skills.work_dirs", "list", []), ("areas.docs_and_config", "list", []), ("areas.list", "dict", {}),
    ("video_folders.globs", "list", []), ("logs.allowed", "list", []), ("temp.folder", "str", "tmp"),
    ("temp.per_area", "dict", {}), ("temp.names", "list", []), ("temp.also_allowed", "list", []),
    ("library.folders", "list", []), ("library.own_folders", "list", []), ("scripts.ext", "list", []),
    ("scripts.not_orphans", "list", []), ("scripts.entry_points", "list", []), ("scripts.history", "list", []),
    ("scripts.no_pointer_check", "list", []), ("scripts.pointer_ignore", "list", []),
    ("scripts.max_text_bytes", "int", 2_000_000), ("scripts.sibling_repos", "list", []),
)
OTHER_TYPE: dict[str, object] = {"list": {}, "dict": [], "str": 3, "int": "2"}   # empty ones too: empty isn't left out


def set_at(rules: Path, name: str, value: object, mode: str = "enforce") -> None:
    """The frozen rules, every rule in this mode, with one setting or section ("temp", "temp.names") set to value."""
    write_rules(rules)
    cfg = json.loads(rules.read_text(encoding="utf-8"))
    cfg["modes"] = {rule: mode for rule in cfg["modes"]}
    section, _, key = name.partition(".")
    if key:
        cfg[section][key] = value
    else:
        cfg[section] = value
    rules.write_text(json.dumps(cfg), encoding="utf-8")


def in_every_mode(repo: Path, rules: Path) -> list[tuple[int, str, str]]:
    return [run_apart("--root", str(repo), "--config", str(rules), *args, stdin="{}") for args in EVERY_MODE]


def stopped(said: str) -> list[tuple[int, str, str]]:
    """What every mode answers when the rules file stops the check: exit 2, and this on stderr."""
    said = f"FILE PLACEMENT: {said}"
    return [(2, "", f"{said}\n")] * 3 + [(2, "", f"{said}. The check can't run until that is fixed.\n")]


# ── a message, the same in every mode ───────────────────────────────────────────────────────────────────────────────

def test_a_file_that_gives_no_modes_says_so_in_every_mode(repo: Path, rules: Path):
    rules.write_text("", encoding="utf-8")
    assert in_every_mode(repo, rules) == stopped(
        f"the rules file can't be read: {rules.resolve()}: Expecting value: line 1 column 1 (char 0)")
    for text in ("[]", '["modes"]', "null", "{}", '{"modes": ["root", "skills"]}'):
        rules.write_text(text, encoding="utf-8")
        assert in_every_mode(repo, rules) == stopped(f"the rules file {rules.resolve()}: {MODES_WRONG}"), text


def test_a_setting_of_the_wrong_type_is_named_in_every_mode(repo: Path, rules: Path):
    for name, value, named in (("root_allowed", {}, "root_allowed' (list)"), ("skills", [], "skills.allow' (list)"),
                               ("temp", {}, "temp.names' (list)"), ("fix", ["root"], "fix' (dict)"),
                               ("fix_footer", 3, "fix_footer' (str)"),
                               ("scripts.max_text_bytes", True, "scripts.max_text_bytes' (int)")):
        set_at(rules, name, value)
        assert in_every_mode(repo, rules) == stopped(f"the rules file {rules.resolve()} needs '{named}"), name


def test_a_fix_that_is_no_rule_or_no_text_is_named_in_every_mode(repo: Path, rules: Path):
    set_at(rules, "fix", {"skills": 3, "root": "fine", "rooot": "typo"})
    assert in_every_mode(repo, rules) == stopped(
        f"the rules file {rules.resolve()}: 'fix' takes a rule name and a message; not skills, rooot")


# ── each setting ─────────────────────────────────────────────────────────────────────────────────────────────────────

def test_every_setting_of_the_wrong_type_is_named_with_its_rule_on_or_off(check: ModuleType, rules: Path):
    for name, kind, _ in SETTINGS:
        for value in (False, OTHER_TYPE[kind]):
            for mode in ("enforce", "off"):
                set_at(rules, name, value, mode)
                with pytest.raises(check.RulesError) as caught:
                    check.load_rules(rules)
                assert str(caught.value) == f"the rules file {rules} needs '{name}' ({kind})", (name, value, mode)


def test_every_null_setting_gets_its_default_while_its_rule_is_off(check: ModuleType, rules: Path):
    for name, _, default in SETTINGS:
        set_at(rules, name, None, "off")
        cfg = check.load_rules(rules)
        section, _, key = name.partition(".")
        assert (cfg[section][key] if key else cfg[section]) == default, name


# ── a section that is null: a traceback, unless a rule that is on needs the section's first setting ──────────────────

def test_a_null_section_ends_in_a_traceback_in_every_mode(repo: Path, rules: Path):
    set_at(rules, "skills", None)
    for code, out, err in in_every_mode(repo, rules):
        assert (code, out) == (1, ""), err
        assert err.startswith("Traceback (most recent call last):\n") and err.endswith(f"\nTypeError: {NULL_SECTION}\n")


def test_a_null_section_is_named_only_when_its_first_setting_is_needed(check: ModuleType, rules: Path):
    named = {"areas": "areas.docs_and_config", "logs": "logs.allowed", "library": "library.folders",
             "scripts": "scripts.ext"}
    for section in ("skills", "areas", "video_folders", "logs", "temp", "library", "scripts"):
        set_at(rules, section, None, "off")
        with pytest.raises(TypeError) as crash:
            check.load_rules(rules)
        assert str(crash.value) == NULL_SECTION, section
        set_at(rules, section, None)
        with pytest.raises(check.RulesError if section in named else TypeError) as caught:
            check.load_rules(rules)
        assert str(caught.value) == (f"the rules file {rules} needs '{named[section]}' (list)" if section in named
                                     else NULL_SECTION), section


# ── what is inside a list or an object is not looked at when the file is read ────────────────────────────────────────

def test_an_entry_of_another_type_is_let_through(repo: Path, rules: Path):
    set_at(rules, "moved_out", {"playbooks/zz_gone": 3})
    put(repo, "playbooks/zz_gone/x.md")
    code, out, err = run_apart("--root", str(repo), "--config", str(rules))
    assert (code, err) == (1, "") and out.startswith("1 item(s) out of place:\n  - playbooks/zz_gone  (3)\n"), out + err
    set_at(rules, "root_allowed", [3, None])
    code, out, err = run_apart("--root", str(repo), "--config", str(rules), "--paths", "CLAUDE.md")
    assert (code, err) == (1, "") and "\n  - CLAUDE.md  (not allowed in the repo root)\n" in out, out + err


def test_a_glob_that_is_no_text_ends_in_a_traceback_and_the_stop_hook_says_nothing(repo: Path, rules: Path):
    set_at(rules, "prune_paths", [3])
    *others, hook = in_every_mode(repo, rules)
    for code, out, err in others:
        assert (code, out) == (1, ""), err
        assert err.endswith("\nAttributeError: 'int' object has no attribute 'startswith'\n"), err
    assert hook == (0, "", "")
