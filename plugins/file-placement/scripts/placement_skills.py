"""The skills rule's pieces: how deep a folder is (the path-bug walk asks too), where the skills/ folders are, and why
a path inside one is out of place. Moved out of check_file_placement.py unchanged (roadmap D3, order T16). Each takes
that script's Ctx, the run, for its type only."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

from placement_constants import PRUNE
from placement_globs import matches

if TYPE_CHECKING:  # the type only: importing the script at run time would load it a second time
    from check_file_placement import Ctx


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
