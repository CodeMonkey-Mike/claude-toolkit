"""What the file-placement tests share: where the check and the frozen rules are, git and file helpers for the
stand-in repo, the rules file writer, and run, which runs the check on the stand-in as a command, the way
every caller does."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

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


# ── added for the split of 2026-12-20 (roadmap D3, order T16): which stream says what, and the check as a module ───

DEFAULT_FOOTER = (  # the note under the first four rules' findings when the rules file gives no "fix_footer"
    "Move each into the folder it belongs to. A 'Users...AppData...' folder is a Windows path that lost its\n"
    "backslashes: fix the command that made it, then delete the copy. If an item isn't yours (another session is\n"
    "mid-run), say so instead of moving it. Something that truly belongs where it is goes on an allowlist in\n"
    ".claude/file-placement.json."
)


def run_apart(*args: str, stdin: str | None = None, env: dict[str, str] | None = None,
              cwd: Path | None = None) -> tuple[int, str, str]:
    """The check with exactly these arguments (no --root or --config added): its exit code, stdout and stderr apart,
    since which stream a message goes to is part of what callers see."""
    p = subprocess.run([sys.executable, str(CHECK), *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", input=stdin, env=env, cwd=cwd)
    return p.returncode, p.stdout, p.stderr


def load_check() -> ModuleType:
    """The check loaded by path as a module, the way social-media's test of its own rules file calls load_rules."""
    spec = importlib.util.spec_from_file_location("check_file_placement", CHECK)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
