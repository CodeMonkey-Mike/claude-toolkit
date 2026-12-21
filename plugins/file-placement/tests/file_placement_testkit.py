"""What the file-placement tests share: where the check and the frozen rules are, git and file helpers for the
stand-in repo, the rules file writer, and run, which runs the check on the stand-in as a command, the way
every caller does."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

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


# ── added for the split of the orphan and pointer rules (2026-12-21, roadmap D3, order T16) ──────────────────────────

def part_of(check: ModuleType, name: str) -> Any:
    """A function or class of the check, by name: the script's own, or, once a split has moved it out of the script,
    the one a placement_* module beside the script defines."""
    if hasattr(check, name):
        return getattr(check, name)
    for module in list(sys.modules.values()):
        module_name = str(getattr(module, "__name__", ""))
        found = getattr(module, name, None)
        if module_name.startswith("placement_") and getattr(found, "__module__", None) == module_name:
            return found
    raise AttributeError(f"the check has no {name}")


def plant(repo: Path, files: dict[str, bytes], add: bool = True) -> None:
    """Write these files, byte for byte (no newline translation), and stage them unless add is False."""
    for rel, data in files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    if add and files:
        git(repo, "add", "-f", *files)


def trace_calls(monkeypatch: pytest.MonkeyPatch, repo: Path) -> list[str]:
    """Record the check's calls outside Python, in order, until the test ends. Each subprocess.run is "git <args>",
    then " @<folder>" when it runs outside the repo, " +env" when it is given an environment of its own, " (bytes)" when
    it isn't in text mode, and " <<<input>" (repr) when it is fed one. Each Path.stat is "stat <path>" (on Python 3.12
    Path.exists, is_dir and resolve call it) and each Path.read_bytes "read <path>": a path in the repo or beside it
    as it is written, relative to the repo ("." and ".." parts kept), any other made relative to it."""
    trace: list[str] = []
    real_run, real_stat, real_read = subprocess.run, Path.stat, Path.read_bytes
    inside, beside = str(repo) + os.sep, str(repo.parent) + os.sep

    def rel(p: object) -> str:
        if str(p) == str(repo):
            return "."
        if str(p).startswith(inside):
            return str(p)[len(inside):].replace("\\", "/")
        if str(p).startswith(beside):
            return "../" + str(p)[len(beside):].replace("\\", "/")
        try:
            return os.path.relpath(str(p), str(repo)).replace("\\", "/")
        except ValueError:                                  # another drive
            return str(p).replace("\\", "/")

    def run(cmd: Any, *args: Any, **kwargs: Any) -> Any:
        event = " ".join(cmd)
        where = rel(kwargs.get("cwd") or repo)
        event += "" if where == "." else f" @{where}"
        event += "" if kwargs.get("env") is None else " +env"
        event += "" if kwargs.get("text") else " (bytes)"
        event += "" if kwargs.get("input") is None else f" <<{kwargs['input']!r}"
        trace.append(event)
        return real_run(cmd, *args, **kwargs)

    def stat(self: Path, *, follow_symlinks: bool = True) -> os.stat_result:
        trace.append(f"stat {rel(self)}")
        return real_stat(self, follow_symlinks=follow_symlinks)

    def read_bytes(self: Path) -> bytes:
        trace.append(f"read {rel(self)}")
        return real_read(self)

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(Path, "stat", stat)
    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    return trace


def stat_and_read(*rels: str) -> list[str]:
    """What reading these files' texts leaves in a trace: each one's size, then its bytes."""
    return [e for r in rels for e in (f"stat {r}", f"read {r}")]


def reads(trace: list[str]) -> list[str]:
    """The files a trace read, in order."""
    return [e[len("read "):] for e in trace if e.startswith("read ")]


def in_git_order(*rels: str) -> list[str]:
    """Paths in the order git lists them (by their bytes: these are ASCII)."""
    return sorted(rels)
