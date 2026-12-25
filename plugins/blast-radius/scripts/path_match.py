"""path_match.py: paths and globs for blast_radius.py (roadmap K3, 2026-12-12).

    norm(word, cwd)          -> the path absolute, with `/`, in lower case; `d:\\x`, `D:/x` and Git Bash's `/d/x`
                                all become `d:/x`. A relative path is from `cwd`
    Place.of(roots, cwd)     -> every checkout of the repo (the call's own root, its main checkout and each worktree)
                                and the call's folder, normalized; and the time this hook run has to look on disk
    matches(word, globs, excepts, place, folders, literal)
                             -> True when the path is one the globs name and no `except` glob names. A relative glob
                                is from the root of the checkout that holds the path, the nearest one (the longest
                                root), so it covers every checkout of the repo; a path outside all of them never
                                matches one. An absolute glob (`D:/**`) matches absolute paths. A shell pattern
                                (`.env*`) counts when it matches a path the glob names. With `folders`, a folder that
                                holds such a path counts too, in any checkout, and a pattern that matches that folder:
                                deleting `src` deletes `src/lib/auth.ts`, and `/` or `/*` everything. The names tell
                                that first, every `{a,b}` alternative of the glob (the first 256). When they don't, a
                                folder on disk is looked through for what a `**/` glob names, 0.2 s at most for all
                                the rules and paths of one hook run; what isn't found by then isn't seen. A shell
                                word with `$` or a backtick in it is skipped (a variable); with `literal` (a file
                                tool's path, such as a route file `$id.tsx`) it is not
    written_by(argv, ps)     -> (the paths a command writes, the paths it deletes or moves away): rm, mv, cp, sed -i,
                                tee, truncate, touch, mkdir and PowerShell's Set-Content, Add-Content, Out-File,
                                Remove-Item, Move-Item, Copy-Item, New-Item (and their aliases). With `ps` (the command
                                was read as PowerShell) a cmdlet or alias binds as PowerShell binds it (ps_binding.py);
                                else each word that isn't an option is an operand. sed -i: every file it is given,
                                however its script is given (-e, -f, --expression=, --file=, joined: -es/a/b/)

Globs: `*` stays inside one folder, `**` crosses folders, `**/` is any number of folders, `?` is one character,
`{a,b}` is either. Paths compare without case, as Windows does. A shell pattern in a command follows bash: its `*`
and `?` don't match a name that starts with `.`, so `ls *` doesn't reach `.env`.
"""
from __future__ import annotations

import functools
import itertools
import os
import re
from collections import deque
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from time import perf_counter

from ps_binding import bind
from shell_calls import program

GIT_BASH_DRIVE = re.compile(r"^/(?:cygdrive/|mnt/)?([a-zA-Z])(?=/|$)")
DRIVE = re.compile(r"^[a-zA-Z]:")
WILDCARD = re.compile(r"[*?]")
BRACES = re.compile(r"\{([^}]*)\}")
SPELLINGS = 256  # a glob's `{a,b}` groups multiply: how many of the paths they make are compared with a delete
LOOK_SECONDS = 0.2  # what one hook run may spend looking through the folders it deletes
# program: what it does to its operands. "remove": deletes them all; "move": moves all but the destination away;
# "all": writes them all; "last": writes the destination; "first": writes the first (the file it writes to)
WRITERS: dict[str, str] = {
    "rm": "remove", "rmdir": "remove", "unlink": "remove", "shred": "remove", "mv": "move", "tee": "all",
    "truncate": "all", "touch": "all", "mkdir": "all", "cp": "last", "install": "last", "ln": "last", "sed": "sed",
    "remove-item": "remove", "ri": "remove", "del": "remove", "erase": "remove", "rd": "remove", "md": "all",
    "move-item": "move", "mi": "move", "move": "move", "copy-item": "last", "cpi": "last", "copy": "last",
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
# GNU sed's long options, so that one cut short (`--expr`) is read as sed reads it
SED_LONG = ("--expression", "--file", "--line-length", "--in-place", "--quiet", "--silent", "--debug",
            "--follow-symlinks", "--null-data", "--zero-terminated", "--posix", "--regexp-extended", "--separate",
            "--sandbox", "--unbuffered", "--binary", "--help", "--version")
SED_LONG_VALUES = frozenset({"--expression", "--file", "--line-length"})  # their value may be the next word


@dataclass
class Look:
    """Looks through folders on disk for one hook run: all its rules and paths share the time."""
    left: float = LOOK_SECONDS

    def below(self, folder: str) -> Iterator[str]:
        """Every path under `folder` as a key, the nearest first, until the time is up. A link isn't followed."""
        end = perf_counter() + self.left
        folders = deque([folder] if self.left > 0 and not is_link(folder) else [])
        while self.goes_on(end) and folders:
            for path, opens in entries(folders.popleft()):
                if opens:
                    folders.append(path)
                yield path
                if not self.goes_on(end):
                    return

    def goes_on(self, end: float) -> bool:
        self.left = end - perf_counter()
        return self.left > 0


def is_link(path: str) -> bool:
    return os.path.islink(path) or os.path.isjunction(path)


def entries(folder: str) -> Iterator[tuple[str, bool]]:
    """(its key, is it a folder and no link) for each entry; nothing for a file or a folder that can't be read."""
    try:
        with os.scandir(folder) as found:
            for e in found:
                yield f"{folder}/{e.name.lower()}", e.is_dir(follow_symlinks=False) and not e.is_junction()
    except (OSError, ValueError):  # ValueError: a NUL character in the path
        return


@dataclass(frozen=True)
class Place:
    roots: tuple[str, ...]  # every checkout's root, normalized, the longest first
    cwd: str
    look: Look = field(default_factory=Look)  # a Place is made for each hook run, and so is its time to look

    @staticmethod
    def of(roots: Sequence[str], cwd: str) -> Place:
        keys = sorted({norm(r, "/") for r in roots}, key=len, reverse=True)
        return Place(tuple(keys), norm(cwd, "/"))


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


def inside(key: str, roots: tuple[str, ...]) -> str | None:
    """The path from the root of the nearest checkout that holds it, or None when `key` is outside every checkout.
    A root itself is ""."""
    for root in roots:  # the longest first, so a worktree inside the main checkout holds its own paths
        if key == root:
            return ""
        if key.startswith(root.rstrip("/") + "/"):
            return key[len(root.rstrip("/")) + 1:]
    return None


def names(key: str, glob: str, roots: tuple[str, ...]) -> bool:
    if is_absolute_glob(glob):
        return bool(glob_regex(slashes(glob)).match(key))
    rel = inside(key, roots)
    return rel is not None and bool(glob_regex(glob).match(rel))


def spelled_out(glob: str) -> Iterator[str]:
    """The glob once for each way to pick one alternative from every `{a,b}`, the first alternatives first."""
    parts = BRACES.split(glob)  # by turns plain text and what stands between two braces
    return map("".join, itertools.product(*(p.split(",") if i % 2 else [p] for i, p in enumerate(parts))))


@functools.cache
def samples(glob: str, roots: tuple[str, ...], spellings: int) -> tuple[str, ...]:
    """Paths the glob names in each checkout (an absolute glob: anywhere), as keys: one for each way to pick from its
    `{a,b}` groups, at most `spellings` of them. Each wildcard stands for a plain name, and `**/` for no folder."""
    tops = [""] if is_absolute_glob(glob) else [root.rstrip("/") + "/" for root in roots]
    out: list[str] = []
    for top in tops:
        g = (top + (slashes(glob) if not top else glob)).replace("**/", "").replace("**", "x")
        out += [norm(WILDCARD.sub("x", one), "/") for one in itertools.islice(spelled_out(g), spellings)]
    return tuple(out)


@functools.cache
def shell_pattern(key: str) -> re.Pattern[str]:
    """A shell pattern as bash expands it: a `*` or `?` that starts a name doesn't match a leading `.`."""
    return re.compile(glob_regex(key).pattern.replace("/[^/]", "/(?!\\.)[^/]"), re.IGNORECASE)


def with_folders_above(path: str) -> list[str]:
    out = [path]
    while "/" in out[-1].rstrip("/"):
        out.append(out[-1].rsplit("/", 1)[0])
    return out


def reaches(key: str, glob: str, roots: tuple[str, ...], folders: bool) -> bool:
    """A shell pattern that matches a path the glob names, in any checkout; with `folders`, a folder above one, or a
    pattern that matches such a folder. Told from the names alone. Only `folders` reads every `{a,b}` alternative."""
    if folders and key.rstrip("*") == "/":
        return True  # `/`, or `/*`: all of it. Git Bash's root is above every drive
    if not WILDCARD.search(key):
        return folders and any(one.startswith(key.rstrip("/") + "/") for one in samples(glob, roots, SPELLINGS))
    pattern = shell_pattern(key)
    if not folders:
        return any(pattern.match(one) for one in samples(glob, roots, 1))
    return any(pattern.match(p) for one in samples(glob, roots, SPELLINGS) for p in with_folders_above(one))


def may_hold(key: str, glob: str, roots: tuple[str, ...]) -> bool:
    """Can a path under the folder be one the glob names? Not when it is outside the folders the glob starts with, up
    to its first wildcard, or outside every checkout."""
    absolute = is_absolute_glob(glob)
    path = key if absolute else inside(key, roots)
    start = re.split(r"[*?{]", slashes(glob) if absolute else glob, maxsplit=1)[0]
    return path is not None and path.startswith(start[:start.rfind("/") + 1].lower())


def holds(key: str, globs: list[str], excepts: list[str], roots: tuple[str, ...], look: Look) -> bool:
    """Is it a folder on disk with a path in it that a `**/` glob names and no `except` glob does? Such a glob can't
    list the folders it reaches, so the folder is looked through, for as long as the hook run has time."""
    wide = [g for g in globs if "**/" in slashes(g) and may_hold(key, g, roots)]
    return bool(wide) and any(any(names(path, g, roots) for g in wide) and
                              not any(names(path, g, roots) for g in excepts) for path in look.below(key))


def matches(word: str, globs: list[str], excepts: list[str], place: Place, folders: bool,
            literal: bool = False) -> bool:
    if not word or (not literal and ("$" in word or "`" in word)):
        return False  # in a shell word, a variable or a substitution: the hook can't know the path
    key = norm(word, place.cwd)
    if any(names(key, g, place.roots) for g in excepts):
        return False
    if any(names(key, g, place.roots) or reaches(key, g, place.roots, folders) for g in globs):
        return True
    return folders and holds(key, globs, excepts, place.roots, place.look)


# ---------------------------------------------------------------- what a command writes


def written_by(argv: list[str], ps: bool = False) -> tuple[list[str], list[str]]:
    """(the paths the command writes, the paths it deletes or moves away). `ps`: it was read as PowerShell, so a
    PowerShell cmdlet or alias binds its parameters as PowerShell does (ps_binding.py)."""
    name = program(argv[0]) if argv else ""
    bound = bind(name, argv[1:]) if ps else None
    if bound is not None:
        return split_operands(*bound)
    how = WRITERS.get(name)
    if how is None:
        return [], []
    if how == "sed":
        return sed_files(argv[1:]), []
    targets = {"-destination"} | ({"-t", "--target-directory"} if name in TARGET_PROGRAMS else set())
    ops, target = operands(argv[1:], PS_VALUE_PARAMS | SHORT_VALUES.get(name, frozenset()), targets)
    return split_operands(how, ops, target)


def split_operands(how: str, ops: list[str], target: str | None) -> tuple[list[str], list[str]]:
    if how == "remove":
        return [], ops
    if how in ("move", "last"):
        sources, dest = (ops, target) if target is not None else (ops[:-1], ops[-1] if ops else "")
        if not dest:
            return [], []
        written = [dest] + [into(dest, s) for s in sources]  # the destination may be a folder
        return written, sources if how == "move" else []
    return (ops[:1], []) if how == "first" else (ops, [])


def into(folder: str, source: str) -> str:
    """Where `source` lands when it is copied or moved into `folder`."""
    return folder.rstrip("/\\") + "/" + re.split(r"[\\/]", source.rstrip("/\\"))[-1]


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


@dataclass
class SedArgs:
    in_place: bool = False
    script_given: bool = False  # by -e or -f; else the first operand is the script
    operands: list[str] = field(default_factory=lambda: [])


def sed_files(args: list[str]) -> list[str]:
    """The files `sed -i` edits: its operands, less the script when no -e or -f gave it."""
    s = read_sed(args)
    if not s.in_place:
        return []
    return s.operands if s.script_given else s.operands[1:]


def read_sed(args: list[str]) -> SedArgs:
    s = SedArgs()
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            s.operands += args[i + 1:]
            break
        if a.startswith("--"):
            i += sed_long(a, s)
        elif a.startswith("-") and a != "-":
            i += sed_short(a[1:], s)
        else:
            s.operands.append(a)
        i += 1
    return s


def sed_long(arg: str, s: SedArgs) -> int:
    """Notes one --option, cut short too (`--expr`, as sed takes it); 1 when the next word is its value."""
    name, eq, _ = arg.partition("=")
    starts = [n for n in SED_LONG if n.startswith(name)]
    name = starts[0] if name not in SED_LONG and len(starts) == 1 else name
    s.in_place |= name == "--in-place"
    s.script_given |= name in ("--expression", "--file")
    return int(name in SED_LONG_VALUES and not eq)


def sed_short(letters: str, s: SedArgs) -> int:
    """Notes one word of short options (`-n`, `-ni`, `-i.bak`, `-es/a/b/`); 1 when the next word is a value."""
    for j, ch in enumerate(letters):
        if ch == "i":
            s.in_place = True  # -i[SUFFIX]: the rest of the word is the backup's suffix
            return 0
        if ch in "efl":  # -e SCRIPT, -f FILE, -l N: the rest of the word, or else the next word
            s.script_given |= ch != "l"
            return int(not letters[j + 1:])
    return 0
