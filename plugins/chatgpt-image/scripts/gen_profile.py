# gen_profile.py — launching the shared chatgpt Chrome profile for gen_images, waiting while another
# process still holds it. Moved out of gen_images.py unchanged (roadmap D3, order T16), which imports
# every name here back, so `gen_images.launch_profile_waiting` keeps working.

from __future__ import annotations
import time
from typing import TYPE_CHECKING
import chat_pool as pool
if TYPE_CHECKING:  # types only: nothing here runs, so importing this module needs no Playwright
    from playwright.sync_api import BrowserContext, Playwright

PROFILE_WAIT_S = 1800      # max wait for another process to let go of the chatgpt profile
PROFILE_POLL_S = 30


def _profile_busy(exc: Exception) -> bool:
    """Chrome hands a second launch on a profile that is already open to the running
    browser ("Opening in existing browser session") and Playwright reports the target as
    closed. That is contention, not a broken profile."""
    s = str(exc)
    return "existing browser session" in s or "has been closed" in s


profile_busy = _profile_busy  # public, so gen_images can import it back under its old private name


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
