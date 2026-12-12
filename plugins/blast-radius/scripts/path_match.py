"""path_match.py: paths and globs for blast_radius.py (roadmap K3, 2026-12-12).

    norm(word, cwd)          -> the path absolute, with `/`, in lower case; `d:\\x`, `D:/x` and Git Bash's `/d/x`
                                all become `d:/x`. A relative path is from `cwd`
    Place(root, cwd)         -> the repo's root and the call's folder, normalized
    matches(word, globs, excepts, place, folders)
                             -> True when the path is one the globs name and no `except` glob names. A relative glob
                                is from the repo's root (a path outside the repo never matches one); an absolute glob
                                (`D:/**`) matches absolute paths. With `folders`, a folder that holds such a path, or
                                a shell pattern (`rm -rf *`) that reaches one, counts too: deleting `src` deletes
                                `src/lib/auth.ts`
    written_by(argv)         -> the paths a command writes: rm, mv, cp, sed -i, tee, truncate, touch, mkdir and
                                PowerShell's Set-Content, Add-Content, Out-File, Remove-Item, Move-Item, Copy-Item,
                                New-Item (and their aliases)

Globs: `*` stays inside one folder, `**` crosses folders, `**/` is any number of folders, `?` is one character,
`{a,b}` is either. Paths compare without case, as Windows does.
"""
from __future__ import annotations

import functools
import os
import re
from dataclasses import dataclass

from shell_calls import program

GIT_BASH_DRIVE = re.compile(r"^/(?:cygdrive/|mnt/)?([a-zA-Z])(?=/|$)")
DRIVE = re.compile(r"^[a-zA-Z]:")
WILDCARD = re.compile(r"[*?]")
# program: which of its operands it writes. "all"; "last" (the destination); "first" (the file it writes to)
WRITERS: dict[str, str] = {
    "rm": "all", "rmdir": "all", "unlink": "all", "shred": "all", "mv": "all", "tee": "all", "truncate": "all",
    "touch": "all", "mkdir": "all", "cp": "last", "install": "last", "ln": "last", "sed": "sed",
    "remove-item": "all", "ri": "all", "del": "all", "erase": "all", "rd": "all", "md": "all",
    "move-item": "all", "mi": "all", "move": "all", "copy-item": "last", "cpi": "last", "copy": "last",
    "set-content": "first", "sc": "first", "add-content": "first", "ac": "first", "out-file": "first",
    "new-item": "first", "ni": "first", "tee-object": "first",
}
# options whose value is not a path: PowerShell's (any writer), and each Unix writer's own
PS_VALUE_PARAMS = frozenset({"-value", "-itemtype", "-type", "-encoding", "-filter", "-include", "-exclude",
                             "-width", "-stream", "-delimiter", "-inputobject", "-credential"})
SHORT_VALUES: dict[str, frozenset[str]] = {
    "truncate": frozenset({"-s", "--size", "-r", "--reference"}), "mkdir": frozenset({"-m", "--mode"}),
    "install": frozenset({"-m", "--mode", "-o", "--owner", "-g", "--group"}),
    "touch": frozenset({"-d", "--date", "-r", "--reference", "-t"}),
}
TARGET_PROGRAMS = frozenset({"cp", "mv", "install", "ln"})  # their -t DIR is the destination
SED_SCRIPT_OPTS = frozenset({"-e", "--expression", "-f", "--file"})


@dataclass
class Place:
    root: str
    cwd: str

    @staticmethod
    def of(root: str, cwd: str) -> Place:
        return Place(norm(root, "/"), norm(cwd, "/"))


@functools.cache
def glob_regex(glob: str, ignore_case: bool = True) -> re.Pattern[str]:
    out: list[str] = []
    i = 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif glob.startswith("**", i):
            out.append(".*")
            i += 2
        elif glob[i] in "*?":
            out.append("[^/]*" if glob[i] == "*" else "[^/]")
            i += 1
        elif glob[i] == "{" and "}" in glob[i:]:
            end = glob.index("}", i)
            out.append("(?:" + "|".join(re.escape(p) for p in glob[i + 1:end].split(",")) + ")")
            i = end + 1
        else:
            out.append(re.escape(glob[i]))
            i += 1
    return re.compile("".join(out) + r"\Z", re.IGNORECASE if ignore_case else 0)


def slashes(path: str) -> str:
    """`\\` to `/`, and Git Bash's `/d/x` (or `/cygdrive/d/x`) to `d:/x`."""
    p = GIT_BASH_DRIVE.sub(lambda m: m.group(1) + ":", path.replace("\\", "/"))
    return p[:2] + "/" + p[2:] if DRIVE.match(p) and p[2:3] != "/" else p


def norm(word: str, cwd: str) -> str:
    p = slashes(os.path.expanduser(word) if word.startswith("~") else word)
    if not DRIVE.match(p) and not p.startswith("/"):
        p = slashes(cwd).rstrip("/") + "/" + p
    head, rest = (p[:2], p[2:]) if DRIVE.match(p) else ("", p)
    parts: list[str] = []
    for seg in rest.split("/"):
        if seg == "..":
            parts = parts[:-1]
        elif seg not in ("", "."):
            parts.append(seg)
    return (head + "/" + "/".join(parts)).lower()


def is_absolute_glob(glob: str) -> bool:
    g = slashes(glob)
    return bool(DRIVE.match(g)) or g.startswith("/")


def inside(key: str, place: Place) -> str | None:
    """The path from the repo's root, or None when `key` is outside the repo. The root itself is ""."""
    if key == place.root:
        return ""
    return key[len(place.root) + 1:] if key.startswith(place.root.rstrip("/") + "/") else None


def names(key: str, glob: str, place: Place) -> bool:
    if is_absolute_glob(glob):
        return bool(glob_regex(slashes(glob)).match(key))
    rel = inside(key, place)
    return rel is not None and bool(glob_regex(glob).match(rel))


def sample(glob: str, place: Place) -> str:
    """One path the glob names, as a key: each wildcard stands for a plain name."""
    g = slashes(glob) if is_absolute_glob(glob) else place.root.rstrip("/") + "/" + glob
    g = re.sub(r"\{([^,}]*)[^}]*\}", r"\1", g.replace("**/", "").replace("**", "x"))
    return norm(WILDCARD.sub("x", g), "/")


def reaches(key: str, glob: str, place: Place, folders: bool) -> bool:
    """A folder that holds a path the glob names, or a shell pattern that matches one (or a folder above one)."""
    one = sample(glob, place)
    candidates = [one]
    while folders and "/" in candidates[-1].rstrip("/"):
        candidates.append(candidates[-1].rsplit("/", 1)[0])
    if WILDCARD.search(key):
        return any(glob_regex(key).match(c) for c in candidates)
    return folders and one.startswith(key.rstrip("/") + "/")


def matches(word: str, globs: list[str], excepts: list[str], place: Place, folders: bool) -> bool:
    if not word or "$" in word or "`" in word:
        return False  # a variable or a substitution: the hook can't know the path
    key = norm(word, place.cwd)
    if any(names(key, g, place) for g in excepts):
        return False
    return any(names(key, g, place) or reaches(key, g, place, folders) for g in globs)


# ---------------------------------------------------------------- what a command writes


def written_by(argv: list[str]) -> list[str]:
    name = program(argv[0]) if argv else ""
    how = WRITERS.get(name)
    if how is None:
        return []
    if how == "sed":
        return sed_files(argv[1:])
    targets = {"-destination"} | ({"-t", "--target-directory"} if name in TARGET_PROGRAMS else set())
    ops, target = operands(argv[1:], PS_VALUE_PARAMS | SHORT_VALUES.get(name, frozenset()), targets)
    if target is not None:
        return [target] + (ops if how == "all" else [])
    if how == "last":
        return ops[-1:]
    return ops[:1] if how == "first" else ops


def operands(args: list[str], values: frozenset[str], targets: set[str]) -> tuple[list[str], str | None]:
    """(the operands, the destination folder that -t or -Destination names). `values`: options that take a value."""
    ops: list[str] = []
    target: str | None = None
    i = 0
    while i < len(args):
        a = args[i]
        name, eq, _ = a.lower().partition("=")
        if a == "--":
            return ops + args[i + 1:], target
        if name in targets:
            target = a[len(name) + 1:] if eq else (args[i + 1] if i + 1 < len(args) else None)
            i += 1 if eq else 2
        elif a.startswith("-") and len(a) > 1:
            i += 2 if name in values and not eq else 1
        else:
            ops.append(a)
            i += 1
    return ops, target


def sed_files(args: list[str]) -> list[str]:
    """The files `sed -i` edits: its operands, less the script when no -e or -f gave it."""
    in_place = any(a.startswith("--in-place") or (a[:1] == "-" and a[1:2] != "-" and "i" in a) for a in args)
    if not in_place:
        return []
    files: list[str] = []
    script_given = False
    i = 0
    while i < len(args):
        a = args[i]
        if a in SED_SCRIPT_OPTS:
            script_given = True
            i += 1
        elif not a.startswith("-") or a == "-":
            files.append(a)
        i += 1
    return files if script_given else files[1:]
