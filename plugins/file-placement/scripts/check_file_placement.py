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

import contextlib
import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Iterable, cast

sys.path.insert(0, str(Path(__file__).resolve().parent))  # finds its modules beside it, under python -I too
from placement_args import parse_args  # noqa: E402
from placement_constants import (BINARY_EXT, GIT_REPO_ENV, NEW_RULES, OLD_RULES, RULES, RULES_FILE,  # noqa: E402
                                 UNSTAGED)
from placement_findings import FIX, Finding  # noqa: E402
from placement_globs import matches  # noqa: E402
from placement_loose import walk_loose  # noqa: E402
from placement_old_rules import scan_old  # noqa: E402
from placement_orphans import rule_orphan_script, staged_orphans  # noqa: E402
from placement_path_rules import path_reason  # noqa: E402
from placement_pointers import rule_dead_pointer, staged_dead_pointers  # noqa: E402
from placement_report import report_only  # noqa: E402
from placement_rules_file import (checked_fix, checked_modes, checked_setting, fill_and_check_settings,  # noqa: E402
                                  is_object, needed_settings, read_rules)
from placement_shape import Rules, RulesError  # noqa: E402
from placement_skills import skill_roots  # noqa: E402
from placement_temp_folder import rule_temp_folder  # noqa: E402
from placement_tree_rules import rule_area_top, rule_library, rule_log_place  # noqa: E402


footer = (  # under the first four rules' findings; a repo replaces it with its rules file's "fix_footer"
    "Move each into the folder it belongs to. A 'Users...AppData...' folder is a Windows path that lost its\n"
    "backslashes: fix the command that made it, then delete the copy. If an item isn't yours (another session is\n"
    "mid-run), say so instead of moving it. Something that truly belongs where it is goes on an allowlist in\n"
    ".claude/file-placement.json."
)

# ── the rules file ───────────────────────────────────────────────────────────────────────────────────────────────────

DEFAULTS: dict[tuple[str, ...], str | int] = {
    ("temp", "folder"): "tmp", ("scripts", "max_text_bytes"): 2_000_000, ("fix_footer",): footer}


def load_rules(path: Path) -> Rules:
    """The rules file, checked: every rule has a mode; every setting a rule that is on reads is there, with the right
    type; a setting only rules that are off read may be left out (it gets an empty default). The file's "fix" section
    replaces those rules' fix messages."""
    read = read_rules(path)
    cfg: dict[str, object] = read if is_object(read) else {}      # any other JSON gives no modes: checked_modes says so
    modes = checked_modes(cfg.get("modes"), path)
    fill_and_check_settings(cfg, needed_settings(modes), DEFAULTS, path)
    FIX.update(checked_fix(checked_setting(cfg["fix"], ("fix",), dict, path), path))
    global footer
    footer = checked_setting(cfg["fix_footer"], ("fix_footer",), str, path)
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
            self._loose = walk_loose(self)
        return self._loose

# ── the five new rules ───────────────────────────────────────────────────────────────────────────────────────────────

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

# ── entry ────────────────────────────────────────────────────────────────────────────────────────────────────────────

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


def staged_findings(ctx: Ctx, enforced: set[str]) -> tuple[list[Finding], list[Finding]]:
    """The commit check's findings, from what git has staged: (what blocks the commit, the orphans from before it)."""
    out = ctx.git("diff", "--cached", "--name-only", "--diff-filter=ACR", "-z").stdout
    staged = [p for p in out.split("\0") if p]
    found = check_paths(ctx, staged, enforced)
    if "dead-pointer" in enforced:
        # every file the commit writes, edits included: with only the added ones (the placement rules' list), an
        # edit that named a missing script passed every commit (Phase E to H; found 2026-12-10)
        out = ctx.git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").stdout
        found += staged_dead_pointers(ctx, [p for p in out.split("\0") if p])
    older: list[Finding] = []
    if "orphan-script" in enforced:
        made, older = staged_orphans(ctx)
        found += made
    return found, older


def run_staged(ctx: Ctx, args: list[str], enforced: set[str]) -> int:
    """--staged, the commit check: its two warnings, then what blocks the commit, on stderr; 1 if anything blocks."""
    found, older = staged_findings(ctx, enforced)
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


def print_found(found: list[Finding]) -> None:
    """What --paths or the full scan found, on stdout, or that all is clean."""
    if found:
        print(report(found, f"{len(found)} item(s) out of place:", limit=200))
    else:
        print("file placement: clean")


def run_paths(ctx: Ctx, args: list[str], enforced: set[str]) -> int:
    """--paths a b: these repo-relative paths, as if they were being added; 1 if one is out of place."""
    found = check_paths(ctx, args[1:], enforced)
    print_found(found)
    return 1 if found else 0


def run_full_scan(ctx: Ctx, args: list[str], enforced: set[str]) -> int:
    """No argument: the enforced rules over the tree, then the report-only rules' findings, listed; 1 if an enforced
    rule found anything."""
    found = scan(ctx, enforced)
    print_found(found)
    listed = {r for r in RULES if ctx.cfg["modes"][r] == "report"}
    extra = scan(ctx, listed) if listed else []
    if extra:
        print(report_only(extra))
    return 1 if found else 0


MODE_RUNS = {"--staged": run_staged, "--paths": run_paths}   # a first argument; none is the full scan


def replace_what_the_console_cannot_encode() -> None:
    for stream in (sys.stdout, sys.stderr):  # a file name the console can't encode must not crash the check
        if isinstance(stream, io.TextIOWrapper):
            with contextlib.suppress(AttributeError, ValueError):
                stream.reconfigure(errors="replace")


def main() -> int:
    replace_what_the_console_cannot_encode()
    try:
        root, rules_file, args = parse_args(sys.argv[1:])
    except ValueError as e:
        print(f"file placement: {e}", file=sys.stderr)
        return 2
    if args[:2] == ["--hook", "stop"]:
        return stop_hook(root, rules_file)
    if args and args[0] not in MODE_RUNS:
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
    run = MODE_RUNS[args[0]] if args else run_full_scan
    return run(ctx, args, enforced)


if __name__ == "__main__":
    sys.exit(main())
