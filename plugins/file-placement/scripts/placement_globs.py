"""Path globs for the file-placement rules: ** spans folders, * and ? stay inside one folder, and a "!glob" in a list
excludes what it matches. Each glob and each list is compiled once. Moved out of check_file_placement.py unchanged
(roadmap D3, order T16)."""

from __future__ import annotations

import re


_GLOBS: dict[str, re.Pattern[str]] = {}

def _glob_re(pat: str) -> re.Pattern[str]:
    """A path glob as a regex: ** spans folders (a trailing /** also matches the folder itself), * and ? stay inside
    one folder, [...] as in fnmatch. Case-insensitive, like Windows."""
    rx = _GLOBS.get(pat)
    if rx is None:
        out, i = [], 0
        while i < len(pat):
            if pat.startswith("**/", i):
                out.append("(?:.*/)?")
                i += 3
            elif pat.startswith("/**", i) and i + 3 == len(pat):
                out.append("(?:/.*)?")
                i += 3
            elif pat.startswith("**", i):
                out.append(".*")
                i += 2
            elif pat[i] == "*":
                out.append("[^/]*")
                i += 1
            elif pat[i] == "?":
                out.append("[^/]")
                i += 1
            elif pat[i] == "[" and "]" in pat[i + 2:]:
                j = pat.index("]", i + 2)
                body = pat[i + 1:j]
                out.append("[" + ("^" + body[1:] if body.startswith("!") else body) + "]")
                i = j + 1
            else:
                out.append(re.escape(pat[i]))
                i += 1
        rx = _GLOBS[pat] = re.compile("".join(out) + r"\Z", re.I)
    return rx

_LISTS: dict[tuple[str, ...], tuple[re.Pattern[str] | None, re.Pattern[str] | None]] = {}

def matches(path: str, globs: list[str]) -> bool:
    """True when the repo-relative posix path matches a glob in the list and no "!glob" in the same list excludes it.
    Each list is compiled once into one pattern for its globs and one for its "!globs": the Stop hook asks ~28,000
    times a turn (Phase E, 2026-12-10)."""
    key = tuple(globs)
    rx = _LISTS.get(key)
    if rx is None:
        def one(gs: list[str]) -> re.Pattern[str] | None:
            return re.compile("|".join(f"(?:{_glob_re(g).pattern})" for g in gs), re.I) if gs else None
        rx = _LISTS[key] = (one([g for g in globs if not g.startswith("!")]),
                            one([g[1:] for g in globs if g.startswith("!")]))
    yes, no = rx
    if no is not None and no.match(path):
        return False
    return yes is not None and yes.match(path) is not None
