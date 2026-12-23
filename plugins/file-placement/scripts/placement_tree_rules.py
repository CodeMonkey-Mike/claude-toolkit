"""Three of the rules that look at the tree: area-top (the top of an area holds docs and its listed config only),
log-place (a log lives with the run it describes, and git never tracks one) and library (no working folder in the
shared library). Moved out of check_file_placement.py unchanged (roadmap D3, order T16). Each takes that script's
Ctx, the run, for its type only."""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

from placement_findings import Finding
from placement_globs import matches

if TYPE_CHECKING:  # the type only: importing the script at run time would load it a second time
    from check_file_placement import Ctx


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


def rule_library(ctx: Ctx) -> list[Finding]:
    return [Finding(d, "a working folder in the shared library", ctx.mtime(d), "library") for d in ctx.loose[2]]
