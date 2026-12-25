"""onto_glossary.py: the `glossary` command, and its part of `check`, for the ontology plugin (roadmap K23).

The glossary is one line per certified term, in the file's order: `- **wallet**: Where a member keeps their coins.
Names: wallet, purse.` A term without names has no "Names:" part. It lists the terms the certified count counts
(certified.by and certified.on both given, and not retired), less any with no meaning (check fails on those anyway).
Every run of whitespace in a meaning or a name becomes one space, so a term is always one line and no text can forge a
marker line. With no certified term the glossary is the one line `_No certified terms yet._`.

It goes in a .md file, between two marker lines. A marker counts only as the whole line, from the first column (a \\r
before the line's \\n, and a BOM before the first line, aside):

    <!-- ontology:glossary:start -->
    <!-- ontology:glossary:end -->

`glossary --write <file>` (a relative path is taken from the current folder) replaces what is between them and keeps
every other byte: the line endings, LF or CRLF, and a BOM. The new lines end as the start marker's line does. It
refuses, with one plain sentence and the file untouched, a file that doesn't exist, isn't UTF-8 or can't be written;
one with no markers, or with broken ones (a start without an end, an end before its start, more than one pair); and
one check would never read (not a .md file, outside the root, in a folder check skips), as it could never go stale.

check looks in every .md file under the root (any letter case of .md). It skips .git, node_modules and any folder below
the root that has its own .git, file or folder: another checkout, such as a worktree under .claude/worktrees/. It tests
a file's bytes for a marker line first, so a file with none is never decoded and never a problem. A section that
differs from the glossary, line endings aside, fails with the command that fixes it; so do broken markers, and markers
in a file that isn't UTF-8.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from onto_load import Ontology, Term
from onto_yaml import OntologyError

START = "<!-- ontology:glossary:start -->"
END = "<!-- ontology:glossary:end -->"
NONE_YET = "_No certified terms yet._"
BOM = b"\xef\xbb\xbf"
SKIPPED = {".git": "a .git folder", "node_modules": "a node_modules folder"}
NEVER_STALE = "so it could never see it go stale"
NO_MARKERS = ("it has no glossary markers; add these two lines where the glossary goes, each a whole line from the "
              f"first column: {START} and {END}")
PLAIN_WORD = re.compile(r"[\w./@+-]+\Z")


@dataclass(frozen=True)
class Section:
    """The one good pair of markers in a file's bytes: the glossary is data[start:end]; eol ends each of its lines."""
    start: int
    end: int
    eol: bytes


def one_line(text: str) -> str:
    """Every run of whitespace, line breaks of any kind too, as one space."""
    return " ".join(text.split())


def term_line(term: Term) -> str | None:
    """The term's glossary line, or None when the glossary leaves it out."""
    if term.certified_by is None or term.certified_on is None or term.retired is not None or term.meaning is None:
        return None
    line = f"- **{term.id}**: {one_line(term.meaning)}"
    return f"{line} Names: {', '.join(one_line(name) for name in term.names)}." if term.names else line


def glossary_lines(terms: list[Term]) -> list[str]:
    """What goes between the markers, one line each."""
    return [line for term in terms if (line := term_line(term)) is not None] or [NONE_YET]


def counted(lines: list[str]) -> str:
    n = 0 if lines == [NONE_YET] else len(lines)
    return f"{n} certified term{'' if n == 1 else 's'}"


def marker_lines(data: bytes) -> tuple[list[int], list[int], list[int]]:
    """The line numbers of the start markers and of the end markers, and the byte each line starts at."""
    starts: list[int] = []
    ends: list[int] = []
    offsets: list[int] = []
    at = 0
    for n, raw in enumerate(data.split(b"\n"), 1):
        offsets.append(at)
        at += len(raw) + 1
        line = raw.removesuffix(b"\r").removeprefix(BOM if n == 1 else b"")
        if line == START.encode():
            starts.append(n)
        elif line == END.encode():
            ends.append(n)
    return starts, ends, offsets


def on_lines(which: str, numbers: list[int]) -> str:
    return f"{which} on line{'s' if len(numbers) > 1 else ''} {', '.join(str(n) for n in numbers)}"


def find_section(data: bytes) -> Section | str | None:
    """The one good pair of markers; a sentence saying how they are broken; or None when the file has none."""
    starts, ends, offsets = marker_lines(data)
    if not starts and not ends:
        return None
    if len(starts) > 1 or len(ends) > 1:
        where = "; ".join(on_lines(which, ns) for which, ns in (("start", starts), ("end", ends)) if ns)
        return f"the markers are there more than once ({where}): keep one pair"
    if not ends:
        return f"the start marker on line {starts[0]} has no end marker after it"
    if not starts:
        return f"the end marker on line {ends[0]} has no start marker before it"
    start, end = starts[0], ends[0]
    if end < start:
        return f"the end marker on line {end} comes before the start marker on line {start}"
    first = offsets[start]   # the line after the start marker
    return Section(first, offsets[end - 1], b"\r\n" if data[first - 2:first] == b"\r\n" else b"\n")


def section_lines(data: bytes, section: Section) -> list[str]:
    """The lines between the markers now, without their line endings."""
    text = data[section.start:section.end].decode("utf-8")
    return [line.removesuffix("\r") for line in text.split("\n")[:-1]]


def not_utf8(data: bytes) -> str | None:
    try:
        data.decode("utf-8")
    except UnicodeDecodeError as e:
        return f"not UTF-8 text (byte {e.start})"
    return None


def skip_reason(folder: Path) -> str | None:
    """Why check doesn't look in this folder below the root, or None when it does."""
    if folder.name in SKIPPED:
        return SKIPPED[folder.name]
    if os.path.lexists(folder / ".git"):
        return "another checkout: it has its own .git"
    return None


def md_files(root: Path) -> list[Path]:
    """Every .md file under the root that check reads, in a steady order."""
    found: list[Path] = []
    for here, folders, files in os.walk(root):
        folders[:] = sorted(f for f in folders if skip_reason(Path(here, f)) is None)
        found += [Path(here, name) for name in sorted(files) if name.lower().endswith(".md")]
    return found


def fix_command(rel: str) -> str:
    """The command that rewrites the file's glossary; the path in quotes when it holds a space or the like."""
    shown = rel if PLAIN_WORD.match(rel) else f'"{rel}"'
    return f"ontology.py glossary --write {shown}"


def stale_problem(path: Path, rel: str, lines: list[str]) -> str | None:
    """What is wrong with one .md file's glossary, or None when it has none or it is up to date."""
    try:
        data = path.read_bytes()
    except OSError as e:
        return f"can't be read to look for glossary markers: {e.strerror or e}"
    section = find_section(data)
    if section is None:
        return None
    bad = not_utf8(data)
    if bad is not None:
        return f"has glossary markers, but is {bad}"
    if isinstance(section, str):
        return f"the glossary markers are broken: {section}"
    if section_lines(data, section) != lines:
        return f"the glossary section is out of date; from the repo's root, run: {fix_command(rel)}"
    return None


def glossary_problems(root: Path, onto: Ontology) -> list[str]:
    """For check: one sentence per .md file under the root whose glossary is stale or broken, starting with its path."""
    lines = glossary_lines(onto.terms)
    found: list[str] = []
    for path in md_files(root):
        rel = path.relative_to(root).as_posix()
        problem = stale_problem(path, rel, lines)
        if problem is not None:
            found.append(f"{rel}: {problem}")
    return found


def place_problem(root: Path, path: Path) -> str | None:
    """Why --write can't use this file (resolved) before reading it, or None."""
    if path.suffix.lower() != ".md":
        return f"it is not a .md file: check reads only .md files, {NEVER_STALE}"
    if not path.is_relative_to(root):
        return f"it lies outside the repo's root ({root}): check looks only under the root, {NEVER_STALE}"
    parts = path.relative_to(root).parts
    for i in range(1, len(parts)):
        why = skip_reason(root.joinpath(*parts[:i]))
        if why is not None:
            return f"it lies in {'/'.join(parts[:i])}, which check skips ({why}), {NEVER_STALE}"
    if path.is_dir():
        return "it is a folder"
    if not path.exists():
        return "it doesn't exist"
    return None


def file_section(root: Path, path: Path) -> tuple[bytes, Section]:
    """The file's bytes and its glossary section; OntologyError's sentence without the file's name when there is none."""
    why = place_problem(root, path)
    if why is not None:
        raise OntologyError([why])
    try:
        data = path.read_bytes()
    except OSError as e:
        raise OntologyError([f"it can't be read: {e.strerror or e}"]) from None
    bad = not_utf8(data)
    if bad is not None:
        raise OntologyError([f"it is {bad}"])
    section = find_section(data)
    if section is None:
        raise OntologyError([NO_MARKERS])
    if isinstance(section, str):
        raise OntologyError([section])
    return data, section


def write_glossary(root: Path, given: str, lines: list[str]) -> str:
    """Put the lines between the markers of the file `given` (from the current folder) and say what was done; or
    OntologyError, with the file untouched."""
    path = Path(given).resolve()
    try:
        data, section = file_section(root, path)
    except OntologyError as e:
        raise OntologyError([f"can't write the glossary to {given}: {e.problems[0]}"]) from None
    if section_lines(data, section) == lines:
        return f"the glossary in {given} is already up to date: {counted(lines)}"
    body = b"".join(line.encode("utf-8") + section.eol for line in lines)
    try:
        path.write_bytes(data[:section.start] + body + data[section.end:])
    except OSError as e:
        raise OntologyError([f"can't write the glossary to {given}: it can't be written: {e.strerror or e}"]) from None
    return f"updated the glossary in {given}: {counted(lines)}"
