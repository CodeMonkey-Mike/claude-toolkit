"""The file-placement check's command line: the repo it checks (--root, else the repo the current folder is in), the
rules file it reads (--config, else the repo's own), and the arguments left for check_file_placement.py's main. Moved
out of it unchanged (roadmap D3, order T16)."""

from __future__ import annotations

import subprocess
from pathlib import Path

from placement_constants import RULES_FILE


def default_root() -> Path:
    """The repo the current folder is in (git's top level), else the current folder."""
    try:
        r = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, encoding="utf-8")
        if r.returncode == 0 and r.stdout.strip():
            return Path(r.stdout.strip()).resolve()
    except OSError:
        pass
    return Path.cwd().resolve()


def parse_args(argv: list[str]) -> tuple[Path, Path, list[str]]:
    args = [a.strip() for a in argv]  # a CRLF-checked-out hook passes a trailing CR on --staged
    root, rules_file, rest = None, None, []
    i = 0
    while i < len(args):
        if args[i] in ("--root", "--config"):
            if i + 1 >= len(args):
                raise ValueError(f"{args[i]} needs a value")
            value = Path(args[i + 1]).resolve()
            if args[i] == "--root":
                root = value
            else:
                rules_file = value
            i += 2
        else:
            rest.append(args[i])
            i += 1
    root = root or default_root()
    return root, rules_file or root / RULES_FILE, rest
