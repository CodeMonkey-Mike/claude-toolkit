"""check_file_placement.py: catch files left where they don't belong. The file-placement plugin of claude-toolkit:
built in social-media (Mike, 2026-11-09; the rules file and six more rules, 2026-12-10), a plugin since 2026-12-10 so
every repo runs the same check.

Each repo's rules live in ONE file, <repo>/.claude/file-placement.json (a check reads them, so nothing depends on an
agent reading prose); this script is only the logic, and templates/file-placement.json in the plugin is a starter. Each
rule has a mode there: "enforce" blocks a commit and is reported at the end of every Claude turn (dead-pointer and
orphan-script at commit only); "report" is listed by a full scan and never blocks; "off" never runs, and the settings
only that rule reads may then be left out. The rules file's optional "fix" section replaces a rule's fix message,
and "fix_footer" the note under the first four rules' findings.

The rules (the names the rules file uses):
  root           the repo root holds only what is on root_allowed
  moved-out      a folder that moved to its own repo must not reappear here
  path-bug       no "Users...AppData..." folder: a Windows path whose backslashes a shell swallowed (typically a Chrome
                 --user-data-dir), which quietly creates a duplicate browser profile, login data included, in the repo
  skills         no media, logs or working folders (_previews, _debug, shots, ...) inside a skills/ folder
  area-top       the top of each area (repurpose/, x-reply-guy/, video-creation/, ...) holds docs and its listed
                 config files only; code goes in the area's scripts/ (or the skills/ or graph/ folder it belongs to)
  log-place      a log lives with the run it describes (a video's folder, a pipeline's graph/data/, a temp folder),
                 never at the top of an area, and git never tracks one
  temp-folder    throwaway output goes in the area's ONE temp folder (tmp/; cache/ in video-creation), which git
                 ignores; any other tmp / temp / debug folder is out of place
  library        video-creation/assets/ is the shared library (Mike, 2026-12-10): library content only, so a folder
                 there whose name starts with _ is a working folder (QA images, tests, A/B checks, rejects) unless the
                 rules file lists it as one of the library's own kinds (_source, _waveforms, _demo)
  orphan-script  every script outside a video's folder is used: imported, called, or named by a doc, agent or config
                 (mentions in history files such as PROJECT-LOG.md don't count), or listed as an entry point
  dead-pointer   no doc, agent, config or script names a script file that doesn't exist

A project's own folder (the rules file's video_folders: one video, batch or project) may hold its own one-off
scripts, logs and _qa / _previews / _debug folders.

Limits worth knowing. orphan-script matches by file name, so a dead script that a doc still mentions passes, and so
does any script with a common name (run.py). dead-pointer sees literal names (<folder>/<name>.py), not paths that code
builds from parts (Phase D found an agent's `sys.path.insert(0,'repurpose')` that way, by a search for the folder
name). Both read tracked files only, and skip files over max_text_bytes (data, not docs). Inside a video folder, only
code counts as a use: notes and QA reports there are records.

Usage:
  python scripts/check_file_placement.py                full scan: the enforced rules (exit 1 if anything is out of
                                                        place), then the report-only rules (listed; they never change
                                                        the exit code)
  python scripts/check_file_placement.py --staged       git pre-commit (the repo's commit hook): what's added, by
                                                        the enforced rules. dead-pointer judges the files being
                                                        committed, and blocks a commit that deletes or renames a script
                                                        while any tracked file still names its old path.
                                                        orphan-script blocks a commit that leaves a script nothing uses:
                                                        one it adds, or one that only a file it changes or deletes
                                                        named; an orphan from before the commit gets a warning. A
                                                        commit that can't make one (no script added, no mention taken
                                                        away, the rules unchanged) skips that scan (~3 s). Logs, temp
                                                        folders and the library's working folders out of place anywhere
                                                        get a warning that never blocks: git ignores them, so no commit
                                                        would show them
  python scripts/check_file_placement.py --hook stop    Claude Code Stop hook (hooks/hooks.json): reports what the
                                                        enforced rules find that appeared in the last 24 h and exits 2
                                                        so the session sees it, once per turn (stop_hook_active).
                                                        dead-pointer and orphan-script are left to the commit check:
                                                        both judge committed files only, and reading the files costs
                                                        ~0.6 s (pointers) and ~3 s (orphans) every turn
  python scripts/check_file_placement.py --paths a b    check these repo-relative paths as if they were being added
                                                        (testing), enforced rules only
  Any of them also takes:
    --root DIR       check DIR instead of the repo the current folder is in (git's top level): a stand-in repo in
                     the tests, or the project the Stop hook runs for
    --config FILE    read the rules from FILE instead of <root>/.claude/file-placement.json
Exit codes: 0 clean, 1 something out of place, 2 the Stop hook's report, or a missing or broken rules file.
Tests: python -m pytest -p no:cacheprovider plugins/file-placement/tests (from the claude-toolkit root)
"""

from __future__ import annotations

import bisect
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Iterable, Iterator, NamedTuple, TypedDict, cast


def default_root() -> Path:
    """The repo the current folder is in (git's top level), else the current folder."""
    try:
        r = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, encoding="utf-8")
        if r.returncode == 0 and r.stdout.strip():
            return Path(r.stdout.strip()).resolve()
    except OSError:
        pass
    return Path.cwd().resolve()

RULES_FILE = ".claude/file-placement.json"

OLD_RULES = ("root", "moved-out", "path-bug", "skills")
NEW_RULES = ("area-top", "log-place", "temp-folder", "library", "orphan-script", "dead-pointer")
RULES = OLD_RULES + NEW_RULES
MODES = ("enforce", "report", "off")
# what git sets to point every git command at one repo (a commit hook sets the first and the third)
GIT_REPO_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
                "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_PREFIX")

PATH_BUG = re.compile(r"^Users.*AppData", re.I)
PRUNE = {".git", "node_modules", "__pycache__", "media", "out", "cache"}  # what the root / path-bug / skills walks skip
SKIP_DIRS = {".git", "node_modules", "__pycache__"}
BINARY_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".svgz", ".mp4", ".mov", ".webm", ".mkv",
              ".m4v", ".mp3", ".wav", ".flac", ".m4a", ".aac", ".aif", ".aiff", ".pdf", ".zip", ".gz", ".7z", ".rar",
              ".sqlite", ".db", ".ttf", ".otf", ".woff", ".woff2", ".psd", ".ai", ".aep", ".prproj", ".exe", ".dll",
              ".pyc", ".npy", ".pkl", ".parquet", ".bin", ".onnx", ".pt"}
TOKEN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]*")
URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://\S+")
WIN_ABS = re.compile(r"^[A-Za-z]:/")
CODE_EXT = {".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".html", ".htm", ".css", ".sh", ".ps1", ".bat", ".cmd"}

footer = (  # under the first four rules' findings; a repo replaces it with its rules file's "fix_footer"
    "Move each into the folder it belongs to. A 'Users...AppData...' folder is a Windows path that lost its\n"
    "backslashes: fix the command that made it, then delete the copy. If an item isn't yours (another session is\n"
    "mid-run), say so instead of moving it. Something that truly belongs where it is goes on an allowlist in\n"
    ".claude/file-placement.json."
)

FIX = {  # what to do about each rule's findings: every message names the fix. A repo replaces any of them with its
    # rules file's "fix" section (social-media keeps its own wording there).
    "root": "Only what root_allowed lists sits in the repo root: move it into the folder it belongs to.",
    "moved-out": "Move it to the repo the folder moved to, and fix the script or doc that wrote it here.",
    "path-bug": "A Windows path that lost its backslashes: fix the command that made it (quote the path), then "
                "delete the copy.",
    "skills": "A skills/ folder holds code and docs only: move it into the folder of the work it belongs to, or into "
              "the area's temp folder if it's throwaway.",
    "area-top": "The top of an area holds docs (*.md) and the config files its entry in .claude/file-placement.json "
                "lists. Code goes in the area's scripts/ folder (or the folder it belongs to); a one-off for one "
                "project goes in that project's folder, or is deleted.",
    "log-place": "A log goes with the run it describes: its project's folder, a folder logs.allowed lists, or the "
                 "area's temp folder (git ignores it). An old log nobody needs is deleted. A log git tracks: "
                 "git rm --cached <path>.",
    "temp-folder": "Throwaway output goes in the area's one temp folder (temp.folder, or temp.per_area for that area, "
                   "in .claude/file-placement.json), which git ignores. A temp file that lives only while one command "
                   "runs may use the system's temp folder.",
    "library": "The shared library holds library content only. Working output (QA images, tests, A/B checks, "
               "rejects) goes in the project's own folder and is deleted when the work is done. A folder that IS a "
               "kind of library content: list it under library.own_folders in .claude/file-placement.json.",
    "orphan-script": "No import, call, doc, agent or config names it. Delete it (git history keeps it). If it is a "
                     "tool still in use, name it in the doc of the step it belongs to; if it is run from outside this "
                     "repo, list it under scripts.entry_points in .claude/file-placement.json.",
    "dead-pointer": "Fix the path to where the script is now, or remove the line if the script is gone on purpose.",
}


class Finding(NamedTuple):
    path: str
    why: str
    mtime: float
    rule: str


class RulesError(Exception):
    """The rules file is missing or broken: the check can't run, and says so instead of passing."""

# ── globs ────────────────────────────────────────────────────────────────────────────────────────────────────────────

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

# ── the rules file ───────────────────────────────────────────────────────────────────────────────────────────────────

SHAPE = {  # every key the check reads, checked on load: a typo fails here, loudly, not halfway through a scan
    ("modes",): dict, ("root_allowed",): list, ("moved_out",): dict, ("prune_paths",): list, ("fix",): dict,
    ("fix_footer",): str,
    ("skills", "allow"): list, ("skills", "artifact_ext"): list, ("skills", "work_dirs"): list,
    ("areas", "docs_and_config"): list, ("areas", "list"): dict,
    ("video_folders", "globs"): list, ("logs", "allowed"): list,
    ("temp", "folder"): str, ("temp", "per_area"): dict, ("temp", "names"): list, ("temp", "also_allowed"): list,
    ("library", "folders"): list, ("library", "own_folders"): list,
    ("scripts", "ext"): list, ("scripts", "not_orphans"): list, ("scripts", "entry_points"): list,
    ("scripts", "history"): list, ("scripts", "no_pointer_check"): list, ("scripts", "pointer_ignore"): list,
    ("scripts", "max_text_bytes"): int, ("scripts", "sibling_repos"): list,
}

# the rules file as load_rules returns it, SHAPE checked (functional TypedDicts: a key of areas is named "list")
Skills = TypedDict("Skills", {"allow": list[str], "artifact_ext": list[str], "work_dirs": list[str]})
Areas = TypedDict("Areas", {"docs_and_config": list[str], "list": dict[str, list[str]]})
Globs = TypedDict("Globs", {"globs": list[str]})
Logs = TypedDict("Logs", {"allowed": list[str]})
Temp = TypedDict("Temp", {"folder": str, "per_area": dict[str, str], "names": list[str], "also_allowed": list[str]})
Library = TypedDict("Library", {"folders": list[str], "own_folders": list[str]})
Scripts = TypedDict("Scripts", {"ext": list[str], "not_orphans": list[str], "entry_points": list[str],
                                "history": list[str], "no_pointer_check": list[str], "pointer_ignore": list[str],
                                "max_text_bytes": int, "sibling_repos": list[str]})
Rules = TypedDict("Rules", {"modes": dict[str, str], "root_allowed": list[str], "moved_out": dict[str, str],
                            "prune_paths": list[str], "fix": dict[str, str], "fix_footer": str, "skills": Skills,
                            "areas": Areas, "video_folders": Globs, "logs": Logs, "temp": Temp, "library": Library,
                            "scripts": Scripts})

NEEDS = {  # the settings a rule can't work without: the file must give them while the rule is on (a typo fails
    # loudly). Every other setting may be left out and gets its default: an empty list or dict, or DEFAULTS.
    "root": [("root_allowed",)],
    "moved-out": [("moved_out",)],
    "path-bug": [],
    "skills": [("skills", "artifact_ext"), ("skills", "work_dirs")],
    "area-top": [("areas", "docs_and_config"), ("areas", "list"), ("scripts", "ext")],
    "log-place": [("logs", "allowed")],
    "temp-folder": [("temp", "names")],
    "library": [("library", "folders"), ("library", "own_folders")],
    "orphan-script": [("scripts", "ext")],
    "dead-pointer": [("scripts", "ext")],
}
DEFAULTS = {("temp", "folder"): "tmp", ("scripts", "max_text_bytes"): 2_000_000, ("fix_footer",): footer}


def load_rules(path: Path) -> Rules:
    """The rules file, checked: every rule has a mode; every setting a rule that is on reads is there, with the right
    type; a setting only rules that are off read may be left out (it gets an empty default). The file's "fix" section
    replaces those rules' fix messages."""
    try:
        cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RulesError(f"the rules file is missing: {path}") from None
    except (OSError, ValueError) as e:
        raise RulesError(f"the rules file can't be read: {path}: {e}") from None
    modes = cfg.get("modes") if isinstance(cfg, dict) else None
    if not isinstance(modes, dict) or set(modes) != set(RULES) or any(m not in MODES for m in modes.values()):
        raise RulesError(f"the rules file {path}: 'modes' must give each of {', '.join(RULES)} "
                         f"exactly one of {' / '.join(MODES)}")
    needed = {k for r in RULES if modes[r] != "off" for k in NEEDS[r]} | {("modes",)}
    for keys, kind in SHAPE.items():
        node, parent = cfg, None
        for k in keys:
            parent, node = node, (node.get(k) if isinstance(node, dict) else None)
        if node is None and keys not in needed and isinstance(parent, dict | None):
            node = DEFAULTS.get(keys, kind())
            holder = cfg
            for k in keys[:-1]:
                holder = holder.setdefault(k, {})
            holder[keys[-1]] = node
        if not isinstance(node, kind) or (kind is int and isinstance(node, bool)):
            raise RulesError(f"the rules file {path} needs '{'.'.join(keys)}' ({kind.__name__})")
    bad = [r for r, msg in cfg["fix"].items() if r not in RULES or not isinstance(msg, str)]
    if bad:
        raise RulesError(f"the rules file {path}: 'fix' takes a rule name and a message; not {', '.join(map(str, bad))}")
    FIX.update(cfg["fix"])
    global footer
    footer = cfg["fix_footer"]
    return cast(Rules, cfg)

# ── one run ──────────────────────────────────────────────────────────────────────────────────────────────────────────

class Ctx:
    """One check run: the folder being checked, its rules, and what several rules share (git's file list, the file
    texts, one walk of the tree), each worked out once."""

    def __init__(self, root: Path, cfg: Rules):
        self.root, self.cfg = root, cfg
        self._root_len = len(str(root)) + 1
        self.areas: dict[str, list[str]] = cfg["areas"]["list"]
        self.video: list[str] = cfg["video_folders"]["globs"]
        self.skip: list[str] = cfg["prune_paths"]
        self._tracked: list[str] | None = None
        self._texts: dict[str, str] | None = None
        self._loose: tuple[list[str], list[str], list[str]] | None = None

    def rel(self, p: Path | str) -> str:
        """The repo-relative posix path of a path under the root ("" for the root itself). String slicing: every path
        here comes from walking the root, and pathlib's relative_to costs seconds over a whole-repo walk."""
        return str(p)[self._root_len:].replace("\\", "/")

    def mtime(self, rel: str) -> float:
        try:
            return (self.root / rel).stat().st_mtime
        except OSError:
            return 0.0

    def git(self, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        """git in this repo, or (cwd) in another one. A commit hook runs with GIT_DIR and GIT_INDEX_FILE pointing at the
        repo being committed; passed on to a git call in a sibling repo, they made it list this repo's files instead,
        so a doc naming a sibling repo's script blocked the commit (found 2026-12-10, at the toolkit's first commit
        through its own hook). Another repo gets an environment without them."""
        env = None
        if cwd is not None and Path(cwd).resolve() != self.root.resolve():
            env = {k: v for k, v in os.environ.items() if k not in GIT_REPO_ENV}
        return subprocess.run(["git", *args], cwd=cwd or self.root, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env)

    @property
    def tracked(self) -> list[str]:
        if self._tracked is None:
            self._tracked = [p for p in self.git("ls-files", "-z").stdout.split("\0") if p]
        return self._tracked

    def ignored_all(self, rels: list[str]) -> set[str]:
        """Which of these paths git ignores, in one git call: one call per path costs ~25 ms each, every turn."""
        if not rels:
            return set()
        p = subprocess.run(["git", "check-ignore", "--stdin", "-z"], cwd=self.root, input="\0".join(rels) + "\0",
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        return {x for x in p.stdout.split("\0") if x}

    def temp_dir(self, area: str) -> str:
        return self.cfg["temp"]["per_area"].get(area, self.cfg["temp"]["folder"])

    def is_temp_name(self, name: str) -> bool:
        return matches(name, self.cfg["temp"]["names"])

    def library_work_dir(self, rel_dir: str, name: str) -> bool:
        """A working folder inside the shared library: one whose name starts with _ that the library doesn't list
        as its own kind."""
        lib = self.cfg["library"]
        return name.startswith("_") and name not in lib["own_folders"] \
            and any(rel_dir.startswith(f + "/") for f in lib["folders"])

    def siblings(self) -> list[Path]:
        """The sibling repos' folders: beside the MAIN checkout, also when this run is in a worktree."""
        common = self.git("rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip()
        if not common:
            return []
        base = Path(common).parent.parent
        return [base / s for s in self.cfg["scripts"]["sibling_repos"] if (base / s / ".git").exists()]

    @property
    def texts(self) -> dict[str, str]:
        """Every tracked text file, read once: not a history file, not binary, not bigger than max_text_bytes."""
        if self._texts is None:
            self._texts = self.texts_of(self.tracked)
        return self._texts

    def texts_of(self, paths: Iterable[str]) -> dict[str, str]:
        """The texts of these files only, by the same test as texts: the commit check judges a few files, and reading
        the whole repo costs about a second."""
        if self._texts is not None:
            return {p: self._texts[p] for p in paths if p in self._texts}
        sc, out = self.cfg["scripts"], {}
        for p in paths:
            if os.path.splitext(p)[1].lower() in BINARY_EXT or matches(p, sc["history"]):
                continue
            f = self.root / p
            try:
                if f.stat().st_size > sc["max_text_bytes"]:
                    continue
                data = f.read_bytes()
            except OSError:
                continue
            if b"\0" not in data[:8192]:
                out[p] = data.decode("utf-8", errors="replace")
        return out

    @property
    def loose(self) -> tuple[list[str], list[str], list[str]]:
        """One walk for the log, temp and library rules: (log files, temp-named folders, the library's working
        folders) outside the places they belong. Never entered: video folders, log and temp places, skills/ folders
        (the skills rule's job), path-bug folders (that rule's), other checkouts, and a folder once it is reported, so
        nothing is reported twice. The root's own files are the root rule's."""
        if self._loose is None:
            temp_places = [f"{a}/{self.temp_dir(a)}/**" for a in self.areas] + self.cfg["temp"]["also_allowed"]
            fine = (self.video, self.cfg["logs"]["allowed"], temp_places, self.skip)
            logs: list[str] = []
            temps: list[str] = []
            library: list[str] = []
            for dirpath, dirs, files in os.walk(self.root):
                here = self.rel(dirpath)
                keep = []
                for d in dirs:
                    rd = f"{here}/{d}" if here else d
                    if d in SKIP_DIRS or d == "skills" or PATH_BUG.match(d) or any(matches(rd, g) for g in fine):
                        continue
                    if self.library_work_dir(rd, d):
                        library.append(rd)
                        continue
                    if self.is_temp_name(d):
                        temps.append(rd)
                        continue
                    keep.append(d)
                dirs[:] = keep
                if here:
                    logs += [f"{here}/{f}" for f in files if f.lower().endswith(".log")]
            self._loose = (logs, temps, library)
        return self._loose

# ── the first four rules (root, moved-out, path-bug, skills): unchanged logic, their lists now in the rules file ──────

def depth_of(ctx: Ctx, dirpath: str) -> int:
    here = ctx.rel(dirpath)
    return here.count("/") + 1 if here else 0


def skill_roots(ctx: Ctx) -> list[Path]:
    roots = []
    for dirpath, dirs, _ in os.walk(ctx.root):
        dirs[:] = [d for d in dirs if d not in PRUNE and not matches(ctx.rel(os.path.join(dirpath, d)), ctx.skip)] \
            if depth_of(ctx, dirpath) < 3 else []
        roots += [Path(dirpath) / d for d in dirs if d == "skills"]
    return roots


def in_skill_violation(ctx: Ctx, relpath: str, skill_root_rels: list[str]) -> str | None:
    """Why this path (inside a skills/ folder) is out of place, or None."""
    sk = ctx.cfg["skills"]
    owner = next((s for s in skill_root_rels if relpath.startswith(s + "/")), None)
    if owner is None or matches(relpath, sk["allow"]):
        return None
    parts = relpath[len(owner) + 1:].split("/")
    if any(p in sk["work_dirs"] for p in parts[:-1]):
        return "working folder inside a skill folder"
    if Path(relpath).suffix.lower() in sk["artifact_ext"]:
        return "media / log file inside a skill folder"
    return None


def scan_old(ctx: Ctx, rules: set[str]) -> list[Finding]:
    root, cfg, found = ctx.root, ctx.cfg, []
    if "moved-out" in rules:
        for moved, why in cfg["moved_out"].items():
            p = root / moved
            if p.exists():                   # the newest time anywhere inside, so a deep new file counts as new
                newest = max([p.stat().st_mtime] + [Path(d).stat().st_mtime for d, _, _ in os.walk(p)])
                found.append(Finding(moved, why, newest, "moved-out"))
    if "root" in rules:
        for entry in root.iterdir():
            if entry.name not in cfg["root_allowed"]:
                found.append(Finding(entry.name, "not allowed in the repo root", entry.stat().st_mtime, "root"))
    if "path-bug" in rules:
        for dirpath, dirs, _ in os.walk(root):
            dirs[:] = [d for d in dirs if d not in PRUNE and not matches(ctx.rel(os.path.join(dirpath, d)), ctx.skip)] \
                if depth_of(ctx, dirpath) < 6 else []
            for d in list(dirs):
                if PATH_BUG.match(d):
                    p = Path(dirpath) / d
                    found.append(Finding(ctx.rel(p), "'Users...AppData...' folder (a path that lost its backslashes)",
                                         p.stat().st_mtime, "path-bug"))
                    dirs.remove(d)
    if "skills" in rules:
        sk = cfg["skills"]
        roots = skill_roots(ctx)
        root_rels = sorted((ctx.rel(r) for r in roots), key=len, reverse=True)
        for sr in roots:
            for dirpath, dirs, files in os.walk(sr):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not PATH_BUG.match(d)]
                for d in dirs:
                    p = Path(dirpath) / d
                    if d in sk["work_dirs"] and not matches(ctx.rel(p) + "/x", sk["allow"]):
                        found.append(Finding(ctx.rel(p), "working folder inside a skill folder", p.stat().st_mtime,
                                             "skills"))
                dirs[:] = [d for d in dirs if d not in sk["work_dirs"]]
                for f in files:
                    p = Path(dirpath) / f
                    why = in_skill_violation(ctx, ctx.rel(p), root_rels)
                    if why:
                        found.append(Finding(ctx.rel(p), why, p.stat().st_mtime, "skills"))
    return found

# ── the five new rules ───────────────────────────────────────────────────────────────────────────────────────────────

def rule_area_top(ctx: Ctx) -> list[Finding]:
    found = []
    docs = ctx.cfg["areas"]["docs_and_config"]
    exts = {e.lower() for e in ctx.cfg["scripts"]["ext"]}
    for area, extra in ctx.areas.items():
        d = ctx.root / area
        if not d.is_dir():
            continue
        for entry in d.iterdir():
            name = entry.name
            if not entry.is_file() or name.lower().endswith(".log") or matches(name, docs + extra):
                continue                     # a log at the top of an area is the log-place rule's
            why = f"code at the top of {area}/" if entry.suffix.lower() in exts \
                else f"not docs or a listed config file, at the top of {area}/"
            found.append(Finding(f"{area}/{name}", why, entry.stat().st_mtime, "area-top"))
    return found


def rule_log_place(ctx: Ctx) -> list[Finding]:
    reasons: dict[str, list[str]] = defaultdict(list)
    logs = ctx.loose[0]
    for p in logs:
        parent = p.rsplit("/", 1)[0]
        reasons[p].append(f"a log at the top of {parent}/" if parent in ctx.areas else "a log outside a log folder")
    for p in ctx.tracked:
        if p.lower().endswith(".log"):
            reasons[p].append("git tracks it")
    return [Finding(p, "; ".join(r), ctx.mtime(p), "log-place") for p, r in reasons.items()]


def rule_temp_folder(ctx: Ctx) -> list[Finding]:
    reasons: dict[str, list[str]] = defaultdict(list)
    temps = ctx.loose[1]
    for d in temps:
        area = d.split("/", 1)[0]
        where = f"{area}/{ctx.temp_dir(area)}/" if area in ctx.areas else "its area's temp folder"
        reasons[d].append(f"a temp folder outside {where}")
    tmps = [t for t in (f"{a}/{ctx.temp_dir(a)}" for a in ctx.areas) if (ctx.root / t).is_dir()]
    ignored = ctx.ignored_all([f"{t}/probe" for t in tmps])
    for t in tmps:
        if f"{t}/probe" not in ignored:
            reasons[t].append("git doesn't ignore it")
    tracked_in: dict[str, int] = defaultdict(int)
    for p in ctx.tracked:
        parts = p.split("/")
        if matches(p, ctx.video) or "skills" in parts[:-1]:
            continue
        for i, seg in enumerate(parts[:-1]):
            if ctx.is_temp_name(seg):
                tracked_in["/".join(parts[:i + 1])] += 1
                break
    for folder, n in tracked_in.items():
        reasons[folder].append(f"git tracks {n} file{'' if n == 1 else 's'} in it")
    return [Finding(p, "; ".join(r), ctx.mtime(p), "temp-folder") for p, r in reasons.items()]


def rule_library(ctx: Ctx) -> list[Finding]:
    return [Finding(d, "a working folder in the shared library", ctx.mtime(d), "library") for d in ctx.loose[2]]


def rule_orphan_script(ctx: Ctx) -> list[Finding]:
    sc = ctx.cfg["scripts"]
    exts = {e.lower() for e in sc["ext"]}
    scripts = [p for p in ctx.tracked if os.path.splitext(p)[1].lower() in exts]
    judged = {p for p in scripts if not matches(p, ctx.video) and not matches(p, sc["not_orphans"])}
    by_stem: dict[str, set[str]] = defaultdict(set)
    for p in scripts:
        by_stem[Path(p).stem.lower()].add(p)
    dotted = [s for s in by_stem if "." in s]   # <name>.template.sh: a name a word token can't hold, so a text search
    texts = ctx.texts

    def named_by(src: str) -> set[str]:
        text = texts[src].lower()
        hits: set[str] = set()
        for tok in set(TOKEN.findall(text)) & by_stem.keys():
            hits |= by_stem[tok]
        for stem in dotted:
            if stem in text:
                hits |= by_stem[stem]
        hits.discard(src)
        return hits

    # Used = named by anything that isn't itself being judged (a doc, an agent, a config, a test, a video folder's
    # one-off script) or by a script already found used; an entry point is used by definition. What's left is the
    # orphans, including scripts that only other orphans name. Inside a video folder only code counts: its notes and
    # QA reports are a record of what happened ("followed the pattern in <name>.py"), not a use. (Examples in this
    # file are placeholders on purpose: a real script name here would count as a use and hide a real orphan.)
    used = {p for p in judged if matches(p, sc["entry_points"])}
    todo = [s for s in texts if s not in judged
            and not (matches(s, ctx.video) and os.path.splitext(s)[1].lower() not in CODE_EXT)] + sorted(used)
    seen: set[str] = set()
    while todo:
        src = todo.pop()
        if src in seen or src not in texts:
            continue
        seen.add(src)
        for s in named_by(src):
            if s in judged and s not in used:
                used.add(s)
                todo.append(s)
    return [Finding(p, "nothing uses it", ctx.mtime(p), "orphan-script") for p in judged - used]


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
        parts = [s for s in name.lower().split("/") if s]
        while parts and set(parts[0]) <= {"."}:   # ./x.py, ../x.py, and the ".../x.py" shorthand: match by the tail
            parts.pop(0)
        if not parts:
            return False
        if self._by_tail(self.here, parts):
            return True
        if self._there is None:
            self._there = self._index([[p for p in self.ctx.git("ls-files", "-z", cwd=s).stdout.split("\0") if p]
                                       for s in self.sibs])
        return self._by_tail(self._there, parts)


def script_mentions(text: str, ext_hit: re.Pattern[str], whole: re.Pattern[str]) -> Iterator[tuple[int, str]]:
    """Each literal script name in the text, as (offset, name). Found from the extension backwards (a pattern tried at
    every character costs seconds over the repo): the run of path characters before ".py" is the name with its
    folders, and it counts only if the whole run is one (a drive, folders, then a name of two characters at least
    that starts with a letter, digit or _; <name>.template.sh counts). Not inside a placeholder (<batch>_x.py,
    {name}.py, *.py), and not the start of a longer name (.pyc, gen.cmd.txt)."""
    for m in ext_hit.finditer(text):
        i = m.start()
        while i > 0 and (text[i - 1].isalnum() or text[i - 1] in "_.\\/:-"):
            i -= 1
        if i > 0 and text[i - 1] in "<>{}*$%~@":
            continue
        name = text[i:m.end()]
        if whole.match(name):
            yield i, name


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
                checked[name] = matches(name, sc["pointer_ignore"]) or known.exists(name, src)
            if checked[name]:
                continue
            if newlines is None:
                newlines = [i.start() for i in re.finditer("\n", text)]
            missing.setdefault(name, []).append(bisect.bisect_left(newlines, start) + 1)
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


def head_texts(ctx: Ctx, paths: list[str]) -> dict[str, str]:
    """HEAD's version of each of these files that the text rules read (the same test as Ctx.texts_of), in one git
    call."""
    sc = ctx.cfg["scripts"]
    want = [p for p in paths if os.path.splitext(p)[1].lower() not in BINARY_EXT and not matches(p, sc["history"])]
    if not want:
        return {}
    r = subprocess.run(["git", "cat-file", "--batch"], cwd=ctx.root, capture_output=True,
                       input="".join(f"HEAD:{p}\n" for p in want).encode("utf-8"))
    out, data, i = {}, r.stdout, 0
    for p in want:
        nl = data.find(b"\n", i)
        if nl < 0:
            break
        head = data[i:nl].split()
        i = nl + 1
        if len(head) == 3 and head[2].isdigit():   # "<sha> <type> <size>", then the content and a newline
            size = int(head[2])
            blob = data[i:i + size]
            i += size + 1
            if head[1] == b"blob" and size <= sc["max_text_bytes"] and b"\0" not in blob[:8192]:
                out[p] = blob.decode("utf-8", errors="replace")
        # else "<name> missing": nothing follows
    return out


def mentioned(text: str, stems: set[str]) -> set[str]:
    """Which of these script names (stems, lower case) the text names: as a word, or, for a dotted name, anywhere."""
    low = text.lower()
    return (set(TOKEN.findall(low)) & stems) | {s for s in stems if "." in s and s in low}


def staged_orphans(ctx: Ctx) -> tuple[list[Finding], list[Finding]]:
    """The orphan-script rule at commit time (Phase G, 2026-12-10). -> (orphans this commit makes: they block; orphans
    from before it: a warning, so an unrelated commit is never held up; the full scan lists them).

    A commit can only make an orphan by adding a script, by taking away a file's mention of one (an edit, or deleting
    the file), or by changing the rules (an entry point or a video folder dropped). Any other commit skips the scan,
    which reads every file (~3 s). A commit that changes the rules must leave no orphan at all."""
    exts = {e.lower() for e in ctx.cfg["scripts"]["ext"]}
    changed = [p for p in ctx.git("diff", "--cached", "--name-only", "-z", "--no-renames").stdout.split("\0") if p]
    if not changed:
        return [], []
    in_head = {p for p in ctx.git("ls-tree", "-r", "-z", "--name-only", "HEAD").stdout.split("\0") if p}
    tracked = set(ctx.tracked)
    added = {p for p in changed if p in tracked and p not in in_head and os.path.splitext(p)[1].lower() in exts}
    rules_changed = RULES_FILE in changed
    stems = {Path(p).stem.lower() for p in tracked if os.path.splitext(p)[1].lower() in exts}
    before = head_texts(ctx, [p for p in changed if p in in_head])
    after = ctx.texts_of([p for p in changed if p in tracked])
    lost: set[str] = set()
    for p, text in before.items():
        if matches(p, ctx.video) and os.path.splitext(p)[1].lower() not in CODE_EXT:
            continue                                   # a video folder's notes never counted as a use (see the rule)
        lost |= mentioned(text, stems) - mentioned(after.get(p, ""), stems)
    if not (added or lost or rules_changed):
        return [], []
    found = sorted(rule_orphan_script(ctx))   # a set underneath: sorted, or the order changes run to run
    made = [f for f in found if rules_changed or f.path in added or Path(f.path).stem.lower() in lost]
    return made, [f for f in found if f not in made]

UNSTAGED = ("log-place", "temp-folder", "library")   # what git ignores, so no commit ever stages it

def unstaged_findings(ctx: Ctx, enforced: set[str]) -> list[Finding]:
    """Logs, temp folders and the library's working folders out of place anywhere on disk. Git ignores them, so the
    commit check never sees them: a commit only warns about them (one may be another session's, mid-run)."""
    return [f for r in UNSTAGED if r in enforced for f in sorted(NEW_SCANS[r](ctx))]

NEW_SCANS = {"area-top": rule_area_top, "log-place": rule_log_place, "temp-folder": rule_temp_folder,
             "library": rule_library, "orphan-script": rule_orphan_script, "dead-pointer": rule_dead_pointer}

def scan(ctx: Ctx, rules: set[str]) -> list[Finding]:
    """Everything these rules find in the tree now. The first four in their old order; then each new rule, by path."""
    found = scan_old(ctx, rules)
    for name in NEW_RULES:
        if name in rules:
            found += sorted(NEW_SCANS[name](ctx))
    return found


def path_reason(ctx: Ctx, p: str, rules: set[str], skill_root_rels: list[str]) -> tuple[str, str] | None:
    """The first rule a path that is about to be added breaks, and why; None if it breaks none."""
    cfg, parts = ctx.cfg, p.split("/")
    if "moved-out" in rules:
        moved = next((m for m in cfg["moved_out"] if p == m or p.startswith(m + "/")), None)
        if moved:
            return "moved-out", cfg["moved_out"][moved]
    if "root" in rules and parts[0] not in cfg["root_allowed"]:
        return "root", "not allowed in the repo root"
    if "path-bug" in rules and any(PATH_BUG.match(x) for x in parts):
        return "path-bug", "'Users...AppData...' folder (a path that lost its backslashes)"
    if "skills" in rules:
        why = in_skill_violation(ctx, p, skill_root_rels)
        if why:
            return "skills", why
    name = parts[-1]
    if "area-top" in rules and len(parts) == 2 and parts[0] in ctx.areas and not name.lower().endswith(".log") \
            and not matches(name, cfg["areas"]["docs_and_config"] + ctx.areas[parts[0]]):
        exts = {e.lower() for e in cfg["scripts"]["ext"]}
        return "area-top", (f"code at the top of {parts[0]}/" if Path(name).suffix.lower() in exts
                            else f"not docs or a listed config file, at the top of {parts[0]}/")
    if "log-place" in rules and name.lower().endswith(".log"):
        return "log-place", "a log: git must not track it"
    if "library" in rules and any(ctx.library_work_dir("/".join(parts[:i + 1]), seg)
                                  for i, seg in enumerate(parts[:-1])):
        return "library", "inside a working folder of the shared library"
    if "temp-folder" in rules and not matches(p, ctx.video) and "skills" not in parts[:-1] \
            and any(ctx.is_temp_name(seg) for seg in parts[:-1]):
        return "temp-folder", "inside a temp folder: git must not track temp output"
    return None


def check_paths(ctx: Ctx, paths: list[str], rules: set[str]) -> list[Finding]:
    """Check repo-relative paths that are about to exist (staged files, or --paths)."""
    root_rels = sorted((ctx.rel(r) for r in skill_roots(ctx)), key=len, reverse=True) if "skills" in rules else []
    found = []
    for p in paths:
        p = p.replace("\\", "/").strip("/")
        if not p:
            continue
        hit = path_reason(ctx, p, rules, root_rels)
        if hit:
            found.append(Finding(p, hit[1], 0.0, hit[0]))
    return found

# ── output ───────────────────────────────────────────────────────────────────────────────────────────────────────────

def report(found: list[Finding], header: str, limit: int = 15) -> str:
    lines = [header]
    for f in found[:limit]:
        lines.append(f"  - {f.path}  ({f.why})")
    if len(found) > limit:
        lines.append(f"  ... and {len(found) - limit} more (run: python scripts/check-file-placement.py)")
    if any(f.rule in OLD_RULES for f in found):
        lines.append(footer)
    lines += [f"{r}: {FIX[r]}" for r in NEW_RULES if any(f.rule == r for f in found)]
    return "\n".join(lines)


def report_only(found: list[Finding]) -> str:
    lines = ["", f"Not enforced yet: {len(found)} item(s), listed only; they never change the exit code "
                 f"(each rule's mode is in {RULES_FILE})."]
    for rule in RULES:
        items = [f for f in found if f.rule == rule]
        if items:
            lines += ["", f"[{rule}] {len(items)}. {FIX[rule]}"]
            lines += [f"  - {f.path}  ({f.why})" for f in items]
    return "\n".join(lines)

# ── entry ────────────────────────────────────────────────────────────────────────────────────────────────────────────

def parse_args(argv: list[str]) -> tuple[Path, Path, list[str]]:
    args = [a.strip() for a in argv]  # a CRLF-checked-out hook passes a trailing CR on --staged
    root, rules_file, rest = None, None, []
    i = 0
    while i < len(args):
        if args[i] in ("--root", "--config"):
            if i + 1 >= len(args):
                raise ValueError(f"{args[i]} needs a value")
            value = Path(args[i + 1]).resolve()
            if args[i] == "--root":
                root = value
            else:
                rules_file = value
            i += 2
        else:
            rest.append(args[i])
            i += 1
    root = root or default_root()
    return root, rules_file or root / RULES_FILE, rest


def stop_hook(root: Path, rules_file: Path) -> int:
    try:
        raw = sys.stdin.read() if not sys.stdin.isatty() else ""
        data = json.loads(raw) if raw.strip() else {}
        if data.get("stop_hook_active"):
            return 0
    except Exception:  # a broken check must never break a session
        return 0
    try:
        cfg = load_rules(rules_file)
    except RulesError as e:
        print(f"FILE PLACEMENT: {e}. The check can't run until that is fixed.", file=sys.stderr)
        return 2
    try:
        ctx = Ctx(root, cfg)
        enforced = {r for r in RULES if cfg["modes"][r] == "enforce"}
        cutoff = time.time() - 24 * 3600
        # dead-pointer and orphan-script are left to the commit check: both judge committed files only, and they would
        # cost ~0.6 s and ~3 s every turn of every session (measured 2026-12-10).
        found = [f for f in scan(ctx, enforced - {"dead-pointer", "orphan-script"}) if f.mtime >= cutoff]
    except Exception:  # a broken check must never break a session
        return 0
    if found:
        print(report(found, f"FILE PLACEMENT: new files were left where they don't belong (rules: {RULES_FILE}):"),
              file=sys.stderr)
        return 2
    return 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # a file name the console can't encode must not crash the check
        if isinstance(stream, io.TextIOWrapper):
            with contextlib.suppress(AttributeError, ValueError):
                stream.reconfigure(errors="replace")
    try:
        root, rules_file, args = parse_args(sys.argv[1:])
    except ValueError as e:
        print(f"file placement: {e}", file=sys.stderr)
        return 2
    if args[:2] == ["--hook", "stop"]:
        return stop_hook(root, rules_file)
    if args and args[0] not in ("--staged", "--paths"):
        print(f"file placement: unknown argument {args[0]!r} (usage: the docstring of scripts/check-file-placement.py)",
              file=sys.stderr)
        return 2
    try:
        cfg = load_rules(rules_file)
    except RulesError as e:
        print(f"FILE PLACEMENT: {e}", file=sys.stderr)
        return 2
    ctx = Ctx(root, cfg)
    enforced = {r for r in RULES if cfg["modes"][r] == "enforce"}
    if args[:1] == ["--staged"]:
        out = ctx.git("diff", "--cached", "--name-only", "--diff-filter=ACR", "-z").stdout
        staged = [p for p in out.split("\0") if p]
        found = check_paths(ctx, staged, enforced)
        if "dead-pointer" in enforced:
            # every file the commit writes, edits included: with only the added ones (the placement rules' list), an
            # edit that named a missing script passed every commit (Phase E to H; found 2026-12-10)
            out = ctx.git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").stdout
            found += staged_dead_pointers(ctx, [p for p in out.split("\0") if p])
        if "orphan-script" in enforced:
            made, older = staged_orphans(ctx)
            found += made
            if older:
                print(report(older, "file placement, a warning (it does not block this commit): these scripts were "
                                    "already orphans before it:"), file=sys.stderr)
        loose = unstaged_findings(ctx, enforced)
        if loose:
            print(report(loose, "file placement, a warning (it does not block this commit): git ignores these, so no "
                                "commit shows them, but they are out of place:"), file=sys.stderr)
        if found:
            print(report(found, f"COMMIT BLOCKED: these files don't belong where they're being added, name a script "
                                f"that doesn't exist, or leave a script nothing uses (rules: {RULES_FILE}):"),
                  file=sys.stderr)
            return 1
        return 0
    if args[:1] == ["--paths"]:
        found = check_paths(ctx, args[1:], enforced)
    else:
        found = scan(ctx, enforced)
    if found:
        print(report(found, f"{len(found)} item(s) out of place:", limit=200))
    else:
        print("file placement: clean")
    if not args:
        listed = {r for r in RULES if cfg["modes"][r] == "report"}
        extra = scan(ctx, listed) if listed else []
        if extra:
            print(report_only(extra))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
