"""score_sources.py: what the scorecard reads: its settings file, each repo's kitchen ledgers, and GitHub."""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from score_log import ScoreError

CONFIG_NAME = "scorecard.json"
WORKING = ("cooking", "tasting")
MOST = 1000                 # GitHub's search gives no more
PR_FIELDS = "number,title,body,headRefName,baseRefName,mergedAt,mergeCommit,author"


@dataclass(frozen=True)
class Repo:
    name: str
    folder: Path
    github: str             # OWNER/NAME
    author: str = ""        # whose pull requests count; empty: everyone's
    pr_stats: bool = True   # whether the page shows its pull request counts, which are everyone's


@dataclass(frozen=True)
class Config:
    since: str              # YYYY-MM-DD: pull requests merged before it are left out
    repos: list[Repo]
    pr_stats: Path | None   # a script that prints a repo's pull request counts (README.md)


@dataclass(frozen=True)
class PullRequest:
    number: int
    title: str
    body: str
    branch: str
    base: str               # the branch it merged into
    merged_at: str
    merge: str
    ours: bool

    @property
    def by(self) -> str:
        """The kitchen's are its tickets' branches, and an order's own (feat/...), which its text names."""
        kitchen = self.branch.startswith(("kitchen/", "task/")) or "Built by the kitchen:" in self.body
        return "other" if not self.ours else "kitchen" if kitchen else "session"


@dataclass
class Ticket:
    """One ticket as the ledgers tell it. `spans` are the times it was being cooked or tasted."""
    order: str
    order_title: str
    id: str
    title: str
    state: str
    branch: str
    pr: int | None
    taster_fail: int
    bot_round: int
    ended: str
    spans: list[tuple[datetime, datetime]] = field(default_factory=list[tuple[datetime, datetime]])


def as_dict(value: object, where: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ScoreError(f"{where} is not a JSON object")
    return {str(k): v for k, v in value.items()}


def as_list(value: object, where: str) -> list[object]:
    if not isinstance(value, list):
        raise ScoreError(f"{where} is not a JSON list")
    return list(value)


def text(data: dict[str, object], key: str, where: str, default: str | None = None) -> str:
    value = data.get(key, default)
    if not isinstance(value, str):
        raise ScoreError(f"{where}: {key} is missing or not a text")
    return value


def read_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ScoreError(f"{path} can't be read: {e}") from e


def load_config(folder: Path) -> Config:
    """The settings file in the results folder. Its paths are relative to that folder, or full."""
    path = folder / CONFIG_NAME
    data = as_dict(read_json(path), str(path))
    since = text(data, "since", str(path))
    try:
        datetime.strptime(since, "%Y-%m-%d")
    except ValueError as e:
        raise ScoreError(f"{path}: since is not a date like 2026-12-01: {since!r}") from e
    author = text(data, "author", str(path), "")
    repos: list[Repo] = []
    for item in as_list(data.get("repos"), f"{path}: repos"):
        one = as_dict(item, f"{path}: a repo")
        name = text(one, "name", f"{path}: a repo")
        repos.append(Repo(name, (folder / text(one, "folder", f"{path}: {name}")).resolve(),
                          text(one, "github", f"{path}: {name}"), author, one.get("pr_stats") is not False))
    stats = text(data, "pr_stats", str(path), "")
    return Config(since, repos, (folder / stats).resolve() if stats else None)


# --- the kitchen's ledgers


def parse_time(stamp: str) -> datetime:
    """The ledger's times: 2026-12-11 16:59:42Z."""
    return datetime.strptime(stamp, "%Y-%m-%d %H:%M:%SZ").replace(tzinfo=timezone.utc)


def history_states(history: list[object]) -> list[tuple[datetime, str]]:
    """Each history line, "<time> <state>" or "<time> <state>: <note>", as (time, state)."""
    out: list[tuple[datetime, str]] = []
    for line in history:
        stamp, state = str(line)[:20], str(line)[21:].split(":", 1)[0].strip()
        out.append((parse_time(stamp), state))
    return out


def working_spans(states: list[tuple[datetime, str]], end: datetime) -> list[tuple[datetime, datetime]]:
    """When it was being cooked or tasted. A last state that never changed again runs to `end`."""
    ends = [t for t, _ in states[1:]] + [end]
    return [(start, stop) for (start, state), stop in zip(states, ends) if state in WORKING and stop > start]


def ledger_ticket(raw: dict[str, object], order: str, order_title: str, end: datetime, where: str) -> Ticket:
    counts = as_dict(raw.get("counts"), f"{where}: counts")
    states = history_states(as_list(raw.get("history"), f"{where}: history"))
    pr = text(raw, "pr", where, "")

    def count(key: str) -> int:
        value = counts.get(key, 0)
        return value if isinstance(value, int) else 0

    return Ticket(order, order_title, text(raw, "id", where), text(raw, "title", where), text(raw, "state", where),
                  text(raw, "branch", where, ""), int(pr) if pr.isdigit() else None, count("taster_fail"), count("bot_round"),
                  states[-1][0].isoformat() if states else "", working_spans(states, end))


def read_ledger(path: Path) -> list[Ticket]:
    data = as_dict(read_json(path), str(path))
    order = text(data, "order", str(path)).replace("\\", "/").rsplit("/", 1)[-1].removesuffix(".md")
    title = text(data, "title", str(path), "")
    try:
        end = parse_time(text(data, "updated", str(path), "") or text(data, "started", str(path)))
        return [ledger_ticket(as_dict(t, f"{path}: a ticket"), order, title, end, str(path))
                for t in as_list(data.get("tickets"), f"{path}: tickets")]
    except ValueError as e:
        raise ScoreError(f"{path} has a time that can't be read: {e}") from e


def same_ticket(a: Ticket, b: Ticket) -> bool:
    """A stopped order leaves an older copy of its ledger, and work blocked in one order can be finished in another on
    the same branch. Two pull requests are two tickets, whatever their ids."""
    if a.pr is not None and b.pr is not None and a.pr != b.pr:
        return False
    return (a.order, a.id) == (b.order, b.id) or (a.branch != "" and a.branch == b.branch)


def merge_copies(found: list[Ticket]) -> list[Ticket]:
    """One entry a ticket: the last one read, with the highest counts and every span."""
    out: list[Ticket] = []
    for t in found:
        for old in [o for o in out if same_ticket(o, t)]:
            out.remove(old)
            t.taster_fail, t.bot_round = max(t.taster_fail, old.taster_fail), max(t.bot_round, old.bot_round)
            t.spans = sorted({*old.spans, *t.spans})
            t.pr = t.pr if t.pr is not None else old.pr
        out.append(t)
    return out


def read_ledgers(repo_folder: Path) -> list[Ticket]:
    paths = list((repo_folder / ".claude" / "kitchen").glob("ledger*.json"))
    paths.sort(key=lambda p: (p.name == "ledger.json", p.name))     # the current ledger last
    return merge_copies([t for p in paths for t in read_ledger(p)])


def at_once(ticket: Ticket, everyone: list[Ticket]) -> int | None:
    """The most tickets, itself included, being cooked or tasted at one moment while this one was."""
    if not ticket.spans:
        return None

    def busy(t: Ticket, moment: datetime) -> bool:
        return any(start <= moment < stop for start, stop in t.spans)

    starts = {start for t in everyone for start, _ in t.spans}
    return max(sum(busy(t, m) for t in everyone) for m in starts if busy(ticket, m))


# --- GitHub


def gh(*args: str) -> str:
    exe = shutil.which("gh") or r"C:\Program Files\GitHub CLI\gh.exe"
    try:
        r = subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8", timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ScoreError(f"gh {' '.join(args[:2])} didn't run: {e}") from e
    if r.returncode != 0:
        raise ScoreError(f"gh {' '.join(args[:2])} failed: {(r.stderr or r.stdout).strip()}")
    return r.stdout


def parse_pull_request(raw: dict[str, object], where: str, ours: str) -> PullRequest:
    number = raw.get("number")
    if not isinstance(number, int):
        raise ScoreError(f"{where}: a pull request has no number")
    where = f"{where} #{number}"
    merge = text(as_dict(raw.get("mergeCommit"), f"{where}: mergeCommit"), "oid", where)
    author = text(as_dict(raw.get("author"), f"{where}: author"), "login", where, "")
    return PullRequest(number, text(raw, "title", where), text(raw, "body", where, ""),
                       text(raw, "headRefName", where), text(raw, "baseRefName", where),
                       text(raw, "mergedAt", where), merge, ours in ("", author))


def fetch_merged(repo: Repo, since: str) -> list[PullRequest]:
    """Everyone's pull requests merged on or after `since`, oldest first: someone else's can fix one of ours."""
    out = gh("pr", "list", "--repo", repo.github, "--state", "merged", "--limit", str(MOST), "--search",
             f"merged:>={since}", "--json", PR_FIELDS)
    items = as_list(json.loads(out), repo.github)
    if len(items) >= MOST:
        raise ScoreError(f"{repo.github} has {MOST} merges or more since {since}, and GitHub lists no more: set a later since")
    found = [parse_pull_request(as_dict(item, repo.github), repo.github, repo.author) for item in items]
    return sorted(found, key=lambda p: p.merged_at)
