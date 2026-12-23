# gen_capture.py — finding the render a sent prompt makes, for gen_images' Generator.gen_one: the post-send
# re-baseline, which image on the page is new, the image-cap reply, and the three places the render is looked
# for in turn (the live page for 80 s, the backend API for 180 s, reloads of the conversation for 240 s).
# Keeping what is found is gen_keep's. Moved out of gen_images.py (roadmap D3, order T16).

from __future__ import annotations
import time
from typing import TYPE_CHECKING
from gen_conv_api import api_fresh_ids, api_new_image_url, is_real_conv, resolve_conv_url
from gen_image_cap import image_limit_wait_s
from gen_keep import keep_render
from gen_page import dismiss_dialog, file_id, get_gen_imgs, goto_chat
if TYPE_CHECKING:  # types only: nothing here runs, so importing this module needs no Playwright
    from collections.abc import Callable
    from pathlib import Path
    from playwright.sync_api import Page
    from gen_images import GenResult, Item


def rebaseline(page: Page, before: set[str]) -> None:
    """Fold every image the page shows 3 s after the send into `before` (in place)."""
    # POST-SEND RE-BASELINE: the attachment is not in the DOM as an estuary <img>
    # until the message is POSTED, so it re-appears as "unseen" right after send.
    # Nothing real completes in ~3s; fold everything present now into `before`.
    page.wait_for_timeout(3000)
    for s in get_gen_imgs(page):
        before.add(file_id(s))


def cap_reply(replies: list[str]) -> tuple[str, int] | None:
    """The first reply that is ChatGPT's image cap, and the seconds it says to wait; None when none is."""
    for reply in replies:
        wait = image_limit_wait_s(reply)
        if wait is not None:
            return reply, wait
    return None


class Capture:
    """The render one send makes: looked for (phase 1, then 2a, then 2), and kept by `finish`. `before` holds
    the ids of the images the page showed before the render could exist; `outdir` gives the folder whose PNGs
    the render may not duplicate, read each time they are compared."""

    def __init__(self, page: Page, item: Item, out_path: Path, before: set[str], outdir: Callable[[], Path]) -> None:
        self.page, self.item, self.out_path, self.before, self.outdir = page, item, out_path, before, outdir

    def pick_new(self) -> str | None:
        imgs = get_gen_imgs(self.page)
        news = [s for s in imgs if file_id(s) not in self.before]
        est = [s for s in news if "estuary/content" in s]
        cand = est if est else news
        return cand[-1] if cand else None       # newest unseen generated image

    def finish(self, src: str) -> bool:
        return keep_render(self.page, src, self.item, self.out_path, self.outdir)

    def wait_for_render(self, conv_url: str | None, send_time: float, capped: Callable[[], bool]) -> GenResult:
        """Phase 1; when it sees nothing in 80 s, phases 2a and 2. True = kept; "limited" = `capped()` said the
        image cap answered; False = nothing came (said)."""
        got = self.from_live_dom(capped)
        if got is not None:
            return got
        # PHASE 2: hung past 80s -> RELOAD to surface the server-side-finished image.
        print(f"   >80s no new image in live DOM (hung) -> reloading to capture {self.item['slug']}")
        reload_url = resolve_conv_url(self.page, conv_url)
        if is_real_conv(reload_url):
            conv_url = reload_url
        if self.from_api(conv_url, send_time):
            return True
        return self.from_reload(reload_url, conv_url, send_time)

    def from_live_dom(self, capped: Callable[[], bool]) -> GenResult | None:
        """PHASE 1: True = kept; "limited" = the image cap answered; None = nothing in 80 s."""
        page = self.page
        # PHASE 1: poll the LIVE DOM up to 80s (fast path).
        t0 = time.monotonic()
        while time.monotonic() - t0 < 80:
            page.wait_for_timeout(5000)
            src = self.pick_new()
            if src:
                page.wait_for_timeout(3000)
                src = self.pick_new() or src
                if self.finish(src):
                    page.wait_for_timeout(2000)
                    return True
            # The image cap answers in text within seconds; catch it here instead of spending
            # phase 2's reload/API waits on a render that will never come.
            if capped():
                return "limited"
        return None

    def from_api(self, conv_url: str | None, send_time: float) -> bool:
        """PHASE 2a: True = kept; False = nothing in 180 s, or what came was refused."""
        page = self.page
        # PHASE 2a (2026-09-10): the render exists server-side even when the DOM never
        # shows it. Read it through the backend API first (up to ~3 min), no reload.
        t_api = time.monotonic()
        while time.monotonic() - t_api < 180:
            url = api_new_image_url(page, conv_url, send_time)
            if url:
                if self.finish(url):
                    page.wait_for_timeout(1000)
                    return True
                break          # found but rejected (ref/dup): fall through to the reload path
            page.wait_for_timeout(15000)
        return False

    def from_reload(self, reload_url: str | None, conv_url: str | None, send_time: float) -> bool:
        """PHASE 2, the reloads (up to 240 s): an image counts only if the backend API says this conversation
        made it after the send. True = kept; False = timeout (said)."""
        page = self.page
        t1 = time.monotonic()
        while time.monotonic() - t1 < 240:
            if reload_url:
                goto_chat(page, reload_url)
                if "/c/" not in page.url:
                    print(f"   reload LEFT the conversation ({page.url}); going back to {reload_url}")
                    goto_chat(page, reload_url)
                dismiss_dialog(page)
            else:
                reload_url = resolve_conv_url(page, conv_url)   # keep trying to find it
            src = self.pick_new()
            if src:
                fresh = api_fresh_ids(page, reload_url, send_time)
                if fresh is None or file_id(src) not in fresh:
                    print(f"   REJECT: reloaded-page image {file_id(src)[:24]} is not a render this "
                          f"conversation made after the send ({self.item['slug']}) - still waiting")
                    src = None
            if src and self.finish(src):
                page.wait_for_timeout(2000)
                return True
            page.wait_for_timeout(15000)
        print(f"FAIL (timeout) {self.item['slug']}")
        return False
