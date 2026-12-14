"""checkouts.py: every checkout of the repo a hook call is in, for blast_radius.py (roadmap K3, order T9, 2026-12-13).

    checkouts(root) -> the call's own root first, then the repo's main checkout and each of its worktrees

Found with no git call, from what git writes on disk:
- a worktree's `.git` is a file, `gitdir: <main>/.git/worktrees/<name>` (the path may be relative to the worktree). Only
  a gitdir whose parent folder is named `worktrees` counts, so a submodule's `.git` file (`gitdir: ../.git/modules/x`)
  doesn't lead anywhere;
- the main checkout's `.git` is a folder, and each `.git/worktrees/<name>/gitdir` names `<worktree>/.git`.
A bare repo's worktrees count; the bare repo has no checkout of its own. Anything unreadable (`gitdir: elsewhere`, a
missing folder, a stale entry whose worktree is gone) is skipped in silence: the hook never fails on it. A root that
isn't on disk has only itself.
"""
from __future__ import annotations

import os
from pathlib import Path

GITDIR = "gitdir:"


def checkouts(root: str) -> list[str]:
    found = [root]
    common = common_dir(Path(root))
    if common is None:
        return found
    if common.name.lower() == ".git":
        found.append(str(common.parent))
    try:
        entries = sorted((common / "worktrees").iterdir())
    except OSError:
        entries = []
    for entry in entries:
        tree = worktree_of(entry / "gitdir")
        if tree is not None:
            found.append(tree)
    return list(dict.fromkeys(found))


def common_dir(root: Path) -> Path | None:
    """The git folder the main checkout and every worktree share, or None."""
    dot = root / ".git"
    try:
        if dot.is_dir():
            return dot
        text = dot.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    if not text.startswith(GITDIR):
        return None
    gitdir = Path(os.path.normpath(os.path.join(root, text[len(GITDIR):].strip())))
    return gitdir.parent.parent if gitdir.parent.name.lower() == "worktrees" else None


def worktree_of(gitdir_file: Path) -> str | None:
    """The worktree a `.git/worktrees/<name>/gitdir` file names, when its `.git` is still there."""
    try:
        text = gitdir_file.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    if not text:
        return None
    dot = Path(os.path.normpath(os.path.join(gitdir_file.parent, text)))
    return str(dot.parent) if dot.name.lower() == ".git" and dot.exists() else None
