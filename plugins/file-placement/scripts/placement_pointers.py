"""The dead-pointer rule: no doc, agent, config or script names a script file that doesn't exist. dead_pointers reads
the files and finds each name in them, Known says whether a named script exists, and staged_dead_pointers is the commit
check's part. Split out of check_file_placement.py (roadmap D3, order T16, 2026-12-21). Each takes that script's Ctx,
the run, for its type only."""

from __future__ import annotations

import bisect
import os
import re
from collections import defaultdict
from pathlib import Path
from typing import TYPE_CHECKING, Iterable

from placement_constants import CODE_EXT, URL, WIN_ABS
from placement_findings import Finding
from placement_globs import matches
from placement_mentions import script_mentions

if TYPE_CHECKING:  # the type only: importing the script at run time would load it a second time
    from check_file_placement import Ctx


class Known:
    """Which script files exist: on disk (beside the naming file, from the repo root, or from the folder that holds
    the sibling repos), or by path tail among this repo's and the sibling repos' tracked files. The commit check runs
    this at every commit (Phase E), so the sibling repos' file lists are read only when a name is not found in this
    repo, and what doesn't depend on the naming file is worked out once per name."""

    def __init__(self, ctx: Ctx):
        self.root, self.ctx = ctx.root, ctx
        self.sibs = ctx.siblings()
        self.bases = sorted({s.parent for s in self.sibs})
        self.here = self._index([ctx.tracked])
        self._there: dict[str, list[str]] | None = None
        self._names: dict[str, bool] = {}

    @staticmethod
    def _index(lists: list[list[str]]) -> dict[str, list[str]]:
        by_name: dict[str, list[str]] = defaultdict(list)
        for paths in lists:
            for p in paths:
                low = p.lower()
                by_name[low.rsplit("/", 1)[-1]].append(low)
        return by_name

    @staticmethod
    def _by_tail(index: dict[str, list[str]], parts: list[str]) -> bool:
        here = index.get(parts[-1], [])
        tail = "/".join(parts)
        return bool(here) if len(parts) == 1 else any(p == tail or p.endswith("/" + tail) for p in here)

    def exists(self, name: str, src: str) -> bool:
        try:
            if WIN_ABS.match(name):
                return Path(name).exists()
            if (self.root / Path(src).parent / name).exists():
                return True
        except (OSError, ValueError):
            return False
        if name not in self._names:
            self._names[name] = self._known(name)
        return self._names[name]

    def _known(self, name: str) -> bool:
        """The part that doesn't depend on the naming file: on disk from the root or the sibling repos' folder, else
        by tail among the tracked files, this repo's first."""
        try:
            if any((base / name).exists() for base in (self.root, *self.bases)):
                return True
        except (OSError, ValueError):
            return False
        parts = self._tail_parts(name)
        if not parts:
            return False
        if self._by_tail(self.here, parts):
            return True
        return self._by_tail(self._siblings_index(), parts)

    @staticmethod
    def _tail_parts(name: str) -> list[str]:
        """The name's folders and file name, lower case, from the first one that isn't only dots."""
        parts = [s for s in name.lower().split("/") if s]
        while parts and set(parts[0]) <= {"."}:   # ./x.py, ../x.py, and the ".../x.py" shorthand: match by the tail
            parts.pop(0)
        return parts

    def _siblings_index(self) -> dict[str, list[str]]:
        """The sibling repos' tracked files by name: read the first time a name isn't found in this repo (one git call
        per sibling, in order), then kept."""
        if self._there is None:
            self._there = self._index([[p for p in self.ctx.git("ls-files", "-z", cwd=s).stdout.split("\0") if p]
                                       for s in self.sibs])
        return self._there


def missing_names(src: str, text: str, ext_hit: re.Pattern[str], whole: re.Pattern[str], only: set[str] | None,
                  pointer_ignore: list[str], known: Known) -> dict[str, list[int]]:
    """Each script name one file gives that doesn't exist, with the lines it is on, in the order the names first
    appear. Each name is asked about once in the file: the answer depends on the naming file's folder."""
    code = os.path.splitext(src)[1].lower() in CODE_EXT   # in code, a bare name is a temp file or an attribute
    text = URL.sub(lambda m: " " * len(m.group()), text)   # blanked, not removed: line numbers stay right
    checked: dict[str, bool] = {}
    missing: dict[str, list[int]] = {}
    newlines: list[int] | None = None
    for start, raw in script_mentions(text, ext_hit, whole):
        name = raw.replace("\\", "/")
        if code and "/" not in name:
            continue
        if only is not None and name.lower().rsplit("/", 1)[-1] not in only:
            continue
        if name not in checked:
            checked[name] = matches(name, pointer_ignore) or known.exists(name, src)
        if checked[name]:
            continue
        if newlines is None:
            newlines = [i.start() for i in re.finditer("\n", text)]
        missing.setdefault(name, []).append(bisect.bisect_left(newlines, start) + 1)
    return missing


def dead_pointers(ctx: Ctx, sources: Iterable[str] | None = None, only: set[str] | None = None) -> list[Finding]:
    """The dead-pointer rule over these files (None: every tracked text file). only: report just the names whose file
    name, lower case, is in this set (a commit that removes scripts asks about those, in every file)."""
    sc = ctx.cfg["scripts"]
    texts = ctx.texts if sources is None else ctx.texts_of(sources)
    texts = {s: t for s, t in texts.items() if not matches(s, ctx.video) and not matches(s, sc["no_pointer_check"])}
    if not texts:
        return []
    alt = "|".join(re.escape(e.lstrip(".")) for e in sc["ext"])
    ext_hit = re.compile(r"\.(?:" + alt + r")(?![\w-]|\.\w)", re.I)
    whole = re.compile(r"(?:[A-Za-z]:[\\/])?(?:[\w.-]+[\\/])*\w[\w.-]*[\w-]\.(?:" + alt + r")\Z", re.I)
    known = Known(ctx)
    found = []
    for src, text in texts.items():
        missing = missing_names(src, text, ext_hit, whole, only, sc["pointer_ignore"], known)
        for name, lines in missing.items():
            at = ", ".join(map(str, lines[:3])) + (", ..." if len(lines) > 3 else "")
            found.append(Finding(f"{src}:{lines[0]}", f"names {name} (line {at}), which doesn't exist",
                                 ctx.mtime(src), "dead-pointer"))
    return found


def rule_dead_pointer(ctx: Ctx) -> list[Finding]:
    return dead_pointers(ctx)


def staged_dead_pointers(ctx: Ctx, staged: list[str]) -> list[Finding]:
    """The dead-pointer rule at commit time, in two parts. The files being committed must not name a script that
    doesn't exist. And a commit that deletes or renames a script must not leave any tracked file naming its old path:
    after a move, the files that still name the old path are ones the commit never touched (Phase D, 2026-12-10)."""
    found = dead_pointers(ctx, staged)
    out = ctx.git("diff", "--cached", "--name-status", "-z", "--diff-filter=DR").stdout.split("\0")
    gone, i = [], 0
    while i + 1 < len(out) and out[i]:
        gone.append(out[i + 1])                        # D: the path. R: the old path, then the new one.
        i += 3 if out[i].startswith("R") else 2
    exts = {e.lower() for e in ctx.cfg["scripts"]["ext"]}
    names = {p.lower().rsplit("/", 1)[-1] for p in gone if os.path.splitext(p)[1].lower() in exts}
    if names:
        seen = {f.path for f in found}
        found += [f for f in dead_pointers(ctx, only=names) if f.path not in seen]
    return found
