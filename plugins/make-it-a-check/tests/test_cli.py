"""Tests for mistakes.py as a real command: the argparse wiring, where --root may go, the repo root it finds without
--root, the exit codes, and UTF-8 output on a console that defaults to cp1252. Each runs in pytest's temp folder,
with git kept from looking above it (GIT_CEILING_DIRECTORIES), so no test writes into a real repo.

Run:  python -m pytest -q -p no:cacheprovider plugins/make-it-a-check/tests
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "mistakes.py"


def clean_env() -> dict[str, str]:
    """This environment with Python's own console encoding (no PYTHONUTF8, no PYTHONIOENCODING) and no git variable
    from a caller's hook: an absolute GIT_DIR there would make git use that repo instead of the test's own."""
    return {k: v for k, v in os.environ.items()
            if k not in ("PYTHONUTF8", "PYTHONIOENCODING") and not k.startswith("GIT_")}


def run(*args: str, cwd: Path, ceiling: Path | None = None) -> subprocess.CompletedProcess[str]:
    """mistakes.py as a command from cwd, in clean_env(). git looks for a repo no higher than the ceiling (default:
    cwd itself)."""
    env = clean_env()
    env["GIT_CEILING_DIRECTORIES"] = str(ceiling or cwd)
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd, env=env, capture_output=True,
                          encoding="utf-8", timeout=60)


def test_the_three_commands_on_the_command_line(tmp_path: Path) -> None:
    """--root before the command or after it; add prints the row, count a bare number, repeats one line a mistake."""
    root = str(tmp_path)
    first = run("--root", root, "add", "--what", "Used an em dash", "--kind", "prose", "--reason", "style",
                "--date", "2026-12-01", cwd=tmp_path)
    assert (first.returncode, first.stdout, first.stderr) == (
        0, "| 1 | 2026-12-01 | Used an em dash | prose | style | |\n", "")
    second = run("add", "--what", "An em dash again", "--kind", "prose", "--reason", "style", "--same-as", "1",
                 "--date", "2026-12-02", "--root", root, cwd=tmp_path)
    assert (second.returncode, second.stdout, second.stderr) == (
        0, "| 2 | 2026-12-02 | An em dash again | prose | style | 1 |\n", "")
    third = run("add", "--what", "Left a print()", "--kind", "lint", "--check", "ruff.toml", "--date", "2026-12-03",
                "--root", root, cwd=tmp_path)
    assert third.returncode == 0, third.stderr
    count = run("count", "--root", root, cwd=tmp_path)
    assert (count.returncode, count.stdout, count.stderr) == (0, "1\n", "")
    repeats = run("--root", root, "repeats", cwd=tmp_path)
    assert (repeats.returncode, repeats.stdout, repeats.stderr) == (0, "rows 1, 2: Used an em dash\n", "")


def test_output_and_the_file_are_utf8_on_a_cp1252_console(tmp_path: Path) -> None:
    """A Windows pipe defaults to cp1252, which has no check mark: without UTF-8 the print would crash."""
    done = run("add", "--what", "Wrote ✓ for 账户", "--kind", "test", "--date", "2026-12-17", "--root", str(tmp_path),
               cwd=tmp_path)
    assert (done.returncode, done.stdout, done.stderr) == (0, "| 1 | 2026-12-17 | Wrote ✓ for 账户 | test | | |\n", "")
    data = (tmp_path / "docs" / "agent-mistakes.md").read_bytes()
    assert data.endswith("| 1 | 2026-12-17 | Wrote ✓ for 账户 | test | | |\n".encode("utf-8"))
    assert b"\r\n" not in data


def test_without_root_the_log_goes_to_the_top_of_the_git_repo(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    deep = repo / "src" / "app"
    deep.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True, env=clean_env())
    assert (repo / ".git").is_dir()
    done = run("add", "--what", "Wrote to D:", "--kind", "hook", "--date", "2026-12-17", cwd=deep, ceiling=tmp_path)
    assert (done.returncode, done.stderr) == (0, "")
    assert (repo / "docs" / "agent-mistakes.md").is_file()
    assert not (deep / "docs").exists()
    assert run("count", cwd=deep, ceiling=tmp_path).stdout == "1\n"


def test_without_root_or_a_repo_the_log_goes_in_the_current_folder(tmp_path: Path) -> None:
    here = tmp_path / "plain"
    here.mkdir()
    done = run("add", "--what", "Wrote to D:", "--kind", "hook", "--date", "2026-12-17", cwd=here)
    assert (done.returncode, done.stderr) == (0, "")
    assert (here / "docs" / "agent-mistakes.md").is_file()


@pytest.mark.parametrize("args", [
    ("add", "--what", "x", "--kind", "docs"),       # not a kind
    ("add", "--kind", "test"),                      # no --what
    ("add", "--what", "x"),                         # no --kind
    ("add", "--what", "x", "--kind", "test", "--same-as", "one"),
    ("forget",),
    (),
])
def test_a_command_line_argparse_refuses_exits_2_and_writes_nothing(tmp_path: Path, args: tuple[str, ...]) -> None:
    done = run(*args, "--root", str(tmp_path), cwd=tmp_path)
    assert (done.returncode, done.stdout) == (2, "")
    assert "Traceback" not in done.stderr
    assert list(tmp_path.iterdir()) == []


def test_bad_input_is_one_line_on_stderr_and_exit_2(tmp_path: Path) -> None:
    done = run("add", "--what", "x", "--kind", "prose", "--root", str(tmp_path), cwd=tmp_path)
    assert (done.returncode, done.stdout, done.stderr) == (
        2, "", "mistakes: a prose row needs --reason: why no check can catch this mistake\n")
    assert list(tmp_path.iterdir()) == []
