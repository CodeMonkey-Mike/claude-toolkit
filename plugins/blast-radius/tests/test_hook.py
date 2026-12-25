"""Tests for the hook as Claude Code runs it (scripts/blast_radius.py, JSON on stdin): the three sizes for a kitchen
caller and for anyone else, in each permission mode (an `ask` rule is refused with prompts off), the answer's shape,
which repo's rules apply, and every way it fails open.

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


PROMPTS_OFF = "bypassPermissions"  # what --dangerously-skip-permissions sends, as the kitchen runs its agents
# Every other permission_mode: `claude --help`'s choices for --permission-mode (Claude Code 2.1.346), `default`,
# no permission_mode key at all (None), and a value Claude Code may add later.
PROMPTS_ON = ["acceptEdits", "auto", "manual", "dontAsk", "plan", "default", None, "someNewMode"]
EVERY_MODE = [PROMPTS_OFF, *PROMPTS_ON]


def bash_call(command: str, cwd: Path, agent: str | None = None, mode: str | None = PROMPTS_OFF) -> dict[str, Any]:
    """A Bash call as Claude Code sends it; `mode` is its permission_mode, and None leaves the key out."""
    data: dict[str, Any] = {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                            "tool_input": {"command": command}, "cwd": str(cwd)}
    if mode is not None:
        data["permission_mode"] = mode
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
def test_ask_asks_every_caller_while_prompts_are_on(repo: Path, agent: str | None) -> None:
    got, reason = decision(run_hook(bash_call("cat .env", repo, agent, mode="default"), repo))
    assert got == "ask"
    assert 'rule "secrets"' in reason and "It holds the keys." in reason


@pytest.mark.parametrize("agent", [None, "probe", "chef", "kitchen:cook"])
def test_ask_is_refused_for_every_caller_while_prompts_are_off(repo: Path, agent: str | None) -> None:
    got, reason = decision(run_hook(bash_call("cat .env", repo, agent, mode=PROMPTS_OFF), repo))
    assert got == "deny"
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


@pytest.mark.parametrize("agent", ["Cook", "KITCHEN:Taster"])
def test_kitchen_is_refused_for_a_kitchen_agent_in_any_letter_case(repo: Path, agent: str) -> None:
    got, reason = decision(run_hook(bash_call("git stash", repo, agent), repo))
    assert got == "deny"
    assert 'rule "kitchen-no-stash"' in reason and f"this caller is {agent})" in reason


@pytest.mark.parametrize("agent", [None, 3, ["cook"], {"cook": "cook"}, "", "other:cook"])
def test_an_agent_type_that_names_no_kitchen_agent_breaks_nothing(repo: Path, agent: object) -> None:
    """null, a number or a list in `agent_type`: no kitchen caller, and the hook still answers (an error inside it
    would let the force push through with a warning)."""
    stash = run_hook({**bash_call("git stash", repo), "agent_type": agent}, repo)
    assert decision(stash) == ("", "") and stash.stderr == ""
    push = run_hook({**bash_call("git push -f", repo), "agent_type": agent}, repo)
    assert decision(push)[0] == "deny" and push.stderr == ""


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


# ---------------------------------------------------------------- the permission mode: ask with prompts off


@pytest.mark.parametrize("agent", [None, "cook"])
@pytest.mark.parametrize("mode", PROMPTS_ON)
def test_ask_stays_ask_in_every_other_mode(repo: Path, mode: str | None, agent: str | None) -> None:
    got, reason = decision(run_hook(bash_call("cat .env", repo, agent, mode), repo))
    assert got == "ask"
    assert reason.startswith('blast-radius rule "secrets" (ask: ') and "It holds the keys." in reason
    assert "prompts are off" not in reason


@pytest.mark.parametrize("agent", [None, "cook"])
def test_with_prompts_off_ask_is_refused_and_the_reason_says_why(repo: Path, agent: str | None) -> None:
    got, reason = decision(run_hook(bash_call("cat .env", repo, agent, PROMPTS_OFF), repo))
    assert got == "deny"
    assert reason.startswith('blast-radius rule "secrets" (')
    assert "ask-first rule" in reason and "nobody can be asked while permission prompts are off" in reason
    assert "Why: It holds the keys. It matched: .env" in reason


@pytest.mark.parametrize("tool", ["Edit", "Write", "Read"])
def test_with_prompts_off_a_file_tool_under_an_ask_rule_is_refused(repo: Path, tool: str) -> None:
    """Mike's finding (2026-12-13): an `ask` for an Edit of a file inside `.claude/` did not stop the call."""
    rule = {"name": "check-files", "size": "ask", "why": "They define the checks.",
            "paths": [".claude/blast-radius.json"], "on": "any"}
    root = repo_with(repo.parent / "rules", {"rules": [rule]})
    data = {"tool_name": tool, "tool_input": {"file_path": str(root / ".claude" / "blast-radius.json")},
            "cwd": str(root), "agent_type": "cook"}
    assert decision(run_hook(data, root))[0] == "ask"
    got, reason = decision(run_hook({**data, "permission_mode": PROMPTS_OFF}, root))
    assert got == "deny" and 'rule "check-files"' in reason and "prompts are off" in reason


@pytest.mark.parametrize("mode", EVERY_MODE)
def test_deny_and_kitchen_rules_answer_the_same_in_every_mode(repo: Path, mode: str | None) -> None:
    for command, agent, rule in (("git push --force origin kitchen/x", None, "no-force-push"),
                                 ("git push --force origin kitchen/x", "cook", "no-force-push"),
                                 ("git stash", "cook", "kitchen-no-stash")):
        got = decision(run_hook(bash_call(command, repo, agent, mode), repo))
        assert got[0] == "deny" and f'rule "{rule}"' in got[1] and "prompts are off" not in got[1]
        assert got == decision(run_hook(bash_call(command, repo, agent, mode=None), repo))
    assert decision(run_hook(bash_call("git stash", repo, None, mode), repo)) == ("", "")


def test_with_prompts_off_a_deny_rule_still_comes_before_an_ask_rule(repo: Path) -> None:
    for agent in (None, "cook"):
        got, reason = decision(run_hook(bash_call("cat .env && git push -f", repo, agent, PROMPTS_OFF), repo))
        assert got == "deny" and 'rule "no-force-push"' in reason and "secrets" not in reason
        assert "refused for every agent and session" in reason and "prompts are off" not in reason


@pytest.mark.parametrize("mode", EVERY_MODE)
def test_no_match_prints_nothing_in_every_mode(repo: Path, mode: str | None) -> None:
    r = run_hook(bash_call("git status && git push -u origin kitchen/x", repo, "cook", mode), repo)
    assert r.returncode == 0 and r.stdout == "" and r.stderr == ""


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
