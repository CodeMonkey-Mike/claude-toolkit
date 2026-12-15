"""onto_places.py: do a term's lives_in files exist, and are its pages routes? For the ontology plugin (roadmap K23).

Files: a path from the repo's root, with / or \\ between folders. It must stay inside the root (no absolute path, no
`..` that climbs out), and each part must match the name on disk in its exact letter case: Windows would open
`Src/Wallet.ts` for `src/wallet.ts`, and the other machines the repo runs on would not.

Pages: Next.js App Router routes, each a folder under src/app/ that holds page.tsx, page.ts, page.jsx or page.js. "/"
is src/app/page.tsx. In the URL:
- a (group) folder and an @slot folder add nothing;
- a _private folder, and everything under it, is not a route; nor is an intercepting folder, (.)x, (..)x or (...)x;
- [slug] is one segment, [...slug] one or more, [[...slug]] none or more. A page may name the pattern itself
  (/blog/[slug]) or a concrete path that fits it (/blog/hello).
An API route (route.ts) is not a page.
"""
from __future__ import annotations

import os
import posixpath
import re
from pathlib import Path

PAGE_FILES = {"page.tsx", "page.ts", "page.jsx", "page.js"}
SEGMENT = r"[^/\[\]]+"   # one concrete segment: a page that names a [pattern] must name it as the folder does


def file_problem(root: Path, rel: str) -> str | None:
    """Why the file isn't there, or None when it is (a file, inside the root, in its exact letter case)."""
    path = rel.replace("\\", "/")
    if path.startswith("/") or re.match(r"[A-Za-z]:", path):
        return f"names the file {rel} by an absolute path; give it from the repo's root"
    clean = posixpath.normpath(path)
    if clean == ".." or clean.startswith("../"):
        return f"names the file {rel}, which is outside the repo"
    here = root
    for part in clean.split("/"):
        try:
            names = os.listdir(here)
        except OSError:
            return f"names the file {rel}, which doesn't exist"
        if part not in names:
            other = next((n for n in names if n.lower() == part.lower()), None)
            if other is not None:
                return f"names the file {rel}, which doesn't exist: on disk it is {other}, in another letter case"
            return f"names the file {rel}, which doesn't exist"
        here = here / part
    if not here.is_file():
        return f"names the file {rel}, which is a folder"
    return None


def skipped(folder: str) -> bool:
    """A folder that is no route, nor anything under it: _private, and the intercepting (.)x, (..)x, (...)x."""
    return folder.startswith("_") or re.match(r"\((?:\.{1,3}|\.\.\)\(\.\.)\)", folder) is not None


def in_url(folder: str) -> bool:
    """A (group) or an @slot folder adds no segment to the URL."""
    return not (folder.startswith("(") and folder.endswith(")")) and not folder.startswith("@")


def segment_pattern(folder: str) -> str:
    """The regular expression one folder matches in a page path, with the / before it."""
    escaped = re.escape(folder)
    if re.fullmatch(r"\[\[\.\.\.[^\[\]]+\]\]", folder):
        return rf"(?:/{escaped}|(?:/{SEGMENT})*)"
    if re.fullmatch(r"\[\.\.\.[^\[\]]+\]", folder):
        return rf"/(?:{escaped}|{SEGMENT}(?:/{SEGMENT})*)"
    if re.fullmatch(r"\[[^\[\]]+\]", folder):
        return rf"/(?:{escaped}|{SEGMENT})"
    return "/" + escaped


def routes(root: Path) -> list[re.Pattern[str]]:
    """One pattern per page under src/app/, matched against a page path without its trailing /."""
    app = root / "src" / "app"
    found: list[re.Pattern[str]] = []
    for here, folders, files in os.walk(app):
        folders[:] = sorted(f for f in folders if not skipped(f))
        if not PAGE_FILES & set(files):
            continue
        parts = Path(here).relative_to(app).parts
        found.append(re.compile("".join(segment_pattern(p) for p in parts if in_url(p)) + r"\Z"))
    return found


def page_problem(known: list[re.Pattern[str]], page: str) -> str | None:
    """Why the page isn't a route, or None when one of the routes fits it."""
    if not page.startswith("/"):
        return f"names the page {page}, which should start with /"
    path = page.rstrip("/")
    if any(route.match(path) for route in known):
        return None
    return f"names the page {page}, which is not a route under src/app/ (no page.tsx, .ts, .jsx or .js fits it)"
