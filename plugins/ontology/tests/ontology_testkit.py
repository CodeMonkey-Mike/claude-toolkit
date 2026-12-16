"""What the ontology plugin's tests share: the made-up site in fixtures/site, copied to pytest's temp folder and
changed there, and two ways to run ontology.py: in this process (fast, main() with an argument list) and as a real
command (exit codes, UTF-8 on a cp1252 console)."""
from __future__ import annotations

import importlib
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

PLUGIN = Path(__file__).resolve().parents[1]
SCRIPTS = PLUGIN / "scripts"
COMMAND = SCRIPTS / "ontology.py"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "site"
sys.path.insert(0, str(SCRIPTS))


def module(name: str) -> ModuleType:
    """One of the plugin's scripts, imported by name (pyrightconfig.json has no entry for this plugin)."""
    return importlib.import_module(name)


def copy_site(tmp_path: Path) -> Path:
    root = tmp_path / "site"
    shutil.copytree(FIXTURE, root)
    return root


def edit(root: Path, old: str, new: str) -> None:
    """Change ontology.yaml once: the old text must be there, so a test can't pass by editing nothing."""
    path = root / "ontology.yaml"
    text = path.read_text(encoding="utf-8")
    assert old in text, f"the fixture has no {old!r}"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def main(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str, str]:
    """ontology.py's main() in this process: (exit code, stdout, stderr)."""
    code = module("ontology").main(list(args))
    captured = capsys.readouterr()
    return int(code), captured.out, captured.err


def run(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    """ontology.py as a command, with Python's own console encoding (no PYTHONUTF8, no PYTHONIOENCODING)."""
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "PYTHONIOENCODING")}
    return subprocess.run([sys.executable, str(COMMAND), *args], cwd=cwd, env=env, capture_output=True,
                          encoding="utf-8", timeout=120)
