# gen_notice.py — ChatGPT's usage-limit NOTICE: text on the page itself, not a reply in the chat. Seen live 2027-01-01
# (social-media batch 2027-pumps): the page said no usage was left until 7:01 pm and took no message, the generator
# looked for a cap only in the replies, and the log said "message never submitted", then "timeout" in a fresh chat.

from __future__ import annotations
import re
from datetime import datetime
from typing import TYPE_CHECKING
from gen_image_cap import LIMIT_DEFAULT_WAIT_S, clock_wait_s, image_limit_wait_s, stated_wait_s
if TYPE_CHECKING:  # types only: nothing here runs, so importing this module needs no Playwright
    from playwright.sync_api import Page

# Every text on the page that is ChatGPT's own. Left out: the messages (an old cap reply, a prompt about limits), the
# composer's draft, and the sidebar (chat titles).
PAGE_NOTICES_JS = """
() => {
  const skip = '[data-message-author-role], [contenteditable="true"], textarea, nav, aside, script, style, noscript';
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const out = [];
  for (let n = walk.nextNode(); n; n = walk.nextNode()) {
    const el = n.parentElement;
    if (el && !el.closest(skip) && el.getClientRects().length && n.data.trim()) out.push(n.data.trim());
  }
  return out.join(' ');
}
"""
# The exact words of the notice were not kept, so this takes the ways of saying that the usage is spent.
NOTICE_RE = re.compile(
    r"\b(?:no|out of)\s+(?:more\s+)?(?:\w+\s+)?(?:usage|messages|images)\b(?:\s+(?:left|remaining))?|"
    r"\b(?:hit|reached)\s+(?:the|your)\s+(?:[\w-]+\s+){0,3}limit|\busage limit (?:reached|hit)|"
    r"\blimit (?:resets|will reset)", re.I)
UNTIL_RE = re.compile(r"\b(?:until|after|resets?\s+at|again\s+at)\s+(\d{1,2}):(\d{2})\s*([AaPp])?\.?\s*[Mm]?\.?", re.I)
NEARBY = 200  # a time counts only this close to the notice's words


def notice_wait_s(text: str, now: datetime | None = None) -> tuple[str, int] | None:
    """The usage-limit notice in the page's text and the seconds to wait for it, or None when there is none."""
    t = " ".join(text.split())
    found = NOTICE_RE.search(t)
    if found is None:
        wait = image_limit_wait_s(t, now)
        return None if wait is None else (t[:NEARBY], wait)
    said = t[max(0, found.start() - 40):found.end() + NEARBY]
    until = UNTIL_RE.search(said)
    wait = clock_wait_s(until, now or datetime.now()) if until else None
    if wait is None:
        wait = stated_wait_s(said)
    return said, LIMIT_DEFAULT_WAIT_S if wait is None else wait


def page_notice(page: Page) -> tuple[str, int] | None:
    """notice_wait_s of the page as it is now; None too when the page can't be read."""
    try:
        text = page.evaluate(PAGE_NOTICES_JS)
    except Exception:
        return None
    return notice_wait_s(text) if isinstance(text, str) else None
