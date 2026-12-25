# gen_send.py — sending the prompt, for gen_images' Generator.gen_one: attaching its references, typing it
# (up to three tries until the composer holds all of it), Enter and then the send button, and the wait for
# the conversation's /c/ URL. Moved out of gen_images.py (roadmap D3, order T16).

from __future__ import annotations
import random
import time
from typing import TYPE_CHECKING
from error_line import first_line
from gen_conv_api import is_real_conv
from gen_page import COMPOSER_SEL, upload_ref
if TYPE_CHECKING:  # types only: nothing here runs, so importing this module needs no Playwright
    from playwright.sync_api import Page


def attach_refs(page: Page, ref: str | list[str] | tuple[str, ...]) -> bool:
    """Attach the item's references (upload_ref), then give the editor 5 s. False = they did not all attach."""
    if not upload_ref(page, ref):
        return False
    # let the editor finish re-rendering the attachment chip before typing: a
    # re-render mid-typing swallows the rest of the keystrokes (seen live 2026-09-10)
    page.wait_for_timeout(5000)
    return True


def type_prompt(page: Page, prompt: str) -> bool:
    """Type the prompt, up to three times, until the composer holds all of it (spaces folded). False = it never
    did (each miss is said)."""
    want = " ".join(prompt.split())
    for attempt in range(1, 4):
        got = _typed_once(page, prompt)
        if got == want:
            return True
        print(f"   composer text != prompt after typing (attempt {attempt}: got {len(got)} "
              f"chars, want {len(want)}); clearing and retyping")
    return False


def _typed_once(page: Page, prompt: str) -> str:
    """Clear the composer, type the prompt a key at a time, and give back what the composer holds (spaces
    folded; a read that fails gives "")."""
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
    for ch in prompt:
        page.keyboard.type(ch)
        page.wait_for_timeout(random.randint(45, 69))
    page.wait_for_timeout(1000)
    try:
        return " ".join(page.locator(COMPOSER_SEL).first.inner_text().split())
    except Exception:
        return ""


def send_prompt(page: Page) -> float | None:
    """Send what the composer holds, after a random pause. The send time (time.time() just before Enter, or
    again after the send button) when the message went; None when the composer still holds it."""
    page.wait_for_timeout(random.randint(6000, 9999))
    send_time = time.time()
    page.keyboard.press("Enter")
    # VERIFY THE SEND (2026-09-10 probe: in a fresh chat with an attachment, Enter no
    # longer submits; the prompt just sits in the composer). If the composer still holds
    # the prompt after 2 s, click the send button; if it still does, fail loudly.
    page.wait_for_timeout(2000)
    if not _composer_has_prompt(page):
        return send_time
    print("   Enter did not submit; clicking the send button")
    _click_send_button(page)
    page.wait_for_timeout(2500)
    if _composer_has_prompt(page):
        return None
    return time.time()


def _composer_has_prompt(page: Page) -> bool:
    """More than 40 characters still in the composer (spaces folded); a read that fails says no."""
    try:
        return len(" ".join(page.locator(COMPOSER_SEL).first.inner_text().split())) > 40
    except Exception:
        return False


def _click_send_button(page: Page) -> None:
    """Click the send button; a click that fails is said, and ignored."""
    btn = page.locator('button[data-testid="send-button"], button[aria-label*="Send"]').first
    try:
        btn.click(timeout=5000)
    except Exception as e:
        print(f"   send button click failed: {first_line(e)[:80]}")


def published_conv_url(page: Page) -> str | None:
    """The /c/ URL of the conversation the send started, once the page shows it (up to 45 s); else None, said."""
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
    return conv_url
