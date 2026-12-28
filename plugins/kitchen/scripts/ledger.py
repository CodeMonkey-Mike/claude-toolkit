#!/usr/bin/env python
"""ledger.py: the chef's ledger for one kitchen order. The chef has no Edit or Write tool; this is how it writes.

    python ledger.py init <dir> --order <order file> --title "<what the order is>" [--fresh]
    python ledger.py add <dir> T1 "persona-lint: a known-bad entry fails" [--after T0]
    python ledger.py set <dir> T1 cooking [--branch task/s1-t1-persona-lint] [--pr 14] [--note "..."]
    python ledger.py order <dir> --branch feat/s1-voice  # the order's own branch; then --pr 14, --review-round, --merged
    python ledger.py bump <dir> T1 taster_fail          # or cook_round, bot_round
    python ledger.py waiting <dir> "Mike: ..."           # the one thing the kitchen needs from Mike; --clear to empty
    python ledger.py decision <dir> "Kept buttonVariants: shadcn components import it"
    python ledger.py found <dir> "T2's taster: utils.py:40 swallows every error"   # outside the tickets, for Mike
    python ledger.py done <dir> --summary "4 of 5 merged; T3 blocked: ..."
    python ledger.py show <dir>                          # prints the ledger

<dir> holds two files: ledger.json (the state) and ledger.md (what Mike reads, rewritten on every change). A new
`init` moves an earlier ledger aside to ledger-<its start time>.json/.md, so nothing is overwritten. It refuses when
the earlier ledger is for the same order and isn't finished: a stopped order is picked up, not started again
(`--fresh` starts it again anyway).

States, in order: planned, cooking, tasting, at-the-pass (its PR is open and under review), joined (that PR is merged into
the order's branch), merged; or blocked, dropped. The order has a branch and a pull request of its own (since 0.3.0): `order`
records them, and `order --merged` turns every joined ticket into merged. Before 0.3.0 a ticket's PR went straight into the
default branch, from at-the-pass to merged.
Every change is stamped (UTC) in the ticket's history and in the timeline, so a finished ledger shows how long each
ticket took, how many times the taster sent it back, and how many review rounds it needed.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import NotRequired, TypedDict

STATES = ["planned", "cooking", "tasting", "at-the-pass", "joined", "merged", "blocked", "dropped"]
COUNTERS = ["cook_round", "taster_fail", "bot_round"]
COUNTER_HEADINGS = {"cook_round": "Cook rounds", "taster_fail": "Taster fails", "bot_round": "Review rounds"}


class LedgerError(Exception):
    pass


class Ticket(TypedDict):
    """One ticket of the ledger."""
    id: str
    title: str
    state: str  # one of STATES
    branch: str
    pr: str  # the number, without the #
    after: list[str]  # the ids of the tickets it waits for
    note: str
    counts: dict[str, int]  # one for each of COUNTERS
    history: list[str]


class Ledger(TypedDict):
    """What ledger.json holds. This script is the only one that writes it, so a loaded file is not checked."""
    title: str
    order: str
    started: str
    updated: str
    finished: str  # empty until `done`, and so is the summary
    waiting: str
    tickets: list[Ticket]
    decisions: list[str]
    found: NotRequired[list[str]]  # a ledger from before 0.2.0 has none
    timeline: list[str]
    summary: str
    order_branch: NotRequired[str]  # the order's own branch, its PR and that PR's review rounds: none before 0.3.0
    order_pr: NotRequired[str]
    review_rounds: NotRequired[int]


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")


def paths(d: Path) -> tuple[Path, Path]:
    return d / "ledger.json", d / "ledger.md"


def load(d: Path) -> Ledger:
    j, _ = paths(d)
    if not j.is_file():
        raise LedgerError(f"no ledger in {d}: start one with `init`")
    return json.loads(j.read_text(encoding="utf-8"))


def save(d: Path, led: Ledger) -> None:
    j, m = paths(d)
    led["updated"] = now()
    j.write_text(json.dumps(led, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    m.write_text(render(led), encoding="utf-8")


def ticket(led: Ledger, tid: str) -> Ticket:
    for t in led["tickets"]:
        if t["id"] == tid:
            return t
    raise LedgerError(f"no ticket {tid} in this ledger (it has: {', '.join(t['id'] for t in led['tickets']) or 'none'})")


def event(led: Ledger, text: str) -> None:
    led["timeline"].append(f"{now()} {text}")


def render(led: Ledger) -> str:
    """The page Mike reads (ledger.md, and `show`): the header, the count, the tickets' table, the tail sections."""
    ts = led["tickets"]
    lines = [
        *header_lines(led),
        "",
        count_line(ts),
        *order_lines(led),
        "",
        "| Ticket | Title | State | Branch | PR | " + " | ".join(COUNTER_HEADINGS[c] for c in COUNTERS) + " | Note |",
        "|---|---|---|---|---|" + "---|" * len(COUNTERS) + "---|",
        *[ticket_row(t) for t in ts],
    ]
    return "\n".join(lines + tail_sections(led)) + "\n"


def header_lines(led: Ledger) -> list[str]:
    """The order's title, its file and times, and the one thing the kitchen waits on Mike for."""
    return [
        f"# Kitchen ledger: {led['title']}",
        "",
        f"Order: `{led['order']}` · started {led['started']} · updated {led['updated']}"
        + (f" · **finished {led['finished']}**" if led.get("finished") else ""),
        "",
        f"**Waiting on Mike:** {led['waiting'] or 'nothing'}",
    ]


def count_line(tickets: list[Ticket]) -> str:
    """How far the order is: "**2 of 5 merged**", then ", 1 blocked" and ", 1 dropped" where there are any."""
    count = {s: sum(1 for t in tickets if t["state"] == s) for s in STATES}
    return (f"**{count['merged']} of {len(tickets)} merged**"
            + (f", {count['joined']} on the order's branch" if count["joined"] else "")
            + "".join(f", {count[s]} {s}" for s in ("blocked", "dropped") if count[s]))


def order_lines(led: Ledger) -> list[str]:
    """The order's branch, its pull request and that PR's review rounds, once there is a branch."""
    branch, pr = led.get("order_branch"), led.get("order_pr")
    if not branch:
        return []
    shown = f"#{pr}, review rounds: {led.get('review_rounds', 0)}" if pr else "not open yet"
    return ["", f"Branch: `{branch}` · pull request: {shown}"]


def ticket_row(t: Ticket) -> str:
    """One ticket's row of the table. A `|` in a cell becomes `/`, so a title or a note can't break the table."""
    cells = [t["id"], t["title"], t["state"], f"`{t['branch']}`" if t["branch"] else "", f"#{t['pr']}" if t["pr"] else "",
             *[str(t["counts"][c]) for c in COUNTERS], t["note"]]
    return "| " + " | ".join(c.replace("|", "/") for c in cells) + " |"


def tail_sections(led: Ledger) -> list[str]:
    """The decisions, what the tasters found outside the tickets, the summary and the timeline."""
    lines: list[str] = []
    for heading, items in (("Decisions", led["decisions"]), ("Found along the way", led.get("found", []))):
        if items:
            lines += ["", f"## {heading}", ""] + [f"- {x}" for x in items]
    if led.get("summary"):
        lines += ["", "## Summary", "", led["summary"]]
    return lines + ["", "## Timeline", ""] + [f"- {x}" for x in led["timeline"]]


def refuse_to_restart(old: Ledger, order: str) -> None:
    """A stopped order is picked up from its ledger, never started over by accident: that would lose its state."""
    if old.get("finished") or Path(str(old.get("order", ""))).name != Path(order).name:
        return
    merged = sum(1 for t in old["tickets"] if t["state"] == "merged")
    raise LedgerError(f"this order's ledger is unfinished ({merged} of {len(old['tickets'])} merged). Pick it up: "
                      "`show`, then carry on from each open ticket. To start the order over: `init --fresh`.")


def cmd_init(d: Path, order: str, title: str, fresh: bool = False) -> str:
    d.mkdir(parents=True, exist_ok=True)
    j, m = paths(d)
    moved = ""
    if j.is_file():
        old: Ledger = json.loads(j.read_text(encoding="utf-8"))
        if not fresh:
            refuse_to_restart(old, order)
        stamp = old.get("started", "old").replace(":", "").replace(" ", "-")
        for p in (j, m):
            if p.is_file():
                p.rename(p.with_name(f"{p.stem}-{stamp}{p.suffix}"))
        moved = f" (the earlier ledger is now ledger-{stamp}.*)"
    led: Ledger = {"title": title, "order": order, "started": now(), "updated": "", "finished": "", "waiting": "",
                   "tickets": [], "decisions": [], "found": [], "timeline": [], "summary": ""}
    event(led, f"ledger started for {order}")
    save(d, led)
    return f"ledger started in {d}{moved}"


def cmd_add(d: Path, tid: str, title: str, after: str | None) -> str:
    led = load(d)
    if any(t["id"] == tid for t in led["tickets"]):
        raise LedgerError(f"ticket {tid} is already in the ledger")
    deps = [x.strip() for x in (after or "").split(",") if x.strip()]
    for x in deps:
        ticket(led, x)
    led["tickets"].append({"id": tid, "title": title, "state": "planned", "branch": "", "pr": "", "after": deps,
                           "note": "", "counts": {c: 0 for c in COUNTERS}, "history": [f"{now()} planned"]})
    event(led, f"{tid} planned: {title}" + (f" (after {', '.join(deps)})" if deps else ""))
    save(d, led)
    return f"{tid} added"


def cmd_set(d: Path, tid: str, state: str, branch: str | None, pr: str | None, note: str | None) -> str:
    if state not in STATES:
        raise LedgerError(f"unknown state {state!r}; one of: {', '.join(STATES)}")
    led = load(d)
    t = ticket(led, tid)
    if state == "cooking" and t["state"] != "cooking":
        t["counts"]["cook_round"] += 1
    t["state"] = state
    if branch is not None:
        t["branch"] = branch
    if pr is not None:
        t["pr"] = str(pr).lstrip("#")
    if note is not None:
        t["note"] = note
    t["history"].append(f"{now()} {state}" + (f": {note}" if note else ""))
    event(led, f"{tid} {state}" + (f" (PR #{t['pr']})" if pr else "") + (f": {note}" if note else ""))
    save(d, led)
    return f"{tid} is {state}"


def cmd_bump(d: Path, tid: str, counter: str) -> str:
    if counter not in COUNTERS:
        raise LedgerError(f"unknown counter {counter!r}; one of: {', '.join(COUNTERS)}")
    led = load(d)
    t = ticket(led, tid)
    t["counts"][counter] += 1
    event(led, f"{tid} {counter} -> {t['counts'][counter]}")
    save(d, led)
    return f"{tid} {counter} = {t['counts'][counter]}"


def cmd_order(d: Path, branch: str | None, pr: str | None, review_round: bool) -> str:
    """Records the order's branch, its pull request, or one more review round without approval."""
    led = load(d)
    told: list[str] = []
    if branch:
        led["order_branch"] = branch
        told.append(f"branch {branch}")
    if pr:
        led["order_pr"] = pr.lstrip("#")
        told.append(f"PR #{led['order_pr']}")
    if review_round:
        led["review_rounds"] = led.get("review_rounds", 0) + 1
        told.append(f"review rounds {led['review_rounds']}")
    if not told:
        raise LedgerError("give --branch, --pr, --review-round or --merged")
    text = "the order: " + ", ".join(told)
    event(led, text)
    save(d, led)
    return text


def cmd_order_merged(d: Path) -> str:
    """The order's pull request is merged, and with it every ticket on its branch."""
    led = load(d)
    pr = led.get("order_pr")
    if not pr:
        raise LedgerError("the order has no pull request yet: `order <dir> --pr <number>` first")
    open_ = [t["id"] for t in led["tickets"] if t["state"] not in ("joined", "merged", "blocked", "dropped")]
    if open_:
        raise LedgerError(f"not on the order's branch yet: {', '.join(open_)}. Join, block or drop each first.")
    joined = [t for t in led["tickets"] if t["state"] == "joined"]
    for t in joined:
        t["state"] = "merged"
        t["history"].append(f"{now()} merged")
    event(led, f"the order: PR #{pr} merged, with {', '.join(t['id'] for t in joined) or 'no ticket'}")
    save(d, led)
    return f"{len(joined)} merged"


def cmd_waiting(d: Path, text: str | None, clear: bool) -> str:
    if not clear and not text:
        raise LedgerError("give the text, or --clear")
    led = load(d)
    led["waiting"] = "" if clear else (text or "")
    event(led, "waiting on Mike: " + (led["waiting"] or "nothing"))
    save(d, led)
    return "waiting line " + ("cleared" if clear else "set")


def cmd_decision(d: Path, text: str) -> str:
    led = load(d)
    led["decisions"].append(f"{now()} {text}")
    event(led, f"decision: {text}")
    save(d, led)
    return "decision recorded"


def cmd_found(d: Path, text: str) -> str:
    led = load(d)
    led.setdefault("found", []).append(text)
    event(led, f"found: {text}")
    save(d, led)
    return "noted under Found along the way"


def cmd_done(d: Path, summary: str) -> str:
    led = load(d)
    open_ = [t["id"] for t in led["tickets"] if t["state"] not in ("merged", "blocked", "dropped")]
    if open_:
        raise LedgerError(f"still open: {', '.join(open_)}. Merge, block or drop each first.")
    led["finished"] = now()
    led["summary"] = summary
    event(led, "order finished")
    save(d, led)
    return "ledger finished"


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="The kitchen chef's ledger.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("dir")
    p.add_argument("--order", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--fresh", action="store_true")
    p = sub.add_parser("add")
    p.add_argument("dir")
    p.add_argument("id")
    p.add_argument("title")
    p.add_argument("--after")
    p = sub.add_parser("set")
    p.add_argument("dir")
    p.add_argument("id")
    p.add_argument("state")
    p.add_argument("--branch")
    p.add_argument("--pr")
    p.add_argument("--note")
    p = sub.add_parser("bump")
    p.add_argument("dir")
    p.add_argument("id")
    p.add_argument("counter")
    p = sub.add_parser("order")
    p.add_argument("dir")
    p.add_argument("--branch")
    p.add_argument("--pr")
    p.add_argument("--review-round", action="store_true")
    p.add_argument("--merged", action="store_true")
    p = sub.add_parser("waiting")
    p.add_argument("dir")
    p.add_argument("text", nargs="?")
    p.add_argument("--clear", action="store_true")
    for name in ("decision", "found"):
        p = sub.add_parser(name)
        p.add_argument("dir")
        p.add_argument("text")
    p = sub.add_parser("done")
    p.add_argument("dir")
    p.add_argument("--summary", required=True)
    p = sub.add_parser("show")
    p.add_argument("dir")
    return ap


def dispatch(a: argparse.Namespace, d: Path) -> str:
    handlers: dict[str, Callable[[], str]] = {
        "init": lambda: cmd_init(d, a.order, a.title, a.fresh),
        "add": lambda: cmd_add(d, a.id, a.title, a.after),
        "set": lambda: cmd_set(d, a.id, a.state, a.branch, a.pr, a.note),
        "bump": lambda: cmd_bump(d, a.id, a.counter),
        "order": lambda: cmd_order_merged(d) if a.merged else cmd_order(d, a.branch, a.pr, a.review_round),
        "waiting": lambda: cmd_waiting(d, a.text, a.clear),
        "decision": lambda: cmd_decision(d, a.text),
        "found": lambda: cmd_found(d, a.text),
        "done": lambda: cmd_done(d, a.summary),
    }
    return handlers[a.cmd]()


def main(argv: list[str]) -> int:
    a = build_parser().parse_args(argv)
    d = Path(a.dir)
    try:
        if a.cmd == "show":
            sys.stdout.write(render(load(d)))
            return 0
        msg = dispatch(a, d)
    except LedgerError as e:
        print(f"LEDGER: {e}", file=sys.stderr)
        return 1
    print(f"ledger: {msg}")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):  # a title the console can't encode must not crash the chef
        if isinstance(stream, io.TextIOWrapper):
            with contextlib.suppress(AttributeError, ValueError):
                stream.reconfigure(errors="replace")
    sys.exit(main(sys.argv[1:]))
