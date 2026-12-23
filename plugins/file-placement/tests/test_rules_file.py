"""The file-placement rules file: a missing or broken one fails loudly, a rule a repo switches off, the
repo's own fix messages; and the command line (an unknown argument, no --root, the starter rules file). How
the tests work: test_check_file_placement.py's docstring."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from file_placement_testkit import CHECK, HERE, git, put, run, write_rules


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
