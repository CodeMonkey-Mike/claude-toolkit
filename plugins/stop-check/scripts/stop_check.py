#!/usr/bin/env python
"""stop_check.py: the stop-check plugin's two hooks (roadmap K1, 2026-12-12).

    python stop_check.py record    PostToolUse on Edit|Write|MultiEdit|NotebookEdit: notes the file the agent edited
    python stop_check.py stop      Stop and SubagentStop: runs the repo's checks on the files this agent edited

Each hook reads Claude Code's JSON from stdin.

**record** appends the edited file's path to a small state file of its own, one per session and agent:
`<temp>/claude-stop-check/<session>__<agent>.txt`. Claude Code names the agent (`agent_id`) when a subagent made
the edit, such as a kitchen cook, and names none for the main session (checked in a real run, 2026-12-12). It never
blocks and never prints.

**stop** reads that agent's list and groups the files by their git repo (a worktree is a repo of its own). For each
repo with a `.claude/stop-check.json`, it runs every check whose globs match one of the files, from the repo's root.
- All pass, or the agent edited nothing: exit 0, and the list is cleared.
- A check fails: exit 2, and stderr (each failed check's command and the end of its output) goes back to the agent,
  which must fix it before it may finish. The list is kept, so the next try checks the same files again.
- The same stop has been blocked `max_blocks` times in a row (default 3): exit 0 with a warning for the person
  instead (`systemMessage`), so an agent that can't fix something never loops. The list is kept for the next turn.
A check that can't start (its program isn't installed) or runs too long counts as failed: it didn't pass.

The rules file, `.claude/stop-check.json`:

    {
      "checks": [
        {"name": "Ruff", "files": ["**/*.py"], "run": ["python", "-m", "ruff", "check", "--quiet", "{files}"]},
        {"name": "types", "files": ["src/**/*.ts", "src/**/*.tsx"], "run": ["npx", "tsc", "--noEmit"]}
      ],
      "max_blocks": 3,
      "timeout": 180
    }

- `files`: globs on the path from the repo's root, with `/`. `*` stays inside one folder, `**/` is any number of
  folders, `{a,b}` is either. `exclude` (optional) takes globs the same way.
- `run`: the command as a list. The item `"{files}"` becomes the matching files; without it the command runs once,
  on the whole repo. The first item is looked up on PATH (so on Windows `npx` is found through its .cmd launcher).
- `timeout` (seconds, per check) and `max_blocks` are optional.

Exit codes: 0 pass (or nothing to check), 2 a check failed. A broken hook never breaks a session: an unexpected error
exits 0 after printing it to stderr.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Required, TypedDict, TypeGuard

CONFIG = ".claude/stop-check.json"
DEFAULT_TIMEOUT_S = 180
DEFAULT_MAX_BLOCKS = 3
OUTPUT_TAIL = 3000  # characters of each failed check's output that go back to the agent
CHUNK = 100  # files per command line: Windows caps a command line at 32,767 characters
STALE_S = 7 * 24 * 3600  # state files older than this are deleted


class HookInput(TypedDict, total=False):
    """What Claude Code sends, by the fields read here. A value can be anything until the line that uses it looks."""
    session_id: object
    agent_id: object
    tool_input: object
    stop_hook_active: object


class Check(TypedDict, total=False):
    """An entry of `checks`, by the keys it may have."""
    name: object
    files: object
    exclude: object
    run: object
    timeout: object


class Config(TypedDict, total=False):
    """The rules file as load_config returns it: `checks` is there and is a list; nothing else has been looked at."""
    checks: Required[list[object]]  # as written: check_repo skips an entry that isn't an object
    timeout: object
    max_blocks: object


def is_hook_input(data: object) -> TypeGuard[HookInput]:
    return isinstance(data, dict)


def is_config(cfg: object) -> TypeGuard[Config]:
    return isinstance(cfg, dict) and isinstance(cfg.get("checks"), list)


def is_check(entry: object) -> TypeGuard[Check]:
    return isinstance(entry, dict)


# A value of the rules file as the type its use needs. One of another type raises the TypeError that Python itself
# raises for that use, and main shows its words.


def as_int(value: object) -> int:
    if isinstance(value, (str, int, float)):
        return int(value)  # a number written as text counts
    raise TypeError("int() argument must be a string, a bytes-like object or a real number, "
                    f"not '{type(value).__name__}'")


def as_texts(value: object) -> list[str]:
    if isinstance(value, Iterable):
        return [str(item) for item in value]
    raise TypeError(f"'{type(value).__name__}' object is not iterable")


def joined(value: object) -> str:
    """The items as written, with spaces between: one that isn't text raises too."""
    if isinstance(value, Iterable):
        return " ".join(value)
    raise TypeError("can only join an iterable")


def state_dir() -> Path:
    return Path(os.environ.get("STOP_CHECK_STATE_DIR") or Path(tempfile.gettempdir()) / "claude-stop-check")


def safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", name) or "_"


def state_files(data: HookInput) -> tuple[Path, Path]:
    stem = f"{safe(str(data.get('session_id') or 'nosession'))}__{safe(str(data.get('agent_id') or 'main'))}"
    d = state_dir()
    return d / f"{stem}.txt", d / f"{stem}.blocks"


def glob_regex(glob: str) -> re.Pattern[str]:
    out: list[str] = []
    i = 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif glob.startswith("**", i):
            out.append(".*")
            i += 2
        elif glob[i] == "*":
            out.append("[^/]*")
            i += 1
        elif glob[i] == "?":
            out.append("[^/]")
            i += 1
        elif glob[i] == "{" and "}" in glob[i:]:
            end = glob.index("}", i)
            out.append("(?:" + "|".join(re.escape(p) for p in glob[i + 1:end].split(",")) + ")")
            i = end + 1
        else:
            out.append(re.escape(glob[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def matches(rel: str, globs: list[str]) -> bool:
    return any(glob_regex(g).match(rel) for g in globs)


# ---------------------------------------------------------------- record


def record(data: HookInput) -> int:
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        return 0
    path: object = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not path:
        return 0
    edits, _ = state_files(data)
    edits.parent.mkdir(parents=True, exist_ok=True)
    with edits.open("a", encoding="utf-8") as f:
        f.write(str(path) + "\n")
    return 0


# ---------------------------------------------------------------- stop


@dataclass
class Failure:
    name: str
    root: Path
    command: str
    output: str


def git_root(path: Path) -> Path | None:
    try:
        p = subprocess.run(["git", "-C", str(path.parent), "rev-parse", "--show-toplevel"], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return Path(p.stdout.strip()).resolve() if p.returncode == 0 and p.stdout.strip() else None


def group_by_repo(paths: list[str]) -> dict[Path, list[str]]:
    """{repo root: [path from the root, with /]} for the edited files that still exist inside a git repo."""
    groups: dict[Path, list[str]] = {}
    roots: dict[Path, Path | None] = {}  # folder -> its repo, so git runs once per folder
    for raw in paths:
        p = Path(raw)
        if not p.is_file():
            continue  # deleted since, or never a file
        p = p.resolve()
        if p.parent not in roots:
            roots[p.parent] = git_root(p)
        root = roots[p.parent]
        if root is None:
            continue
        rel = p.relative_to(root).as_posix()
        groups.setdefault(root, [])
        if rel not in groups[root]:
            groups[root].append(rel)
    return groups


def load_config(root: Path) -> Config | None:
    f = root / CONFIG
    if not f.is_file():
        return None
    cfg: object = json.loads(f.read_text(encoding="utf-8"))
    if not is_config(cfg):
        raise ValueError('it needs a "checks" list')
    return cfg


def tail(text: str) -> str:
    text = text.strip()
    return text if len(text) <= OUTPUT_TAIL else "[...]\n" + text[-OUTPUT_TAIL:]


def commands(exe: str, run: list[str], files: list[str]) -> list[list[str]]:
    """The argv of each run: one per batch of CHUNK files where `run` has "{files}", else one with no files."""
    batches = [files[i:i + CHUNK] for i in range(0, len(files), CHUNK)] if "{files}" in run else [[]]
    return [[exe] + [x for a in run[1:] for x in (batch if a == "{files}" else [a])] for batch in batches]


def run_batches(name: str, root: Path, run: list[str], argvs: list[list[str]], timeout_s: int) -> Failure | None:
    """Runs every batch, even after one fails. The Failure shows the last batch's command, as `run` writes it."""
    outputs: list[str] = []
    failed = False
    shown = ""
    for argv in argvs:
        shown = " ".join([run[0]] + argv[1:])
        try:
            p = subprocess.run(argv, cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=timeout_s, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return Failure(name, root, shown, f"it ran longer than {timeout_s} s and was stopped, so it hasn't passed.")
        except OSError as e:
            return Failure(name, root, shown, f"couldn't start it: {e}")
        if p.returncode != 0:
            failed = True
            outputs.append((p.stdout or "") + (p.stderr or ""))
    return Failure(name, root, shown, tail("\n".join(outputs)) or "(no output)") if failed else None


def run_check(root: Path, check: Mapping[str, object], files: list[str], timeout_s: int) -> Failure | None:
    name = str(check.get("name") or joined(check.get("run") or []))
    run = as_texts(check.get("run") or [])
    if not run:
        return Failure(name, root, "", f'the check has no "run" command in {CONFIG}.')
    exe = shutil.which(run[0])
    if exe is None:
        return Failure(name, root, " ".join(run), f"couldn't start `{run[0]}`: it isn't on PATH. This check didn't "
                       "run, so it hasn't passed. Install it, or tell the person.")
    return run_batches(name, root, run, commands(exe, run, files), timeout_s)


def picked_files(check: Check, rels: list[str]) -> list[str]:
    """The files the check's `files` globs match and its `exclude` globs don't."""
    globs = as_texts(check.get("files") or [])
    excludes = as_texts(check.get("exclude") or [])
    return [r for r in rels if matches(r, globs) and not matches(r, excludes)]


def check_repo(root: Path, rels: list[str]) -> list[Failure]:
    try:
        cfg = load_config(root)
    except (ValueError, OSError) as e:
        return [Failure("stop-check rules", root, "", f"{CONFIG} can't be read ({e}). Fix the file.")]
    if cfg is None:
        return []
    failures: list[Failure] = []
    timeout_s = as_int(cfg.get("timeout") or DEFAULT_TIMEOUT_S)
    for check in cfg["checks"]:
        if not is_check(check):
            continue
        picked = picked_files(check, rels)
        if not picked:
            continue
        f = run_check(root, check, picked, as_int(check.get("timeout") or timeout_s))
        if f is not None:
            failures.append(f)
    return failures


def max_blocks(groups: dict[Path, list[str]]) -> int:
    for root in groups:
        try:
            cfg = load_config(root)
        except (ValueError, OSError):
            continue
        if cfg and cfg.get("max_blocks"):
            return as_int(cfg.get("max_blocks"))
    return DEFAULT_MAX_BLOCKS


def report(failures: list[Failure]) -> str:
    lines = [f"STOP CHECK: {len(failures)} check(s) failed on the files you edited. Fix the cause before you finish; "
             f"don't loosen the check. (The checks are listed in {CONFIG}.)"]
    for f in failures:
        lines.append("")
        lines.append(f"== {f.name} (in {f.root.name})" + (f"\n$ {f.command}" if f.command else ""))
        lines.append(f.output)
    return "\n".join(lines)


def clean_stale() -> None:
    cutoff = time.time() - STALE_S
    try:
        for f in state_dir().glob("*"):
            if f.stat().st_mtime < cutoff:
                f.unlink(missing_ok=True)
    except OSError:
        pass


def stop(data: HookInput) -> int:
    edits, blocks = state_files(data)
    if not data.get("stop_hook_active"):
        blocks.unlink(missing_ok=True)  # a fresh stop: the count of blocks in a row starts again
    if not edits.is_file():
        return 0
    clean_stale()
    paths = [line.strip() for line in edits.read_text(encoding="utf-8").splitlines() if line.strip()]
    groups = group_by_repo(list(dict.fromkeys(paths)))
    failures = [f for root, rels in groups.items() for f in check_repo(root, rels)]
    if not failures:
        edits.unlink(missing_ok=True)
        blocks.unlink(missing_ok=True)
        return 0
    count = (int(blocks.read_text() or 0) if blocks.is_file() else 0) + 1
    limit = max_blocks(groups)
    if count > limit:
        blocks.unlink(missing_ok=True)
        names = ", ".join(f"{f.name} ({f.root.name})" for f in failures)
        print(json.dumps({"systemMessage": f"stop-check: {names} still failed after {limit} tries, so the agent was "
                          "allowed to stop. Look at it before you merge anything."}))
        return 0
    blocks.write_text(str(count))
    print(report(failures), file=sys.stderr)
    return 2


def read_input(raw: str) -> HookInput:
    """The hook's input; none at all is an empty one. Anything but an object raises what reading a field of it does."""
    data: object = json.loads(raw) if raw.strip() else {}
    if not is_hook_input(data):
        raise AttributeError(f"'{type(data).__name__}' object has no attribute 'get'")
    return data


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):  # a file name the console can't encode must not crash the hook
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace", newline="\n")
    mode = argv[1] if len(argv) > 1 else ""
    if mode not in ("record", "stop"):
        print(__doc__, file=sys.stderr)
        return 0
    try:
        data = read_input(sys.stdin.read())
        return record(data) if mode == "record" else stop(data)
    except Exception as e:  # a broken hook must never break a session
        print(f"stop-check: the hook itself failed ({type(e).__name__}: {e}); nothing was checked.", file=sys.stderr)
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
