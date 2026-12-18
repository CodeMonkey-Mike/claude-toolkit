#!/usr/bin/env python
"""mistakes.py: the mistake log's bookkeeping (roadmap K8, "Make it a check"; order T15).

When Mike corrects an agent, the mistake goes in the repo's mistake log: one Markdown table row each, with the check
that now catches it, or for a `prose` row the reason no check can. This script is the log's only writer, so its format
never drifts. Agents in any repo run it: its arguments and output are an interface (the plugin's README.md).

    python mistakes.py add --what "..." --kind <kind> [--check <path>] [--reason "..."] [--same-as <row>]
                           [--date YYYY-MM-DD]      append a row and print it; the file and its header if it is new
    python mistakes.py count                        how many checks were added (the rows that aren't prose)
    python mistakes.py repeats                      the mistakes logged twice or more that are still only prose
    --root <dir>    the repo, before or after the command (default: git's top level of the current folder, else the
                    current folder)

The log is <root>/docs/agent-mistakes.md, or the path .claude/make-it-a-check.json names: {"log": "<path from the
root>"}. Kinds: type, lint, test, check, hook, prose. A prose row needs --reason; the other kinds may name their check's
file with --check. Rows are the same mistake only through --same-as, and chains join. The file is UTF-8 with "\\n" line
ends; a row added to a file with "\\r\\n" ends takes the file's own, and nothing else in the file changes.

The table runs from its header to its first blank line, as Markdown reads it. Every line there must be a mistake row
with a number no other row has, and a "same as" that is empty or names an earlier row: a log edited by hand into
anything else is refused by every command, never guessed around.

Exit codes: 0 done, 2 bad input or a file it can't use: nothing is written, and stderr says why (one line starting
"mistakes:", or argparse's usage and error for a command line it can't parse).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path, PureWindowsPath
from typing import NamedTuple

KINDS = ("type", "lint", "test", "check", "hook", "prose")
DEFAULT_LOG = "docs/agent-mistakes.md"
CONFIG = ".claude/make-it-a-check.json"
HEADER = ("#", "Date", "What happened", "Fix", "Check, or why no check", "Same as")
# A new log's first lines. They name no script: a repo's dead-pointer rule would fail on one it doesn't have.
NEW_LOG = (
    "# Agent mistakes",
    "",
    "One row per mistake an agent was corrected on, with the check that now catches it, or for `prose` why no check "
    "can. The make-it-a-check plugin writes the rows: add one with its `add` command, never by hand.",
    "",
)
NO_REPEATS = "no repeats: no mistake logged twice or more is still only prose"

LINE = re.compile(r"[^\n]*\n|[^\n]+\Z")          # a line with its own "\n"; the last may have none
PIPE = re.compile(r"(?<!\\)\|")                   # a pipe that splits cells: an escaped one (\|) doesn't
SEPARATOR = re.compile(r"\|(?:\s*:?-+:?\s*\|){6}")
DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class LogError(Exception):
    """Bad input, or a file this script can't use: main() prints it on stderr and exits 2."""


class Row(NamedTuple):
    number: int
    date: str
    what: str
    kind: str
    check: str              # the check's file; for a prose row, why no check can hold the mistake
    same_as: int | None


class Log(NamedTuple):
    path: Path
    name: str               # the path from the repo root, as messages show it
    lines: list[str]        # the file's lines, each with its own line end; [] when there is no table to keep
    end: int                # the index of the line after the table's last row
    eol: str                # the line end the table uses
    rows: list[Row]


def utf8_output() -> None:
    """Windows consoles default to cp1252: a mistake's text may not fit it."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def repo_root(given: str | None) -> Path:
    """--root if given, else git's top level of the current folder, else the current folder."""
    if given is not None:
        root = Path(given).resolve()
        if not root.is_dir():
            raise LogError(f"--root {root} is not a folder")
        return root
    try:
        done = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=30)
        if done.returncode == 0 and done.stdout.strip():
            return Path(done.stdout.strip()).resolve()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return Path.cwd().resolve()


def log_name(root: Path) -> str:
    """The log's path from the root: the default, or the "log" of .claude/make-it-a-check.json, checked."""
    config = root / CONFIG
    if not config.exists():
        return DEFAULT_LOG
    try:
        data = json.loads(config.read_bytes().decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise LogError(f"{CONFIG} is not a JSON file this script can read: {e}") from None
    if not isinstance(data, dict):
        raise LogError(f'{CONFIG} must hold one JSON object, such as {{"log": "{DEFAULT_LOG}"}}')
    rel = data.get("log", DEFAULT_LOG)
    if not isinstance(rel, str) or not rel.strip():
        raise LogError(f'{CONFIG}: "log" must be text: a path from the repo root, such as "{DEFAULT_LOG}"')
    if PureWindowsPath(rel).anchor:
        raise LogError(f'{CONFIG}: "log" is {rel!r}, an absolute path: give a path from the repo root')
    path = (root / rel).resolve()
    if not path.is_relative_to(root):
        raise LogError(f'{CONFIG}: "log" is {rel!r}, which leaves the repo root: give a path inside it')
    return path.relative_to(root).as_posix()


def one_line(text: str) -> str:
    """Every run of spaces, tabs and line breaks becomes one space, so a cell stays on its row."""
    return " ".join(text.split())


def cells(line: str) -> list[str]:
    """A table line's cells, split only on unescaped pipes, each with `\\|` back to `|`. [] for any other line."""
    inner = line.strip()
    if not inner.startswith("|"):
        return []
    parts = PIPE.split(inner[1:])
    if parts[-1] == "":                             # after the closing pipe
        parts.pop()
    return [part.strip().replace("\\|", "|") for part in parts]


def format_row(values: tuple[str, ...]) -> str:
    """One table line: each value on one line, its pipes escaped; an empty cell is a single space."""
    texts = [one_line(v).replace("|", "\\|") for v in values]
    return "|" + "|".join(f" {t} " if t else " " for t in texts) + "|"


def row_line(row: Row) -> str:
    same = "" if row.same_as is None else str(row.same_as)
    return format_row((str(row.number), row.date, row.what, row.kind, row.check, same))


def parse_row(line: str, where: str) -> Row:
    if not line.strip().startswith("|"):
        raise LogError(f"{where} doesn't start with |: it is not a mistake row, and the table runs to its first blank "
                       "line; fix it by hand")
    found = cells(line)
    if len(found) != len(HEADER):
        raise LogError(f"{where} has {len(found)} cells, not {len(HEADER)}: it is not a mistake row; fix it by hand")
    number, day, what, kind, check, same = found
    if not number.isdecimal() or kind not in KINDS or not (same == "" or same.isdecimal()):
        raise LogError(f"{where} is not a mistake row: it needs a row number, a kind ({', '.join(KINDS)}) and, in "
                       "the last cell, a row number or nothing; fix it by hand")
    return Row(int(number), day, what, kind, check, int(same) if same else None)


def table_start(lines: list[str]) -> int | None:
    """The index of the table's header line: the first line with the header's cells and a --- line under it."""
    for i in range(len(lines) - 1):
        if cells(lines[i]) == list(HEADER) and SEPARATOR.fullmatch(lines[i + 1].strip()):
            return i
    return None


def table_rows(lines: list[str], head: int, name: str) -> tuple[list[Row], int]:
    """The rows from under the --- line to the first blank line, where Markdown ends a table, and the index of that
    blank line (or of the end). Every line there must be a mistake row, its number no other row's, its "same as" an
    earlier row of the table: a log edited by hand into anything else is refused, never guessed around."""
    rows: list[Row] = []
    line_of: dict[int, int] = {}                    # a row's number: its line in the file, counted from 1
    end = head + 2
    while end < len(lines) and lines[end].strip():
        row = parse_row(lines[end], f"{name}: line {end + 1}")
        if row.number in line_of:
            raise LogError(f"{name}: line {end + 1} is row {row.number}, as line {line_of[row.number]} is: two rows "
                           "can't share a number (as when two branches that each added a row are merged); fix it by "
                           'hand: give the later row the next free number, and fix any "same as" that pointed at it')
        line_of[row.number] = end + 1
        rows.append(row)
        end += 1
    for row in rows:
        if row.same_as is not None and (row.same_as >= row.number or row.same_as not in line_of):
            raise LogError(f'{name}: line {line_of[row.number]} is row {row.number}, whose "same as" is {row.same_as}: '
                           "not an earlier row of the table; fix it by hand")
    return rows, end


def read_text(path: Path, name: str) -> str:
    if path.is_dir():
        raise LogError(f"{name} is a folder, not a mistake log")
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        raise LogError(f"{name} is not UTF-8 text: it may be another file, so it is left as it is") from None
    except OSError as e:
        raise LogError(f"can't read {name}: {e.strerror or e}") from None


def read_log(root: Path) -> Log:
    """The log and its rows. No file, or an empty one: no rows, and add writes a new file."""
    name = log_name(root)
    path = root / name
    text = read_text(path, name) if path.exists() else ""
    if not text.strip():
        return Log(path, name, [], 0, "\n", [])
    lines = LINE.findall(text)
    head = table_start(lines)
    if head is None:
        raise LogError(f"{name} holds no mistake table (no line {format_row(HEADER)} with its --- line under it): "
                       f"it may be another file, so it is left as it is; name another log in {CONFIG}")
    rows, end = table_rows(lines, head, name)
    eol = "\r\n" if lines[head].endswith("\r\n") else "\n"
    return Log(path, name, lines, end, eol, rows)


def checked_date(given: str | None) -> str:
    if given is None:
        return date.today().isoformat()
    try:
        real = DAY.fullmatch(given) is not None and date.fromisoformat(given).isoformat() == given
    except ValueError:
        real = False
    if not real:
        raise LogError(f"--date {given!r} is not a date: write it as YYYY-MM-DD, such as 2026-12-17")
    return given


def fix_detail(args: argparse.Namespace) -> str:
    """The fifth cell: the check's file, or for a prose row the reason no check can hold the mistake."""
    if args.kind != "prose":
        if args.reason is not None:
            raise LogError(f"--reason is for a prose row; a {args.kind} row names its check's file with --check")
        return one_line(args.check or "")
    if args.check is not None:
        raise LogError("a prose row has no check, so --check doesn't fit: give --reason instead")
    reason = one_line(args.reason or "")
    if not reason:
        raise LogError("a prose row needs --reason: why no check can catch this mistake")
    return reason


def new_row(args: argparse.Namespace, log: Log) -> Row:
    what = one_line(args.what)
    if not what:
        raise LogError("--what is empty: say in one line what happened")
    detail = fix_detail(args)
    numbers = [row.number for row in log.rows]
    if args.same_as is not None and args.same_as not in numbers:
        raise LogError(f"--same-as {args.same_as}: {log.name} has no row {args.same_as}")
    return Row(max(numbers, default=0) + 1, checked_date(args.date), what, args.kind, detail, args.same_as)


def write_row(log: Log, line: str) -> None:
    """The row after the table's last one; every other byte of an existing file stays as it was."""
    if log.lines:
        lines = list(log.lines)
        if not lines[log.end - 1].endswith("\n"):
            lines[log.end - 1] += log.eol
        lines.insert(log.end, line + log.eol)
    else:
        lines = [text + "\n" for text in (*NEW_LOG, format_row(HEADER), format_row(("---",) * len(HEADER)), line)]
    try:
        log.path.parent.mkdir(parents=True, exist_ok=True)
        log.path.write_bytes("".join(lines).encode("utf-8"))
    except OSError as e:
        raise LogError(f"can't write {log.name}: {e.strerror or e}") from None


def cmd_add(args: argparse.Namespace, root: Path) -> int:
    log = read_log(root)
    line = row_line(new_row(args, log))
    write_row(log, line)
    print(line)
    return 0


def cmd_count(args: argparse.Namespace, root: Path) -> int:
    print(sum(1 for row in read_log(root).rows if row.kind != "prose"))
    return 0


def mistakes(rows: list[Row]) -> list[list[Row]]:
    """The rows grouped into mistakes through "same as", chains joined (3 same as 1, 5 same as 3: rows 1, 3, 5).
    table_rows has made sure each "same as" names an earlier row of these."""
    parent = {row.number: row.number for row in rows}

    def top(number: int) -> int:
        while parent[number] != number:
            number = parent[number]
        return number

    for row in rows:
        if row.same_as is not None:
            parent[top(row.number)] = top(row.same_as)
    groups: dict[int, list[Row]] = {}
    for row in sorted(rows, key=lambda r: r.number):
        groups.setdefault(top(row.number), []).append(row)
    return sorted(groups.values(), key=lambda group: group[0].number)


def cmd_repeats(args: argparse.Namespace, root: Path) -> int:
    repeats = [group for group in mistakes(read_log(root).rows)
               if len(group) > 1 and all(row.kind == "prose" for row in group)]
    for group in repeats:
        print(f"rows {', '.join(str(row.number) for row in group)}: {group[0].what}")
    if not repeats:
        print(NO_REPEATS)
    return 0


COMMANDS: dict[str, Callable[[argparse.Namespace, Path], int]] = {
    "add": cmd_add, "count": cmd_count, "repeats": cmd_repeats}


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(add_help=False)
    root.add_argument("--root", default=argparse.SUPPRESS,
                      help="the repo (default: git's top level of the current folder, else the current folder)")
    ap = argparse.ArgumentParser(prog="mistakes.py", parents=[root],
                                 description="The mistake log: one Markdown table row per mistake an agent made.")
    sub = ap.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add", parents=[root], help="append a row, and print it")
    add.add_argument("--what", required=True, help="what happened, in one line")
    add.add_argument("--kind", required=True, choices=KINDS, help="the kind of fix")
    add.add_argument("--check", help="the check's file (not for prose)")
    add.add_argument("--reason", help="for prose, and needed there: why no check can catch it")
    add.add_argument("--same-as", type=int, metavar="ROW", help="the number of an earlier row of the same mistake")
    add.add_argument("--date", metavar="YYYY-MM-DD", help="the day (default: today)")
    sub.add_parser("count", parents=[root], help="how many checks were added: the rows that aren't prose")
    sub.add_parser("repeats", parents=[root], help="the mistakes logged twice or more that are still only prose")
    return ap


def main(argv: list[str] | None = None) -> int:
    utf8_output()
    args = parser().parse_args(argv)
    try:
        return COMMANDS[args.command](args, repo_root(getattr(args, "root", None)))
    except LogError as e:
        print(f"mistakes: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
