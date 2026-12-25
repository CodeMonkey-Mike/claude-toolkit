"""delete_chats as its callers see it (roadmap D3, order T16, ticket T8b): social-media's cleanup runs it by path
(--dry-run, --fix) and shows what it prints, so its command line and its help stay as they are; each name it had stays,
with the same signature; main returns None; importing it needs no Playwright."""
from __future__ import annotations

import argparse
import datetime
import inspect
import io
import json
import pathlib
import re
import subprocess
import sys
from pathlib import Path

import pytest

import chat_delete
import chat_pool
import delete_chats
import project_folders
import reconcile_chats

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
MODULES = {"pool": chat_pool, "chat_delete": chat_delete, "reconcile_chats": reconcile_chats,
           "project_folders": project_folders, "argparse": argparse, "io": io, "json": json, "re": re, "sys": sys}
NAMES = {"datetime": datetime.datetime, "timezone": datetime.timezone, "Path": pathlib.Path}
FUNCTIONS = {
    "batch_status_map": "() -> 'dict[str, object]'",
    "build_plan": "(reg: 'pool.Registry', statuses: 'dict[str, object]', retire_purposes: 'set[str]') -> 'Plan'",
    "print_last_reconcile": "(lr: 'pool.LastReconcile | None') -> 'None'",
    "approved_deletes": "(page: 'Page', path: 'str', reg_path: 'pool.RegPath' = None) -> 'tuple[int, int]'",
    "main": "() -> 'None'",
}
HELP = """\
usage: delete_chats.py [-h] [--dry-run] [--retire PURPOSE]
                       [--approved-file APPROVED_FILE] [--no-reconcile]
                       [--fix] [--since SINCE] [--registry REGISTRY]

Delete spent ChatGPT image chats and reconcile the registry (one browser
session).

options:
  -h, --help            show this help message and exit
  --dry-run
  --retire PURPOSE      also queue this purpose's active chat
  --approved-file APPROVED_FILE
                        JSON of chat URLs/ids Mike explicitly approved for
                        deletion
  --no-reconcile
  --fix                 let the reconcile pass apply its safe repairs (cleanup
                        does)
  --since SINCE         YYYY-MM-DD: reconcile REVIEW widened to chats created
                        since
  --registry REGISTRY   alternate registry path (tests)
"""


def test_every_module_and_name_it_had_is_there() -> None:
    assert {name: getattr(delete_chats, name, None) for name in MODULES} == MODULES
    assert {name: getattr(delete_chats, name, None) for name in NAMES} == NAMES
    assert delete_chats.TERMINAL == {"completed", "archived"}
    assert delete_chats.TYPE_CHECKING is False
    assert getattr(delete_chats, "annotations").compiler_flag  # from __future__ import annotations


def test_the_signatures() -> None:
    assert {name: str(inspect.signature(getattr(delete_chats, name))) for name in FUNCTIONS} == FUNCTIONS


def test_help(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("COLUMNS", "80")
    monkeypatch.setattr(sys, "argv", ["delete_chats.py", "--help"])
    with pytest.raises(SystemExit) as stopped:
        delete_chats.main()
    assert stopped.value.code == 0
    assert capsys.readouterr() == (HELP, "")


@pytest.mark.parametrize(("argv", "error"), [
    (["--since"], "argument --since: expected one argument"),
    (["--fixx"], "unrecognized arguments: --fixx"),
    (["--retire"], "argument --retire: expected one argument"),
])
def test_a_bad_command_line_exits_2(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
                                    argv: list[str], error: str) -> None:
    monkeypatch.setenv("COLUMNS", "80")
    monkeypatch.setattr(sys, "argv", ["delete_chats.py", *argv])
    with pytest.raises(SystemExit) as stopped:
        delete_chats.main()
    assert stopped.value.code == 2
    assert capsys.readouterr() == ("", HELP.split("\n\n")[0] + f"\ndelete_chats.py: error: {error}\n")


def test_importing_it_needs_no_playwright() -> None:
    code = ("import sys\nsys.modules['playwright'] = None\nsys.modules['playwright.sync_api'] = None\n"
            "sys.path.insert(0, sys.argv[1])\nimport delete_chats\nprint(sorted(delete_chats.__dict__))\n")
    done = subprocess.run([sys.executable, "-I", "-c", code, str(SCRIPTS)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=60)
    assert (done.returncode, done.stderr) == (0, "")
    assert "'approved_deletes'" in done.stdout and "'main'" in done.stdout
