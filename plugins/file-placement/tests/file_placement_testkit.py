"""What the file-placement tests share: where the check and the frozen rules are, git and file helpers for the
stand-in repo, the rules file writer, and run, which runs the check on the stand-in as a command, the way
every caller does."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHECK = HERE.parent / "scripts" / "check_file_placement.py"
REAL_RULES = HERE / "fixtures" / "rules-social-media.json"   # a real repo's rules, frozen for these tests


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", *args], cwd=repo,
                   check=True, capture_output=True)


def put(repo: Path, rel: str, text: str = "x\n") -> Path:
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def write_rules(path: Path, modes: dict[str, str] | None = None, **scripts: list[str]) -> None:
    """The REAL rules file, with every rule set to enforce unless `modes` says otherwise."""
    cfg = json.loads(REAL_RULES.read_text(encoding="utf-8"))
    cfg["modes"] = {r: "enforce" for r in cfg["modes"]}
    cfg["modes"].update(modes or {})
    cfg["scripts"]["sibling_repos"] = []      # a stand-in has no repos beside it
    cfg["scripts"].update(scripts)
    path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def run(repo: Path, *args: str, stdin: str | None = None) -> tuple[int, str]:
    p = subprocess.run([sys.executable, str(CHECK), "--root", str(repo), "--config", str(repo.parent / "rules.json"),
                        *args], capture_output=True, text=True, encoding="utf-8", errors="replace", input=stdin)
    return p.returncode, p.stdout + p.stderr
