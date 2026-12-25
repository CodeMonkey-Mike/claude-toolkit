#!/usr/bin/env python
"""blast_radius.py: the blast-radius plugin's PreToolUse hook (roadmap K3, 2026-12-12).

Claude Code runs it before each Bash, PowerShell, Read, Edit, Write, MultiEdit and NotebookEdit call, with the call
as JSON on stdin. It reads the repo's `.claude/blast-radius.json` and answers:
- nothing (exit 0, no output) when no rule matches, so Claude Code's own permission checks go on as before;
- `deny` when a `deny` rule matches, or a `kitchen` rule and the caller is a kitchen agent (`agent_type` chef, cook
  or taster, with or without the `kitchen:` prefix);
- `ask` when an `ask` rule matches, so that in an interactive session Claude Code asks the person first; but `deny`
  when prompts are off (`permission_mode` `bypassPermissions`, which --dangerously-skip-permissions gives, as the
  kitchen runs), since nobody can be asked then: Claude Code 2.1.346 with prompts off ran an `ask`ed Edit of a file
  inside `.claude/` (see the README). Every other permission mode, and an input without one, keeps `ask`.
The answer is JSON on stdout (`permissionDecision`), and its reason names the rule and gives its `why`.

The repo: the nearest folder at or above the call's `cwd` that holds a `.git` entry (a worktree is a repo of its
own); CLAUDE_PROJECT_DIR when there is none. A repo without the file is never touched. Its rules apply, and a
relative glob in them covers every checkout of the repo: the call's own, the main checkout and each worktree
(checkouts.py). Every relative path is read from the call's own folder: a `cd` inside the command isn't followed.

A broken hook never breaks a session: input that isn't a tool call passes in silence, and a config that can't be
read, a config of the wrong shape, or an error inside the hook lets the call through with one warning line on
stderr. A single rule of the wrong shape is skipped (with the warning) and the others still apply.

The rules file, the shell reading and what isn't caught: plugins/blast-radius/README.md.
"""
from __future__ import annotations

import fnmatch
import functools
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypedDict, TypeGuard

from checkouts import checkouts
from git_checks import BUILTINS, GitContext, parse_git
from path_match import Place, matches, written_by
from shell_calls import calls, program, scripts_run
from shell_words import Simple

CONFIG = ".claude/blast-radius.json"
SIZES = ("deny", "kitchen", "ask")  # strongest first
KINDS = ("builtin", "paths", "runs", "commands")
KITCHEN_AGENTS = frozenset({"chef", "cook", "taster"})
WRITE_TOOLS = frozenset({"Edit", "Write", "MultiEdit", "NotebookEdit"})
SHELL_TOOLS = {"Bash": False, "PowerShell": True}  # tool: read as PowerShell?
SHOWN = 200  # characters of the matching command or path that the reason quotes
SIZE_TEXT = {
    "deny": "deny: refused for every agent and session",
    "kitchen": "kitchen: refused for the kitchen's agents, and this caller is {caller}",
    "ask": "ask: an ask-first rule, so Claude Code asks a person first",
}
PROMPTS_OFF = "bypassPermissions"  # the permission_mode --dangerously-skip-permissions gives: no prompt is shown
PROMPTS_OFF_TEXT = "ask: an ask-first rule, and nobody can be asked while permission prompts are off, so it is refused"


class HookInput(TypedDict, total=False):
    """What Claude Code sends, by the fields read here. A value can be anything until the line that uses it looks."""
    tool_name: object
    tool_input: object
    cwd: object
    agent_type: object
    permission_mode: object


class ToolInput(TypedDict, total=False):
    """A call's `tool_input`, by the fields read here."""
    command: object
    file_path: object
    notebook_path: object


@dataclass
class Rule:
    name: str
    size: str
    why: str
    kind: str
    builtin: str = ""
    globs: list[str] = field(default_factory=lambda: [])
    on: str = "write"
    excepts: list[str] = field(default_factory=lambda: [])
    allow: list[str] = field(default_factory=lambda: [])


@dataclass
class Answer:
    decision: str = ""  # "deny", "ask", or "" when no rule matched
    reason: str = ""
    warnings: list[str] = field(default_factory=lambda: [])


@dataclass
class Call:
    """What one tool call touches."""
    commands: list[Simple]  # Bash and PowerShell: every simple command that runs
    written: list[str]  # paths it writes
    removed: list[str]  # paths it deletes or moves away (a folder counts for every path in it)
    words: list[str]  # every word and path it names, for "on": "any"
    place: Place
    git: GitContext
    literal: bool = False  # its paths are a file tool's, read as they are (`$id.tsx`), not shell words


# ---------------------------------------------------------------- the rules file


def text_field(raw: dict[str, object], key: str, label: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{label} needs "{key}" (text)')
    return value


def text_list(raw: dict[str, object], key: str, label: str, required: bool = False) -> list[str]:
    value = raw.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value) or (required and not value):
        raise ValueError(f'{label}: "{key}" must be a list of globs')
    return [str(v) for v in value]


def parse_rule(raw: object, n: int, default_branch: str | None) -> Rule:
    if not isinstance(raw, dict):
        raise ValueError(f"rule {n} isn't an object")
    raw_rule: dict[str, object] = raw
    name = text_field(raw_rule, "name", f"rule {n}")
    label = f'rule "{name}"'
    size = text_field(raw_rule, "size", label)
    if size not in SIZES:
        raise ValueError(f'{label}: "size" must be deny, ask or kitchen')
    kinds = [k for k in KINDS if k in raw_rule]
    if len(kinds) != 1:
        raise ValueError(f"{label} needs exactly one of builtin, paths, runs, commands")
    rule = Rule(name, size, text_field(raw_rule, "why", label), kinds[0],
                excepts=text_list(raw_rule, "except", label), allow=text_list(raw_rule, "allow", label))
    if rule.kind == "builtin":
        rule.builtin = str(raw_rule["builtin"])
        if rule.builtin not in BUILTINS:
            raise ValueError(f'{label}: no builtin is named "{rule.builtin}"')
        if rule.builtin == "push-to-default-branch" and not default_branch:
            raise ValueError(f'{label} needs "default_branch" at the top of the file')
    else:
        rule.globs = text_list(raw_rule, rule.kind, label, required=True)
    rule.on = str(raw_rule.get("on", "write"))
    if rule.on not in ("write", "any"):
        raise ValueError(f'{label}: "on" must be write or any')
    return rule


def parse_config(raw: object) -> tuple[list[Rule], str | None, list[str]]:
    """(the rules that are well formed, the default branch, a problem for each rule that isn't)."""
    if not isinstance(raw, dict) or not isinstance(listed := raw.get("rules"), list):
        raise ValueError('it must be an object with a "rules" list')
    default_branch: object = raw.get("default_branch")
    if default_branch is not None and not isinstance(default_branch, str):
        raise ValueError('"default_branch" must be text')
    rules: list[Rule] = []
    problems: list[str] = []
    for n, item in enumerate(listed, start=1):
        try:
            rules.append(parse_rule(item, n, default_branch))
        except ValueError as e:
            problems.append(f"{e} (skipped)")
    return rules, default_branch, problems


# ---------------------------------------------------------------- the call


def is_hook_input(data: object) -> TypeGuard[HookInput]:
    return isinstance(data, dict)


def is_tool_input(value: object) -> TypeGuard[ToolInput]:
    return isinstance(value, dict)


def tool_input(data: HookInput) -> ToolInput:
    ti = data.get("tool_input")
    return ti if is_tool_input(ti) else {}


def read_call(data: HookInput, root: str, default_branch: str | None, roots: list[str]) -> Call:
    """What the call touches. `roots`: every checkout of the repo, which a relative glob covers."""
    tool = str(data.get("tool_name") or "")
    ti = tool_input(data)
    cwd = str(data.get("cwd") or root)
    call = Call([], [], [], [], Place.of(roots, cwd), GitContext(cwd, default_branch))
    path = str(ti.get("file_path") or ti.get("notebook_path") or "")
    call.literal = tool in WRITE_TOOLS or tool == "Read"
    if path and tool in WRITE_TOOLS:
        call.written.append(path)
    if path and call.literal:
        call.words.append(path)
    if tool in SHELL_TOOLS:
        add_commands(call, calls(str(ti.get("command") or ""), SHELL_TOOLS[tool]))
    return call


def add_commands(call: Call, commands: list[Simple]) -> None:
    call.commands = commands
    for s in commands:
        written, removed = written_by(s.argv, s.ps)
        call.written += s.writes + written
        call.removed += removed
        call.words += s.words + s.reads + s.writes + [w.split("=", 1)[1] for w in s.words if "=" in w]


def command_text(argv: list[str]) -> str:
    """One simple command, normalized: the program's bare name, and for git no options before the subcommand."""
    git = parse_git(argv)
    if git is not None:
        return " ".join(["git", git.sub, *git.args])
    return " ".join([program(argv[0]), *argv[1:]]) if argv else ""


@functools.cache
def command_glob(glob: str) -> re.Pattern[str]:
    return re.compile(fnmatch.translate(glob), re.IGNORECASE)


# ---------------------------------------------------------------- matching


def builtin_hit(rule: Rule, call: Call) -> str | None:
    check = BUILTINS[rule.builtin]
    for s in call.commands:
        git = parse_git(s.argv)
        if git is not None and check(git, call.git, rule.allow):
            return " ".join(s.argv)
    return None


def paths_hit(rule: Rule, call: Call) -> str | None:
    for path in call.removed:
        if matches(path, rule.globs, rule.excepts, call.place, folders=True):
            return path
    words = call.written + (call.words if rule.on == "any" else [])
    return next((w for w in words if matches(w, rule.globs, rule.excepts, call.place, False, call.literal)), None)


def runs_hit(rule: Rule, call: Call) -> str | None:
    for s in call.commands:
        for script in scripts_run(s.argv):
            if matches(script, rule.globs, rule.excepts, call.place, folders=False):
                return " ".join(s.argv)
    return None


def commands_hit(rule: Rule, call: Call) -> str | None:
    for s in call.commands:
        text = command_text(s.argv)
        if text and any(command_glob(g).match(text) for g in rule.globs):
            return text
    return None


HITS = {"builtin": builtin_hit, "paths": paths_hit, "runs": runs_hit, "commands": commands_hit}


def as_text(value: object) -> str:
    """A value of the call's JSON as text, whatever its type: null, or no value, is ""."""
    return str(value or "")


def kitchen_caller(agent_type: str) -> str:
    """The caller's agent name when it is one of the kitchen's (chef, cook, taster; `kitchen:cook` too), else ""."""
    return agent_type if agent_type.lower().removeprefix("kitchen:") in KITCHEN_AGENTS else ""


def decide(data: HookInput, raw_config: object, root: str, roots: list[str] | None = None) -> Answer:
    """The answer for one call, with the rules of the repo at `root`. `roots`: every checkout of the repo, which a
    relative glob covers (found from `root` on disk when not given; a root that isn't on disk has only itself)."""
    try:
        rules, default_branch, problems = parse_config(raw_config)
    except ValueError as e:
        return Answer(warnings=[f"{CONFIG} is of the wrong shape ({e}); nothing was checked"])
    answer = Answer(warnings=[f"{CONFIG}: {p}" for p in problems])
    call = read_call(data, root, default_branch, [root, *roots] if roots is not None else checkouts(root))
    caller = kitchen_caller(as_text(data.get("agent_type")))
    hits = [(r, what) for r in rules if (r.size != "kitchen" or caller) and (what := HITS[r.kind](r, call))]
    hits.sort(key=lambda h: SIZES.index(h[0].size))
    if hits:
        rule, what = hits[0]
        answer.decision = "ask" if rule.size == "ask" else "deny"
        text = SIZE_TEXT[rule.size].format(caller=caller)
        if rule.size == "ask" and data.get("permission_mode") == PROMPTS_OFF:
            answer.decision, text = "deny", PROMPTS_OFF_TEXT
        answer.reason = f'blast-radius rule "{rule.name}" ({text}). Why: {rule.why} It matched: {what[:SHOWN]}'
    return answer


# ---------------------------------------------------------------- the hook


def find_root(cwd: str) -> Path:
    """The nearest folder at or above `cwd` with a `.git` entry; else CLAUDE_PROJECT_DIR; else `cwd`."""
    start = Path(cwd) if cwd else Path.cwd()
    for folder in (start, *start.parents):
        if (folder / ".git").exists():
            return folder
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or start)


def warn(text: str) -> None:
    print(f"blast-radius: {text}", file=sys.stderr)


def answer_call(data: HookInput) -> None:
    root = find_root(str(data.get("cwd") or ""))
    config_file = root / CONFIG
    if not config_file.is_file():
        return
    try:
        raw_config = json.loads(config_file.read_text(encoding="utf-8-sig"))  # a BOM in front, as Windows writes it
    except (OSError, ValueError) as e:
        warn(f"{config_file} can't be read ({e}); the call was let through, nothing was checked.")
        return
    answer = decide(data, raw_config, str(root))
    if answer.warnings:
        warn("; ".join(answer.warnings))
    if answer.decision:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "permissionDecision": answer.decision,
                                                 "permissionDecisionReason": answer.reason}}))


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # a path the console can't encode must not crash the hook
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace", newline="\n")
    reconfigure_in = getattr(sys.stdin, "reconfigure", None)
    if reconfigure_in is not None:  # Claude Code sends UTF-8; Windows would read a pipe as cp1252
        reconfigure_in(encoding="utf-8", errors="replace")
    try:
        raw = sys.stdin.read()
        try:
            data: object = json.loads(raw) if raw.strip() else None
        except ValueError:
            warn("its input isn't JSON, so it isn't a tool call; the call was let through.")
            return 0
        if is_hook_input(data) and data.get("tool_name"):
            answer_call(data)
    except Exception as e:  # a broken hook must never break a session
        warn(f"the hook itself failed ({type(e).__name__}: {e}); the call was let through, nothing was checked.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
