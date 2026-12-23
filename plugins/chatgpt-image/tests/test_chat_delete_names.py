"""chat_delete as its callers see it (roadmap D3, order T16, ticket T8a): gen_images, chat_pool, delete_chats,
reconcile_chats and test_chat_lifecycle use its names, so each name it had stays, with the same signature, and
importing it needs no Playwright. sweep_retired reaches heal_titles and delete_chat by their module-level names when it
runs; the last tests here hold that, through one sweep."""
from __future__ import annotations

import inspect
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import chat_delete
import chat_pool

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
NAMES = ["CHAT_ID_RE", "_GET_CHAT_JS", "_HIDE_JS", "_RENAME_JS", "_try_click", "RATE_LIMIT_WAITS_MS", "_api_get_chat",
         "api_get_chat", "HIDE_JS", "RENAME_JS", "delete_chat", "heal_titles", "sweep_retired", "pool", "re",
         "TYPE_CHECKING", "annotations"]
SIGNATURES = {
    "delete_chat": "(page: 'Page', url: 'str') -> 'DeleteResult'",
    "heal_titles": "(page: 'Page', reg_path: 'pool.RegPath' = None) -> 'HealResult'",
    "sweep_retired": "(page: 'Page', reg_path: 'pool.RegPath' = None) -> 'dict[str, int]'",
    "_api_get_chat": "(page: 'Page', chat_id: 'str', waits: 'tuple[int, ...]' = (15000, 30000, 45000, 60000)) -> "
                     "'ChatStatus'",
    "_try_click": "(page: 'Page', candidates: 'list[str]', timeout: 'int' = 3000) -> 'str | None'",
}
URL = "https://chatgpt.com/c/id-1"


def test_every_name_it_had_is_there() -> None:
    assert [name for name in NAMES if not hasattr(chat_delete, name)] == []


def test_the_public_names_are_the_private_ones() -> None:
    assert chat_delete.api_get_chat is getattr(chat_delete, "_api_get_chat")
    assert chat_delete.HIDE_JS is getattr(chat_delete, "_HIDE_JS")
    assert chat_delete.RENAME_JS is getattr(chat_delete, "_RENAME_JS")
    assert chat_delete.pool is chat_pool


def test_the_values_callers_read() -> None:
    assert (chat_delete.CHAT_ID_RE.pattern, chat_delete.CHAT_ID_RE.flags) == (r"/c/([a-z0-9-]+)", 34)  # IGNORECASE
    assert chat_delete.RATE_LIMIT_WAITS_MS == (15000, 30000, 45000, 60000)
    assert inspect.signature(chat_delete.api_get_chat).parameters["waits"].default is chat_delete.RATE_LIMIT_WAITS_MS


def test_the_signatures() -> None:
    assert {name: str(inspect.signature(getattr(chat_delete, name))) for name in SIGNATURES} == SIGNATURES


def test_importing_it_needs_no_playwright() -> None:
    code = ("import sys\nsys.modules['playwright'] = None\nsys.modules['playwright.sync_api'] = None\n"
            "sys.path.insert(0, sys.argv[1])\nimport chat_delete\nprint(sorted(chat_delete.__dict__))\n")
    done = subprocess.run([sys.executable, "-I", "-c", code, str(SCRIPTS)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=60)
    assert (done.returncode, done.stderr) == (0, "")
    assert "'delete_chat'" in done.stdout


def registry(tmp_path: Path, **groups: object) -> Path:
    path = tmp_path / "reg.json"
    path.write_text(json.dumps(groups), encoding="utf-8")
    return path


def test_a_sweep_heals_then_deletes_each_retired_chat(chat: Any, tmp_path: Path) -> None:
    path = registry(tmp_path, retired=[{"url": URL, "title": "b-roll: city", "purpose": "city"}])
    chat.answers["evaluate", "get"] = [{"status": 200, "title": "b-roll: city"}, {"status": 404}]
    assert chat_delete.sweep_retired(chat, path) == {"deleted": 1, "failed": 0, "gated": 0}
    assert chat.events == [("pool", "status", path), ("evaluate", "get", "id-1"), ("pool", "get_retired", path),
                           ("print", "\n[chat-delete] sweeping 1 retired chat(s)..."), ("evaluate", "get", "id-1"),
                           ("pool", "remove_retired", URL, path), ("print", f"  deleted (already-gone) city: {URL}"),
                           ("wait", 1200), ("print", "[chat-delete] sweep done: 1 deleted, 0 still queued.")]
    assert json.loads(path.read_text(encoding="utf-8"))["retired"] == []


def test_a_sweep_says_why_healing_stopped_and_moves_a_gated_chat_aside(chat: Any, tmp_path: Path) -> None:
    gated = {"url": URL, "title": "b-roll: city", "purpose": "city"}
    path = registry(tmp_path, chats=[{"url": URL, "title": 5}], retired=[gated])
    chat.answers["evaluate", "get"] = [{"status": 200, "title": "Mike's notes"}]
    assert chat_delete.sweep_retired(chat, path) == {"deleted": 0, "failed": 0, "gated": 1}
    note = "TITLE GATE: live title \"Mike's notes\" does not start with b-roll/social - refusing to delete"
    assert chat.events == [("pool", "status", path),
                           ("print", "  [heal] skipped: expected string or bytes-like object, got 'int'"),
                           ("pool", "get_retired", path), ("print", "\n[chat-delete] sweeping 1 retired chat(s)..."),
                           ("evaluate", "get", "id-1"), ("pool", "record_gate_skip", gated, note, path),
                           ("print", f"  GATED city: {URL} - {note}"),
                           ("print", "     Left alive and OFF the delete queue (recorded in title_gate_skipped). "
                                     "Delete manually if it truly is disposable."),
                           ("wait", 1200),
                           ("print", "[chat-delete] sweep done: 0 deleted, 0 still queued, 1 REFUSED by the title "
                                     "gate (see title_gate_skipped).")]
    after = json.loads(path.read_text(encoding="utf-8"))
    assert (after["retired"], after["title_gate_skipped"]) == ([], [{**gated, "gate_skipped_at": "<now>",
                                                                     "gate_note": note}])
