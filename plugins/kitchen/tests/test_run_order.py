"""Tests for the kitchen's launcher (scripts/run_order.py). A fake chef stands in for Claude Code: each run writes the
stream events it is given, and may finish the order's ledger."""
from __future__ import annotations

import importlib.util
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

_spec = importlib.util.spec_from_file_location("run_order", Path(__file__).resolve().parent.parent / "scripts" / "run_order.py")
assert _spec is not None and _spec.loader is not None
run_order: Any = importlib.util.module_from_spec(_spec)
sys.modules["run_order"] = run_order  # its dataclasses look themselves up there
_spec.loader.exec_module(run_order)

ORDER = ".claude/kitchen/orders/c3.md"
INIT = {"type": "system", "subtype": "init", "session_id": "sess-1"}
FABLE_OUT = {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "rateLimitType": "seven_day"}}
QUIT = {"type": "result", "is_error": False, "result": "I stopped: the review workflow is broken."}


def write_ledger(repo: Path, finished: bool, started: str = "2026-12-12 10:00:00Z") -> None:
    d = repo / ".claude" / "kitchen"
    d.mkdir(parents=True, exist_ok=True)
    led = {"order": ORDER, "started": started, "finished": "2026-12-12 11:00:00Z" if finished else ""}
    (d / "ledger.json").write_text(json.dumps(led), encoding="utf-8")


class FakeChef:
    def __init__(self, *runs: tuple[list[dict[str, Any]], bool]) -> None:
        self.runs = list(runs)
        self.calls: list[tuple[list[str], str]] = []

    def __call__(self, cmd: list[str], prompt: str, cwd: Path, log: Path) -> int:
        self.calls.append((cmd, prompt))
        events, finish = self.runs.pop(0)
        log.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
        write_ledger(cwd, finish, started="2026-12-12 12:00:00Z")
        return 0


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / ".claude" / "kitchen" / "orders").mkdir(parents=True)
    (tmp_path / ORDER).write_text("# C3\n", encoding="utf-8")
    return tmp_path


def launch(repo: Path, chef: FakeChef, *extra: str) -> int:
    return run_order.main([ORDER, "--repo", str(repo), "--claude", "claude", *extra], runner=chef)


def flag(cmd: list[str], name: str) -> str:
    return cmd[cmd.index(name) + 1] if name in cmd else ""


def test_an_order_that_finishes_on_fable_runs_once(repo: Path) -> None:
    chef = FakeChef(([INIT], True))
    assert launch(repo, chef) == 0
    cmd, prompt = chef.calls[0]
    assert len(chef.calls) == 1 and prompt == f"Run the order {ORDER}"
    assert (flag(cmd, "--agent"), flag(cmd, "--model"), flag(cmd, "--effort"), flag(cmd, "--resume")) == ("chef", "fable", "high", "")
    assert len(list((repo / ".claude" / "kitchen" / "ledger-runs").glob("c3-*-fable.jsonl"))) == 1


def test_fable_running_out_resumes_the_same_conversation_on_opus_at_max(repo: Path) -> None:
    chef = FakeChef(([INIT, FABLE_OUT], False), ([INIT], True))
    assert launch(repo, chef) == 0
    cmd, prompt = chef.calls[1]
    assert (flag(cmd, "--model"), flag(cmd, "--effort"), flag(cmd, "--resume")) == ("opus", "max", "sess-1")
    assert prompt.startswith("Fable's allowance ran out") and "Don't run init again" in prompt and ORDER in prompt


def test_a_run_that_stops_for_another_reason_is_reported_not_retried(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    chef = FakeChef(([INIT, QUIT], False))
    assert launch(repo, chef) == 1
    out = capsys.readouterr().out
    assert len(chef.calls) == 1 and "NOT finished" in out and "the review workflow is broken" in out
    assert "--pick-up sess-1" in out


def test_opus_running_out_too_ends_it_after_two_runs(repo: Path) -> None:
    chef = FakeChef(([INIT, FABLE_OUT], False), ([INIT, FABLE_OUT], False))
    assert launch(repo, chef) == 1
    assert len(chef.calls) == 2


def test_pick_up_carries_on_a_stopped_session_on_opus_at_max(repo: Path) -> None:
    chef = FakeChef(([INIT], True))
    assert launch(repo, chef, "--pick-up", "sess-9") == 0
    cmd, prompt = chef.calls[0]
    assert (flag(cmd, "--model"), flag(cmd, "--effort"), flag(cmd, "--resume")) == ("opus", "max", "sess-9")
    assert prompt.startswith("The chef's earlier run stopped")


def test_a_ledger_already_finished_at_launch_does_not_count(repo: Path) -> None:
    write_ledger(repo, True)

    def chef_that_never_starts(cmd: list[str], prompt: str, cwd: Path, log: Path) -> int:
        log.write_text(json.dumps(QUIT) + "\n", encoding="utf-8")
        return 1

    assert run_order.main([ORDER, "--repo", str(repo), "--claude", "claude"], runner=chef_that_never_starts) == 1


def test_a_missing_order_file_is_refused(repo: Path) -> None:
    chef = FakeChef()
    assert run_order.main(["nope.md", "--repo", str(repo), "--claude", "claude"], runner=chef) == 2
    assert chef.calls == []


@pytest.mark.parametrize(("event", "stopped"), [
    (FABLE_OUT, True),
    ({"type": "rate_limit_event", "rate_limit_info": {"status": "allowed"}}, False),
    ({"type": "assistant", "error": "rate_limit", "message": {"content": [{"type": "text", "text": "..."}]}}, True),
    ({"type": "assistant", "isApiErrorMessage": True, "message": {"content": [{"type": "text", "text": "Fable limit reached"}]}}, True),
    ({"type": "assistant", "message": {"content": [{"type": "text", "text": "T2 adds a usage limit check"}]}}, False),
    ({"type": "assistant", "parent_tool_use_id": "tu_1", "error": "rate_limit", "message": {"content": "x"}}, False),
    ({"type": "result", "is_error": True, "result": "You've hit your limit · resets 5pm"}, True),
    ({"type": "result", "is_error": True, "result": "API Error: 500"}, False),
    ({"type": "result", "is_error": True, "api_error_status": 429, "result": ""}, True),
])
def test_what_counts_as_the_chef_stopping_on_a_limit(event: dict[str, Any], stopped: bool) -> None:
    assert run_order.is_limit_stop(event) is stopped


def test_the_real_runner_sends_the_prompt_on_stdin_with_both_settings(tmp_path: Path) -> None:
    probe = "import os, sys; print(os.environ['CLAUDE_CODE_NO_MODEL_FALLBACK'], os.environ['CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS'], sys.stdin.read())"
    log = tmp_path / "run.jsonl"
    assert run_order.run_claude([sys.executable, "-c", probe], "Run the order x.md", tmp_path, log) == 0
    assert log.read_text(encoding="utf-8").strip() == "1 0 Run the order x.md"


# Events and ledgers with a field missing or of another type: what the launcher does today, pinned before they got
# their types (order T19). A crash here is what the script does, not what it should do.
def says(text: object, **fields: object) -> dict[str, object]:
    """An assistant's event whose one block says text."""
    return {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}, **fields}


@pytest.mark.parametrize(("event", "stopped"), [
    ({}, False),
    ({"type": None, "is_error": True, "result": "usage limit"}, False),
    ({"type": ["result"], "is_error": True, "result": "usage limit"}, False),
    ({"type": "user", "error": "rate_limit"}, False),
    ({"type": "rate_limit_event"}, False),
    ({"type": "rate_limit_event", "rate_limit_info": None}, False),
    ({"type": "rate_limit_event", "rate_limit_info": ""}, False),
    ({"type": "rate_limit_event", "rate_limit_info": []}, False),
    ({"type": "rate_limit_event", "rate_limit_info": {}}, False),
    ({"type": "rate_limit_event", "rate_limit_info": {"rateLimitType": "seven_day"}}, False),
    ({"type": "rate_limit_event", "rate_limit_info": {"status": ["rejected"]}}, False),
    ({**FABLE_OUT, "parent_tool_use_id": "tu_1"}, True),  # looked at before a cook's or a taster's events are left out
    ({"type": "assistant"}, False),
    ({"type": "assistant", "error": True}, False),
    ({"type": "assistant", "error": True, "message": None}, False),
    ({"type": "assistant", "error": True, "message": {}}, False),
    ({"type": "assistant", "error": True, "message": {"role": "assistant"}}, False),
    ({"type": "assistant", "error": True, "message": {"content": None}}, False),
    ({"type": "assistant", "error": True, "message": {"content": {"text": "usage limit"}}}, False),
    ({"type": "assistant", "error": True, "message": {"content": 5}}, False),
    ({"type": "assistant", "error": True, "message": {"content": "usage limit"}}, True),
    ({"type": "assistant", "error": True, "message": {"content": ["usage limit", None, 5, {"type": "tool_use"}]}}, False),
    ({"type": "assistant", "error": True, "message": {"content": [{"text": "usage"}, None, {"text": "limit"}]}}, True),
    ({"type": "assistant", "error": "rate_limit", "message": "text"}, True),
    (says("usage limit", error={"code": 1}), True),
    (says(["usage limit"], error="other"), True),
    (says(None, isApiErrorMessage=1), False),
    (says("usage limit", error="", isApiErrorMessage=False), False),
    (says("usage limit", error="other", parent_tool_use_id=""), True),
    ({"type": "result"}, False),
    ({"type": "result", "is_error": True, "result": None}, False),
    ({"type": "result", "is_error": True, "result": {"why": "usage limit"}}, True),
    ({"type": "result", "is_error": "yes", "result": "usage limit"}, True),
    ({"type": "result", "is_error": False, "result": "usage limit"}, False),
    ({"type": "result", "api_error_status": "429"}, False),
    ({"type": "result", "api_error_status": 429.0}, True),
    ({"type": "result", "api_error_status": 429, "parent_tool_use_id": "tu_1"}, False),
])
def test_an_event_with_odd_fields_stops_on_a_limit_or_not(event: dict[str, object], stopped: bool) -> None:
    assert run_order.is_limit_stop(event) is stopped


@pytest.mark.parametrize(("event", "error"), [
    ({"type": "rate_limit_event", "rate_limit_info": "rejected"}, "'str' object has no attribute 'get'"),
    ({"type": "rate_limit_event", "rate_limit_info": ["rejected"]}, "'list' object has no attribute 'get'"),
    ({"type": "rate_limit_event", "rate_limit_info": 429}, "'int' object has no attribute 'get'"),
    ({"type": "assistant", "message": "text"}, "'str' object has no attribute 'get'"),
    ({"type": "assistant", "error": True, "message": [{"text": "usage limit"}]}, "'list' object has no attribute 'get'"),
    ({"type": "assistant", "message": True}, "'bool' object has no attribute 'get'"),
])
def test_an_event_that_nests_something_else_than_an_object_stops_the_script(event: dict[str, object], error: str) -> None:
    with pytest.raises(AttributeError, match=f"^{error}$"):
        run_order.is_limit_stop(event)


@pytest.mark.parametrize(("stream", "session_id", "limit_stop", "last_result"), [
    ("", "", False, ""),
    ("\n\nnot json\n[1]\nnull\n5\n\"text\"\n{}\n{\"type\": \"sys", "", False, ""),
    ('[1]\n{"type": "system", "subtype": "init", "session_id": "s"}\n', "s", False, ""),
    ('{"type": "system", "subtype": "init"}\n{"type": "system", "subtype": "init", "session_id": 7}\n'
     '{"type": "system", "subtype": "init", "session_id": "late"}\n', "7", False, ""),
    ('{"type": "system", "subtype": "other", "session_id": "no"}\n{"type": "user", "session_id": "no"}\n', "", False, ""),
    ('{"type": "result", "result": "first"}\n{"type": "result", "result": "last"}\n'
     '{"type": "result", "result": "a cook\'s", "parent_tool_use_id": "tu_1"}\n', "", False, "last"),
    ('{"type": "result", "result": "first"}\n{"type": "result"}\n', "", False, ""),
    ('{"type": "result", "result": ["a", 1]}\n', "", False, "['a', 1]"),
    ('{"type": "rate_limit_event", "rate_limit_info": {"status": "rejected"}}\nnot json\n'
     '{"type": "rate_limit_event", "rate_limit_info": {"status": "allowed"}}\n', "", True, ""),
])
def test_what_is_read_from_a_stream(
    tmp_path: Path, stream: str, session_id: str, limit_stop: bool, last_result: str,
) -> None:
    log = tmp_path / "run.jsonl"
    log.write_text(stream, encoding="utf-8")
    assert run_order.read_run(log) == run_order.Run(session_id, limit_stop, last_result)


def leaves(text: str | None, launches: list[str]) -> Callable[[list[str], str, Path, Path], int]:
    """A chef that starts, says nothing, and leaves text as the ledger's file (None: leaves the file alone)."""
    def chef(cmd: list[str], prompt: str, cwd: Path, log: Path) -> int:
        launches.append(prompt)
        log.write_text("", encoding="utf-8")
        if text is not None:
            (cwd / ".claude" / "kitchen" / "ledger.json").write_text(text, encoding="utf-8")
        return 0
    return chef


@pytest.mark.parametrize(("text", "code"), [
    (None, 1),
    ("{}", 1),
    ('{"finished": "2026-12-12 11:00:00Z"}', 1),  # it doesn't say which order it is for
    ('{"order": null, "finished": "2026-12-12 11:00:00Z"}', 1),
    ('{"order": "orders/other.md", "started": "2026-12-12 10:00:00Z", "finished": "2026-12-12 11:00:00Z"}', 1),
    ('{"order": "elsewhere/c3.md", "started": "2026-12-12 10:00:00Z", "finished": "2026-12-12 11:00:00Z"}', 0),
    ('{"order": "c3.md", "started": "2026-12-12 10:00:00Z"}', 1),
    ('{"order": "c3.md", "started": "2026-12-12 10:00:00Z", "finished": null}', 1),
    ('{"order": "c3.md", "finished": "2026-12-12 11:00:00Z"}', 0),
    ('{"order": "c3.md", "finished": "2026-12-12 11:00:00Z", "waiting": "“go”"}', 0),
    ('{"order": "c3.md", "started": 5, "finished": true}', 0),
])
def test_which_ledger_counts_as_this_order_finished(repo: Path, text: str | None, code: int) -> None:
    launches: list[str] = []
    assert run_order.main([ORDER, "--repo", str(repo), "--claude", "claude"], runner=leaves(text, launches)) == code
    assert launches == [f"Run the order {ORDER}"]


@pytest.mark.parametrize(("text", "error"), [
    ("", json.JSONDecodeError), ("{not json", json.JSONDecodeError), ("[]", AttributeError), ("null", AttributeError),
])
def test_a_broken_ledger_stops_the_launcher(repo: Path, text: str, error: type[Exception]) -> None:
    launches: list[str] = []
    with pytest.raises(error):  # broken when the chef ends
        run_order.main([ORDER, "--repo", str(repo), "--claude", "claude"], runner=leaves(text, launches))
    assert len(launches) == 1
    with pytest.raises(error):  # broken at launch: the chef never starts
        run_order.main([ORDER, "--repo", str(repo), "--claude", "claude"], runner=leaves(None, launches))
    assert len(launches) == 1
