"""Tests for what the hook (scripts/blast_radius.py) answers when its input or the rules file has the wrong shape: a
field or a key that is missing or of another type, JSON that isn't an object, no JSON, bytes that aren't UTF-8. Each
runs the hook as Claude Code does and compares the exit code, all of stdout and all of stderr, word for word: this hook
guards every repo, so a wrong field that lets a call through must go on saying so, and one that doesn't must go on
blocking.

Run:  python -m pytest -q -p no:cacheprovider plugins/blast-radius/tests/test_wrong_shapes.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / "scripts" / "blast_radius.py"
CONFIG = ".claude/blast-radius.json"
PUSH = "git push --force origin kitchen/x"
FORCE: dict[str, object] = {"name": "no-force-push", "size": "deny", "why": "History would be lost.",
                            "builtin": "force-push"}
RULES: list[object] = [
    FORCE,
    {"name": "secrets", "size": "ask", "why": "It holds the keys.", "paths": [".env"], "on": "any"},
    {"name": "no-stash", "size": "kitchen", "why": "The stash is shared.", "builtin": "discard-work"},
    # what a number or a true becomes when the hook reads it as text
    {"name": "odd-command", "size": "deny", "why": "Odd.", "commands": ["3", "true"]},
    {"name": "odd-path", "size": "deny", "why": "Odd.", "paths": ["3"]},
]
SILENT = (0, "", "")  # let through, with nothing said

Ran = tuple[int, str, str]  # exit code, stdout, stderr


def run_hook(raw: bytes, repo: Path) -> Ran:
    """The hook run in `repo`, with these bytes on stdin."""
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
    p = subprocess.run([sys.executable, str(HOOK)], input=raw, capture_output=True, cwd=repo, env=env, timeout=60)
    return p.returncode, p.stdout.decode("utf-8"), p.stderr.decode("utf-8")


def send(data: object, repo: Path) -> Ran:
    return run_hook(json.dumps(data).encode("utf-8"), repo)


def repo_with(root: Path, rules_file: bytes) -> Path:
    """A stand-in repo with these bytes as its rules file."""
    (root / ".git").mkdir(parents=True)
    (root / ".claude").mkdir()
    (root / CONFIG).write_bytes(rules_file)
    return root


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return repo_with(tmp_path / "repo", json.dumps({"default_branch": "master", "rules": RULES}).encode("utf-8"))


def answered(decision: str, reason: str, stderr: str = "") -> Ran:
    """What the hook prints for this decision, as Claude Code reads it."""
    return 0, json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                                 "permissionDecisionReason": reason}}) + "\n", stderr


def refused_push(command: str = PUSH, stderr: str = "") -> Ran:
    return answered("deny", 'blast-radius rule "no-force-push" (deny: refused for every agent and session). '
                            f"Why: History would be lost. It matched: {command}", stderr)


def refused_odd(name: str, matched: str) -> Ran:
    return answered("deny", f'blast-radius rule "{name}" (deny: refused for every agent and session). '
                            f"Why: Odd. It matched: {matched}")


ASKED = answered("ask", 'blast-radius rule "secrets" (ask: an ask-first rule, so Claude Code asks a person first). '
                        "Why: It holds the keys. It matched: .env")


# ---------------------------------------------------------------- the call: a field missing or of the wrong type


def test_a_call_of_the_right_shape_is_the_sample_the_others_change(repo: Path) -> None:
    call = {"tool_name": "Bash", "tool_input": {"command": PUSH}, "cwd": str(repo), "agent_type": "cook",
            "permission_mode": "default"}
    assert send(call, repo) == refused_push()
    assert send({**call, "tool_input": {"command": "git status"}}, repo) == SILENT


@pytest.mark.parametrize("name", [None, "", 0, False, [], {}, 3, True, ["Bash"], {"Bash": 1}])
def test_a_tool_name_that_names_no_tool_lets_the_call_through(repo: Path, name: object) -> None:
    assert send({"tool_name": name, "tool_input": {"command": PUSH}, "cwd": str(repo)}, repo) == SILENT


def test_without_a_tool_name_the_rules_file_is_not_even_read(tmp_path: Path) -> None:
    """A number as the name is a call, so the broken file is reported; no name, or an empty one, is no call."""
    broken = repo_with(tmp_path / "broken", b"[]")
    rest = {"tool_input": {"command": PUSH}, "cwd": str(broken)}
    assert send(rest, broken) == SILENT
    assert send({"tool_name": [], **rest}, broken) == SILENT
    assert send({"tool_name": 3, **rest}, broken) == (0, "", wrong_shape('it must be an object with a "rules" list'))


@pytest.mark.parametrize("tool", ["Bash", "Read"])
@pytest.mark.parametrize("given", [{}, {"tool_input": None}, {"tool_input": PUSH}, {"tool_input": ".env"},
                                   {"tool_input": [PUSH, ".env"]}, {"tool_input": 3}, {"tool_input": {}}])
def test_a_tool_input_that_is_missing_or_no_object_lets_the_call_through(repo: Path, tool: str,
                                                                          given: dict[str, object]) -> None:
    assert send({"tool_name": tool, "cwd": str(repo), **given}, repo) == SILENT


@pytest.mark.parametrize("command", [None, "", 0, [], [PUSH], {"command": PUSH}])
def test_a_command_that_is_no_text_runs_nothing(repo: Path, command: object) -> None:
    assert send({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(repo)}, repo) == SILENT


def test_a_number_or_a_true_as_the_command_is_read_as_its_text(repo: Path) -> None:
    for command, text in ((3, "3"), (True, "true")):  # a program's name is shown in lower case
        got = send({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(repo)}, repo)
        assert got == refused_odd("odd-command", text)


@pytest.mark.parametrize("path", [None, "", 0, [".env"], {".env": 1}])
def test_a_file_path_that_is_no_text_is_no_path_of_the_repo(repo: Path, path: object) -> None:
    assert send({"tool_name": "Read", "tool_input": {"file_path": path}, "cwd": str(repo)}, repo) == SILENT


def test_a_number_as_the_file_path_is_read_as_its_text(repo: Path) -> None:
    got = send({"tool_name": "Write", "tool_input": {"file_path": 3}, "cwd": str(repo)}, repo)
    assert got == refused_odd("odd-path", "3")


@pytest.mark.parametrize("path", [{}, {"file_path": None}, {"file_path": ""}, {"file_path": 0}, {"file_path": []}])
def test_without_a_file_path_the_notebook_path_counts(repo: Path, path: dict[str, object]) -> None:
    data = {"tool_name": "Read", "tool_input": {**path, "notebook_path": ".env"}, "cwd": str(repo)}
    assert send(data, repo) == ASKED


@pytest.mark.parametrize("given", [{}, {"cwd": None}, {"cwd": ""}, {"cwd": 0}, {"cwd": []}, {"cwd": {}}])
def test_without_a_cwd_the_hooks_own_folder_counts(repo: Path, given: dict[str, object]) -> None:
    assert send({"tool_name": "Bash", "tool_input": {"command": PUSH}, **given}, repo) == refused_push()
    assert send({"tool_name": "Read", "tool_input": {"file_path": ".env"}, **given}, repo) == ASKED


@pytest.mark.parametrize("cwd", [3, True, ["sub"], {"sub": 1}])
def test_a_cwd_that_is_no_text_is_a_folder_of_that_name(repo: Path, cwd: object) -> None:
    """The folder isn't there, so the repo above it counts, which is the hook's own; `.env` is then `3/.env`."""
    assert send({"tool_name": "Bash", "tool_input": {"command": PUSH}, "cwd": cwd}, repo) == refused_push()
    assert send({"tool_name": "Read", "tool_input": {"file_path": ".env"}, "cwd": cwd}, repo) == SILENT


@pytest.mark.parametrize("agent", [None, 0, 3, True, ["cook"], {"cook": 1}])
def test_an_agent_type_that_is_no_text_is_no_kitchen_agent(repo: Path, agent: object) -> None:
    call = {"tool_name": "Bash", "tool_input": {"command": "git stash"}, "cwd": str(repo)}
    assert send({**call, "agent_type": agent}, repo) == SILENT
    assert send({**call, "agent_type": "cook"}, repo) == answered(
        "deny", "blast-radius rule \"no-stash\" (kitchen: refused for the kitchen's agents, and this caller is cook). "
                "Why: The stash is shared. It matched: git stash")


@pytest.mark.parametrize("mode", [None, 3, True, ["bypassPermissions"], {"bypassPermissions": True}])
def test_a_permission_mode_that_is_no_text_leaves_ask_as_it_is(repo: Path, mode: object) -> None:
    call = {"tool_name": "Bash", "tool_input": {"command": "cat .env"}, "cwd": str(repo)}
    assert send({**call, "permission_mode": mode}, repo) == ASKED


# ---------------------------------------------------------------- the call: no object, no JSON, no UTF-8

NOT_JSON = "blast-radius: its input isn't JSON, so it isn't a tool call; the call was let through.\n"


@pytest.mark.parametrize("raw", [b"", b" \r\n", b"[]", b'[{"tool_name": "Bash"}]', b"3", b'"tool_name"', b"null",
                                 b"true", b"{}"])
def test_an_input_that_is_empty_or_no_object_is_let_through_in_silence(repo: Path, raw: bytes) -> None:
    assert run_hook(raw, repo) == SILENT


@pytest.mark.parametrize("raw", [b"{not json", b'{"tool_name": "Bash"', b"{} {}", b"\xef\xbb\xbf{}",
                                 b"\xff\xfe{\x00}\x00"])
def test_an_input_that_is_no_json_is_let_through_with_a_warning(repo: Path, raw: bytes) -> None:
    assert run_hook(raw, repo) == (0, "", NOT_JSON)


def test_an_input_nested_too_deep_to_read_is_let_through_as_a_failure_of_the_hook(repo: Path) -> None:
    assert run_hook(b"[" * 200_000, repo) == (
        0, "", "blast-radius: the hook itself failed (RecursionError: maximum recursion depth exceeded while decoding "
               "a JSON array from a unicode string); the call was let through, nothing was checked.\n")


def test_a_byte_that_is_not_utf8_inside_the_command_does_not_stop_the_answer(repo: Path) -> None:
    raw = json.dumps({"tool_name": "Bash", "tool_input": {"command": PUSH + "@"}, "cwd": str(repo)}).encode("utf-8")
    assert run_hook(raw.replace(b"@", b"\xff"), repo) == refused_push(PUSH + "\N{REPLACEMENT CHARACTER}")


# ---------------------------------------------------------------- the rules file as a whole


def wrong_shape(problem: str) -> str:
    return f"blast-radius: {CONFIG} is of the wrong shape ({problem}); nothing was checked\n"


def push_in(repo: Path) -> Ran:
    """The forced push, in a repo whose rules file is broken in some way."""
    return send({"tool_name": "Bash", "tool_input": {"command": PUSH}, "cwd": str(repo)}, repo)


@pytest.mark.parametrize(("rules_file", "problem"), [
    (b"", "Expecting value: line 1 column 1 (char 0)"),
    (b"rules", "Expecting value: line 1 column 1 (char 0)"),
    (b'{"rules": []} []', "Extra data: line 1 column 15 (char 14)"),
    (b'{"rules": "\xff"}', "'utf-8' codec can't decode byte 0xff in position 11: invalid start byte"),
])
def test_a_rules_file_that_cannot_be_read_lets_the_call_through(tmp_path: Path, rules_file: bytes,
                                                                problem: str) -> None:
    root = repo_with(tmp_path / "bad", rules_file)
    assert push_in(root) == (0, "", f"blast-radius: {root / CONFIG} can't be read ({problem}); the call was let "
                                    "through, nothing was checked.\n")


@pytest.mark.parametrize("config", [[], [FORCE], 3, "rules", None, True, {}, {"default_branch": "master"},
                                    {"rules": None}, {"rules": FORCE}, {"rules": "no-force-push"}, {"rules": 3}])
def test_a_rules_file_without_a_rules_list_lets_the_call_through(tmp_path: Path, config: object) -> None:
    root = repo_with(tmp_path / "bad", json.dumps(config).encode("utf-8"))
    assert push_in(root) == (0, "", wrong_shape('it must be an object with a "rules" list'))


@pytest.mark.parametrize("branch", [3, 0, False, [], ["master"], {}])
def test_a_default_branch_that_is_no_text_lets_the_call_through(tmp_path: Path, branch: object) -> None:
    root = repo_with(tmp_path / "bad", json.dumps({"default_branch": branch, "rules": [FORCE]}).encode("utf-8"))
    assert push_in(root) == (0, "", wrong_shape('"default_branch" must be text'))


@pytest.mark.parametrize("branch", [{}, {"default_branch": None}, {"default_branch": ""}])
def test_without_a_default_branch_only_the_rule_that_needs_it_is_skipped(tmp_path: Path,
                                                                         branch: dict[str, object]) -> None:
    config = {**branch, "rules": [but("builtin", "push-to-default-branch"), FORCE]}
    root = repo_with(tmp_path / "bad", json.dumps(config).encode("utf-8"))
    assert push_in(root) == refused_push(
        stderr=f'blast-radius: {CONFIG}: rule "r" needs "default_branch" at the top of the file (skipped)\n')


def test_a_bom_in_front_of_the_rules_file_changes_nothing(tmp_path: Path) -> None:
    root = repo_with(tmp_path / "bom", b"\xef\xbb\xbf" + json.dumps({"rules": [FORCE]}).encode("utf-8"))
    assert push_in(root) == refused_push()


# ---------------------------------------------------------------- one rule of the rules file

BASE: dict[str, object] = {"name": "r", "size": "deny", "why": "x"}  # with one kind, a rule of the right shape


def but(key: str, value: object, base: dict[str, object] = BASE) -> dict[str, object]:
    return {**base, key: value}


def without(key: str) -> dict[str, object]:
    return {k: v for k, v in STATUS.items() if k != key}


STATUS = but("commands", ["git status"])  # a rule of the right shape, which PUSH doesn't match
ONE_KIND = 'rule "r" needs exactly one of builtin, paths, runs, commands'
# each rule that is skipped, and what the hook says of it (<n>: the rule's place in the file)
BAD_RULES: list[tuple[object, str]] = [
    *[(rule, "rule <n> isn't an object") for rule in (None, 3, "no-force-push", [], [FORCE])],
    *[(rule, 'rule <n> needs "name" (text)')
      for rule in ({}, without("name"), *[but("name", v, STATUS) for v in (None, "", " ", 3, ["r"])])],
    *[(rule, 'rule "r" needs "size" (text)')
      for rule in (without("size"), *[but("size", v, STATUS) for v in (None, "", 3, ["deny"])])],
    *[(but("size", v, STATUS), 'rule "r": "size" must be deny, ask or kitchen') for v in ("huge", "DENY")],
    *[(rule, 'rule "r" needs "why" (text)')
      for rule in (without("why"), *[but("why", v, STATUS) for v in (None, " ", 3, ["x"])])],
    (BASE, ONE_KIND),
    (but("paths", ["a"], STATUS), ONE_KIND),
    (but("runs", None, STATUS), ONE_KIND),  # a key that is there counts, whatever it holds
    *[(but("builtin", v), f'rule "r": no builtin is named "{text}"')
      for v, text in (("force", "force"), ("", ""), (None, "None"), (3, "3"), (["force-push"], "['force-push']"))],
    *[(but(kind, v), f'rule "r": "{kind}" must be a list of globs')
      for kind in ("paths", "runs", "commands") for v in (None, "a", 3, {}, [], [3], ["a", None], [["a"]])],
    *[(but(key, v, STATUS), f'rule "r": "{key}" must be a list of globs')
      for key in ("except", "allow") for v in (None, "a", 3, {}, [3], ["a", None])],
    *[(but("on", v, STATUS), 'rule "r": "on" must be write or any') for v in (None, "", "read", 3, ["any"])],
]


def test_each_bad_rule_is_named_and_skipped_and_the_good_one_still_applies(tmp_path: Path) -> None:
    config = {"default_branch": "master", "rules": [*[rule for rule, _ in BAD_RULES], FORCE]}
    code, out, err = push_in(repo_with(tmp_path / "bad", json.dumps(config).encode("utf-8")))
    assert (code, out) == refused_push()[:2]
    assert err.startswith("blast-radius: ") and err.count("\n") == 1
    said = err.removeprefix("blast-radius: ").rstrip("\n").split("; ")
    assert said == [f"{CONFIG}: {problem.replace('<n>', str(n))} (skipped)"
                    for n, (_, problem) in enumerate(BAD_RULES, start=1)]


def test_what_a_rule_may_leave_out_or_leave_empty_is_no_problem(tmp_path: Path) -> None:
    fine = [STATUS, but("except", [], STATUS), but("allow", [], STATUS), but("on", "any", STATUS),
            but("note", 3, STATUS)]
    root = repo_with(tmp_path / "fine", json.dumps({"about": 3, "rules": [*fine, FORCE]}).encode("utf-8"))
    assert push_in(root) == refused_push()
