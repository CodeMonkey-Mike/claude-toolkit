# gen_images.py — CANONICAL pool-managed ChatGPT image generator (Python port of
# gen-images.js, Wave 6 Lane 3 migration 2026-08-09; the JS twin was deleted 2026-11-27).
#
# Drives the SHARED chatgpt-profile Chrome via Playwright. Callers that can overlap a
# remotion-builder MUST hold the `chatgpt` stage lock around the run (lane3_batch.py
# does; the lock stays at the caller like it did for the JS).
#
# Usage: python gen_images.py --list <items.json> --prefix x-tweets|yt-posts|ig-single|ig-carousel
#   items.json: [{ "image_id":"ab12cd34", "slug":"my-slug", "prompt":"...",
#                  "ref": "C:\\...png" | ["...png", ...] (optional) }]
#   out: <images-base>/<x|yt|ig>/<prefix>-<image_id>-<slug>.png   (skips existing)
#
# Machine lines for the graph (per item + final):
#   IMG OK purpose=<p> id=<id> slug=<slug> bytes=<n> out=<path>
#   IMG SKIP purpose=<p> id=<id> slug=<slug> (exists)
#   IMG FAIL purpose=<p> id=<id> slug=<slug> reason=<...>
#   PROGRESS <n>%  ·  GEN DONE ok=N skip=N fail=N
# Exit 1 if any item failed (the graph HALTS; zero-retry doctrine lives above us —
# within a run each item gets the JS twin's single in-run retry, which is
# side-effect-safe for image gen, unlike posters).
#
# Ported hardening (2026-07-11 -> 2026-07-30, byte-faithful in behavior):
#   - RELOAD-based capture: send ONCE, poll the live DOM up to 80s, then RELOAD to
#     surface the server-side-finished image (automation-detected DOM can spin forever).
#     NEVER re-send on a hung DOM (a re-send = duplicate generation).
#   - Capture keys on the STABLE estuary file_id (id=file_...), which survives reloads.
#   - Ref upload BEFORE the baseline snapshot + POST-SEND RE-BASELINE at +3s: an
#     uploaded reference re-appears as an "unseen" file_id right after send and a naive
#     pick captures OUR OWN UPLOAD as the result (shipped a byte-identical kaspa-logo
#     as a finished image once, and cascaded filenames by one).
#   - Prefer estuary/content urls (generated) over oaiusercontent (uploads).
#   - MECHANICAL GATE: reject a capture byte-identical to any uploaded ref, and any
#     byte-dup of an existing sibling PNG (every image is unique).
#   - Modal dismissal for the full-screen "Compare responses" A/B overlay.
#   - Fresh-chat registration via chat_pool.confirm_and_register (API-confirmed id,
#     gated rename) AT BIRTH — right after the first send lands (2026-09-17; it used to
#     wait for the first successful image, which stranded an auto-titled chat on every
#     post-send failure: 68 piled up between 2026-08-04 and 09-13). Count via
#     record_image on success only.
#   - End of run, in a `finally` (crash/kill-proof): a chat born this run that holds
#     zero images is retired; chat_delete.sweep_retired runs (a sweep failure never
#     blocks the run); the run's journal window closes (reconcile_chats reads it).
#   - SWEEP ONCE PER BATCH, NOT PER ITEM (2026-11-09, batch stock-market): the sweep's
#     heal_titles step GETs EVERY pool chat through the backend API (session + conversation
#     = 2 requests per chat, ~22 with 11 chats). lane3_batch runs one Generator PER ITEM, so
#     that burst landed after every image, stacked on the capture's own API polling, and the
#     account went 429: the next item's page loaded with its composer covered and the click
#     timed out (3 Lane 3 runs died at item 4-5). Callers that loop items pass sweep=False
#     and call sweep_once() at the end; the default (sweep=True) keeps every other caller as
#     it was. A composer that will not take a click now gets a screenshot (to %TEMP%, never
#     the public repo), a 60 s cool-down, a reload and one more try, then a clean item
#     FAIL instead of an exception that killed the whole stage.

from __future__ import annotations
import argparse
import io
import json
import random
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING
if TYPE_CHECKING:  # types only: nothing here runs, so importing this module stays as it was
    from datetime import datetime
    from typing import Any, Literal, TypedDict, TypeGuard
    from playwright.sync_api import BrowserContext, Page, Playwright
    Item = dict[str, Any]  # one image to make: an item of a --list file is parsed JSON (gen_batch adds "_out")
    GenResult = bool | Literal["skip", "limited"]  # what gen_one returns ("limited" = ChatGPT's image cap)
    GenSummary = TypedDict("GenSummary", {"ok": int, "skip": int, "fail": int})  # what run() returns
    ConvImage = TypedDict("ConvImage", {"id": str, "size": int, "w": int | None, "h": int | None, "t": float})  # _CONV_IMAGES_JS

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chat_pool as pool  # noqa: E402
import chat_delete  # noqa: E402
import project_folders  # noqa: E402

if isinstance(sys.stdout, io.TextIOWrapper) and isinstance(sys.stderr, io.TextIOWrapper):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

PROFILE_DIR = pool.PROFILE_DIR           # one profile, defined once in chat_pool
# Where post images go, and which reference images must never come back as a render, are the
# CALLING project's folders (2026-12-09, when these tools left social-media for the
# claude-toolkit repo): "images_base" and "reference_dirs" in its .claude/chatgpt-image.json,
# see project_folders.py. social-media's: schedule-tweets/images and its reference/ folder.
IMAGE_URL_PATTERN = "estuary/content"
# The 2026-09-27 ChatGPT UI (Chat/Work toggle) dropped #prompt-textarea: the composer is now a bare
# ProseMirror div (role=textbox, aria-label "Ask ChatGPT", no id/data-id). Old selectors kept first.
COMPOSER_SEL = ('#prompt-textarea, div[contenteditable="true"][data-id], '
                'div.ProseMirror[contenteditable="true"][role="textbox"]')
FILE_ID_RE = re.compile(r"id=(file_[A-Za-z0-9]+)")
# Composer-click failure diagnostics live OUTSIDE the repo (it is public on GitHub and a
# ChatGPT screenshot shows the account): %TEMP%\chatgpt-diag\.
DIAG_DIR = Path(tempfile.gettempdir()) / "chatgpt-diag"
COMPOSER_COOLDOWN_MS = 60000   # wait before the one reload + re-click (429 windows are short)

# ChatGPT's IMAGE CAP replies (seen live 2026-11-23, batch evaa-pieverse): "You're out of image
# creations for now. Try again in 15 minutes." and "... will be available after 10:59 AM. Do you
# want to try ...". The capture loop used to read either as a hung render: ~8 min of reload/API
# waits, the one retry, then IMG FAIL, so the cap ate the row's attempts (and a caller re-running
# the list kept poking the cap). Now the reply is recognised, the run WAITS until the stated time
# and re-sends the same item (no image was made, so a re-send cannot duplicate one).
IMAGE_LIMIT_RE = re.compile(
    r"out of image creations|image (?:generation|creation)s?\s+limit|"
    r"(?:hit|reached)\s+(?:the|your)\s+(?:\w+\s+)?limit|\brate limit", re.I)
LIMIT_AFTER_RE = re.compile(r"available\s+(?:again\s+)?after\s+(\d{1,2}):(\d{2})\s*([AaPp])?\.?\s*[Mm]?\.?", re.I)
LIMIT_IN_RE = re.compile(
    r"(?:try again|available(?: again)?)\s+in\s+(?:about\s+|around\s+|roughly\s+)?(\d+)\s*"
    r"(seconds?|secs?|minutes?|mins?|hours?|hrs?)", re.I)
LIMIT_DEFAULT_WAIT_S = 15 * 60       # a cap reply that names no time
LIMIT_MARGIN_S = 60                  # wait a minute past the stated time
LIMIT_MAX_TOTAL_S = 3 * 3600         # past this the row fails loudly instead of waiting on

_ASSISTANT_TEXTS_JS = """
() => Array.from(document.querySelectorAll('[data-message-author-role="assistant"]'))
  .map(m => m.innerText || '')
"""
ASSISTANT_TEXTS_JS = _ASSISTANT_TEXTS_JS  # the public name diag_chatgpt.py reads


def image_limit_wait_s(text: str | None, now: datetime | None = None) -> int | None:
    """Seconds to wait when `text` is ChatGPT's image-cap reply, else None. `now` = a naive local
    datetime (tests pass one; the clock times ChatGPT prints are the browser's local time)."""
    import datetime as _dt
    t = " ".join((text or "").split())
    if not t or not (IMAGE_LIMIT_RE.search(t) or LIMIT_AFTER_RE.search(t)):
        return None
    now = now or _dt.datetime.now()
    m = LIMIT_AFTER_RE.search(t)
    if m:
        hh, mm, ap = int(m.group(1)), int(m.group(2)), (m.group(3) or "").lower()
        if ap == "p" and hh < 12:
            hh += 12
        elif ap == "a" and hh == 12:
            hh = 0
        if hh < 24 and mm < 60:
            target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if target < now - _dt.timedelta(minutes=5):
                # an earlier clock time than now: no AM/PM given and it means the evening, or
                # it is tomorrow's time. Take the next occurrence (12 h steps when no AM/PM).
                step = _dt.timedelta(hours=12 if not ap else 24)
                while target < now - _dt.timedelta(minutes=5):
                    target += step
            return max(0, int((target - now).total_seconds())) + LIMIT_MARGIN_S
    m = LIMIT_IN_RE.search(t)
    if m:
        n, unit = int(m.group(1)), m.group(2).lower()
        mult = 1 if unit.startswith("s") else 3600 if unit.startswith("h") else 60
        return n * mult + LIMIT_MARGIN_S
    return LIMIT_DEFAULT_WAIT_S

_GET_GEN_IMGS_JS = """
() => Array.from(document.querySelectorAll('img')).map(i => i.src)
  .filter(s => s.includes('estuary/content') || s.includes('oaiusercontent'))
"""


def subdir_for(prefix: str) -> str:
    return {"x-tweets": "x", "yt-posts": "yt", "ig-carousel": "ig", "ig-single": "ig"}.get(prefix, "x")


def default_images_base() -> Path:
    """The calling project's post-image folder ("images_base"); stops the run when the
    project names none (pass --images-base instead)."""
    return project_folders.folder("images_base", flag="--images-base")


def ref_list(ref: str | list[str] | tuple[str, ...] | None) -> list[str]:
    """`ref` may be one path or a list (multi-coin lineups upload several)."""
    if not ref:
        return []
    return list(ref) if isinstance(ref, (list, tuple)) else [ref]


def file_id(src: str) -> str:
    m = FILE_ID_RE.search(src)
    return m.group(1) if m else src


def get_gen_imgs(page: Page) -> list[str]:
    return page.evaluate(_GET_GEN_IMGS_JS)


def composer_loaded(page: Page, ms: int = 12000) -> bool:
    try:
        page.locator(COMPOSER_SEL).first.wait_for(timeout=ms)
        return True
    except Exception:
        return False


def upload_ref(page: Page, ref: str | list[str] | tuple[str, ...] | None) -> bool:
    """Attach every reference before the prompt is typed. ChatGPT's first file input is NOT `multiple`
    (2026-10-10, retire-early IMG-22: "Non-multiple file input can only accept single file" on a four-logo
    row, and the prompt went out with no references): attach them ONE AT A TIME, re-finding the input each
    time because the composer re-renders, unless a `multiple` input exists. True only if all attached."""
    refs = ref_list(ref)
    if not refs:
        return False
    try:
        multi = page.locator('input[type="file"][multiple]')
        if len(refs) > 1 and multi.count() > 0:
            fi = multi.first
            fi.wait_for(state="attached", timeout=8000)
            fi.set_input_files(refs, timeout=8000)
            page.wait_for_timeout(4000 * len(refs))
            print(f"   attached {len(refs)} references (one multi-file input)")
            return True
        for i, r in enumerate(refs, 1):
            fi = page.locator('input[type="file"]').first
            fi.wait_for(state="attached", timeout=8000)
            fi.set_input_files(r, timeout=8000)
            page.wait_for_timeout(4000)
            if len(refs) > 1:
                print(f"   attached reference {i}/{len(refs)}: {Path(r).name}")
        return True
    except Exception as e:
        print("   ref upload failed:", str(e).splitlines()[0])
        return False


_NEWEST_CONV_JS = r"""
async () => {
  const s = await fetch('/api/auth/session', { credentials: 'include' })
    .then(x => (x.ok ? x.json() : null)).catch(() => null);
  const tok = s && s.accessToken;
  if (!tok) return { error: 'no access token' };
  const H = { Authorization: 'Bearer ' + tok, 'Content-Type': 'application/json' };
  const l = await fetch('/backend-api/conversations?offset=0&limit=1&order=updated',
    { credentials: 'include', headers: H });
  if (!l.ok) return { error: 'conversations list HTTP ' + l.status };
  const j = await l.json();
  if (!j.items || !j.items.length) return { error: 'conversations list empty' };
  const it = j.items[0];
  const ageMin = (Date.now() - new Date(it.create_time).getTime()) / 60000;
  if (!(ageMin >= -5 && ageMin <= 10)) return { error: 'newest conversation is ' + Math.round(ageMin) + 'm old, not this run' };
  return { id: it.id };
}
"""


_CONV_IMAGES_JS = r"""
async (convId) => {
  const s = await fetch('/api/auth/session', { credentials: 'include' }).then(x => x.ok ? x.json() : null).catch(() => null);
  const tok = s && s.accessToken; if (!tok) return { error: 'no token' };
  const H = { Authorization: 'Bearer ' + tok, 'Content-Type': 'application/json' };
  const g = await fetch('/backend-api/conversation/' + convId, { credentials: 'include', headers: H });
  if (!g.ok) return { error: 'conversation HTTP ' + g.status };
  const c = await g.json();
  const msgs = Object.values(c.mapping || {}).map(n => n.message).filter(Boolean).sort((a, b) => (a.create_time || 0) - (b.create_time || 0));
  const out = [];
  for (const m of msgs) {
    const role = m.author && m.author.role;
    if (role !== 'tool' && role !== 'assistant') continue;
    for (const part of ((m.content && m.content.parts) || [])) {
      if (part && typeof part === 'object' && part.content_type === 'image_asset_pointer' && part.asset_pointer) {
        const id = part.asset_pointer.split('://')[1] || part.asset_pointer;
        out.push({ id, size: part.size_bytes || 0, w: part.width, h: part.height, t: m.create_time || 0 });
      }
    }
  }
  return { images: out };
}
"""

_FILE_URL_JS = r"""
async (fileId) => {
  const s = await fetch('/api/auth/session', { credentials: 'include' }).then(x => x.ok ? x.json() : null).catch(() => null);
  const tok = s && s.accessToken; if (!tok) return { error: 'no token' };
  const H = { Authorization: 'Bearer ' + tok, 'Content-Type': 'application/json' };
  const d = await fetch('/backend-api/files/' + fileId + '/download', { credentials: 'include', headers: H });
  if (!d.ok) return { error: 'download HTTP ' + d.status };
  const j = await d.json();
  return { url: j.download_url || j.url || null, name: j.file_name || null };
}
"""


def is_real_conv(url: str | None) -> TypeGuard[str]:
    """A /c/<id> URL of a SERVER conversation. A fresh chat first shows a client-side
    placeholder /c/local-chatgpt:<uuid> (seen 2026-10-05, batch grapes): it contains "/c/"
    but the backend API 400s on it and a reload of it lands on the home page, so the
    capture loop spun on it. Treat it as unresolved."""
    return bool(url) and "/c/" in url and "/c/local-" not in url


def conv_id_of(conv_url: str | None) -> str | None:
    if conv_url and "/c/" in conv_url:
        return conv_url.split("/c/")[1].split("?")[0].strip("/")
    return None


def api_new_image_url(page: Page, conv_url: str | None, after_ts: float) -> str | None:
    """The signed download URL of the newest image the conversation holds that was created
    AFTER `after_ts` (the send), read through the backend API. None if not there yet."""
    conv_id = conv_id_of(conv_url)
    if not conv_id:
        return None
    try:
        r = page.evaluate(_CONV_IMAGES_JS, conv_id)
    except Exception as e:
        print(f"   api-capture: conversation read failed ({str(e).splitlines()[0][:80]})")
        return None
    if not isinstance(r, dict) or r.get("error"):
        print(f"   api-capture: {(r or {}).get('error')}")
        return None
    fresh: list[ConvImage] = [im for im in r.get("images", []) if (im.get("t") or 0) >= after_ts - 5]
    if not fresh:
        return None
    im = sorted(fresh, key=lambda x: x.get("t") or 0)[-1]
    try:
        u = page.evaluate(_FILE_URL_JS, im["id"])
    except Exception as e:
        print(f"   api-capture: download-url failed ({str(e).splitlines()[0][:80]})")
        return None
    if not isinstance(u, dict) or not u.get("url"):
        print(f"   api-capture: no download url ({(u or {}).get('error')})")
        return None
    print(f"   api-capture: render {im['id']} ({im.get('w')}x{im.get('h')}, {im.get('size')} bytes) "
          "found via the backend API")
    return u["url"]


def api_fresh_ids(page: Page, conv_url: str | None, after_ts: float) -> set[str] | None:
    """file_ids of the images THIS conversation created after `after_ts`, per the
    backend API; None if it cannot be read. The reload path accepts only these: a
    reloaded page surfaces images the baseline never saw (older renders of a long pool
    chat, other chats' images), and a hung send that never generated anything used to
    capture one of those strays as the result (golden-kitty-dominance, 2026-09-25: a
    carousel slide captured another chat's tweet image, then an old carousel's slide)."""
    conv_id = conv_id_of(conv_url)
    if not conv_id:
        return None
    try:
        r = page.evaluate(_CONV_IMAGES_JS, conv_id)
    except Exception:
        return None
    if not isinstance(r, dict) or r.get("error"):
        return None
    return {im["id"] for im in r.get("images", []) if (im.get("t") or 0) >= after_ts - 5}


def resolve_conv_url(page: Page, conv_url: str | None) -> str | None:
    """The /c/<id> URL of the conversation that is generating. A reload that lands
    anywhere else abandons the render, so never guess: current URL, else the backend
    API's newest just-created conversation, else None (caller must NOT navigate)."""
    if is_real_conv(conv_url):
        return conv_url
    if is_real_conv(page.url):
        return page.url
    try:
        r = page.evaluate(_NEWEST_CONV_JS)
    except Exception as e:
        r = {"error": str(e).splitlines()[0]}
    if isinstance(r, dict) and r.get("id"):
        url = "https://chatgpt.com/c/" + r["id"]
        print(f"   conversation id resolved via backend API: {url}")
        return url
    print(f"   could not resolve the conversation URL ({(r or {}).get('error')}); staying on the page instead of reloading")
    return None


def goto_chat(page: Page, url: str) -> None:
    page.goto(url)
    page.wait_for_load_state("domcontentloaded")
    composer_loaded(page, 30000)
    page.wait_for_timeout(3000)
    try:
        page.evaluate("() => window.scrollTo(0, document.body.scrollHeight)")
    except Exception:
        pass
    page.wait_for_timeout(500)


def dismiss_dialog(page: Page) -> bool:
    """ChatGPT occasionally throws a full-screen modal ("Compare responses" A/B eval)
    that overlays the composer and hangs the next prompt."""
    try:
        def is_open() -> bool:
            return page.locator('div[role="dialog"][data-state="open"], div[role="dialog"]').count() > 0
        if not is_open():
            return False
        print("   modal dialog present -> dismissing")
        for _ in range(3):
            page.keyboard.press("Escape")
            page.wait_for_timeout(700)
            if not is_open():
                return True
        for pat in (r"skip", r"no thanks", r"close", r"dismiss", r"done", r"prefer"):
            b = page.locator('div[role="dialog"] button', has_text=re.compile(pat, re.IGNORECASE)).first
            if b.count():
                try:
                    b.click(timeout=4000)
                except Exception:
                    pass
                page.wait_for_timeout(700)
                if not is_open():
                    return True
        b0 = page.locator('div[role="dialog"] button').first
        if b0.count():
            try:
                b0.click(timeout=4000)
            except Exception:
                pass
            page.wait_for_timeout(700)
        if is_open():
            try:
                page.reload()
                page.wait_for_load_state("domcontentloaded")
            except Exception:
                pass
            page.wait_for_timeout(3000)
        return not is_open()
    except Exception:
        return False


PROFILE_WAIT_S = 1800      # max wait for another process to let go of the chatgpt profile
PROFILE_POLL_S = 30


def _profile_busy(exc: Exception) -> bool:
    """Chrome hands a second launch on a profile that is already open to the running
    browser ("Opening in existing browser session") and Playwright reports the target as
    closed. That is contention, not a broken profile."""
    s = str(exc)
    return "existing browser session" in s or "has been closed" in s


def launch_profile_waiting(p: Playwright) -> BrowserContext:
    """chat_pool.launch_profile, but WAIT (poll 30 s, up to 30 min) while another process
    still holds the shared chatgpt profile. 2026-11-09: a shorts builder released the
    `chatgpt` stage lock when its images were done, while its gen run was still sweeping
    with the profile open; Lane 3 then got the lock and crashed on launch. The lock alone
    does not cover a holder's tail, so the launch waits. Any other error raises at once.
    (chat_pool.launch_profile itself stays fail-loud for its other callers.)"""
    t0 = time.monotonic()
    while True:
        try:
            return pool.launch_profile(p)
        except Exception as e:
            waited = time.monotonic() - t0
            if not _profile_busy(e) or waited >= PROFILE_WAIT_S:
                raise
            print(f"   chatgpt profile is open in another process; waiting "
                  f"{PROFILE_POLL_S}s (waited {int(waited)}s of {PROFILE_WAIT_S}s)")
            time.sleep(PROFILE_POLL_S)


def sweep_once(registry: pool.RegPath = None) -> dict[str, int] | dict[str, int | str]:
    """ONE retired-chat sweep (heal_titles + delete, chat_delete's gates intact) in its own
    browser, for callers that ran their Generators with sweep=False (lane3_batch: one
    Generator per item). Opens the shared chatgpt profile, so call it only after every
    Generator has closed its browser. Never raises: anything missed stays queued for
    delete_chats.py (cleanup). Always runs (no early return): heal_titles also
    re-asserts ACTIVE chats' gated titles, which the per-item sweep used to do."""
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = launch_profile_waiting(p)
            try:
                page = browser.new_page()
                page.goto("https://chatgpt.com/", wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(2000)
                print("[chat-delete] end-of-batch sweep (once, after the last item)")
                return chat_delete.sweep_retired(page, registry)
            finally:
                browser.close()
    except Exception as e:
        print("  [chat-delete] end-of-batch sweep error: " + str(e).splitlines()[0])
        return {"deleted": 0, "failed": 0, "gated": 0, "error": str(e).splitlines()[0]}


class Generator:
    def __init__(self, prefix: str, images_base: str | Path | None = None, registry: pool.RegPath = None,
                 batch: str | None = None, fake: bool = False, sweep: bool = True, outdir: str | Path | None = None) -> None:
        self.prefix = prefix
        self.purpose = prefix                    # purpose == prefix, like the JS
        self.reg = registry                      # None = production registry
        self.batch = batch
        self.fake = fake
        # sweep=False: the CALLER sweeps once at the end (sweep_once). See the header
        # note "SWEEP ONCE PER BATCH" for why a per-item sweep tripped the 429 limit.
        self.sweep = sweep
        if outdir is not None:                   # gen_batch: the caller names the folder
            self.outdir = Path(outdir)
        else:
            base = Path(images_base) if images_base else default_images_base()
            self.outdir = base / subdir_for(prefix)
        self.outdir.mkdir(parents=True, exist_ok=True)
        self.page: Page | None = None
        self.navigated_url: str | None = None    # the /c/ chat we're on (None = fresh chatgpt.com/)
        self.pending_fresh = False   # fresh chat awaiting registration (at its first send)
        self.born_url: str | None = None         # chat registered by THIS run (zero-image rule)
        self.run_id: str | None = None           # journal window id (chat_pool.journal_start)
        self.limit_wait_s: int | None = None     # set by gen_one when ChatGPT answers with its image cap
        self.limit_waited_s = 0      # total cap wait this run (bounded by LIMIT_MAX_TOTAL_S)
        self._route = f"**/*{IMAGE_URL_PATTERN}*"

    def out_path(self, item: Item) -> Path:
        return self.outdir / f"{self.prefix}-{item['image_id']}-{item['slug']}.png"

    # ── chat management (pool-managed, port of ensureChat/openFresh) ──────────
    def open_fresh(self) -> None:
        page = self.page
        assert page is not None  # set by run() before any chat is opened
        page.route(self._route, lambda r: r.abort())
        page.goto("https://chatgpt.com/")
        page.wait_for_load_state("domcontentloaded")
        composer_loaded(page, 30000)
        page.wait_for_timeout(2500)
        page.unroute(self._route)
        self.navigated_url, self.pending_fresh = None, True
        print("  opened a FRESH chat (registers at its first send)")

    def ensure_chat(self) -> None:
        active = pool.get_active_url(self.purpose, self.reg)
        if not active:
            if not (self.navigated_url is None and self.pending_fresh):
                self.open_fresh()
            return
        if active == self.navigated_url:
            return                                   # already on it, has room
        page = self.page
        assert page is not None  # set by run() before any chat is opened
        page.route(self._route, lambda r: r.abort())  # block history images during load
        page.goto(active)
        page.wait_for_load_state("domcontentloaded")
        ok = composer_loaded(page, 12000)
        page.wait_for_timeout(2500)
        page.unroute(self._route)
        if not ok:
            print("  stored chat unreachable/deleted -> markDead + fresh")
            pool.mark_dead(self.purpose, self.reg)
            self.open_fresh()
            return
        self.navigated_url, self.pending_fresh = active, False
        print(f"  reusing pool chat ({pool.count_for(self.purpose, self.reg)}/{pool.cap(self.reg)}): {active}")

    def _diag_shot(self, item: Item, tag: str) -> None:
        """Screenshot + the first visible text, so a covered composer can be SEEN next
        time instead of guessed at. Written to %TEMP% (the repo is public). Never raises."""
        try:
            DIAG_DIR.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y%m%d-%H%M%S")
            shot = DIAG_DIR / f"{stamp}-{self.prefix}-{item['slug']}-{tag}.png"
            assert self.page is not None, "no browser page"
            self.page.screenshot(path=str(shot))
            try:
                txt = " ".join(self.page.locator("body").inner_text(timeout=3000).split())[:300]
            except Exception:
                txt = "(body text unreadable)"
            print(f"   diag screenshot: {shot}")
            print(f"   diag page text: {txt}")
        except Exception as e:
            print("   diag screenshot failed: " + str(e).splitlines()[0][:80])

    def _click_composer(self, item: Item) -> bool:
        """Click the composer. On a timeout (2026-11-09: a 429-throttled page whose composer
        is visible but covered), screenshot it, cool down, reload the chat, dismiss any modal
        and try ONCE more. False = a clean item failure (the caller's retry / rotate paths
        take over); this never raises, so one bad page can no longer kill a whole batch.
        Nothing has been sent yet at this point, so the retry cannot duplicate a render."""
        page = self.page
        assert page is not None  # set by run() before any item is sent
        try:
            page.locator(COMPOSER_SEL).first.click(timeout=30000)
            return True
        except Exception as e:
            print(f"   composer click timed out ({str(e).splitlines()[0][:70]})")
        self._diag_shot(item, "composer-1")
        print(f"   cooling down {COMPOSER_COOLDOWN_MS // 1000}s, then reloading the chat once")
        page.wait_for_timeout(COMPOSER_COOLDOWN_MS)
        try:
            target = self.navigated_url if is_real_conv(self.navigated_url) else page.url
            goto_chat(page, target)
            dismiss_dialog(page)
            page.locator(COMPOSER_SEL).first.click(timeout=30000)
            print("   composer click OK after the cool-down")
            return True
        except Exception as e:
            print(f"   composer still not clickable ({str(e).splitlines()[0][:70]})")
            self._diag_shot(item, "composer-2")
            print(f"FAIL (composer not clickable) {item['slug']}: prompt NOT sent")
            return False

    # ── one image (port of genOne, all gates intact) ──────────────────────────
    def _assistant_texts(self) -> list[str]:
        try:
            assert self.page is not None
            return self.page.evaluate(_ASSISTANT_TEXTS_JS) or []
        except Exception:
            return []

    def _after_limit(self, item: Item, r: GenResult) -> GenResult:
        """gen_one returned "limited": wait out ChatGPT's image cap, then send the SAME item again
        (the cap reply means no image was made). Repeats while the cap keeps answering, up to
        LIMIT_MAX_TOTAL_S of waiting in this run; past that the item fails loudly. Any other
        result is passed through untouched."""
        while r == "limited":
            wait = int(self.limit_wait_s or LIMIT_DEFAULT_WAIT_S)
            if self.limit_waited_s + wait > LIMIT_MAX_TOTAL_S:
                print(f"IMG LIMIT purpose={self.prefix} slug={item['slug']} gave up: the cap would "
                      f"need {wait // 60} more min after {self.limit_waited_s // 60} min waited")
                return False
            until = time.strftime("%H:%M", time.localtime(time.time() + wait))
            print(f"IMG LIMIT purpose={self.prefix} slug={item['slug']} waiting {wait // 60} min "
                  f"(until {until}), then re-sending the same prompt", flush=True)
            end = time.monotonic() + wait
            while time.monotonic() < end:                 # a heartbeat line every 5 min
                time.sleep(min(300, max(1, end - time.monotonic())))
                left = int(end - time.monotonic())
                if left > 0:
                    print(f"   image cap: {left // 60} min left", flush=True)
            self.limit_waited_s += wait
            self.limit_wait_s = None
            self.ensure_chat()
            r = self.gen_one(item)
        return r

    def gen_one(self, item: Item) -> GenResult:
        page = self.page
        out_path = self.out_path(item)
        if out_path.exists():
            print(f"SKIP (exists) {item['slug']}")
            return "skip"
        assert page is not None  # set by run() before any item is sent
        dismiss_dialog(page)
        if not self._click_composer(item):
            return False
        page.wait_for_timeout(600)
        # Upload the ref FIRST, THEN snapshot: the ref must be part of the `before`
        # baseline or it looks like a brand-new file_id and gets captured as the result.
        if item.get("ref"):
            if not upload_ref(page, item["ref"]):
                # never send a prompt whose references did not attach: ChatGPT either asks for them (no image)
                # or invents the marks. False = the caller's one retry, then the row fails loudly.
                print(f"FAIL (reference upload) {item['slug']}: prompt NOT sent")
                return False
            # let the editor finish re-rendering the attachment chip before typing: a
            # re-render mid-typing swallows the rest of the keystrokes (seen live 2026-09-10)
            page.wait_for_timeout(5000)
        before = {file_id(s) for s in get_gen_imgs(page)}
        asst_before = len(self._assistant_texts())    # only replies AFTER this send can be a cap reply
        want = " ".join(item["prompt"].split())
        typed_ok = False
        for attempt in range(1, 4):
            composer = page.locator(COMPOSER_SEL).first      # re-locate: the node can be replaced
            composer.click()
            page.wait_for_timeout(400)
            # ChatGPT restores an unsent DRAFT (an interrupted run leaves a half-typed
            # prompt behind) and a click lands mid-text; clear it first, every time.
            page.keyboard.press("Control+A")
            page.keyboard.press("Delete")
            page.wait_for_timeout(400)
            composer.click()
            page.keyboard.press("End")
            for ch in item["prompt"]:
                page.keyboard.type(ch)
                page.wait_for_timeout(random.randint(45, 69))
            page.wait_for_timeout(1000)
            try:
                got = " ".join(page.locator(COMPOSER_SEL).first.inner_text().split())
            except Exception:
                got = ""
            if got == want:
                typed_ok = True
                break
            print(f"   composer text != prompt after typing (attempt {attempt}: got {len(got)} "
                  f"chars, want {len(want)}); clearing and retyping")
        if not typed_ok:
            print(f"FAIL (composer never held the full prompt) {item['slug']}")
            return False
        page.wait_for_timeout(random.randint(6000, 9999))
        send_time = time.time()
        page.keyboard.press("Enter")
        # VERIFY THE SEND (2026-09-10 probe: in a fresh chat with an attachment, Enter no
        # longer submits; the prompt just sits in the composer). If the composer still holds
        # the prompt after 2 s, click the send button; if it still does, fail loudly.
        def composer_has_prompt():
            try:
                return len(" ".join(page.locator(COMPOSER_SEL).first.inner_text().split())) > 40
            except Exception:
                return False
        page.wait_for_timeout(2000)
        if composer_has_prompt():
            print("   Enter did not submit; clicking the send button")
            btn = page.locator('button[data-testid="send-button"], button[aria-label*="Send"]').first
            try:
                btn.click(timeout=5000)
            except Exception as e:
                print(f"   send button click failed: {str(e).splitlines()[0][:80]}")
            page.wait_for_timeout(2500)
            if composer_has_prompt():
                print(f"FAIL (message never submitted) {item['slug']}")
                return False
            send_time = time.time()
        # A fresh chat navigates chatgpt.com/ -> /c/<id> shortly AFTER the first send;
        # capture that url so a reload targets the generating chat.
        conv_url = page.url
        for _ in range(45):
            if is_real_conv(conv_url):
                break
            page.wait_for_timeout(1000)
            conv_url = page.url
        if not is_real_conv(conv_url):
            conv_url = None
            print("   fresh chat has not published its /c/ URL yet; will resolve via the "
                  "backend API before any reload")

        # POST-SEND RE-BASELINE: the attachment is not in the DOM as an estuary <img>
        # until the message is POSTED, so it re-appears as "unseen" right after send.
        # Nothing real completes in ~3s; fold everything present now into `before`.
        page.wait_for_timeout(3000)
        for s in get_gen_imgs(page):
            before.add(file_id(s))

        # BIRTH REGISTRATION (2026-09-17): the conversation exists server-side from this
        # send on, so register it NOW (API-confirmed id + gated rename), not after the
        # first successful image. Every post-send failure path (capture timeout, dup
        # reject, exception, kill) used to strand an auto-titled chat the sweep could not
        # see. Runs AFTER the re-baseline above on purpose: the rename routine can wait
        # up to ~1 min on ChatGPT's auto-title, and a baseline taken after that would
        # swallow a finished render. If it fails, pending_fresh stays set and the
        # post-success path in run() retries.
        if self.pending_fresh:
            self._register_born_chat()

        def pick_new():
            imgs = get_gen_imgs(page)
            news = [s for s in imgs if file_id(s) not in before]
            est = [s for s in news if "estuary/content" in s]
            cand = est if est else news
            return cand[-1] if cand else None       # newest unseen generated image

        def finish(src: str) -> bool:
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
            if not buf or len(buf) < 5000:
                return False
            # Never accept our own uploaded reference as the output: identical bytes
            # prove a mis-capture (a model cannot reproduce an input byte-for-byte).
            # ...and not ANY reference this pipeline ever uploads: a sibling item's exemplar
            # was captured as a "render" on kaspa (2026-09-10, md5 == version4/slide.png).
            ref_paths = [Path(r) for r in ref_list(item.get("ref"))]
            for d in project_folders.folders("reference_dirs"):    # subfolders included
                if d.is_dir():
                    ref_paths += [f for f in d.rglob("*") if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")]
            for rp in ref_paths:
                if not rp.exists() or rp.stat().st_size != len(buf):
                    continue
                if rp.read_bytes() == buf:
                    print(f"   REJECT: captured a reference file ({rp.name}), not a render "
                          f"({item['slug']}) - still waiting")
                    return False
            for sib in self.outdir.glob("*.png"):
                sb = sib.read_bytes()
                if len(sb) == len(buf) and sb == buf:
                    print(f"FAIL (dup of {sib.name}) {item['slug']}")
                    return False
            out_path.write_bytes(buf)
            print(f"OK {item['slug']} ({len(buf) // 1024} KB)")
            return True

        # PHASE 1: poll the LIVE DOM up to 80s (fast path).
        t0 = time.monotonic()
        while time.monotonic() - t0 < 80:
            page.wait_for_timeout(5000)
            src = pick_new()
            if src:
                page.wait_for_timeout(3000)
                src = pick_new() or src
                if finish(src):
                    page.wait_for_timeout(2000)
                    return True
            # The image cap answers in text within seconds; catch it here instead of spending
            # phase 2's reload/API waits on a render that will never come.
            for reply in self._assistant_texts()[asst_before:]:
                wait = image_limit_wait_s(reply)
                if wait is not None:
                    self.limit_wait_s = wait
                    print(f"   IMAGE CAP reply: \"{' '.join(reply.split())[:140]}\"")
                    return "limited"
        # PHASE 2: hung past 80s -> RELOAD to surface the server-side-finished image.
        print(f"   >80s no new image in live DOM (hung) -> reloading to capture {item['slug']}")
        reload_url = resolve_conv_url(page, conv_url)
        if is_real_conv(reload_url):
            conv_url = reload_url
        # PHASE 2a (2026-09-10): the render exists server-side even when the DOM never
        # shows it. Read it through the backend API first (up to ~3 min), no reload.
        t_api = time.monotonic()
        while time.monotonic() - t_api < 180:
            url = api_new_image_url(page, conv_url, send_time)
            if url:
                if finish(url):
                    page.wait_for_timeout(1000)
                    return True
                break          # found but rejected (ref/dup): fall through to the reload path
            page.wait_for_timeout(15000)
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
            src = pick_new()
            if src:
                fresh = api_fresh_ids(page, reload_url, send_time)
                if fresh is None or file_id(src) not in fresh:
                    print(f"   REJECT: reloaded-page image {file_id(src)[:24]} is not a render this "
                          f"conversation made after the send ({item['slug']}) - still waiting")
                    src = None
            if src and finish(src):
                page.wait_for_timeout(2000)
                return True
            page.wait_for_timeout(15000)
        print(f"FAIL (timeout) {item['slug']}")
        return False

    # ── registry hygiene (2026-09-17) ─────────────────────────────────────────
    def _register_born_chat(self) -> None:
        """Register the fresh chat this run just created (see the BIRTH REGISTRATION
        note in gen_one). Never raises; a failure leaves pending_fresh set."""
        assert self.page is not None
        reg = pool.confirm_and_register(self.page, self.purpose, self.batch, self.reg)
        if reg:
            self.navigated_url = reg["url"]
            self.pending_fresh = False
            self.born_url = reg["url"]
        else:
            print("   birth registration failed; will retry after the first "
                  "successful image (reconcile_chats lists it for review if both fail)")

    def _end_of_run(self, ok: int, fail: int) -> None:
        """End-of-run hygiene, called from a `finally` so a crash, a timeout or a kill
        cannot skip it:
        1. ZERO-IMAGE RULE: a chat born this run that holds no image is retired (a
           fresh chat is free; a stranded one is sidebar sprawl).
        2. Sweep the retired queue (rotated / dead / zero-image chats) while the
           browser is open. A sweep failure never blocks the run — anything missed
           stays queued for delete_chats.py (cleanup).
        3. Close the run's journal window (reconcile_chats' REVIEW class reads it)."""
        try:
            if self.born_url and pool.count_for_url(self.born_url, self.reg) == 0:
                pool.retire_url(self.born_url, "zero images: born this run, produced nothing", self.reg)
        except Exception as e:
            print("  [chat-pool] zero-image retire error: " + str(e).splitlines()[0])
        if self.sweep:
            try:
                assert self.page is not None, "no browser page"
                chat_delete.sweep_retired(self.page, self.reg)
            except Exception as e:
                print("  [chat-delete] sweep error: " + str(e).splitlines()[0])
        try:
            pool.journal_end(self.run_id, self.reg, ok=ok, fail=fail, born=self.born_url)
        except Exception as e:
            print("  [chat-pool] journal error: " + str(e).splitlines()[0])

    # ── fake mode (SANDBOX ONLY — the graph passes it under --test-sandbox) ───
    def gen_one_fake(self, item: Item) -> GenResult:
        out_path = self.out_path(item)
        if out_path.exists():
            print(f"SKIP (exists) {item['slug']}")
            return "skip"
        from PIL import Image, ImageDraw
        dims = {"ig-single": (1024, 1280)}.get(self.prefix, (1024, 1024))
        img = Image.new("RGB", dims, (10, 14, 30))
        dr = ImageDraw.Draw(img)
        dr.text((40, 40), f"FAKE SANDBOX {self.prefix}\n{item['image_id']}\n{item['slug']}", fill=(58, 244, 66))
        img.save(out_path)
        print(f"OK {item['slug']} (FAKE sandbox render)")
        return True

    # ── run a list ────────────────────────────────────────────────────────────
    def run(self, items: list[Item]) -> GenSummary:
        ok = skip = fail = 0
        results = []
        if self.fake:
            print(f"gen_images: {len(items)} images | purpose=\"{self.purpose}\" | "
                  "** FAKE SANDBOX MODE — no browser, placeholder renders **")
            for i, item in enumerate(items):
                r = self.gen_one_fake(item)
                ok, skip = ok + (r is True), skip + (r == "skip")
                results.append((item, r))
                self._emit(item, r)
                print(f"PROGRESS {int((i + 1) * 100 / len(items))}%")
            print(f"GEN DONE ok={ok} skip={skip} fail={fail}")
            return {"ok": ok, "skip": skip, "fail": fail}

        from playwright.sync_api import sync_playwright
        print(f"gen_images: {len(items)} images | purpose=\"{self.purpose}\" | "
              f"cap={pool.cap(self.reg)} | current count="
              f"{pool.count_for(self.purpose, self.reg)}")
        with sync_playwright() as p:
            browser = launch_profile_waiting(p)
            self.page = browser.new_page()
            self.run_id = pool.journal_start(self.purpose, self.batch, self.reg)
            try:
                for i, item in enumerate(items):
                    if self.out_path(item).exists():
                        print(f"SKIP (exists) {item['slug']}")
                        skip += 1
                        self._emit(item, "skip")
                        continue
                    self.ensure_chat()
                    r = self._after_limit(item, self.gen_one(item))
                    if r is False:
                        print("   retry once...")   # side-effect-safe for image gen
                        r = self._after_limit(item, self.gen_one(item))
                    if r is True:
                        if self.pending_fresh:
                            reg = pool.confirm_and_register(self.page, self.purpose, self.batch, self.reg)
                            if reg:
                                self.navigated_url = reg["url"]
                                self.pending_fresh = False
                        pool.record_image(self.purpose, self.reg)
                        ok += 1
                    elif r == "skip":
                        skip += 1
                    else:
                        fail += 1
                    self._emit(item, r)
                    print(f"PROGRESS {int((i + 1) * 100 / len(items))}%")
                print(f"\nDone: {ok + skip}/{len(items)} | {self.purpose} chat now "
                      f"{pool.count_for(self.purpose, self.reg)}/{pool.cap(self.reg)}")
            finally:
                # Success, exception and Ctrl-C alike: nothing born this run may outlive
                # it unregistered or, if it holds no image, at all.
                self._end_of_run(ok, fail)
                browser.close()
        print(f"GEN DONE ok={ok} skip={skip} fail={fail}")
        return {"ok": ok, "skip": skip, "fail": fail}

    def _emit(self, item: Item, r: GenResult) -> None:
        out = self.out_path(item)
        if r is True:
            print(f"IMG OK purpose={self.prefix} id={item['image_id']} "
                  f"slug={item['slug']} bytes={out.stat().st_size} out={out}")
        elif r == "skip":
            print(f"IMG SKIP purpose={self.prefix} id={item['image_id']} "
                  f"slug={item['slug']} (exists)")
        else:
            print(f"IMG FAIL purpose={self.prefix} id={item['image_id']} "
                  f"slug={item['slug']} reason=no-capture")


def main() -> None:
    ap = argparse.ArgumentParser(description="Pool-managed ChatGPT image generator (canonical Python port).")
    ap.add_argument("--list", required=True, help="items JSON path")
    ap.add_argument("--prefix", default="x-tweets", choices=["x-tweets", "yt-posts", "ig-single", "ig-carousel"])
    ap.add_argument("--images-base", default=None,
                    help="where post images go (default: images_base in the "
                         "project's .claude/chatgpt-image.json)")
    ap.add_argument("--registry", default=None, help="override the chat registry path (sandbox)")
    ap.add_argument("--batch", default=None,
                    help="the project's batch id to tie a fresh chat to "
                         "(delete_chats.py deletes it when the batch completes)")
    ap.add_argument("--fake", action="store_true", help="SANDBOX ONLY: placeholder renders, no browser")
    args = ap.parse_args()

    items = json.loads(Path(args.list).read_text(encoding="utf-8"))
    g = Generator(args.prefix, images_base=args.images_base, registry=args.registry, batch=args.batch, fake=args.fake)
    res = g.run(items)
    sys.exit(1 if res["fail"] else 0)


if __name__ == "__main__":
    main()
