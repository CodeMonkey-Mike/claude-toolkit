"""The orphan-script rule: every script outside a video's folder is used (imported, called, or named by a doc, agent or
config), or listed as an entry point. rule_orphan_script judges the whole repo; staged_orphans is the commit check's
part, which runs it only when a commit can make an orphan, and head_texts reads what HEAD holds of the files a commit
changes. Split out of check_file_placement.py (roadmap D3, order T16, 2026-12-21). Each takes that script's Ctx, the
run, for its type only."""

from __future__ import annotations

import os
import subprocess
from collections import defaultdict
from pathlib import Path
from typing import TYPE_CHECKING

from placement_constants import BINARY_EXT, CODE_EXT, RULES_FILE, TOKEN
from placement_findings import Finding
from placement_globs import matches
from placement_mentions import mentioned

if TYPE_CHECKING:  # the type only: importing the script at run time would load it a second time
    from check_file_placement import Ctx


def named_by(src: str, text: str, by_stem: dict[str, set[str]], dotted: list[str]) -> set[str]:
    """The scripts one file's text names, other than itself: by a word that is a script's stem, or by a dotted stem
    found anywhere in it."""
    text = text.lower()
    hits: set[str] = set()
    for tok in set(TOKEN.findall(text)) & by_stem.keys():
        hits |= by_stem[tok]
    for stem in dotted:
        if stem in text:
            hits |= by_stem[stem]
    hits.discard(src)
    return hits


def sources_that_count(texts: dict[str, str], judged: set[str], video: list[str]) -> list[str]:
    """The files whose mentions make a script used from the start, in the texts' order: every one that isn't itself
    being judged, except a video folder's files that aren't code."""
    return [s for s in texts if s not in judged
            and not (matches(s, video) and os.path.splitext(s)[1].lower() not in CODE_EXT)]


def used_scripts(texts: dict[str, str], judged: set[str], by_stem: dict[str, set[str]], dotted: list[str],
                 entry_points: list[str], video: list[str]) -> set[str]:
    """The judged scripts something uses: the entry points, and every script a file that counts names, or a script
    found used names, followed to the end."""
    # Used = named by anything that isn't itself being judged (a doc, an agent, a config, a test, a video folder's
    # one-off script) or by a script already found used; an entry point is used by definition. What's left is the
    # orphans, including scripts that only other orphans name. Inside a video folder only code counts: its notes and
    # QA reports are a record of what happened ("followed the pattern in <name>.py"), not a use. (Examples in this
    # file are placeholders on purpose: a real script name here would count as a use and hide a real orphan.)
    used = {p for p in judged if matches(p, entry_points)}
    todo = sources_that_count(texts, judged, video) + sorted(used)
    seen: set[str] = set()
    while todo:
        src = todo.pop()
        if src in seen or src not in texts:
            continue
        seen.add(src)
        for s in named_by(src, texts[src], by_stem, dotted):
            if s in judged and s not in used:
                used.add(s)
                todo.append(s)
    return used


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
    used = used_scripts(texts, judged, by_stem, dotted, sc["entry_points"], ctx.video)
    return [Finding(p, "nothing uses it", ctx.mtime(p), "orphan-script") for p in judged - used]


def cat_file_texts(want: list[str], data: bytes, max_text_bytes: int) -> dict[str, str]:
    """`git cat-file --batch`'s answer, walked in the order the files were asked for: the text of each blob that is no
    bigger than max_text_bytes and has no NUL in its first 8,192 bytes. The answer ends where a newline is missing."""
    out, i = {}, 0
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
            if head[1] == b"blob" and size <= max_text_bytes and b"\0" not in blob[:8192]:
                out[p] = blob.decode("utf-8", errors="replace")
        # else "<name> missing": nothing follows
    return out


def head_texts(ctx: Ctx, paths: list[str]) -> dict[str, str]:
    """HEAD's version of each of these files that the text rules read (the same test as Ctx.texts_of), in one git
    call."""
    sc = ctx.cfg["scripts"]
    want = [p for p in paths if os.path.splitext(p)[1].lower() not in BINARY_EXT and not matches(p, sc["history"])]
    if not want:
        return {}
    r = subprocess.run(["git", "cat-file", "--batch"], cwd=ctx.root, capture_output=True,
                       input="".join(f"HEAD:{p}\n" for p in want).encode("utf-8"))
    return cat_file_texts(want, r.stdout, sc["max_text_bytes"])


def scripts_added(changed: list[str], tracked: set[str], in_head: set[str], exts: set[str]) -> set[str]:
    """The scripts a commit adds: changed, staged, and not in HEAD."""
    return {p for p in changed if p in tracked and p not in in_head and os.path.splitext(p)[1].lower() in exts}


def texts_before_and_after(ctx: Ctx, changed: list[str], in_head: set[str],
                           tracked: set[str]) -> tuple[dict[str, str], dict[str, str]]:
    """The changed files' texts as HEAD holds them (one git call), then as the commit leaves them (from the disk, or
    from the run's texts if a rule read them already)."""
    before = head_texts(ctx, [p for p in changed if p in in_head])
    after = ctx.texts_of([p for p in changed if p in tracked])
    return before, after


def mentions_lost(before: dict[str, str], after: dict[str, str], stems: set[str], video: list[str]) -> set[str]:
    """The script names (stems) a changed file named in HEAD and names no more."""
    lost: set[str] = set()
    for p, text in before.items():
        if matches(p, video) and os.path.splitext(p)[1].lower() not in CODE_EXT:
            continue                                   # a video folder's notes never counted as a use (see the rule)
        lost |= mentioned(text, stems) - mentioned(after.get(p, ""), stems)
    return lost


def orphans_made(found: list[Finding], added: set[str], lost: set[str],
                 rules_changed: bool) -> tuple[list[Finding], list[Finding]]:
    """The orphans, in two lists: those the commit makes (all of them when it changes the rules; else a script it adds,
    or one whose name it takes away), then the rest, from before it."""
    made = [f for f in found if rules_changed or f.path in added or Path(f.path).stem.lower() in lost]
    return made, [f for f in found if f not in made]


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
    added = scripts_added(changed, tracked, in_head, exts)
    rules_changed = RULES_FILE in changed
    stems = {Path(p).stem.lower() for p in tracked if os.path.splitext(p)[1].lower() in exts}
    before, after = texts_before_and_after(ctx, changed, in_head, tracked)
    lost = mentions_lost(before, after, stems, ctx.video)
    if not (added or lost or rules_changed):
        return [], []
    found = sorted(rule_orphan_script(ctx))   # a set underneath: sorted, or the order changes run to run
    return orphans_made(found, added, lost, rules_changed)
