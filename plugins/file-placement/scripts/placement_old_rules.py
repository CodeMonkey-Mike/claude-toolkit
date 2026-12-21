"""The first four rules over the tree (moved-out, root, path-bug, skills): one function a rule, each finding what breaks
it in walk order, and scan_old, which runs those asked for in OLD_SCANS's order. Their logic is unchanged since
social-media; their lists are in the rules file. Split out of check_file_placement.py's scan_old (roadmap D3, order
T16, 2026-12-21). Each takes that script's Ctx, the run, for its type only."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from placement_constants import PATH_BUG, PRUNE, SKIP_DIRS
from placement_findings import Finding
from placement_globs import matches
from placement_skills import depth_of, in_skill_violation, skill_roots

if TYPE_CHECKING:  # the type only: importing the script at run time would load it a second time
    from check_file_placement import Ctx


def scan_moved_out(ctx: Ctx) -> list[Finding]:
    """Each folder that moved to its own repo and is here again, in the rules file's order."""
    root, cfg, found = ctx.root, ctx.cfg, []
    for moved, why in cfg["moved_out"].items():
        p = root / moved
        if p.exists():                   # the newest time anywhere inside, so a deep new file counts as new
            newest = max([p.stat().st_mtime] + [Path(d).stat().st_mtime for d, _, _ in os.walk(p)])
            found.append(Finding(moved, why, newest, "moved-out"))
    return found


def scan_root(ctx: Ctx) -> list[Finding]:
    """Each item in the repo root that root_allowed doesn't list."""
    root, cfg, found = ctx.root, ctx.cfg, []
    for entry in root.iterdir():
        if entry.name not in cfg["root_allowed"]:
            found.append(Finding(entry.name, "not allowed in the repo root", entry.stat().st_mtime, "root"))
    return found


def scan_path_bug(ctx: Ctx) -> list[Finding]:
    """Each 'Users...AppData...' folder, six folders deep at most, outside PRUNE and prune_paths; one found is not
    entered."""
    root, found = ctx.root, []
    for dirpath, dirs, _ in os.walk(root):
        dirs[:] = [d for d in dirs if d not in PRUNE and not matches(ctx.rel(os.path.join(dirpath, d)), ctx.skip)] \
            if depth_of(ctx, dirpath) < 6 else []
        for d in list(dirs):
            if PATH_BUG.match(d):
                p = Path(dirpath) / d
                found.append(Finding(ctx.rel(p), "'Users...AppData...' folder (a path that lost its backslashes)",
                                     p.stat().st_mtime, "path-bug"))
                dirs.remove(d)
    return found


def skill_work_dirs(ctx: Ctx, dirpath: str, dirs: list[str], work_dirs: list[str],
                    allow: list[str]) -> list[Finding]:
    """The working folders (skills.work_dirs) among one folder's subfolders inside a skills/ folder, unless
    skills.allow lists them."""
    found = []
    for d in dirs:
        p = Path(dirpath) / d
        if d in work_dirs and not matches(ctx.rel(p) + "/x", allow):
            found.append(Finding(ctx.rel(p), "working folder inside a skill folder", p.stat().st_mtime, "skills"))
    return found


def skill_files(ctx: Ctx, dirpath: str, files: list[str], root_rels: list[str]) -> list[Finding]:
    """The media and log files among one folder's files inside a skills/ folder."""
    found = []
    for f in files:
        p = Path(dirpath) / f
        why = in_skill_violation(ctx, ctx.rel(p), root_rels)
        if why:
            found.append(Finding(ctx.rel(p), why, p.stat().st_mtime, "skills"))
    return found


def scan_skills(ctx: Ctx) -> list[Finding]:
    """Working folders, media and logs inside each skills/ folder, in walk order: in each folder, its working folders
    (never entered), then its files. The skills/ folders are found once, before the first is walked."""
    sk = ctx.cfg["skills"]
    roots = skill_roots(ctx)
    root_rels = sorted((ctx.rel(r) for r in roots), key=len, reverse=True)
    found: list[Finding] = []
    for sr in roots:
        for dirpath, dirs, files in os.walk(sr):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not PATH_BUG.match(d)]
            found += skill_work_dirs(ctx, dirpath, dirs, sk["work_dirs"], sk["allow"])
            dirs[:] = [d for d in dirs if d not in sk["work_dirs"]]
            found += skill_files(ctx, dirpath, files, root_rels)
    return found


# the order their findings come out in (not OLD_RULES's)
OLD_SCANS: dict[str, Callable[[Ctx], list[Finding]]] = {
    "moved-out": scan_moved_out, "root": scan_root, "path-bug": scan_path_bug, "skills": scan_skills}


def scan_old(ctx: Ctx, rules: set[str]) -> list[Finding]:
    """The first four rules that are in rules, in OLD_SCANS's order: each one's findings in walk order."""
    found: list[Finding] = []
    for rule, scan_rule in OLD_SCANS.items():
        if rule in rules:
            found += scan_rule(ctx)
    return found
