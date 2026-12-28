"""score_log.py: the scorecard's log, verdicts.jsonl. One JSON object a line, and lines are only ever added.

Row types:
  ticket   a kitchen ticket that ended: merged (with its pull request) or dropped
  pr       a merged pull request
  suspect  a later pull request, `fixed_by`, that looks like a fix and changed lines `pr` had written
  label    what a person or agent who read that pair says it is; the last label of a pair counts
  shipped  one line on what a user can see that shipped in a month; the last one of a month counts
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal, TypedDict, cast

LOG_NAME = "verdicts.jsonl"
LABELS = ("caused", "older", "not-a-fix")


class ScoreError(Exception):
    """Bad input, or a source that can't be read: the command says why and exits 2."""


class TicketRow(TypedDict):
    type: Literal["ticket"]
    repo: str
    order: str              # the order file's name, without .md
    ticket: str
    title: str
    state: str              # merged or dropped
    pr: int | None
    taster_fail: int
    bot_round: int          # times the pull request's reviewer asked for changes
    at_once: int | None     # the most tickets being cooked or tasted in the repo while this one was; None: no times
    at: str                 # when it merged or was dropped


class PrRow(TypedDict):
    type: Literal["pr"]
    repo: str
    pr: int
    title: str
    by: str                 # kitchen or session; other: someone else's, read only for the fixes in it
    at: str                 # when it merged
    merge: str


class SuspectRow(TypedDict):
    type: Literal["suspect"]
    repo: str
    pr: int
    fixed_by: int
    lines: int


class LabelRow(TypedDict):
    type: Literal["label"]
    repo: str
    pr: int
    fixed_by: int
    label: str              # one of LABELS
    reason: str
    at: str


class ShippedRow(TypedDict):
    type: Literal["shipped"]
    month: str
    text: str
    at: str


Row = TicketRow | PrRow | SuspectRow | LabelRow | ShippedRow
ROW_TYPES: dict[str, type] = {"ticket": TicketRow, "pr": PrRow, "suspect": SuspectRow, "label": LabelRow,
                              "shipped": ShippedRow}
Pair = tuple[str, int, int]     # repo, pr, fixed_by


def parse_row(line: str, where: str) -> Row:
    try:
        data: object = json.loads(line)
    except ValueError as e:
        raise ScoreError(f"{where} is not JSON: {e}") from e
    kind = data.get("type") if isinstance(data, dict) else None
    fields = ROW_TYPES.get(kind) if isinstance(kind, str) else None
    if not isinstance(data, dict) or fields is None:
        raise ScoreError(f"{where} is not a row of the log: its type is {kind!r}")
    missing = sorted(set(fields.__annotations__) - set(data))
    if missing:
        raise ScoreError(f"{where} has no {', '.join(missing)}")
    return cast(Row, data)


def read_log(folder: Path) -> list[Row]:
    path = folder / LOG_NAME
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8").split("\n")     # not splitlines(): a title may hold U+2028
    return [parse_row(line, f"{path} line {n}") for n, line in enumerate(lines, 1) if line.strip()]


def append(folder: Path, rows: list[Row]) -> None:
    if rows:
        text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
        with (folder / LOG_NAME).open("a", encoding="utf-8", newline="\n") as f:
            f.write(text)


def ticket_key(row: TicketRow) -> tuple[str, str, str, int | None]:
    return row["repo"], row["order"], row["ticket"], row["pr"]


def pair(row: SuspectRow | LabelRow) -> Pair:
    return row["repo"], row["pr"], row["fixed_by"]


def tickets(rows: list[Row]) -> list[TicketRow]:
    """A ticket that was dropped, then taken up again and merged, is only a merged one."""
    found = [r for r in rows if r["type"] == "ticket"]
    done = {ticket_key(t)[:3] for t in found if t["pr"] is not None}
    return [t for t in found if t["pr"] is not None or ticket_key(t)[:3] not in done]


def pull_requests(rows: list[Row]) -> dict[tuple[str, int], PrRow]:
    return {(r["repo"], r["pr"]): r for r in rows if r["type"] == "pr"}


def suspects(rows: list[Row]) -> dict[Pair, SuspectRow]:
    return {pair(r): r for r in rows if r["type"] == "suspect"}


def labels(rows: list[Row]) -> dict[Pair, LabelRow]:
    return {pair(r): r for r in rows if r["type"] == "label"}


def unread(rows: list[Row]) -> list[SuspectRow]:
    read = labels(rows)
    return [s for p, s in suspects(rows).items() if p not in read]


def shipped(rows: list[Row], month: str) -> str:
    return next((r["text"] for r in reversed(rows) if r["type"] == "shipped" and r["month"] == month), "")
