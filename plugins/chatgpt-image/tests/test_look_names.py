"""chat_pool, list_chats_api, probe_first_prompts and chatgpt-open-lint as their callers see them (roadmap D3, order
T16, ticket T8d): every name each one had stays, with the same signature; the two command lines and their help stay as
they are; the lint keeps what it allows, skips and flags; importing the first three needs no Playwright."""
from __future__ import annotations

import contextlib
import importlib.util
import inspect
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

import chat_pool
import list_chats_api
import probe_first_prompts

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def loaded_lint() -> ModuleType:
    """chatgpt-open-lint.py as a module: its name has hyphens, so it is loaded by path."""
    spec = importlib.util.spec_from_file_location("chatgpt_open_lint", SCRIPTS / "chatgpt-open-lint.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


lint = loaded_lint()
NAMES = {
    chat_pool: """annotations contextlib json os re datetime timezone Path TYPE_CHECKING CHROME_DIR PROFILE_DIR REG
        JOURNAL_MAX TITLE_GATE_RE now_iso_z _warned _warn_once load save cap get_active_url count_for _push_retired
        title_for register_new_chat _CONFIRM_JS confirm_and_register record_image mark_dead retire count_for_url
        retire_url queue_orphan journal_start journal_end run_windows set_last_reconcile record_manual_delete
        launch_profile probe_session get_retired remove_retired record_gate_skip requeue_gate_skipped status""",
    list_chats_api: """annotations argparse io json sys datetime timezone Path TYPE_CHECKING pool reconcile_chats SHOWN
        inventory main""",
    probe_first_prompts: "argparse io json sys Path pool gen_images _FIRST_PROMPTS_JS main",
    lint: "argparse re sys Path HERE ALLOW SKIP_DIRS EXTS OPEN_RE PROFILE_RE main",
}
LIST_HELP = """\
usage: list_chats_api.py [-h] [--json JSON] [--registry REGISTRY]

List every ChatGPT conversation on the account (read-only).

options:
  -h, --help           show this help message and exit
  --json JSON          write the full list to this file
  --registry REGISTRY  alternate registry path (tests)
"""
PROMPTS_HELP = """\
usage: probe_first_prompts.py [-h] --ids IDS [--json JSON]

Print the first user prompts of each chat id (read-only).

options:
  -h, --help   show this help message and exit
  --ids IDS    text file, one chat id per line
  --json JSON  also write the results to this file
"""


@pytest.mark.parametrize("module", NAMES, ids=lambda module: module.__name__)
def test_every_name_it_had_is_there(module: ModuleType) -> None:
    assert [name for name in NAMES[module].split() if not hasattr(module, name)] == []


@pytest.mark.parametrize(("function", "signature"), [
    (chat_pool.probe_session, "(name: 'str', reg_path: 'RegPath' = None) -> 'Generator[Page]'"),
    (chat_pool.launch_profile, "(p: 'Playwright') -> 'BrowserContext'"),
    (list_chats_api.inventory, "(live: 'list[reconcile_chats.LiveChat]', reg: 'pool.Registry') -> "
                               "'tuple[list[Row], dict[str | None, Known]]'"),
    (list_chats_api.main, "() -> 'None'"), (probe_first_prompts.main, "() -> None"),
    (getattr(lint, "main"), "()")])
def test_the_signatures(function: Callable[..., object], signature: str) -> None:
    assert str(inspect.signature(function)) == signature


def test_probe_session_gives_a_context_manager() -> None:
    assert isinstance(chat_pool.probe_session("x"), contextlib.AbstractContextManager)


def test_what_the_lint_allows_skips_and_flags() -> None:
    held = {name: getattr(lint, name) for name in ("HERE", "ALLOW", "SKIP_DIRS", "EXTS")}
    assert held == {
        "HERE": SCRIPTS, "EXTS": {".py", ".js", ".mjs", ".ts"},
        "ALLOW": {"chat_pool.py", "chat_delete.py", "gen_images.py", "gen_batch.py", "reconcile_chats.py",
                  "delete_chats.py", "test_chat_lifecycle.py", "setup_chatgpt.py", "list_chats_api.py",
                  "probe_first_prompts.py"},
        "SKIP_DIRS": {"node_modules", ".git", "archive", "_superseded", "out", "dist", "build"}}
    openers, words = getattr(lint, "OPEN_RE"), getattr(lint, "PROFILE_RE")
    assert (openers.pattern, openers.flags) == (
        r"""goto\(\s*['"]https://chatgpt\.com/?['"]|launchPersistentContext\(|launch_persistent_context\(""", re.UNICODE)
    assert (words.pattern, words.flags) == (r"chatgpt-profile|chatgpt\.com", re.UNICODE)


@pytest.mark.parametrize(("module", "argv", "code", "error"), [
    (list_chats_api, ["--help"], 0, None), (probe_first_prompts, ["--help"], 0, None),
    (list_chats_api, ["--jsn", "x"], 2, "unrecognized arguments: --jsn x"),
    (list_chats_api, ["--registry"], 2, "argument --registry: expected one argument"),
    (probe_first_prompts, [], 2, "the following arguments are required: --ids"),
    (probe_first_prompts, ["--ids", "x", "y"], 2, "unrecognized arguments: y")])
def test_the_help_and_a_bad_command_line(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
                                         module: ModuleType, argv: list[str], code: int, error: str | None) -> None:
    script = f"{module.__name__}.py"
    shown = LIST_HELP if module is list_chats_api else PROMPTS_HELP
    monkeypatch.setenv("COLUMNS", "80")
    monkeypatch.setattr(sys, "argv", [script, *argv])
    with pytest.raises(SystemExit) as stopped:
        getattr(module, "main")()
    assert stopped.value.code == code
    usage = shown.split("\n\n")[0] + "\n"
    assert capsys.readouterr() == ((shown, "") if error is None else ("", f"{usage}{script}: error: {error}\n"))


@pytest.mark.parametrize("name", ["chat_pool", "list_chats_api", "probe_first_prompts"])
def test_importing_it_needs_no_playwright(name: str) -> None:
    code = ("import sys\nsys.modules['playwright'] = None\nsys.modules['playwright.sync_api'] = None\n"
            "sys.path.insert(0, sys.argv[1])\nmodule = __import__(sys.argv[2])\nprint(module.__name__)\n")
    done = subprocess.run([sys.executable, "-I", "-c", code, str(SCRIPTS), name], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=60)
    assert (done.returncode, done.stdout, done.stderr) == (0, f"{name}\n", "")
