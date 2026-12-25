#!/usr/bin/env python
"""check.py: the one check command for claude-toolkit (roadmap K1, 2026-12-11). Exit 0 = every check passed.

    python scripts/check.py              # every plugin's tests and the repo-wide checks, in parallel (about 3 minutes)
    python scripts/check.py --only kitchen   # only the items whose name contains "kitchen"
    python scripts/check.py --list       # what it would run, and how

What it runs:
- **Every plugin's tests:** `python -m pytest -q -p no:cacheprovider plugins/<name>/tests`, for each plugin with a
  tests/ folder. A new plugin's tests join by themselves.
- **The repo-wide checks** (CHECKS below): file placement, the full scan of this repo with its own rules file;
  harness-check over this repo: every agent's description (plugin agents included) and every CLAUDE.md; and the code
  checks of roadmap K4 (2026-12-12):
  - **Ruff** (`ruff.toml`): undefined names, unused imports and variables, pycodestyle's errors.
  - **Types:** basedpyright in strict mode for our own code (`pyrightconfig.json`). The errors that existed on
    2026-12-12 are recorded in `.claude/basedpyright-baseline.json`; only new ones fail. `Any` is refused in a script
    and allowed in tests (2026-12-25).
  - **Code limits** (`.claude/code-limits.json`): file length, and each function's length, branches and nesting. What
    was over a limit on 2026-12-12 is in `.claude/code-limits-baseline.json` at its size, and may not grow.
  Both baselines only shrink: never write either again to make a check pass.

What it needs beyond Python: `python -m pip install --user -r scripts/requirements-check.txt` (CI installs the same).

Left out on purpose:
- `plugins/chatgpt-image/scripts/test_chat_lifecycle.py`. It is an end-to-end test that drives the live ChatGPT
  account in the logged-in Chrome profile: it creates and deletes real chats, and an early run deleted seven real
  ones (its header). Only a person runs it, by hand, when no image job is running.

The kitchen's cooks and tasters run it (.claude/kitchen.md), and a session runs it before opening a pull request. It
never fixes anything and never loosens a check: a red line is reported, and whoever owns the change fixes the cause.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
TIMEOUT_S = 600

Item = tuple[str, list[str]]  # a check's name, and its command


def placement_args() -> list[str]:
    """On GitHub's runner the sibling repos (.claude/file-placement.json, scripts.sibling_repos) aren't there, so the
    dead-pointer rule, which also looks for a named script in them, would call every name of theirs dead. CI runs the
    scan with that one rule off; on this machine it runs in full (here, at commit and at the end of every turn)."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return []
    rules = json.loads((REPO_ROOT / ".claude" / "file-placement.json").read_text(encoding="utf-8"))
    rules["modes"]["dead-pointer"] = "off"
    copy = Path(tempfile.gettempdir()) / "file-placement-ci.json"
    copy.write_text(json.dumps(rules), encoding="utf-8")
    return ["--config", str(copy)]


# Repo-wide checks: (name, command). Each runs from the repo root and exits 0 when clean.
CHECKS = [
    ("file placement (full scan)", [PY, "plugins/file-placement/scripts/check_file_placement.py", *placement_args()]),
    ("harness-check (this repo)", [PY, "plugins/harness-check/scripts/harness_check.py", "--root", "."]),
    ("Ruff", [PY, "-m", "ruff", "check", "--no-cache", "--quiet", "."]),
    ("types (basedpyright, strict)", [PY, "-m", "basedpyright"]),
    ("code limits", [PY, "plugins/code-limits/scripts/code_limits.py"]),
]


def plugin_tests() -> list[Item]:
    """One pytest run per plugin that has a tests/ folder with test files in it."""
    items: list[Item] = []
    for tests in sorted((REPO_ROOT / "plugins").glob("*/tests")):
        if any(tests.glob("test_*.py")):
            rel = tests.relative_to(REPO_ROOT).as_posix()
            items.append((f"{tests.parent.name} tests", [PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", rel]))
    return items


def run_one(name: str, cmd: list[str]) -> tuple[str, int, float, str]:
    start = time.monotonic()
    try:
        done = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=TIMEOUT_S)
        code, out = done.returncode, (done.stdout + done.stderr)
    except subprocess.TimeoutExpired:
        code, out = 124, f"timed out after {TIMEOUT_S} s"
    return name, code, time.monotonic() - start, out


def last_line(out: str) -> str:
    lines = [line for line in out.strip().splitlines() if line.strip()]
    return lines[-1].strip() if lines else ""


def chosen(only: str | None) -> list[Item]:
    items = plugin_tests() + CHECKS
    return [item for item in items if only.lower() in item[0].lower()] if only else items


def print_list(items: list[Item]) -> None:
    for name, cmd in items:
        print(f"{name}: {' '.join(Path(c).name if c == PY else c for c in cmd)}")


def run_side_by_side(items: list[Item]) -> list[tuple[str, str]]:
    """Run them all at once and print a line for each as it ends. Returns the name and output of each that failed."""
    failed: list[tuple[str, str]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(items)) as pool:
        futures = [pool.submit(run_one, name, cmd) for name, cmd in items]
        for future in concurrent.futures.as_completed(futures):
            name, code, secs, out = future.result()
            print(f"{'PASS' if code == 0 else 'FAIL'}  {name}  ({secs:.0f} s)  {last_line(out)}", flush=True)
            if code != 0:
                failed.append((name, out))
    return failed


def main() -> int:
    ap = argparse.ArgumentParser(description="Run every check in claude-toolkit.")
    ap.add_argument("--only", help="run only the items whose name contains this text")
    ap.add_argument("--list", action="store_true", help="print what would run, and how, then stop")
    args = ap.parse_args()

    items = chosen(args.only)
    if not items:
        print("check: nothing to run")
        return 1
    if args.list:
        print_list(items)
        return 0

    start = time.monotonic()
    failed = run_side_by_side(items)
    for name, out in failed:
        tail = "\n".join(out.strip().splitlines()[-30:])
        print(f"\n---- {name} (last 30 lines) ----\n{tail}")
    total = len(items)
    print(f"\ncheck: {total - len(failed)} of {total} passed in {time.monotonic() - start:.0f} s")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
