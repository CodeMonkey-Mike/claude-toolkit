"""reconcile_chats as its callers see it (roadmap D3, order T16, ticket T8c): delete_chats calls run_reconcile, cid_of
and ts, list_chats_api calls list_live and cid_of, and both run from social-media, so each name it had stays, with the
same signature, and importing it needs no Playwright."""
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

import chat_delete
import chat_pool
import project_folders
import reconcile_chats

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
NAMES = {"pool": chat_pool, "chat_delete": chat_delete, "project_folders": project_folders, "argparse": argparse,
         "io": io, "json": json, "re": re, "sys": sys, "datetime": datetime.datetime, "timedelta": datetime.timedelta,
         "timezone": datetime.timezone, "Path": pathlib.Path, "TYPE_CHECKING": False}
FUNCTIONS = {
    "cid_of": "(url: 'str | None') -> 'str | None'",
    "_ts": "(s: 'str | None') -> 'datetime | None'",
    "ts": "(s: 'str | None') -> 'datetime | None'",
    "list_live": "(page: 'Page', limit: 'int' = 0) -> 'tuple[list[LiveChat], list[str]]'",
    "review_reason": "(created: 'str | None', windows: 'list[Window]', since: 'datetime | None' = None) -> 'str | None'",
    "run_reconcile": "(page: 'Page', reg_path: 'pool.RegPath' = None, limit: 'int' = 0, fix: 'bool' = False, since: "
                     "'datetime | None' = None, fix_ids: 'Container[str | None] | None' = None) -> 'Summary | Fatal'",
    "main": "() -> 'None'",
}


def test_every_module_and_name_it_had_is_there() -> None:
    assert {name: getattr(reconcile_chats, name, None) for name in NAMES} == NAMES
    assert getattr(reconcile_chats, "annotations").compiler_flag  # from __future__ import annotations
    assert reconcile_chats.ts is getattr(reconcile_chats, "_ts")


def test_the_signatures() -> None:
    assert {name: str(inspect.signature(getattr(reconcile_chats, name))) for name in FUNCTIONS} == FUNCTIONS


def test_the_values_it_holds() -> None:
    assert (reconcile_chats.PURPOSE_RE.pattern, reconcile_chats.PURPOSE_RE.flags) == (
        r"^(?:b-roll|social)\s*:\s*(\S+)", re.IGNORECASE | re.UNICODE)
    assert reconcile_chats.WINDOW_PAD == datetime.timedelta(minutes=2)
    assert reconcile_chats.OPEN_WINDOW_CAP == datetime.timedelta(hours=6)
    assert "/backend-api/conversations?offset=" in getattr(reconcile_chats, "_LIST_JS")


def test_importing_it_needs_no_playwright() -> None:
    code = ("import sys\nsys.modules['playwright'] = None\nsys.modules['playwright.sync_api'] = None\n"
            "sys.path.insert(0, sys.argv[1])\nimport reconcile_chats\nprint(sorted(reconcile_chats.__dict__))\n")
    done = subprocess.run([sys.executable, "-I", "-c", code, str(SCRIPTS)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=60)
    assert (done.returncode, done.stderr) == (0, "")
    assert "'run_reconcile'" in done.stdout and "'main'" in done.stdout
