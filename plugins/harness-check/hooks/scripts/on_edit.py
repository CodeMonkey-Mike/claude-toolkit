"""on_edit.py: the harness-check plugin's PostToolUse hook (Write and Edit).

Claude Code hands the tool call to this script as JSON on stdin. When the file just written is an agent definition
(any .md under a `.claude/agents/` folder) or a CLAUDE.md, it runs harness_check.py on that one file. On a failure
it prints what is wrong to stderr and exits 2, which shows the message to the session at once, so the fix happens
while the file is still open. In every other case it prints nothing and exits 0: a hook's output goes into the
context, so silence on success is the point.

It never blocks on its own trouble: bad input, a missing file or a broken limits file all exit 0, except that a
broken limits file is reported (exit 2) when the file being edited is one this hook checks.
"""

from __future__ import annotations

import io
import json
import os
import sys
from contextlib import redirect_stdout, suppress
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))


def _edited_file() -> Path | None:
    """The file the tool call on stdin names, or None when stdin is not a tool call that names one."""
    try:
        event = json.load(sys.stdin)
        file_path = (event.get("tool_input") or {}).get("file_path")
    except (json.JSONDecodeError, AttributeError, UnicodeDecodeError):
        return None
    if not file_path:
        return None
    return Path(file_path)


def _session_root(path: Path) -> Path | None:
    """The session's own project (CLAUDE_PROJECT_DIR) when `path` is inside it, else None."""
    project = os.environ.get("CLAUDE_PROJECT_DIR")
    if not project:
        return None
    try:
        path.resolve().relative_to(Path(project).resolve())
        return Path(project).resolve()
    except (ValueError, OSError):
        return None


def main() -> int:
    path = _edited_file()
    if path is None:
        return 0
    rel = path.as_posix()
    try:
        import harness_check as hc
    except ImportError:
        return 0
    if not (hc.is_agent_file(rel) or hc.is_claude_md(rel)) or not path.is_file():
        return 0
    # The session's own project when the file is inside it (that is where the limits file is), else the project
    # the file itself belongs to.
    root = _session_root(path)
    out = io.StringIO()
    with redirect_stdout(out):
        code = hc.main(["--root", str(root or hc.find_root(path)), "--quiet-pass", str(path)])
    if code == 0:
        return 0
    if isinstance(sys.stderr, io.TextIOWrapper):
        with suppress(AttributeError, ValueError):
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.write("harness-check (the file you just wrote is over a limit; fix it now):\n" + out.getvalue())
    return 2


if __name__ == "__main__":
    sys.exit(main())
