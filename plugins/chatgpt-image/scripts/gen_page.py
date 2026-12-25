# gen_page.py — the ChatGPT page as gen_images' Generator works it: the composer, the click on it (with
# a screenshot, a cool-down and a second try when something covers it), reference uploads, the
# generated images on the page, going to a chat, and the modal dialog that can cover the composer.
# Moved out of gen_images.py (roadmap D3, order T16; the click D6, order T19), which imports every name
# here back, so `from gen_images import COMPOSER_SEL, dismiss_dialog` and the rest keep working.

from __future__ import annotations
import re
import time
from pathlib import Path
from typing import TYPE_CHECKING
from error_line import first_line
from gen_conv_api import is_real_conv
if TYPE_CHECKING:  # types only: nothing here runs, so importing this module needs no Playwright
    from collections.abc import Callable
    from playwright.sync_api import Locator, Page

# The 2026-09-27 ChatGPT UI (Chat/Work toggle) dropped #prompt-textarea: the composer is now a bare
# ProseMirror div (role=textbox, aria-label "Ask ChatGPT", no id/data-id). Old selectors kept first.
COMPOSER_SEL = ('#prompt-textarea, div[contenteditable="true"][data-id], '
                'div.ProseMirror[contenteditable="true"][role="textbox"]')
FILE_ID_RE = re.compile(r"id=(file_[A-Za-z0-9]+)")

_GET_GEN_IMGS_JS = """
() => Array.from(document.querySelectorAll('img')).map(i => i.src)
  .filter(s => s.includes('estuary/content') || s.includes('oaiusercontent'))
"""
GET_GEN_IMGS_JS = _GET_GEN_IMGS_JS  # public, so gen_images can import it back under its old private name

# The modal dialog (dismiss_dialog): how to find it and its buttons, and the buttons that close it.
_DIALOG_SEL = 'div[role="dialog"][data-state="open"], div[role="dialog"]'
_DIALOG_BUTTON_SEL = 'div[role="dialog"] button'
_CLOSING_BUTTON_TEXTS = (r"skip", r"no thanks", r"close", r"dismiss", r"done", r"prefer")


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


def click_composer(page: Page, slug: object, chat_url: str | None, cooldown_ms: int,
                   shoot: Callable[[object, str], None]) -> bool:
    """Click the composer. On a timeout (2026-11-09: a 429-throttled page whose composer
    is visible but covered), screenshot it (`shoot`), cool down, reload the chat, dismiss any
    modal and try ONCE more. False = a clean item failure (the caller's retry / rotate paths
    take over); this never raises, so one bad page can no longer kill a whole batch.
    Nothing has been sent yet at this point, so the retry cannot duplicate a render."""
    try:
        page.locator(COMPOSER_SEL).first.click(timeout=30000)
        return True
    except Exception as e:
        print(f"   composer click timed out ({first_line(e)[:70]})")
    shoot(slug, "composer-1")
    print(f"   cooling down {cooldown_ms // 1000}s, then reloading the chat once")
    page.wait_for_timeout(cooldown_ms)
    try:
        target = chat_url if is_real_conv(chat_url) else page.url
        goto_chat(page, target)
        dismiss_dialog(page)
        page.locator(COMPOSER_SEL).first.click(timeout=30000)
        print("   composer click OK after the cool-down")
        return True
    except Exception as e:
        print(f"   composer still not clickable ({first_line(e)[:70]})")
        shoot(slug, "composer-2")
        print(f"FAIL (composer not clickable) {slug}: prompt NOT sent")
        return False


def diag_shot(page: Page | None, folder: Path, prefix: str, slug: object, tag: str) -> None:
    """Screenshot + the first visible text, so a covered composer can be SEEN next
    time instead of guessed at. Written to `folder`, which must lie outside the repo (it is
    public): gen_images passes its DIAG_DIR, in %TEMP%. Never raises."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        shot = folder / f"{stamp}-{prefix}-{slug}-{tag}.png"
        assert page is not None, "no browser page"
        page.screenshot(path=str(shot))
        try:
            txt = " ".join(page.locator("body").inner_text(timeout=3000).split())[:300]
        except Exception:
            txt = "(body text unreadable)"
        print(f"   diag screenshot: {shot}")
        print(f"   diag page text: {txt}")
    except Exception as e:
        print("   diag screenshot failed: " + first_line(e)[:80])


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
        print("   ref upload failed:", first_line(e))
        return False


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
    that overlays the composer and hangs the next prompt. Tries, in order, until it is gone:
    Escape (three times), each named button, the first button, a reload. True = gone now."""
    try:
        if not _dialog_open(page):
            return False
        print("   modal dialog present -> dismissing")
        if _escaped(page) or _closed_by_a_named_button(page):
            return True
        if _clicked(page.locator(_DIALOG_BUTTON_SEL).first):
            page.wait_for_timeout(700)
        if _dialog_open(page):
            _reload(page)
        return not _dialog_open(page)
    except Exception:
        return False


def _dialog_open(page: Page) -> bool:
    return page.locator(_DIALOG_SEL).count() > 0


def _escaped(page: Page) -> bool:
    """Press Escape up to three times; True as soon as the dialog is gone."""
    for _ in range(3):
        page.keyboard.press("Escape")
        page.wait_for_timeout(700)
        if not _dialog_open(page):
            return True
    return False


def _closed_by_a_named_button(page: Page) -> bool:
    """Click each named button the dialog has, in order; True as soon as the dialog is gone."""
    for pat in _CLOSING_BUTTON_TEXTS:
        if _clicked(page.locator(_DIALOG_BUTTON_SEL, has_text=re.compile(pat, re.IGNORECASE)).first):
            page.wait_for_timeout(700)
            if not _dialog_open(page):
                return True
    return False


def _clicked(button: Locator) -> bool:
    """Click the button if the dialog has it (a click that fails is ignored); True if it was there."""
    if not button.count():
        return False
    try:
        button.click(timeout=4000)
    except Exception:
        pass
    return True


def _reload(page: Page) -> None:
    """Reload the page (a failed reload is ignored), then give it 3 s."""
    try:
        page.reload()
        page.wait_for_load_state("domcontentloaded")
    except Exception:
        pass
    page.wait_for_timeout(3000)
