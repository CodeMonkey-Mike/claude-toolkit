"""Tests for the hook as Claude Code runs it (scripts/blast_radius.py, JSON on stdin): the three sizes for a kitchen
caller and for anyone else, the answer's shape, which repo's rules apply, and every way it fails open.

Run:  python -m pytest -q -p no:cacheprovider plugins/blast-radius/tests
"""
from __future__ import annotations

import importlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
HOOK = SCRIPTS / "blast_radius.py"
sys.path.insert(0, str(SCRIPTS))
br = importlib.import_module("blast_radius")

RULES: list[dict[str, Any]] = [
    {"name": "no-force-push", "size": "deny", "why": "History others built on would be lost.", "builtin": "force-push"},
    {"name": "secrets", "size": "ask", "why": "It holds the keys.", "paths": [".env"], "on": "any"},
    {"name": "kitchen-no-stash", "size": "kitchen", "why": "The stash is shared.", "builtin": "discard-work"},
]


def run_hook(data: object, cwd: Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    raw = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)  # raw UTF-8, as Claude Code sends
    return subprocess.run([sys.executable, str(HOOK)], input=raw, capture_output=True, text=True, encoding="utf-8",
                          cwd=cwd, env={**os.environ, **(env or {})}, timeout=60)


def repo_with(root: Path, config: object | None, git_file: bool = False) -> Path:
    """A stand-in repo (a `.git` folder, or a `.git` file as a worktree has) with `config` as its rules file."""
    (root / ".claude").mkdir(parents=True)
    if git_file:
        (root / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")
    else:
        (root / ".git").mkdir()
    if config is not None:
        text = config if isinstance(config, str) else json.dumps(config)
        (root / ".claude" / "blast-radius.json").write_text(text, encoding="utf-8")
    return root


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return repo_with(tmp_path / "repo", {"default_branch": "master", "rules": RULES})


def bash_call(command: str, cwd: Path, agent: str | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                            "tool_input": {"command": command}, "cwd": str(cwd), "permission_mode": "bypassPermissions"}
    if agent:
        data["agent_type"] = agent
    return data


def decision(r: subprocess.CompletedProcess[str]) -> tuple[str, str]:
    assert r.returncode == 0, r.stderr
    if not r.stdout.strip():
        return "", ""
    out = json.loads(r.stdout)["hookSpecificOutput"]
    assert out["hookEventName"] == "PreToolUse"
    return out["permissionDecision"], out["permissionDecisionReason"]


# ---------------------------------------------------------------- the three sizes, for both callers


@pytest.mark.parametrize("agent", [None, "probe", "cook", "kitchen:taster"])
def test_deny_is_refused_for_every_caller_and_names_the_rule(repo: Path, agent: str | None) -> None:
    got, reason = decision(run_hook(bash_call("git push --force origin kitchen/x", repo, agent), repo))
    assert got == "deny"
    assert 'rule "no-force-push"' in reason and "History others built on would be lost." in reason


@pytest.mark.parametrize("agent", [None, "probe", "chef", "kitchen:cook"])
def test_ask_asks_every_caller(repo: Path, agent: str | None) -> None:
    got, reason = decision(run_hook(bash_call("cat .env", repo, agent), repo))
    assert got == "ask"
    assert 'rule "secrets"' in reason and "It holds the keys." in reason


@pytest.mark.parametrize("agent", ["chef", "cook", "taster", "kitchen:chef", "kitchen:cook", "kitchen:taster"])
def test_kitchen_is_refused_for_a_kitchen_agent(repo: Path, agent: str) -> None:
    got, reason = decision(run_hook(bash_call("git stash", repo, agent), repo))
    assert got == "deny"
    assert 'rule "kitchen-no-stash"' in reason and agent in reason


@pytest.mark.parametrize("agent", [None, "probe", "general-purpose", "kitchen:helper", "cooking"])
def test_kitchen_is_allowed_for_anyone_else(repo: Path, agent: str | None) -> None:
    r = run_hook(bash_call("git stash", repo, agent), repo)
    assert decision(r) == ("", "") and r.stderr == ""


def test_no_match_prints_nothing_and_never_answers_allow(repo: Path) -> None:
    r = run_hook(bash_call("git status && git push -u origin kitchen/x", repo, "cook"), repo)
    assert r.returncode == 0 and r.stdout == "" and r.stderr == ""


def test_a_command_split_over_two_lines_is_read_as_one(repo: Path) -> None:
    got, reason = decision(run_hook(bash_call("cd sub && \\\n  git push --force origin kitchen/x", repo, "cook"), repo))
    assert got == "deny" and 'rule "no-force-push"' in reason


def test_the_strongest_size_wins_when_several_rules_match(repo: Path) -> None:
    got, reason = decision(run_hook(bash_call("cat .env && git push -f", repo), repo))
    assert got == "deny" and 'rule "no-force-push"' in reason


def test_a_path_with_letters_beyond_ascii_is_read_as_claude_code_sends_it(tmp_path: Path) -> None:
    rule = {"name": "café-notes", "size": "deny", "why": "Gardé.", "paths": ["docs/café/**"], "on": "write"}
    root = repo_with(tmp_path / "accents", {"rules": [rule]})
    got, reason = decision(run_hook(bash_call("echo x > docs/café/menu.md", root), root))
    assert got == "deny" and 'rule "café-notes"' in reason and "Gardé." in reason


def test_the_file_tools_are_checked(repo: Path) -> None:
    data = {"tool_name": "Read", "tool_input": {"file_path": str(repo / ".env")}, "cwd": str(repo)}
    assert decision(run_hook(data, repo))[0] == "ask"


# ---------------------------------------------------------------- which repo's rules apply


def test_a_worktree_has_its_own_rules(tmp_path: Path) -> None:
    outer = repo_with(tmp_path / "outer", {"rules": RULES})
    inner = repo_with(outer / "inner", None, git_file=True)  # a worktree with no rules file: untouched
    assert decision(run_hook(bash_call("git push -f", outer), outer))[0] == "deny"
    assert decision(run_hook(bash_call("git push -f", inner), outer)) == ("", "")
    assert decision(run_hook(bash_call("git push -f", inner / "sub"), outer)) == ("", "")


def test_a_folder_inside_the_repo_uses_the_repo_rules(repo: Path) -> None:
    (repo / "sub").mkdir()
    assert decision(run_hook(bash_call("git push -f", repo / "sub"), repo))[0] == "deny"


def test_outside_any_repo_the_project_dir_rules_apply(tmp_path: Path, repo: Path) -> None:
    loose = tmp_path / "loose"
    loose.mkdir()
    r = run_hook(bash_call("git push -f", loose), loose, env={"CLAUDE_PROJECT_DIR": str(repo)})
    assert decision(r)[0] == "deny"


# ---------------------------------------------------------------- failing open


def test_a_repo_without_the_file_is_untouched(tmp_path: Path) -> None:
    root = repo_with(tmp_path / "plain", None)
    r = run_hook(bash_call("git push -f", root), root)
    assert r.returncode == 0 and r.stdout == "" and r.stderr == ""


def test_a_rules_file_saved_with_a_bom_still_blocks(tmp_path: Path) -> None:
    """Windows PowerShell 5.1's `Set-Content -Encoding UTF8` puts a byte order mark in front of the JSON."""
    root = repo_with(tmp_path / "bom", None)
    (root / ".claude" / "blast-radius.json").write_text(json.dumps({"rules": RULES}), encoding="utf-8-sig")
    r = run_hook(bash_call("git push -f", root), root)
    got, reason = decision(r)
    assert got == "deny" and 'rule "no-force-push"' in reason
    assert r.stderr == ""


@pytest.mark.parametrize("config", ["{not json", "", "[]", '{"rules": {}}', '{"rules": []}', '"rules"',
                                    '{"default_branch": 3, "rules": []}'])
def test_a_config_that_is_not_json_or_of_the_wrong_shape_lets_the_call_through(tmp_path: Path, config: str) -> None:
    root = repo_with(tmp_path / "bad", config)
    r = run_hook(bash_call("git push -f", root), root)
    assert r.returncode == 0 and r.stdout == ""
    if config != '{"rules": []}':
        assert len(r.stderr.strip().splitlines()) == 1 and r.stderr.startswith("blast-radius: ")


def test_a_bad_rule_is_skipped_and_the_good_ones_still_apply(tmp_path: Path) -> None:
    bad = [{"name": "typo", "size": "huge", "why": "x", "builtin": "force-push"},
           {"name": "no-kind", "size": "deny", "why": "x"},
           {"name": "unknown", "size": "deny", "why": "x", "builtin": "push-sideways"},
           {"name": "no-default", "size": "deny", "why": "x", "builtin": "push-to-default-branch"},
           {"name": "bad-on", "size": "deny", "why": "x", "paths": ["a"], "on": "sometimes"},
           "not a rule"]
    root = repo_with(tmp_path / "mixed", {"rules": [*bad, RULES[0]]})
    r = run_hook(bash_call("git push -f", root), root)
    assert decision(r)[0] == "deny"
    assert len(r.stderr.strip().splitlines()) == 1
    assert all(name in r.stderr for name in ("typo", "no-kind", "unknown", "no-default", "bad-on", "rule 6"))


@pytest.mark.parametrize("raw", ["", "not json", "[]", "{}", '{"hook_event_name": "Stop"}', '"text"'])
def test_input_that_is_not_a_tool_call_lets_it_through(repo: Path, raw: str) -> None:
    r = run_hook(raw, repo)
    assert r.returncode == 0 and r.stdout == ""


def test_an_error_inside_the_hook_lets_the_call_through(repo: Path, monkeypatch: pytest.MonkeyPatch,
                                                        capsys: pytest.CaptureFixture[str]) -> None:
    def broken(*_: object) -> None:
        raise RuntimeError("a bug in the hook")

    monkeypatch.setattr(br, "decide", broken)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(bash_call("git push -f", repo))))
    assert br.main() == 0
    out, err = capsys.readouterr()
    assert out == ""
    assert err.startswith("blast-radius: the hook itself failed (RuntimeError: a bug in the hook)")
    assert len(err.strip().splitlines()) == 1


def test_the_hook_itself_is_wired_as_claude_code_runs_it() -> None:
    hooks = json.loads((SCRIPTS.parent / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    [entry] = hooks
    assert set(entry["matcher"].split("|")) == {"Bash", "PowerShell", "Edit", "Write", "MultiEdit", "NotebookEdit",
                                                 "Read"}
    assert entry["hooks"][0]["command"] == 'python "${CLAUDE_PLUGIN_ROOT}/scripts/blast_radius.py"'
