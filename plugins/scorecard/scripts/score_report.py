"""score_report.py: the month's page, from the log's rows. It reads no file and calls nothing."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from score_log import (LABELS, LabelRow, PrRow, Row, SuspectRow, TicketRow, labels, pull_requests, shipped, tickets,
                       unread)

SETTLED_DAYS = 14           # a bug needs time to surface: younger merges are counted apart
BUSY = (("1 or 2", 1, 2), ("3 or 4", 3, 4), ("5 or more", 5, 10_000))
STATS = ("opened", "merged", "closed", "reviewed", "changes", "fixed")


@dataclass
class Outside:
    """What the page shows that isn't in the log: checks added so far, and the pull request counts, per repo."""
    checks: dict[str, int] = field(default_factory=dict[str, int])
    stats: dict[str, dict[str, int]] = field(default_factory=dict[str, dict[str, int]])


@dataclass
class Month:
    """One month's rows, picked by when the pull request merged or the ticket was dropped."""
    name: str
    tickets: list[TicketRow]
    prs: list[PrRow]
    caused: dict[tuple[str, int], list[LabelRow]]      # the merges a reader found to have caused a later fix
    asked: dict[str, int]                               # suspects by what they turned out to be, "unread" included
    unread: list[SuspectRow]


def pick_month(rows: list[Row], month: str) -> Month:
    prs = {k: p for k, p in pull_requests(rows).items() if p["at"].startswith(month) and p["by"] != "other"}
    caused: dict[tuple[str, int], list[LabelRow]] = {}
    asked: dict[str, int] = {name: 0 for name in LABELS}
    for (repo, pr, _), row in labels(rows).items():
        if (repo, pr) in prs:
            asked[row["label"]] += 1
            if row["label"] == "caused":
                caused.setdefault((repo, pr), []).append(row)
    left = [s for s in unread(rows) if (s["repo"], s["pr"]) in prs]
    asked["unread"] = len(left)
    return Month(month, [t for t in tickets(rows) if t["at"].startswith(month)], list(prs.values()), caused, asked, left)


def share(part: int, whole: int) -> str:
    return f"{part} of {whole} ({part / whole:.0%})" if whole else "none"


def table(head: list[str], lines: list[list[str]]) -> list[str]:
    return ["| " + " | ".join(cells) + " |" for cells in (head, ["---"] * len(head), *lines)] + [""]


def clean(t: TicketRow) -> bool:
    return t["taster_fail"] == 0 and t["bot_round"] == 0


def merged(m: Month) -> list[TicketRow]:
    return [t for t in m.tickets if t["state"] == "merged"]


def caused_in(m: Month, prs: list[PrRow]) -> int:
    return sum((p["repo"], p["pr"]) in m.caused for p in prs)


def caused_by_who(m: Month, prs: list[PrRow]) -> list[str]:
    """The share of these merges that caused a later fix: the kitchen's, then the sessions' own."""
    groups = [[p for p in prs if (p["by"] == "kitchen") is kitchen] for kitchen in (True, False)]
    return [share(caused_in(m, group), len(group)) for group in groups]


def summary(m: Month, what_shipped: str) -> list[str]:
    done = merged(m)
    kitchen, sessions = caused_by_who(m, m.prs)
    lines = [f"- **Right the first time:** {share(sum(map(clean, done)), len(done))} of the kitchen's merged tickets.",
             f"- **Caused a later fix:** {kitchen} of the kitchen's merges, and {sessions} of the sessions' own.",
             f"- **What shipped:** {what_shipped or 'not written yet'}"]
    if m.unread:
        lines.insert(0, f"- **Not final: {len(m.unread)} suspects are still unread**, so more merges may have caused a "
                        "later fix than this page says.")
    return [*lines, ""]


def by_busy(m: Month) -> list[str]:
    def line(name: str, group: list[TicketRow]) -> list[str]:
        bad = sum((t["repo"], t["pr"]) in m.caused for t in group if t["pr"] is not None)
        return [name, str(len(group)), share(sum(map(clean, group)), len(group)), share(bad, len(group))]

    done = merged(m)
    lines = [line(name, [t for t in done if t["at_once"] is not None and low <= t["at_once"] <= high])
             for name, low, high in BUSY]
    untimed = [t for t in done if t["at_once"] is None]
    if untimed:
        lines.append(line("not known", untimed))
    return ["## Does it get worse when more run at once?", "",
            "Tickets being cooked or tasted at the same moment in one repo, at the busiest point of each ticket.", "",
            *table(["At once", "Merged tickets", "Right the first time", "Caused a later fix"], lines)]


def repo_line(repo: str, m: Month) -> list[str]:
    ended = [t for t in m.tickets if t["repo"] == repo]
    done = [t for t in ended if t["state"] == "merged"]
    sent_back = [sum(t["taster_fail"] > 0 for t in done), sum(t["bot_round"] > 0 for t in done)]
    return [repo, share(sum(map(clean, done)), len(done)), *map(str, sent_back), str(len(ended) - len(done)),
            *caused_by_who(m, [p for p in m.prs if p["repo"] == repo])]


def by_repo(m: Month) -> list[str]:
    repos = sorted({p["repo"] for p in m.prs} | {t["repo"] for t in m.tickets})
    return ["## By repo", "",
            "\"Dropped\" is every ticket that ended without its own merge: given up, or moved, split or done by hand.", "",
            *table(["Repo", "Kitchen: right the first time", "Sent back by the taster", "Sent back by the reviewer",
                    "Dropped", "Kitchen merges that caused a later fix", "Sessions' merges that did"],
                   [repo_line(repo, m) for repo in repos])]


def by_age(m: Month, today: date) -> list[str]:
    edge = today - timedelta(days=SETTLED_DAYS)
    lines: list[list[str]] = []
    tests: list[tuple[str, Callable[[date], bool]]] = [
        (f"{SETTLED_DAYS} days or older", lambda d: d <= edge), ("younger", lambda d: d > edge)]
    for name, fits in tests:
        prs = [p for p in m.prs if fits(datetime.fromisoformat(p["at"]).date())]
        lines.append([name, *caused_by_who(m, prs)])
    return ["## Old enough to judge?", "",
            "A bug needs time to surface, so the younger merges' share can still rise.", "",
            *table(["Merged", "Kitchen merges that caused a later fix", "Sessions' merges that did"], lines)]


def caused_list(m: Month, prs: dict[tuple[str, int], PrRow]) -> list[str]:
    lines: list[str] = []
    for (repo, number), found in sorted(m.caused.items()):
        lines.append(f"- **{repo} #{number}** ({prs[repo, number]['by']}): {prs[repo, number]['title']}")
        lines += [f"  - fixed by #{row['fixed_by']}: {row['reason']}" for row in found]
    a = m.asked
    return ["## The merges that caused a later fix", "", *(lines or ["None."]), "",
            f"Pairs read: {a['caused']} caused, {a['older']} an older bug, {a['not-a-fix']} not a fix. "
            f"Unread: {a['unread']}.", ""]


def outside(o: Outside) -> list[str]:
    added = ", ".join(f"{repo} {n}" for repo, n in o.checks.items() if n) or "none yet"
    lines = ["## Checks added", "", f"Corrections that became a check, so far: **{sum(o.checks.values())}** ({added}).",
             ""]
    if o.stats:
        lines += ["## Pull requests, and what the second reviewer caught", "",
                  "Everyone's. Opened and reviewed: by the month it opened; merged and closed: by the month that happened. "
                  "\"Then fixed\": a commit came after the reviewer asked for changes.",
                  "", *table(["Repo", "Opened", "Merged", "Closed", "Reviewed", "Asked for changes", "Then fixed"],
                             [[repo, *(str(n.get(k, 0)) for k in STATS)] for repo, n in o.stats.items()])]
    return lines


def render(rows: list[Row], month: str, today: date, o: Outside) -> str:
    m = pick_month(rows, month)
    title = datetime.strptime(month, "%Y-%m").strftime("%B %Y")
    lines = [f"# Scorecard: {title}", "",
             f"_Written {today.isoformat()} by the scorecard plugin, which rewrites this page: don't edit it by hand._", "",
             *summary(m, shipped(rows, month)), *by_busy(m), *by_repo(m), *by_age(m, today),
             *caused_list(m, pull_requests(rows)), *outside(o)]
    return "\n".join(lines).rstrip() + "\n"
