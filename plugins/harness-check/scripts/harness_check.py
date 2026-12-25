"""harness_check.py: keep what a project loads into every Claude Code session small (Mike, 2026-12-09).

Some files are read by EVERY session in a project, on every turn: each agent's `description:`, every CLAUDE.md, and
the memory index. They grow a line at a time and nobody notices. This check gives each of them a limit.

What it checks, for the project at --root:

  1. AGENT DESCRIPTIONS (fails). Every agent file needs a `description:` of at most `agent_description_max_chars`
     characters (default 200). An agent file is any .md under a `.claude/agents/` folder, or a plugin agent: an .md
     directly inside an `agents/` folder whose parent folder holds `.claude-plugin/plugin.json`. A description says
     two things only: what the agent produces, and when to use it. Everything else belongs in the agent's BODY,
     below the frontmatter: the body is the agent's own instructions and loads only when that agent runs. An agent
     never reads its own description (tested 2026-12-09), so nothing the agent must obey may live only there.
  2. CLAUDE.md SIZE (fails). Every CLAUDE.md in the project is at most `claude_md_max_chars` characters (default
     40,000: past that, Claude Code cuts the file off when it loads part-way through a session) and at most
     `claude_md_max_lines` lines (default 200, the docs' target).
  3. MEMORY INDEX SIZE (warns, never fails). The project's MEMORY.md lives outside the repo, under
     ~/.claude/projects/. Over `memory_index_warn_chars` characters (default 10,000) prints one WARN line.

The limits are per project: `.claude/harness-check.json` in the project, every key optional, `null` switches a
limit off, keys that start with "_" are notes:

    {
      "agent_description_max_chars": 200,
      "claude_md_max_chars": 40000,
      "claude_md_max_lines": 200,
      "memory_index_warn_chars": 10000
    }

Usage:
  python harness_check.py                      check the project the current folder is in
  python harness_check.py --root <project>     check that project
  python harness_check.py [--root R] a.md b.md check only these files (the hook does this; other files are skipped)
  python harness_check.py --quiet-pass ...     print nothing when everything passes

Prints one machine line: HARNESS-CHECK PASS|FAIL. Exit 0 on pass, 1 on fail, 2 on a bad limits file.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import re
import subprocess
import sys
from pathlib import Path

DEFAULTS = {
    "agent_description_max_chars": 200,
    "claude_md_max_chars": 40000,
    "claude_md_max_lines": 200,
    "memory_index_warn_chars": 10000,
}
LIMITS_FILE = ".claude/harness-check.json"
SKIP_PARTS = {".git", "node_modules", ".venv", "__pycache__"}


class BadLimits(ValueError):
    """The project's limits file cannot be used. Never guessed around: a typo in a key would silently switch a
    limit back to its default."""


def find_root(start: Path) -> Path:
    """The project a path belongs to: the nearest folder at or above it that holds `.git` (a clone or a worktree),
    else the nearest that holds the limits file, else the folder that holds the `.claude` folder the path is in,
    else the starting folder. The last two cover a project that is not a git repo."""
    start = start.resolve()
    here = start if start.is_dir() else start.parent
    for d in (here, *here.parents):
        if (d / ".git").exists():
            return d
    for d in (here, *here.parents):
        if (d / LIMITS_FILE).is_file():
            return d
    for d in (here, *here.parents):
        if d.name == ".claude":
            return d.parent
    return here


def load_limits(root: Path) -> dict[str, int | None]:
    limits: dict[str, int | None] = dict(DEFAULTS)
    f = root / LIMITS_FILE
    if not f.is_file():
        return limits
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except UnicodeDecodeError as e:
        raise BadLimits(f"{f}: not valid UTF-8 ({e})")
    except (OSError, json.JSONDecodeError) as e:
        raise BadLimits(f"{f}: not valid JSON ({e})")
    if not isinstance(data, dict):
        raise BadLimits(f"{f}: must be a JSON object")
    for key, value in data.items():
        if key.startswith("_"):
            continue
        if key not in DEFAULTS:
            raise BadLimits(f"{f}: unknown key \"{key}\". Known keys: {', '.join(DEFAULTS)}.")
        if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value <= 0):
            raise BadLimits(f"{f}: \"{key}\" must be a whole number above 0, or null to switch the limit off.")
        limits[key] = value
    return limits


def is_agent_file(path: str) -> bool:
    """`path` uses forward slashes; relative to the project or absolute, the answer is the same. Two kinds: any .md
    under a `.claude/agents/` folder (any depth), and a plugin agent: an .md directly inside an `agents/` folder
    whose parent folder holds `.claude-plugin/plugin.json` (the one rule that looks at the filesystem)."""
    if not path.endswith(".md"):
        return False
    if "/.claude/agents/" in "/" + path:
        return True
    folder = Path(path).parent
    if folder.name != "agents":
        return False
    try:
        return (folder.parent / ".claude-plugin" / "plugin.json").is_file()
    except OSError:
        return False


def is_claude_md(path: str) -> bool:
    return path.rsplit("/", 1)[-1] == "CLAUDE.md"


def project_files(root: Path) -> list[str]:
    """Repo-relative paths (forward slashes) of every .md file the project owns: what git tracks or would add, so
    ignored folders and other worktrees stay out. Outside a git repo: every .md file under the folder."""
    try:
        out = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "--", "*.md"], cwd=root,
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
        if out.returncode == 0:
            return [line for line in out.stdout.splitlines() if not line.startswith(".claude/worktrees/")]
    except OSError:
        pass
    return [p.relative_to(root).as_posix() for p in root.rglob("*.md") if not SKIP_PARTS & set(p.parts)]


def description_of(path: Path) -> str | None:
    """The description as a session sees it: one line, folded. None when the file has no frontmatter or no
    description (Claude Code does not load such a file as an agent)."""
    text = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    fm = re.match(r"---\n(.*?)\n---(\n|$)", text, re.S)
    if not fm:
        return None
    block = re.search(r"^description:(.*?)(?=^[A-Za-z_][\w-]*:|\Z)", fm.group(1), re.S | re.M)
    if not block:
        return None
    value = block.group(1).strip()
    value = re.sub(r"^[>|][+-]?\s*", "", value)          # a folded (>) or literal (|) block marker
    value = " ".join(part.strip() for part in value.splitlines() if part.strip())
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    return value or None


def check_agent(path: Path, shown: str, limit: int | None) -> list[str]:
    if limit is None:
        return []
    desc = description_of(path)
    if desc is None:
        return [f"{shown}: no `description:` in the frontmatter. Add one, at most {limit} characters."]
    if len(desc) > limit:
        return [f"{shown}: description is {len(desc)} characters, the limit is {limit}. Keep what the agent produces "
                f"and when to use it; move the rest into the agent's body (below the frontmatter)."]
    return []


def check_claude_md(path: Path, shown: str, limits: dict[str, int | None]) -> list[str]:
    text = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    problems = []
    max_chars, max_lines = limits["claude_md_max_chars"], limits["claude_md_max_lines"]
    fix = ("Move detail into the doc or skill that owns it and leave a pointer, or turn the rule into a check "
           f"(a lint, a test, a hook). The limit is in {LIMITS_FILE}.")
    if max_chars is not None and len(text) > max_chars:
        problems.append(f"{shown}: {len(text):,} characters, the limit is {max_chars:,}. {fix}")
    lines = len(text.splitlines())
    if max_lines is not None and lines > max_lines:
        problems.append(f"{shown}: {lines} lines, the limit is {max_lines}. {fix}")
    return problems


def memory_index(root: Path) -> Path | None:
    """The project's MEMORY.md under ~/.claude/projects/. Claude Code names the folder after the project path with
    every character that is not a letter or a digit turned into a dash."""
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(root.resolve()))
    projects = Path.home() / ".claude" / "projects"
    if not projects.is_dir():
        return None
    for d in projects.iterdir():
        if d.name.lower() == slug.lower() and (d / "memory" / "MEMORY.md").is_file():
            return d / "memory" / "MEMORY.md"
    return None


def _named_rels(root: Path, only: list[Path]) -> list[str]:
    """The named files as they are shown: relative to `root` (forward slashes), or their full path when outside it."""
    rels: list[str] = []
    for p in only:
        p = p.resolve()
        try:
            rels.append(p.relative_to(root).as_posix())
        except ValueError:
            rels.append(p.as_posix())
    return rels


def _check_files(root: Path, rels: list[str], limits: dict[str, int | None]) -> tuple[list[str], int]:
    """(problems, files checked) for the agent files and CLAUDE.md files among `rels`, in sorted order, each once.
    A path that is not a file, or is neither kind, is skipped."""
    problems: list[str] = []
    checked = 0
    for rel in sorted(set(rels)):
        path = Path(rel) if Path(rel).is_absolute() else root / rel
        if not path.is_file():
            continue
        # What kind of file it is comes from its FULL path: a root that sits inside `.claude/` (a wrong --root, or
        # a project found by a fallback) must not hide that a file is an agent definition.
        full = path.resolve().as_posix()
        if is_agent_file(full):
            checked += 1
            problems += check_agent(path, rel, limits["agent_description_max_chars"])
        elif is_claude_md(full):
            checked += 1
            problems += check_claude_md(path, rel, limits)
    return problems, checked


def _memory_warnings(root: Path, warn_at: int | None) -> list[str]:
    """One WARN line when the project's memory index is over `warn_at` characters; none when `warn_at` is None (the
    limit is off) or there is no memory index."""
    if warn_at is None:
        return []
    index = memory_index(root)
    if index is None:
        return []
    size = len(index.read_text(encoding="utf-8", errors="replace"))
    if size > warn_at:
        return [f"WARN memory index is {size:,} characters (warns over {warn_at:,}): {index}. It "
                "loads into every session of this project. Review the notes it points at."]
    return []


def run(root: Path, only: list[Path] | None = None) -> tuple[list[str], list[str], int]:
    """(problems, warnings, files checked). `only` = check just these files (those that are an agent file or a
    CLAUDE.md; anything else is skipped) and leave the memory index alone."""
    limits = load_limits(root)
    rels = project_files(root) if only is None else _named_rels(root, only)
    problems, checked = _check_files(root, rels, limits)
    warnings = _memory_warnings(root, limits["memory_index_warn_chars"]) if only is None else []
    return problems, warnings, checked


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Check the size of what a project loads into every session.")
    ap.add_argument("--root", help="the project folder (default: the project the current folder is in)")
    ap.add_argument("--quiet-pass", action="store_true", help="print nothing when everything passes")
    ap.add_argument("paths", nargs="*", help="check only these files")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            with contextlib.suppress(AttributeError, ValueError):
                stream.reconfigure(encoding="utf-8", errors="replace")
    only = [Path(p) for p in args.paths] or None
    root = Path(args.root).resolve() if args.root else find_root(only[0] if only else Path.cwd())
    try:
        problems, warnings, checked = run(root, only)
    except BadLimits as e:
        print(f"HARNESS-CHECK FAIL bad limits file: {e}")
        return 2
    for w in warnings:
        print(w)
    if problems:
        for p in problems:
            print(p)
        print(f"HARNESS-CHECK FAIL {len(problems)} problem(s) in {checked} file(s) checked ({root})")
        return 1
    if not args.quiet_pass:
        print(f"HARNESS-CHECK PASS {checked} file(s) checked ({root})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
