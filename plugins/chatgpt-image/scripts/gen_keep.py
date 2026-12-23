# gen_keep.py — keeping a render gen_images' Generator.gen_one found (what was its `finish`): fetch it,
# refuse it when it equals a reference file or a sibling PNG, else write it. Fetching, reading the files
# and deciding are separate functions. Moved out of gen_images.py (roadmap D3, order T16).

from __future__ import annotations
from pathlib import Path
from typing import TYPE_CHECKING
import project_folders
from gen_page import ref_list
if TYPE_CHECKING:  # types only: nothing here runs, so importing this module needs no Playwright
    from collections.abc import Callable
    from playwright.sync_api import Page
    from gen_images import Item


def keep_render(page: Page, src: str, item: Item, out_path: Path, outdir: Callable[[], Path]) -> bool:
    """Fetch the render at `src` and write it to `out_path`, unless it is missing or under 5000 bytes, or
    equals a reference file (said: still waiting) or a PNG in the folder `outdir()` gives (said: FAIL). The
    item's "ref" and the folder are read where they always were: after the fetch, and after the references."""
    buf = fetch_render(page, src)
    if not buf or len(buf) < 5000:
        return False
    # Never accept our own uploaded reference as the output: identical bytes
    # prove a mis-capture (a model cannot reproduce an input byte-for-byte).
    # ...and not ANY reference this pipeline ever uploads: a sibling item's exemplar
    # was captured as a "render" on kaspa (2026-09-10, md5 == version4/slide.png).
    rp = same_bytes(reference_files(ref_list(item.get("ref"))), buf)
    if rp is not None:
        print(f"   REJECT: captured a reference file ({rp.name}), not a render "
              f"({item['slug']}) - still waiting")
        return False
    sib = duplicate_png(outdir(), buf)
    if sib is not None:
        print(f"FAIL (dup of {sib.name}) {item['slug']}")
        return False
    out_path.write_bytes(buf)
    print(f"OK {item['slug']} ({len(buf) // 1024} KB)")
    return True


def fetch_render(page: Page, src: str) -> bytes | None:
    """The render's bytes: up to four fetches while they come back missing or under 5000 bytes. Each failed
    try is said and waited 4 s on, the fourth too; a failed try keeps what an earlier one got."""
    buf = None
    # The render's download URL is intermittently not fetchable on the first try
    # (2026-10-05, batch grapes: 3 renders "found via the backend API" then silently
    # dropped, each costing a re-sent duplicate generation). Retry the fetch briefly.
    for _attempt in range(4):
        try:
            r = page.request.get(src)
            if r.ok:
                buf = r.body()
        except Exception:
            pass
        if buf and len(buf) >= 5000:
            break
        print(f"   fetch of the render failed (attempt {_attempt + 1}/4) - retrying")
        page.wait_for_timeout(4000)
    return buf


def reference_files(refs: list[str]) -> list[Path]:
    """The files a render may not equal: the item's own references, then every image under each of the
    project's reference folders that is a folder (subfolders included)."""
    ref_paths = [Path(r) for r in refs]
    for d in project_folders.folders("reference_dirs"):    # subfolders included
        if d.is_dir():
            ref_paths += [f for f in d.rglob("*") if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")]
    return ref_paths


def same_bytes(paths: list[Path], buf: bytes) -> Path | None:
    """The first of `paths` that holds exactly `buf`. A file that is missing or of another size is never read."""
    for rp in paths:
        if not rp.exists() or rp.stat().st_size != len(buf):
            continue
        if rp.read_bytes() == buf:
            return rp
    return None


def duplicate_png(folder: Path, buf: bytes) -> Path | None:
    """The first PNG in `folder` that holds exactly `buf` (each one is read, in the folder's order)."""
    for sib in folder.glob("*.png"):
        sb = sib.read_bytes()
        if len(sb) == len(buf) and sb == buf:
            return sib
    return None
