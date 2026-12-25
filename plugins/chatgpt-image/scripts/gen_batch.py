# gen_batch.py — CANONICAL builder-facing ChatGPT batch image generator (Python port
# of gen-batch-freshchat.js + generate-broll-reload.js, 2026-08-11; both JS twins were
# deleted 2026-11-27). This closes the last still-JS execution path in the livestream
# lanes — the Phase 7 builder b-roll pipeline.
#
# It is a thin routing/semantics wrapper over gen_images.Generator, which already
# carries every piece of blessed capture hardening (reload-after-80s, stable
# estuary file_id keying, ref-upload-before-baseline + post-send re-baseline,
# estuary preference over oaiusercontent, ref-byte + sibling-dup rejection, modal
# dismissal, draft-guard via fresh composer state, pool registration + retired-chat
# sweep). Nothing capture-related is reimplemented here.
#
# The two JS behaviors it unifies:
#   FRESH-CHAT batches (gen-batch-freshchat.js): --fresh opens a brand-new chat for
#     the whole list (one-off batches: a project's b-roll, persona images), registers
#     it in the shared registry after the first success (API-confirmed id, gated
#     rename), tied to --chat-batch/--batch for cleanup.
#   POOL b-roll (generate-broll-reload.js): default for --prefix broll without
#     --fresh — reuses the active "broll" pool chat until cap, then rotates, exactly
#     like Lane 3's queue images. --chat-url pins a specific /c/ chat instead.
#
# Item schemas (both accepted, mixed lists fine):
#   { "image_id": "ab12cd34", "slug": "my-slug", "prompt": "...",
#     "ref": "C:\\...png" | ["...", ...] }            (freshchat shape)
#   { "file": "..\\shorts\\<b>\\render-assets\\broll-x.png", "prompt": "..." }
#     (broll-reload shape; `file` resolves like the JS did — absolute wins, else
#      relative to the project's "shared_assets" folder (social-media:
#      video-creation/assets) so legacy ..\shorts\ lists still land in the batch's
#      own render-assets/; a project with no shared_assets: the current folder)
#
# Output routing (track-aware, Mike 2026-06-18 / 2026-06-25). The folders are the
# CALLING project's, named in its .claude/chatgpt-image.json (project_folders.py):
#   --outdir <abs>      LONGFORM/PERSONA: the project's OWN render-assets/ folder.
#   --batch <id>        SHORTS: "batch_render_assets" (social-media:
#                       video-creation/shorts/<id>/render-assets/).
#   (neither)           "images_base"/<x|yt|ig> per --prefix (social-media:
#                       schedule-tweets/images/).
#   b-roll may NEVER resolve under the shared assets tree ("shared_assets"); that
#   misroute is refused up front, same as the JS guard.
#
# Machine lines (graph-ready, same contract as gen_images.py):
#   IMG OK/SKIP/FAIL ... · PROGRESS n% · GEN DONE ok=N skip=N fail=N   exit 1 on fail
#
# ⚠ Callers that can overlap another ChatGPT run MUST hold the `chatgpt` stage lock
#   (social-media: video-creation/shorts/_tooling/stage_lock.py) around the run,
#   exactly as the remotion-shorts-build skill documents. The lock stays at the caller.

from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # types only: nothing here runs, so importing this module stays as it was
    from chat_pool import RegPath
    from gen_images import Item

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen_images  # noqa: E402
from gen_images import Generator, goto_chat  # noqa: E402
import project_folders  # noqa: E402

if isinstance(sys.stdout, io.TextIOWrapper) and isinstance(sys.stderr, io.TextIOWrapper):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def _slug_from_file(p: Path) -> str:
    return p.stem


def normalize_items(raw: list[Item], outdir: Path, prefix: str) -> list[Item]:
    """Fold both item schemas into the freshchat shape + an explicit absolute out
    path (`_out`), so the Generator's gates (skip-exists, ref rejection, sibling
    byte-dup) all run against the real destination."""
    items: list[Item] = []
    shared = project_folders.folder("shared_assets") or Path.cwd()
    for i, it in enumerate(raw):
        if "file" in it:
            f = project_folders.as_path(it["file"])
            out = f if f.is_absolute() else (shared / f).resolve()
            item: Item = {
                "image_id": it.get("image_id") or f"file{i + 1}",
                "slug": it.get("slug") or _slug_from_file(out),
                "prompt": it["prompt"],
                "ref": it.get("ref"),
                "_out": out,
            }
        else:
            dict(it)  # an item that is no object stops here, with what dict() says about it
            out = outdir / f"{prefix}-{it['image_id']}-{it['slug']}.png"
            item = {**it, "_out": out}
        items.append(item)
    return items


def _out_of(item: Item) -> Path:
    """The item's own out path (normalize_items puts it there); one without it is a KeyError."""
    if "_out" not in item:
        raise KeyError("_out")
    return Path(item["_out"])


class BatchGenerator(Generator):
    """gen_images.Generator with the two builder-facing deviations: per-item
    explicit out paths, and fresh-always / pinned-chat modes."""

    def __init__(self, prefix: str, outdir: str | Path, purpose: str | None = None, batch: str | None = None,
                 fresh: bool = False, chat_url: str | None = None, registry: RegPath = None, fake: bool = False) -> None:
        super().__init__(prefix, registry=registry, batch=batch, fake=fake,
                         outdir=outdir)
        if purpose:
            self.purpose = purpose               # registry purpose ≠ prefix here
        self.fresh_always = fresh
        self.chat_url = chat_url                 # pinned /c/ chat (no registration)

    def out_path(self, item: Item) -> Path:
        return _out_of(item)

    def ensure_chat(self) -> None:
        if self.chat_url:
            if self.navigated_url == self.chat_url:
                return
            assert self.page is not None  # set by run() before any chat is opened
            goto_chat(self.page, self.chat_url)
            self.navigated_url, self.pending_fresh = self.chat_url, False
            print(f"  pinned chat: {self.chat_url}")
            return
        if self.fresh_always:
            # ONE fresh chat for the whole list: open it once, then stay on it
            # (it registers at its first send and navigated_url is set).
            if self.pending_fresh or self.navigated_url:
                return
            self.open_fresh()
            return
        super().ensure_chat()                    # pool-managed (broll default)


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Builder-facing ChatGPT batch image generator (canonical "
                    "Python port of gen-batch-freshchat.js + generate-broll-reload.js).")
    ap.add_argument("--list", required=True, help="items JSON path (either schema)")
    ap.add_argument("--prefix", default="broll",
                    help="filename prefix / routing hint (broll, x-tweets, yt-posts, "
                         "ig-single, ig-carousel, ...)")
    ap.add_argument("--batch", default=None,
                    help="SHORTS batch id -> the project's batch_render_assets folder "
                         "(social-media: video-creation/shorts/<id>/render-assets/)")
    ap.add_argument("--outdir", default=None,
                    help="absolute output dir (LONGFORM/PERSONA project folder); "
                         "overrides --batch")
    ap.add_argument("--purpose", default=None,
                    help="chat registry purpose (default: --prefix; broll lists "
                         "default to 'broll')")
    ap.add_argument("--chat-batch", default=None,
                    help="the project's batch id to tie a FRESH chat to "
                         "(delete_chats.py deletes the chat when that batch completes); "
                         "defaults to --batch")
    ap.add_argument("--fresh", action="store_true",
                    help="always open a brand-new chat for this list "
                         "(gen-batch-freshchat semantics)")
    ap.add_argument("--chat-url", default=None,
                    help="pin a specific /c/ chat (generate-broll-reload override)")
    ap.add_argument("--registry", default=None, help="registry override (sandbox)")
    ap.add_argument("--fake", action="store_true",
                    help="SANDBOX/TEST ONLY: placeholder renders, no browser")
    return ap.parse_args()


def _output_folder(outdir: str | None, batch: str | None, prefix: str) -> Path:
    """Where the list's images go: --outdir, else the project's folder for the --batch,
    else the project's images_base/<x|yt|ig> for the --prefix."""
    if outdir:
        return Path(outdir)
    if batch:
        return project_folders.folder("batch_render_assets", flag="--outdir",
                                      batch=batch)
    return project_folders.folder("images_base", flag="--outdir or --batch") \
        / gen_images.subdir_for(prefix)


def _read_list(path: str) -> list[Item]:
    """The --list file's items (a byte-order mark at its start is fine)."""
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _is_broll(prefix: str) -> bool:
    return prefix.lower().startswith("broll")


def _refuse_broll_without_a_folder(batch: str | None, outdir: str | None, raw: list[Item]) -> None:
    """Stop the run when b-roll names no folder: no --batch, no --outdir, and an item
    without its own `file`."""
    if not batch and not outdir and not all("file" in it for it in raw):
        sys.exit("ERROR: --prefix broll requires --batch=<id> (SHORTS -> "
                 "shorts/<id>/render-assets/) or --outdir (LONGFORM/PERSONA "
                 "-> the project folder). Refusing to mis-route b-roll.")


def _refuse_broll_under_shared_assets(items: list[Item]) -> None:
    """Stop the run when an item would land in the project's shared assets tree."""
    shared = project_folders.folder("shared_assets")
    root = shared.resolve() if shared else None
    for it in items:
        out = _out_of(it).resolve()
        if root and (out == root or root in out.parents):
            sys.exit(f"ERROR: refusing to write b-roll under the shared assets "
                     f"tree ({out}). Use --batch or --outdir at the project "
                     "folder.")


def main() -> None:
    args = _parse_args()
    outdir = _output_folder(args.outdir, args.batch, args.prefix)
    raw = _read_list(args.list)
    items = normalize_items(raw, outdir, args.prefix)

    # The JS guard, kept verbatim in spirit: b-roll never writes under the shared
    # assets tree (loose b-roll there is the regression this prevents).
    if _is_broll(args.prefix):
        _refuse_broll_without_a_folder(args.batch, args.outdir, raw)
        _refuse_broll_under_shared_assets(items)

    for it in items:                     # the JS mkdir'd each item's parent
        _out_of(it).parent.mkdir(parents=True, exist_ok=True)

    purpose = args.purpose or ("broll" if _is_broll(args.prefix) else args.prefix)
    g = BatchGenerator(args.prefix, outdir, purpose=purpose,
                       batch=args.chat_batch or args.batch, fresh=args.fresh,
                       chat_url=args.chat_url, registry=args.registry,
                       fake=args.fake)
    res = g.run(items)
    sys.exit(1 if res["fail"] else 0)


if __name__ == "__main__":
    main()
