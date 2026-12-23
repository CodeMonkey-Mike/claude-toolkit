"""The temp-folder rule: throwaway output goes in its area's one temp folder, which git ignores. A folder is out of place
for up to three reasons, found in this order: a temp-named folder outside its area's temp folder (from the shared
walk, Ctx.loose), an area's temp folder git doesn't ignore (one git call), and a temp folder git tracks files in.
rule_temp_folder reports each folder once, its reasons joined in the order they were found, the folders in the order
their first reason was. Split out of check_file_placement.py (roadmap D3, order T16, 2026-12-21). Each takes that
script's Ctx, the run, for its type only."""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

from placement_findings import Finding
from placement_globs import matches

if TYPE_CHECKING:  # the type only: importing the script at run time would load it a second time
    from check_file_placement import Ctx


def temps_out_of_place(ctx: Ctx) -> list[tuple[str, str]]:
    """(folder, why) for each temp-named folder outside its area's temp folder, in walk order."""
    found: list[tuple[str, str]] = []
    temps = ctx.loose[1]
    for d in temps:
        area = d.split("/", 1)[0]
        where = f"{area}/{ctx.temp_dir(area)}/" if area in ctx.areas else "its area's temp folder"
        found.append((d, f"a temp folder outside {where}"))
    return found


def temp_folders_not_ignored(ctx: Ctx) -> list[tuple[str, str]]:
    """(folder, why) for each area's temp folder that is there and that git doesn't ignore, in the areas' order."""
    tmps = [t for t in (f"{a}/{ctx.temp_dir(a)}" for a in ctx.areas) if (ctx.root / t).is_dir()]
    ignored = ctx.ignored_all([f"{t}/probe" for t in tmps])
    return [(t, "git doesn't ignore it") for t in tmps if f"{t}/probe" not in ignored]


def temp_folders_tracked(ctx: Ctx) -> list[tuple[str, str]]:
    """(folder, why) for each temp folder git tracks files in, counted by the outermost temp-named folder of each
    tracked file outside video and skills/ folders, in the order git lists them."""
    tracked_in: dict[str, int] = defaultdict(int)
    for p in ctx.tracked:
        parts = p.split("/")
        if matches(p, ctx.video) or "skills" in parts[:-1]:
            continue
        for i, seg in enumerate(parts[:-1]):
            if ctx.is_temp_name(seg):
                tracked_in["/".join(parts[:i + 1])] += 1
                break
    return [(folder, f"git tracks {n} file{'' if n == 1 else 's'} in it") for folder, n in tracked_in.items()]


TEMP_REASONS = (temps_out_of_place, temp_folders_not_ignored, temp_folders_tracked)   # in the order they are found


def rule_temp_folder(ctx: Ctx) -> list[Finding]:
    reasons: dict[str, list[str]] = defaultdict(list)
    for find in TEMP_REASONS:
        for folder, why in find(ctx):
            reasons[folder].append(why)
    return [Finding(p, "; ".join(r), ctx.mtime(p), "temp-folder") for p, r in reasons.items()]
