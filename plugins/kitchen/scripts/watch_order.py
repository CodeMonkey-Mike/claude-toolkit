#!/usr/bin/env python
"""watch_order.py: wait beside a running order, and end as soon as somebody should look at it.

    python watch_order.py <order file> [--repo <main checkout>] [--ledger .claude/kitchen] [--quiet 60]

The session that starts an order with run_order.py starts this one beside it, also in the background. A session is woken
when a background command ends, so this script ends when there is news for it:

- the order is finished;
- the chef needs Mike (the ledger's "Waiting on Mike" line has a new text);
- the ledger has had no new line for --quiet minutes. That may be fine, a big ticket can take that long. Look at what the
  crew is doing, then start this script again.

Why: on 2026-12-31 an order's last ticket repeated three tests about 720 times, and a finished release waited for it. The
session only waited for the order's end, so nobody saw it for over an hour. The chef can't see it either: while a
cook works, the chef sleeps.

It only reads. Exit code: 0 finished, 1 no news, 2 bad input, 3 the chef needs Mike.
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict

LOOK_EVERY_S = 30
OPEN_STATES = ("cooking", "tasting", "at-the-pass")
FINISHED, NO_NEWS, BAD_INPUT, NEEDS_MIKE = 0, 1, 2, 3


class TicketState(TypedDict):
    id: str
    state: str


class LedgerState(TypedDict):
    """The fields this script reads of ledger.json. ledger.py writes that file, and has its whole shape (Ledger)."""
    order: str
    updated: str
    finished: str
    waiting: str
    tickets: list[TicketState]


@dataclass(frozen=True)
class Clock:
    now: Callable[[], datetime]
    sleep: Callable[[float], None]


@dataclass(frozen=True)
class Watch:
    order: str
    ledger: Path
    quiet_minutes: float
    clock: Clock


def read_ledger(ledger: Path, order: str) -> LedgerState | None:
    """This order's ledger, or None while the folder holds another order's, none, or one that is being written."""
    try:
        led: LedgerState = json.loads((ledger / "ledger.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, PermissionError, json.JSONDecodeError):
        return None
    return led if Path(led["order"]).name == Path(order).name else None


def updated_at(led: LedgerState) -> datetime:
    return datetime.strptime(led["updated"], "%Y-%m-%d %H:%M:%SZ").replace(tzinfo=timezone.utc)


def last_step(ledger: Path, order: str) -> str:
    """What the crew did last, in the words of the newest run's stream; empty when the stream doesn't say."""
    logs = sorted((ledger / "ledger-runs").glob(f"{Path(order).stem}-*.jsonl"), key=lambda p: p.stat().st_mtime)
    lines = logs[-1].read_text(encoding="utf-8", errors="replace").splitlines() if logs else []
    for line in reversed(lines):
        if '"task_progress"' not in line:
            continue
        try:
            event: object = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("subtype") == "task_progress":
            return str(event.get("description") or "")
    return ""


def no_news(w: Watch, led: LedgerState | None) -> str:
    text = f"no new line in the ledger for {w.quiet_minutes:g} minutes."
    if led is None:
        return f"{text} The chef hasn't opened this order's ledger yet."
    working = ", ".join(f"{t['id']} {t['state']}" for t in led["tickets"] if t["state"] in OPEN_STATES)
    step = last_step(w.ledger, w.order)
    return f"{text} Open: {working or 'no ticket'}." + (f" The crew's last step: {step}." if step else "")


def this_runs(led: LedgerState | None, first: LedgerState | None) -> LedgerState | None:
    """The ledger, unless it is an earlier run's: that one was finished at the start, and it stays there until the chef
    of this run puts it away."""
    if led and first and first["finished"] and led["finished"] == first["finished"]:
        return None
    return led


def news(led: LedgerState | None, first: LedgerState | None) -> tuple[int, str] | None:
    """What somebody should know right away. A question that was there at the start is no news."""
    if led and led["finished"]:
        return FINISHED, "the order is finished."
    if led and led["waiting"] and led["waiting"] != (first["waiting"] if first else ""):
        return NEEDS_MIKE, f"the chef needs Mike: {led['waiting']}"
    return None


def watch(w: Watch) -> tuple[int, str]:
    """Look until there is news, or none for too long."""
    started = w.clock.now()
    first = read_ledger(w.ledger, w.order)
    while True:
        led = this_runs(read_ledger(w.ledger, w.order), first)
        found = news(led, first)
        if found:
            return found
        last_line = max(started, updated_at(led)) if led else started
        if (w.clock.now() - last_line).total_seconds() >= w.quiet_minutes * 60:
            return NO_NEWS, no_news(w, led)
        w.clock.sleep(LOOK_EVERY_S)


def main(argv: list[str], clock: Clock | None = None) -> int:
    ap = argparse.ArgumentParser(description="Wait beside a running order until somebody should look at it.")
    ap.add_argument("order", help="the order file, relative to --repo")
    ap.add_argument("--repo", default=".", help="the repo's main checkout (default: the current folder)")
    ap.add_argument("--ledger", default=".claude/kitchen", help="the ledger folder, relative to --repo")
    ap.add_argument("--quiet", type=float, default=60, metavar="MINUTES", help="how long no news is fine (default: 60)")
    a = ap.parse_args(argv)
    repo = Path(a.repo).resolve()
    if not (repo / a.order).is_file():
        print(f"WATCH_ORDER: no order file at {repo / a.order}", file=sys.stderr)
        return BAD_INPUT
    clock = clock or Clock(lambda: datetime.now(timezone.utc), time.sleep)
    code, text = watch(Watch(a.order, repo / a.ledger, a.quiet, clock))
    print(f"watch_order: {text}", flush=True)
    return code


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):  # a character the console can't show must not hide the news
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="replace")
    sys.exit(main(sys.argv[1:]))
