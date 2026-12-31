#!/usr/bin/env python
"""run_order.py: run one kitchen order unattended, and restart the chef on Opus if Fable's allowance runs out.

    python run_order.py <order file> [--repo <main checkout>] [--ledger .claude/kitchen]
    python run_order.py <order file> --pick-up <session id>     # carry on a stopped chef, on Opus at max

The chef runs in --repo (default: the current folder); the order file's path is relative to it. The chef starts on
Fable at high effort. When Fable's weekly allowance runs out, Claude Code would carry on with another model at the
same effort; CLAUDE_CODE_NO_MODEL_FALLBACK makes it stop instead. If a run stops on a usage limit before the order's
ledger is finished, this script resumes the same conversation once, on Opus at max effort. A run that ends early for
any other reason is reported, not retried.

An agent file's `effort:` doesn't reach the session's main thread (order C2's chef ran at medium, 2026-12-12), so the
chef's effort is set here, on the command line. The cooks and tasters take theirs from their agent files.

Each run's stream goes to <ledger>/ledger-runs/<order>-<UTC time>-<model>.jsonl, git-ignored with the ledger.
A run says nothing until it ends. watch_order.py, started beside it, ends when the chef needs Mike or there has been no
news for an hour.
Exit code: 0 when the order's ledger is finished, 1 when it isn't, 2 for bad input.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict, TypeGuard

FIRST = ("fable", "high")
FALLBACK = ("opus", "max")
# Without these, a headless chef stops background cooks 10 minutes after its last turn, and Claude Code swaps
# models by itself when Fable runs out (at the same effort) instead of stopping.
ENV = {"CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS": "0", "CLAUDE_CODE_NO_MODEL_FALLBACK": "1"}
LIMIT_TEXT = re.compile(r"usage limit|hit your limit|limit reached|included fable usage|model substitution", re.I)

WATCHER = Path(__file__).with_name("watch_order.py")

Runner = Callable[[list[str], str, Path, Path], int]


class Event(TypedDict, total=False):
    """The fields this script reads of one event in a run's stream. Claude Code writes the stream, so any field may be
    missing or hold anything: it is an object until the code has looked."""
    type: object
    subtype: object
    session_id: object
    parent_tool_use_id: object
    rate_limit_info: object
    error: object
    isApiErrorMessage: object
    message: object
    api_error_status: object
    is_error: object
    result: object


class LedgerHead(TypedDict, total=False):
    """The fields this script reads of ledger.json. ledger.py writes that file, and has its whole shape (Ledger)."""
    order: str
    started: str
    finished: str


@dataclass(frozen=True)
class Run:
    session_id: str
    limit_stop: bool
    last_result: str


@dataclass(frozen=True)
class Kitchen:
    order: str
    repo: Path
    ledger: Path
    claude: str
    runner: Runner
    finished_before: str  # the start time of this order's ledger if it was already finished at launch


def chef_command(claude: str, model: str, effort: str, resume: str = "") -> list[str]:
    cmd = [claude, "-p", "--agent", "chef", "--model", model, "--effort", effort,
           "--dangerously-skip-permissions", "--output-format", "stream-json", "--verbose"]
    return cmd + (["--resume", resume] if resume else [])


def pick_up_prompt(order: str, why: str) -> str:
    return (f"{why}, so this conversation now carries on with Opus at max effort. Pick up the order {order} where it "
            "stopped. Any cook or taster whose result you haven't seen is gone. Read the ledger with show, check each "
            "open ticket's branch and PR, and carry on. Don't run init again.")


def is_event(value: object) -> TypeGuard[Event]:
    """Whether a line of the stream holds an event: any JSON object is one, as Event requires no field."""
    return isinstance(value, dict)


def nested(value: object, key: str) -> object:
    """One field of an object inside an event; None when the event has no such object. Anything else in its place
    stops the script with the error that calling its .get would give."""
    if not value:
        return None
    if not isinstance(value, dict):
        raise AttributeError(f"{type(value).__name__!r} object has no attribute 'get'")
    return value.get(key)


def text_of(content: object) -> str:
    """The text of a message's content: a string, or a list of blocks."""
    if isinstance(content, str):
        return content
    blocks = content if isinstance(content, list) else []
    return " ".join(str(b.get("text", "")) for b in blocks if isinstance(b, dict))


def is_limit_stop(e: Event) -> bool:
    """Whether one stream event says the chef's run stopped on a usage limit."""
    kind = e.get("type")
    if kind == "rate_limit_event":
        return nested(e.get("rate_limit_info"), "status") == "rejected"
    if e.get("parent_tool_use_id"):
        return False  # a cook's or a taster's stop is the chef's to handle, not this script's
    if kind == "assistant":
        return assistant_hit_limit(e)
    return kind == "result" and result_hit_limit(e)


def says_limit(failed: bool, text: str) -> bool:
    return failed and LIMIT_TEXT.search(text) is not None


def assistant_hit_limit(e: Event) -> bool:
    failed = bool(e.get("error") or e.get("isApiErrorMessage"))
    return e.get("error") == "rate_limit" or says_limit(failed, text_of(nested(e.get("message"), "content")))


def result_hit_limit(e: Event) -> bool:
    return e.get("api_error_status") == 429 or says_limit(bool(e.get("is_error")), str(e.get("result") or ""))


def read_run(log: Path) -> Run:
    session_id, last, limit = "", "", False
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            e: object = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not is_event(e):
            continue
        if e.get("type") == "system" and e.get("subtype") == "init":
            session_id = session_id or str(e.get("session_id") or "")
        if e.get("type") == "result" and not e.get("parent_tool_use_id"):
            last = str(e.get("result") or "")
        limit = limit or is_limit_stop(e)
    return Run(session_id, limit, last)


def ledger_of(ledger: Path, order: str) -> LedgerHead:
    """This order's ledger, or {} when the ledger folder holds another order's or none."""
    j = ledger / "ledger.json"
    if not j.is_file():
        return {}
    led: LedgerHead = json.loads(j.read_text(encoding="utf-8"))
    return led if Path(str(led.get("order", ""))).name == Path(order).name else {}


def finished(k: Kitchen) -> bool:
    led = ledger_of(k.ledger, k.order)
    return bool(led.get("finished")) and led.get("started") != k.finished_before


def stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def say(text: str) -> None:
    print(f"run_order: {text}", flush=True)


def one_run(k: Kitchen, stage: tuple[str, str], prompt: str, resume: str = "") -> Run:
    model, effort = stage
    log = k.ledger / "ledger-runs" / f"{Path(k.order).stem}-{stamp()}-{model}.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    say(f"start this beside it, so that a stuck order gets noticed: python {WATCHER.as_posix()} {k.order}")
    say(f"chef on {model} at {effort} effort" + (f", resuming {resume}" if resume else "") + f"; stream: {log}")
    code = k.runner(chef_command(k.claude, model, effort, resume), prompt, k.repo, log)
    run = read_run(log)
    say(f"the chef's run ended (exit {code})" + ("; it stopped on a usage limit" if run.limit_stop else ""))
    return run


def report(k: Kitchen, run: Run) -> int:
    if finished(k):
        say(f"order finished: {k.ledger / 'ledger.md'}")
        return 0
    say(f"the order is NOT finished: {k.ledger / 'ledger.md'}")
    if run.last_result:
        say(f"the chef's last words: {run.last_result[:500]}")
    if run.session_id:
        say(f"to carry on with Opus at max: python {Path(__file__).as_posix()} {k.order} --pick-up {run.session_id}")
    return 1


def run_order(k: Kitchen, pick_up: str = "") -> int:
    why = "The chef's earlier run stopped before the order was done"
    if not pick_up:
        run = one_run(k, FIRST, f"Run the order {k.order}")
        if finished(k) or not (run.limit_stop and run.session_id):
            return report(k, run)
        pick_up, why = run.session_id, "Fable's allowance ran out"
        say("Fable's allowance ran out: resuming the same conversation on Opus at max effort")
    return report(k, one_run(k, FALLBACK, pick_up_prompt(k.order, why), resume=pick_up))


def run_claude(cmd: list[str], prompt: str, cwd: Path, log: Path) -> int:
    """The real runner: the prompt goes in on stdin, the stream into the log, stderr beside it."""
    env = {**os.environ, **ENV}
    with log.open("wb") as out, log.with_suffix(".err.txt").open("wb") as err:
        done = subprocess.run(cmd, input=prompt.encode("utf-8"), stdout=out, stderr=err, cwd=cwd, env=env, check=False)
    return done.returncode


def find_claude() -> str:
    return shutil.which("claude.exe") or shutil.which("claude.cmd") or shutil.which("claude") or ""


def main(argv: list[str], runner: Runner = run_claude) -> int:
    ap = argparse.ArgumentParser(description="Run one kitchen order unattended (see the module docstring).")
    ap.add_argument("order", help="the order file, relative to --repo")
    ap.add_argument("--repo", default=".", help="the repo's main checkout (default: the current folder)")
    ap.add_argument("--ledger", default=".claude/kitchen", help="the ledger folder, relative to --repo")
    ap.add_argument("--pick-up", default="", metavar="SESSION", help="carry on a stopped chef's session on Opus at max")
    ap.add_argument("--claude", default="", help="the claude program (default: found on PATH)")
    a = ap.parse_args(argv)
    repo = Path(a.repo).resolve()
    claude = a.claude or find_claude()
    problem = "" if (repo / a.order).is_file() else f"no order file at {repo / a.order}"
    problem = problem or ("" if claude else "no claude program on PATH (give --claude)")
    if problem:
        print(f"RUN_ORDER: {problem}", file=sys.stderr)
        return 2
    ledger = repo / a.ledger
    before = ledger_of(ledger, a.order)
    k = Kitchen(a.order, repo, ledger, claude, runner, str(before.get("started", "")) if before.get("finished") else "")
    return run_order(k, a.pick_up)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):  # a path the console can't encode must not stop the run
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="replace")
    sys.exit(main(sys.argv[1:]))
