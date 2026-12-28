#!/usr/bin/env python
"""scorecard.py: does the agents' work hold up? (roadmap K16)

    python scorecard.py collect <dir>                 add what ended since last time to the log
    python scorecard.py unread <dir>                  the suspects nobody has read yet, one a line
    python scorecard.py label <dir> <repo> <pr> <fixed_by> caused|older|not-a-fix --reason "..."
    python scorecard.py report <dir> [--month YYYY-MM] [--shipped "..."]     write <dir>/<month>.md (default: this month)

<dir> is the results folder. It holds scorecard.json (the settings: which repos), verdicts.jsonl (the log, only ever
added to) and one page a month. Keep it out of a public repo when it names private ones. The repos are only read.

`collect` reads each repo's kitchen ledgers (.claude/kitchen), its merged pull requests from GitHub and its git history
as last fetched. A later pull request that looks like a fix makes a suspect of each earlier one whose lines it changed.
A person or agent reads the pair and labels it: `caused` (the earlier one put the bug there), `older` (the bug was there
before it) or `not-a-fix`. `label` also takes a pair the script didn't find. A second label on a pair replaces the first.

Exit codes: 0 done; 1 some repo couldn't be read (the others are saved, and a second run picks it up); 2 bad input.
"""
from __future__ import annotations

import argparse
import io
import json
import subprocess
import sys
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import score_log as log
from score_log import LabelRow, PrRow, Row, ScoreError, ShippedRow, SuspectRow, TicketRow
from score_report import Outside, render
from score_sources import (Config, PullRequest, Repo, Ticket, as_dict, at_once, fetch_merged, load_config, read_ledgers)
from score_suspects import commit_owners, looks_like_fix, whose_lines

MISTAKES = Path(__file__).resolve().parents[2] / "make-it-a-check" / "scripts" / "mistakes.py"
WORKERS = 4


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --- collect


def ticket_rows(repo: str, found: list[Ticket], prs: dict[int, PullRequest]) -> list[TicketRow]:
    """The tickets that ended. GitHub decides whether one merged: where a person reviews, the ledger stops earlier."""
    rows: list[TicketRow] = []
    for t in found:
        pr = prs.get(t.pr) if t.pr is not None else None
        if pr or t.state == "dropped":
            rows.append({"type": "ticket", "repo": repo, "order": t.order, "ticket": t.id, "title": t.title,
                         "state": "merged" if pr else "dropped", "pr": pr.number if pr else None,
                         "taster_fail": t.taster_fail, "bot_round": t.bot_round, "at_once": at_once(t, found),
                         "at": pr.merged_at if pr else t.ended})
    return rows


def suspect_rows(repo: Repo, prs: list[PullRequest], orders: dict[int, str], known: set[int]) -> list[SuspectRow]:
    """The suspects each new fix makes. `known` holds the pull requests an earlier run already looked at."""
    ours = {p.number for p in prs if p.ours}
    fixes = [p for p in prs if p.number not in known and looks_like_fix(p, orders.get(p.number, ""))]
    owners = commit_owners(repo.folder, prs) if fixes else {}

    def changed_by(fix: PullRequest) -> Counter[int]:
        return whose_lines(repo.folder, fix.merge, owners)

    with ThreadPoolExecutor(WORKERS) as pool:       # git blame is most of the work, and each fix is its own
        changed = list(pool.map(changed_by, fixes))
    return [{"type": "suspect", "repo": repo.name, "pr": pr, "fixed_by": fix.number, "lines": lines}
            for fix, found in zip(fixes, changed) for pr, lines in sorted(found.items()) if pr in ours]


def collect_repo(repo: Repo, since: str, old: list[Row]) -> list[Row]:
    if not (repo.folder / ".git").exists():
        raise ScoreError(f"{repo.folder} is no git repo: check its folder in the settings")
    prs = fetch_merged(repo, since)
    found = read_ledgers(repo.folder)
    have_tickets = {log.ticket_key(t) for t in log.tickets(old)}
    known = {number for name, number in log.pull_requests(old) if name == repo.name}
    orders = {t.pr: f"{t.order} {t.order_title}" for t in found if t.pr is not None}
    new_tickets = [t for t in ticket_rows(repo.name, found, {p.number: p for p in prs})
                   if log.ticket_key(t) not in have_tickets]
    new_prs: list[PrRow] = [{"type": "pr", "repo": repo.name, "pr": p.number, "title": p.title, "by": p.by,
                             "at": p.merged_at, "merge": p.merge} for p in prs if p.number not in known]
    return [*new_tickets, *new_prs, *suspect_rows(repo, prs, orders, known)]


def cmd_collect(folder: Path, config: Config) -> int:
    old = log.read_log(folder)

    def one(repo: Repo) -> tuple[Repo, list[Row], str]:
        try:
            return repo, collect_repo(repo, config.since, old), ""
        except ScoreError as e:
            return repo, [], str(e)

    failed = False
    with ThreadPoolExecutor(WORKERS) as pool:
        for repo, rows, problem in pool.map(one, config.repos):
            log.append(folder, rows)
            counts = {kind: sum(r["type"] == kind for r in rows) for kind in ("ticket", "pr", "suspect")}
            print(f"{repo.name}: NOT READ: {problem}" if problem else
                  f"{repo.name}: {counts['ticket']} tickets, {counts['pr']} pull requests, {counts['suspect']} suspects added")
            failed = failed or bool(problem)
    return 1 if failed else 0


# --- unread and label


def cmd_unread(folder: Path) -> int:
    rows = log.read_log(folder)
    prs = log.pull_requests(rows)
    for s in log.unread(rows):
        early, late = prs[s["repo"], s["pr"]], prs[s["repo"], s["fixed_by"]]
        print(f"{s['repo']} #{s['pr']} ({early['title']}) <- {s['lines']} lines changed by #{s['fixed_by']} ({late['title']})")
    return 0


def cmd_label(folder: Path, repo: str, pr: int, fixed_by: int, label: str, reason: str) -> int:
    prs = log.pull_requests(log.read_log(folder))
    for number in (pr, fixed_by):
        if (repo, number) not in prs:
            raise ScoreError(f"the log has no merged pull request {repo} #{number}")
    if not reason.strip():
        raise ScoreError("--reason is empty: say in a line why")
    if prs[repo, pr]["by"] == "other":
        raise ScoreError(f"#{pr} is someone else's: only ours are scored")
    if prs[repo, pr]["at"] >= prs[repo, fixed_by]["at"]:
        raise ScoreError(f"#{fixed_by} merged before #{pr}, so it can't have fixed it")
    row: LabelRow = {"type": "label", "repo": repo, "pr": pr, "fixed_by": fixed_by, "label": label,
                     "reason": reason.strip(), "at": now()}
    log.append(folder, [row])
    print(f"{repo} #{pr} <- #{fixed_by}: {label}")
    return 0


# --- report


def run_python(script: Path, *args: str) -> str:
    r = subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True, encoding="utf-8",
                       timeout=300)
    if r.returncode != 0:
        raise ScoreError(f"{script.name} {' '.join(args)} failed: {(r.stderr or r.stdout).strip()}")
    return r.stdout


def month_counts(printed: str, month: str, repo: str) -> dict[str, int]:
    months = as_dict(as_dict(json.loads(printed), repo).get("months"), f"{repo}: months")
    return {k: v for k, v in as_dict(months.get(month, {}), f"{repo}: {month}").items() if isinstance(v, int)}


def look_outside(config: Config, month: str) -> Outside:
    """The checks added in every repo, and the pull request counts of the repos that show them."""
    def checks(repo: Repo) -> int:
        return int(run_python(MISTAKES, "count", "--root", str(repo.folder)))

    def stats(repo: Repo) -> dict[str, int]:
        return month_counts(run_python(script, "--repo", repo.github, "--json"), month, repo.name) if script else {}

    script = config.pr_stats
    counted = [r for r in config.repos if script and r.pr_stats]
    with ThreadPoolExecutor(WORKERS) as pool:
        added, counts = pool.map(checks, config.repos), pool.map(stats, counted)
        return Outside({r.name: n for r, n in zip(config.repos, added)}, {r.name: c for r, c in zip(counted, counts)})


def cmd_report(folder: Path, config: Config, month: str, what_shipped: str | None) -> int:
    try:
        datetime.strptime(month, "%Y-%m")
    except ValueError as e:
        raise ScoreError(f"--month is not a month like 2026-12: {month!r}") from e
    if what_shipped:
        row: ShippedRow = {"type": "shipped", "month": month, "text": what_shipped, "at": now()}
        log.append(folder, [row])
    page = folder / f"{month}.md"
    text = render(log.read_log(folder), month, datetime.now(timezone.utc).date(), look_outside(config, month))
    page.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {page}")
    return 0


# The settings are read for every command: without them a mistyped folder would look like one with nothing left to read.
COMMANDS: dict[str, Callable[[Path, Config, argparse.Namespace], int]] = {
    "collect": lambda folder, config, a: cmd_collect(folder, config),
    "unread": lambda folder, config, a: cmd_unread(folder),
    "label": lambda folder, config, a: cmd_label(folder, a.repo, a.pr, a.fixed_by, a.label, a.reason),
    "report": lambda folder, config, a: cmd_report(folder, config, a.month, a.shipped),
}


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Does the agents' work hold up? A log and a monthly page.")
    sub = ap.add_subparsers(dest="command", required=True)
    for name in COMMANDS:
        sub.add_parser(name).add_argument("dir", type=Path)
    label = sub.choices["label"]
    label.add_argument("repo")
    label.add_argument("pr", type=int)
    label.add_argument("fixed_by", type=int)
    label.add_argument("label", choices=log.LABELS)
    label.add_argument("--reason", required=True)
    report = sub.choices["report"]
    report.add_argument("--month", default=datetime.now(timezone.utc).strftime("%Y-%m"))
    report.add_argument("--shipped", help="one line: what shipped this month that a user can see")
    return ap


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
    a = build_parser().parse_args(argv)
    try:
        folder: Path = a.dir.resolve()
        return COMMANDS[a.command](folder, load_config(folder), a)
    except ScoreError as e:
        print(f"scorecard: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
