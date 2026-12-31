"""Tests for the watcher beside a running order (scripts/watch_order.py). The clock is made up: a "sleep" moves it on,
and can change the ledger the way a running kitchen would."""
from __future__ import annotations

import importlib.util
import json
import sys
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

_spec = importlib.util.spec_from_file_location("watch_order", Path(__file__).resolve().parent.parent / "scripts" / "watch_order.py")
assert _spec is not None and _spec.loader is not None
watch_order: Any = importlib.util.module_from_spec(_spec)
sys.modules["watch_order"] = watch_order  # its dataclasses look themselves up there
_spec.loader.exec_module(watch_order)

ORDER = ".claude/kitchen/orders/w5.md"
START = datetime(2026, 12, 31, 14, 0, tzinfo=timezone.utc)


class Kitchen:
    """A repo with an order, a ledger, and a clock that runs `at` a minute's changes when it gets there."""

    def __init__(self, repo: Path) -> None:
        self.repo, self.time = repo, START
        self.at: dict[int, Callable[[], None]] = {}
        (repo / ".claude/kitchen/orders").mkdir(parents=True)
        (repo / ORDER).write_text("# Order W5", encoding="utf-8")

    def minutes(self) -> float:
        return (self.time - START).total_seconds() / 60

    def sleep(self, seconds: float) -> None:
        self.time += timedelta(seconds=seconds)
        for minute in [m for m in self.at if m <= self.minutes()]:
            self.at.pop(minute)()

    def write(self, order: str = ORDER, updated: datetime | None = None, finished: str = "", waiting: str = "") -> None:
        led = {"order": order, "updated": f"{updated or self.time:%Y-%m-%d %H:%M:%SZ}", "finished": finished, "waiting": waiting,
               "tickets": [{"id": "T4", "state": "joined"}, {"id": "T5", "state": "cooking"}]}
        (self.repo / ".claude/kitchen/ledger.json").write_text(json.dumps(led), encoding="utf-8")

    def watch(self, *more: str) -> int:
        clock = watch_order.Clock(lambda: self.time, self.sleep)
        code: int = watch_order.main([ORDER, "--repo", str(self.repo), *more], clock)
        return code


@pytest.fixture
def kitchen(tmp_path: Path) -> Kitchen:
    return Kitchen(tmp_path)


def test_a_quiet_hour_ends_the_watch_and_says_what_is_going_on(kitchen: Kitchen, capsys: pytest.CaptureFixture[str]) -> None:
    kitchen.write()
    runs = kitchen.repo / ".claude/kitchen/ledger-runs"
    runs.mkdir()
    steps = [{"type": "system", "subtype": "task_progress", "description": d} for d in ("Read the test", "Repeat each test 40 times")]
    (runs / "w5-20261231T065627Z-fable.jsonl").write_text("\n".join(map(json.dumps, steps)) + '\n{"half a li', encoding="utf-8")
    assert kitchen.watch() == 1
    assert kitchen.minutes() == 60
    out = capsys.readouterr().out
    assert "T5 cooking" in out and "T4" not in out and "Repeat each test 40 times" in out


def test_a_new_line_in_the_ledger_starts_the_hour_again(kitchen: Kitchen) -> None:
    kitchen.write()
    kitchen.at[50] = kitchen.write
    assert kitchen.watch() == 1
    assert kitchen.minutes() == 110


def test_an_old_line_does_not_end_a_watch_that_has_just_started(kitchen: Kitchen) -> None:
    kitchen.write(updated=START - timedelta(hours=5))
    assert kitchen.watch("--quiet", "20") == 1
    assert kitchen.minutes() == 20


def test_a_finished_order_ends_the_watch(kitchen: Kitchen) -> None:
    kitchen.write()
    kitchen.at[10] = lambda: kitchen.write(finished="2026-12-31 14:10:00Z")
    assert kitchen.watch() == 0
    assert kitchen.minutes() == 10


def test_a_new_question_for_mike_ends_the_watch_and_an_old_one_does_not(kitchen: Kitchen, capsys: pytest.CaptureFixture[str]) -> None:
    kitchen.write(waiting="May T2 add a package?")
    kitchen.at[10] = lambda: kitchen.write(waiting="May T2 add a package?")
    kitchen.at[20] = lambda: kitchen.write(waiting="Which title is right?")
    assert kitchen.watch() == 3
    assert kitchen.minutes() == 20
    assert "Which title is right?" in capsys.readouterr().out


def test_another_orders_ledger_is_no_news(kitchen: Kitchen, capsys: pytest.CaptureFixture[str]) -> None:
    other = ".claude/kitchen/orders/l1.md"
    kitchen.write(order=other)
    kitchen.at[10] = lambda: kitchen.write(order=other, waiting="A question about the other order")
    kitchen.at[20] = lambda: kitchen.write(order=other, finished="2026-12-31 14:20:00Z")
    assert kitchen.watch() == 1
    assert kitchen.minutes() == 60
    assert "hasn't opened this order's ledger" in capsys.readouterr().out


def test_an_earlier_runs_finished_ledger_is_no_news(kitchen: Kitchen, capsys: pytest.CaptureFixture[str]) -> None:
    kitchen.write(finished="2026-12-30 09:00:00Z")
    kitchen.at[5] = kitchen.write  # the chef has started the order over
    kitchen.at[20] = lambda: kitchen.write(finished="2026-12-31 14:20:00Z")
    assert kitchen.watch() == 0
    assert kitchen.minutes() == 20
    kitchen.write(finished="2026-12-31 14:20:00Z")
    assert kitchen.watch() == 1  # and a chef that never starts is noticed too
    assert "hasn't opened this order's ledger" in capsys.readouterr().out


def test_a_ledger_that_is_being_written_is_read_again(kitchen: Kitchen) -> None:
    (kitchen.repo / ".claude/kitchen/ledger.json").write_text('{"order": "', encoding="utf-8")
    kitchen.at[1] = lambda: kitchen.write(finished="2026-12-31 14:01:00Z")
    assert kitchen.watch() == 0


def test_no_order_file_is_bad_input(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert watch_order.main(["orders/none.md", "--repo", str(tmp_path)]) == 2
    assert "no order file" in capsys.readouterr().err
