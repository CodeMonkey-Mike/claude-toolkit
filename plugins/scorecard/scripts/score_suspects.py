"""score_suspects.py: which later pull requests look like fixes, and whose lines they changed.

A suspect is only a question for a reader. git names whoever last wrote a line, which isn't always whoever put the bug
there, and a fix that only adds lines changes nobody's: a reader adds that pair with `label`.
"""
from __future__ import annotations

import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

from score_log import ScoreError
from score_sources import PullRequest

TITLE_WORDS = re.compile(r"\b(fix(es|ed)?|revert(s|ed)?|bugs?|regression|broke|broken|crash(es|ed)?|wrong(ly)?|no longer)"
                         r"\b", re.I)
BODY_WORDS = re.compile(r"\b(fix(es|ed)|bugs?|regression|crash(es|ed)?|broke|reverts?)\b", re.I)
ORDER_WORDS = re.compile(r"\b(bugs?|fix(es)?)\b", re.I)
BODY_START = 500            # characters: a fix says so at the start; further down, most bodies name some bug
CODE = re.compile(r"\.(py|tsx?|jsx?|mjs|cjs|sh|ya?ml|css|sql|graphql)$")
TEST = re.compile(r"(^|/)(tests?|e2e|__tests__)/|(^|/)test_|(^|/)conftest\.py$|\.(test|spec)\.")
HUNK = re.compile(r"@@ -(\d+)(?:,(\d+))? \+\d+(?:,(\d+))? @@")
DEFAULT_BRANCHES = ("main", "master")   # both: a repo renamed from one to the other has pull requests into each
AT_A_TIME = 300             # ranges in one git blame: Windows limits a command's length
BLAMED = re.compile(r"^([0-9a-f]{40}) \d+ \d+", re.M)


def spaced(name: str) -> str:
    return re.sub(r"[-/_]", " ", name)


def looks_like_fix(pr: PullRequest, order: str) -> bool:
    """`order` is its kitchen order's name and title, empty for a pull request no ledger names."""
    return bool(TITLE_WORDS.search(f"{pr.title} {spaced(pr.branch)}") or BODY_WORDS.search(pr.body[:BODY_START])
                or ORDER_WORDS.search(spaced(order)))


def git(folder: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if r.returncode != 0:
        raise ScoreError(f"git {args[0]} failed in {folder}: {r.stderr.strip()}")
    return r.stdout


def default_branch_line(folder: Path, prs: list[PullRequest]) -> set[str]:
    """The commits made on the default branch itself, up to its newest merge. A kitchen ticket's pull request merges
    into its order's branch, so its merge doesn't say where the default branch is."""
    into_default = [p for p in prs if p.base in DEFAULT_BRANCHES] or prs
    return set(git(folder, "rev-list", "--first-parent", into_default[-1].merge).split())


def commit_owners(folder: Path, prs: list[PullRequest]) -> dict[str, int]:
    """Every commit the pull requests brought in -> its pull request's number. `prs` is oldest first."""
    if not prs:
        return {}
    known = git(folder, "log", "--all", "--format=%H %P")
    parents = {line.split()[0]: line.split()[1:] for line in known.splitlines()}
    lost = [p.number for p in prs if p.merge not in parents]
    if lost:
        raise ScoreError(f"{folder} hasn't got the merge of #{lost[0]} yet: git -C {folder} fetch origin")
    main_line = default_branch_line(folder, prs)
    owners: dict[str, int] = {}
    for pr in prs:
        todo = [pr.merge]
        while todo:
            commit = todo.pop()
            if commit in owners or commit not in parents or (commit in main_line and commit != pr.merge):
                continue
            owners[commit] = pr.number
            todo += parents[commit]
    return owners


def changed_lines(diff: str) -> dict[str, list[tuple[int, int]]]:
    """The old lines a `git diff -U0` changes or deletes, per file: code only, no tests."""
    ranges: dict[str, list[tuple[int, int]]] = defaultdict(list)
    path, inside = "", 0                            # inside: lines left of this change, which may themselves read "--- "
    for line in diff.split("\n"):
        if inside and line[:1] in ("-", "+"):
            inside -= 1
        elif line.startswith("--- "):
            path = line[6:].rstrip("\t\r") if line.startswith("--- a/") else ""
        elif hunk := HUNK.match(line):
            start, count, added = int(hunk[1]), int(hunk[2] or 1), int(hunk[3] or 1)
            inside = count + added
            if count and CODE.search(path) and not TEST.search(path):
                ranges[path].append((start, start + count - 1))
    return ranges


def whose_lines(folder: Path, merge: str, owners: dict[str, int]) -> Counter[int]:
    """How many lines of each earlier pull request this merge changed. A line that was only moved or re-indented
    counts for whoever wrote it (git needs a move of some length to see it)."""
    before = f"{merge}^1"
    found: Counter[int] = Counter()
    diff = git(folder, "-c", "core.quotepath=off", "diff", "-U0", "-M", "-w", "--no-ext-diff", "--src-prefix=a/",
               before, merge)
    for path, ranges in changed_lines(diff).items():
        for i in range(0, len(ranges), AT_A_TIME):
            wanted = [arg for first, last in ranges[i:i + AT_A_TIME] for arg in ("-L", f"{first},{last}")]
            blamed = git(folder, "blame", "-w", "-M", "-C", "--porcelain", *wanted, before, "--", path)
            found.update(owners[c] for c in BLAMED.findall(blamed) if c in owners)
    del found[owners[merge]]
    return found
