"""The one walk the log-place, temp-folder and library rules share (Ctx.loose in check_file_placement.py, which keeps
its result for the run): the log files, temp-named folders and the library's working folders outside the places they
belong. Split out of Ctx.loose (roadmap D3, order T16, 2026-12-21). Each takes that script's Ctx, the run, for its
type only."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from placement_constants import PATH_BUG, SKIP_DIRS
from placement_globs import matches

if TYPE_CHECKING:  # the type only: importing the script at run time would load it a second time
    from check_file_placement import Ctx


def fine_places(ctx: Ctx) -> tuple[list[str], list[str], list[str], list[str]]:
    """The globs of the places where logs and temp folders belong, and of the folders no rule walks: video folders,
    logs.allowed, each area's temp folder and temp.also_allowed, and prune_paths."""
    temp_places = [f"{a}/{ctx.temp_dir(a)}/**" for a in ctx.areas] + ctx.cfg["temp"]["also_allowed"]
    return (ctx.video, ctx.cfg["logs"]["allowed"], temp_places, ctx.skip)


def classify_subfolders(ctx: Ctx, here: str, dirs: list[str],
                        fine: tuple[list[str], ...]) -> tuple[list[str], list[str], list[str]]:
    """One folder's subfolders, each in the walk's order: (those to walk into, temp-named ones, the library's working
    ones). The last two are reported and never entered. Neither reported nor entered: SKIP_DIRS, skills/ folders (the
    skills rule's job), path-bug folders (that rule's), and the fine places. The library's test comes before the temp
    name's."""
    keep: list[str] = []
    temps: list[str] = []
    library: list[str] = []
    for d in dirs:
        rd = f"{here}/{d}" if here else d
        if d in SKIP_DIRS or d == "skills" or PATH_BUG.match(d) or any(matches(rd, g) for g in fine):
            continue
        if ctx.library_work_dir(rd, d):
            library.append(rd)
            continue
        if ctx.is_temp_name(d):
            temps.append(rd)
            continue
        keep.append(d)
    return keep, temps, library


def walk_loose(ctx: Ctx) -> tuple[list[str], list[str], list[str]]:
    """(log files, temp-named folders, the library's working folders) out of place, each in walk order. The root's own
    files are the root rule's."""
    fine = fine_places(ctx)
    logs: list[str] = []
    temps: list[str] = []
    library: list[str] = []
    for dirpath, dirs, files in os.walk(ctx.root):
        here = ctx.rel(dirpath)
        keep, temps_here, library_here = classify_subfolders(ctx, here, dirs, fine)
        temps += temps_here
        library += library_here
        dirs[:] = keep
        if here:
            logs += [f"{here}/{f}" for f in files if f.lower().endswith(".log")]
    return logs, temps, library
