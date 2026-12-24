#!/usr/bin/env python
"""
chatgpt-open-lint.py — flag any script that opens chatgpt.com / the shared chatgpt Chrome
profile OUTSIDE the pool.

Why (Mike, 2026-09-17): every ChatGPT conversation our automation starts must be
registered in chatgpt-image-chats.json at birth (gated title -> counted, rotated, swept).
A script that drives the profile by hand — a one-off probe, a superseded batch script —
creates untitled chats the sweep can never see; 68 piled up in six weeks. The pool's
`chat_pool.launch_profile(p)` (pipeline code) and `chat_pool.probe_session(name)`
(probes/diagnostics) are the ONLY ways to open the profile; this lint is the mechanical
gate behind that rule. It is static (no browser); social-media's cleanup runs it on every
pass.

It scans ONE project folder (2026-12-09: the tools moved from social-media into the
claude-toolkit repo, so the folder is an input now, not "the repo this file is in").

Usage:
  python chatgpt-open-lint.py --root <project folder>            # WARN lines, exit 0
  python chatgpt-open-lint.py --root <project folder> --strict   # exit 1 when anything is flagged
    --root    the folder to scan (default: the current folder)
    --allow   a file, relative to --root, that may open the profile itself (repeatable)
"""
import argparse
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

# The pool, the scripts built on it, and the three tools that open the profile WITHOUT sending a
# prompt (the login setup and two read-only backend-API readers), so they start no conversation.
# All of them sit beside this file. All Python: the JS half of the pool was deleted 2026-11-27.
ALLOW = {
    "chat_pool.py", "chat_delete.py", "gen_images.py",
    "gen_batch.py", "reconcile_chats.py", "delete_chats.py",
    "test_chat_lifecycle.py",
    "setup_chatgpt.py", "list_chats_api.py",
    "probe_first_prompts.py",
}
SKIP_DIRS = {"node_modules", ".git", "archive", "_superseded", "out", "dist", "build"}
EXTS = {".py", ".js", ".mjs", ".ts"}

OPEN_RE = re.compile(
    r"""goto\(\s*['"]https://chatgpt\.com/?['"]"""          # bare fresh-chat open
    r"""|launchPersistentContext\(|launch_persistent_context\(""")  # profile launch
PROFILE_RE = re.compile(r"chatgpt-profile|chatgpt\.com")


def _exempt(f: Path, rel: str, allow: set[str]) -> bool:
    """A file the lint leaves alone: in a skipped folder, allowed on the command line, or the pool's own."""
    if any(part in SKIP_DIRS for part in f.parts):
        return True
    return rel in allow or (f.parent.resolve() == HERE and f.name in ALLOW)


def _openers(text: str) -> list[tuple[int, str]]:
    """The lines of one script that open the profile: (line number, the line cut to 110 characters)."""
    if not PROFILE_RE.search(text):
        return []  # a Playwright script on some OTHER profile is not our business
    return [(n, line.strip()[:110]) for n, line in enumerate(text.splitlines(), 1) if OPEN_RE.search(line)]


def _scan(root: Path, allow: set[str]) -> list[tuple[str, int, str]]:
    """Every opener below `root`: (file, line number, the line). A file that can't be read is skipped."""
    hits: list[tuple[str, int, str]] = []
    for f in root.rglob("*"):
        if f.suffix not in EXTS or not f.is_file():
            continue
        rel = f.relative_to(root).as_posix()
        if _exempt(f, rel, allow):
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        hits.extend((rel, n, line) for n, line in _openers(text))
    return hits


def main():
    ap = argparse.ArgumentParser(description="Flag chatgpt.com / chatgpt-profile openers "
                                             "outside the chat pool.")
    ap.add_argument("--root", default=".", help="the project folder to scan (default: .)")
    ap.add_argument("--allow", action="append", default=[],
                    help="a file relative to --root that may open the profile (repeatable)")
    ap.add_argument("--strict", action="store_true", help="exit 1 when anything is flagged")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    allow = {a.replace("\\", "/") for a in args.allow}
    hits = _scan(root, allow)
    if not hits:
        print("  ok — no chatgpt.com / chatgpt-profile opener outside the pool")
        return 0
    print(f"  WARN {len(hits)} opener(s) outside the pool (must use chat_pool.launch_profile "
          "or chat_pool.probe_session; delete or archive one-off probes):")
    for rel, n, line in hits:
        print(f"    {rel}:{n}  {line}")
    return 1 if args.strict else 0


if __name__ == "__main__":
    sys.exit(main())
