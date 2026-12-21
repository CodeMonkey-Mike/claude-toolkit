"""The rules a path about to be added must keep (the commit check, --staged, and --paths): eight tests, tried in
PATH_RULES's order, and the first one the path breaks is the one reported, with why. Each test takes the run (that
script's Ctx, for its type only), the path, its parts, and the skills/ folders' paths, longest first (only the skills
test reads those), and gives (rule, why) or None. Split out of check_file_placement.py's path_reason (roadmap D3,
order T16, 2026-12-21)."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Callable

from placement_constants import PATH_BUG
from placement_globs import matches
from placement_skills import in_skill_violation

if TYPE_CHECKING:  # the type only: importing the script at run time would load it a second time
    from check_file_placement import Ctx


def moved_out_hit(ctx: Ctx, p: str, parts: list[str], skill_root_rels: list[str]) -> tuple[str, str] | None:
    """Inside a folder that moved to its own repo."""
    cfg = ctx.cfg
    moved = next((m for m in cfg["moved_out"] if p == m or p.startswith(m + "/")), None)
    if moved:
        return "moved-out", cfg["moved_out"][moved]
    return None


def root_hit(ctx: Ctx, p: str, parts: list[str], skill_root_rels: list[str]) -> tuple[str, str] | None:
    """Under a name in the repo root that root_allowed doesn't list."""
    if parts[0] not in ctx.cfg["root_allowed"]:
        return "root", "not allowed in the repo root"
    return None


def path_bug_hit(ctx: Ctx, p: str, parts: list[str], skill_root_rels: list[str]) -> tuple[str, str] | None:
    """A 'Users...AppData...' name anywhere in the path."""
    if any(PATH_BUG.match(x) for x in parts):
        return "path-bug", "'Users...AppData...' folder (a path that lost its backslashes)"
    return None


def skills_hit(ctx: Ctx, p: str, parts: list[str], skill_root_rels: list[str]) -> tuple[str, str] | None:
    """Media, a log or a working folder inside a skills/ folder."""
    why = in_skill_violation(ctx, p, skill_root_rels)
    if why:
        return "skills", why
    return None


def area_top_hit(ctx: Ctx, p: str, parts: list[str], skill_root_rels: list[str]) -> tuple[str, str] | None:
    """At the top of an area, and neither docs, its listed config, nor a log (the log-place rule's)."""
    cfg, name = ctx.cfg, parts[-1]
    if len(parts) == 2 and parts[0] in ctx.areas and not name.lower().endswith(".log") \
            and not matches(name, cfg["areas"]["docs_and_config"] + ctx.areas[parts[0]]):
        exts = {e.lower() for e in cfg["scripts"]["ext"]}
        return "area-top", (f"code at the top of {parts[0]}/" if Path(name).suffix.lower() in exts
                            else f"not docs or a listed config file, at the top of {parts[0]}/")
    return None


def log_place_hit(ctx: Ctx, p: str, parts: list[str], skill_root_rels: list[str]) -> tuple[str, str] | None:
    """A log: git never tracks one."""
    if parts[-1].lower().endswith(".log"):
        return "log-place", "a log: git must not track it"
    return None


def library_hit(ctx: Ctx, p: str, parts: list[str], skill_root_rels: list[str]) -> tuple[str, str] | None:
    """Inside a working folder of the shared library."""
    if any(ctx.library_work_dir("/".join(parts[:i + 1]), seg) for i, seg in enumerate(parts[:-1])):
        return "library", "inside a working folder of the shared library"
    return None


def temp_folder_hit(ctx: Ctx, p: str, parts: list[str], skill_root_rels: list[str]) -> tuple[str, str] | None:
    """Inside a temp-named folder, outside video and skills/ folders."""
    if not matches(p, ctx.video) and "skills" not in parts[:-1] and any(ctx.is_temp_name(seg) for seg in parts[:-1]):
        return "temp-folder", "inside a temp folder: git must not track temp output"
    return None


PATH_RULES: dict[str, Callable[[Ctx, str, list[str], list[str]], tuple[str, str] | None]] = {
    "moved-out": moved_out_hit, "root": root_hit, "path-bug": path_bug_hit, "skills": skills_hit,
    "area-top": area_top_hit, "log-place": log_place_hit, "library": library_hit, "temp-folder": temp_folder_hit}


def path_reason(ctx: Ctx, p: str, rules: set[str], skill_root_rels: list[str]) -> tuple[str, str] | None:
    """The first rule a path that is about to be added breaks, and why; None if it breaks none."""
    parts = p.split("/")
    for rule, hit in PATH_RULES.items():
        if rule in rules:
            found = hit(ctx, p, parts, skill_root_rels)
            if found is not None:
                return found
    return None
