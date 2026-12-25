# chat_delete.py — Python port of chat-delete.js (Wave 6 Lane 3 migration, 2026-08-09).
# Shared "delete a ChatGPT chat in the UI" routine for the image-gen pipeline.
#
# Why deletion at all: spent image chats were piling up in the ChatGPT sidebar (Mike,
# 2026-07-08). Chats are disposable — every generated image is downloaded to the project
# folder at generation time — so a chat that leaves the registry gets DELETED, not
# orphaned. The JS twin (chat-delete.js) was deleted 2026-11-27, once no JS
# script loaded it.
#
# TWO HARD RULES (Mike, 2026-07-22 — earned, do not relax):
#   1. TITLE GATE: the chat's LIVE title must start with "b-roll" or "social"
#      (chat_pool.TITLE_GATE_RE). Anything else is presumed a human's chat and is NEVER
#      deleted, no matter what the registry claims. Gated refusals return gated=True.
#   2. VERIFIED DELETE: after any delete path, the conversation must ACTUALLY be gone
#      (API 404). "The URL bounced" is not proof — bad ids bounce too, and for ~2 weeks
#      that false success let every real chat survive its own "deletion".
#
# The in-page fetch bodies stay LITERAL JS (page.evaluate) — moved verbatim from the
# battle-tested chat-delete.js so the hardening travels with the code.

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import chat_pool as pool
from error_line import first_line

if TYPE_CHECKING:  # types only: nothing here runs, so importing this module stays as it was
    from collections.abc import Iterator
    from typing import NotRequired, TypedDict

    from playwright.sync_api import Page

    # What _GET_CHAT_JS returns (title is null for an untitled chat), and what the functions below return.
    ChatStatus = TypedDict("ChatStatus", {"status": int, "title": NotRequired[str | None],
                                          "note": NotRequired[str]})
    DeleteResult = TypedDict("DeleteResult", {"ok": bool, "how": NotRequired[str], "note": NotRequired[str],
                                              "gated": NotRequired[bool]})
    HealResult = TypedDict("HealResult", {"healed": int, "failed": int, "deferred": NotRequired[bool]})
    RenameResult = TypedDict("RenameResult", {"ok": bool, "note": NotRequired[str]})  # what _RENAME_JS returns

CHAT_ID_RE = re.compile(r"/c/([a-z0-9-]+)", re.IGNORECASE)

_GET_CHAT_JS = r"""
async (cid) => {
  const s = await fetch('/api/auth/session', { credentials: 'include' })
    .then(r => (r.ok ? r.json() : null)).catch(() => null);
  const tok = s && s.accessToken;
  if (!tok) return { status: 0, note: 'no access token' };
  const r = await fetch('/backend-api/conversation/' + cid, {
    credentials: 'include', headers: { Authorization: 'Bearer ' + tok },
  });
  if (!r.ok) return { status: r.status };
  const j = await r.json();
  return { status: 200, title: j.title };
}
"""

_HIDE_JS = r"""
async (cid) => {
  const s = await fetch('/api/auth/session', { credentials: 'include' })
    .then(r => (r.ok ? r.json() : null)).catch(() => null);
  const tok = s && s.accessToken;
  if (!tok) return { status: 0, note: 'no access token' };
  const r = await fetch('/backend-api/conversation/' + cid, {
    method: 'PATCH',
    headers: { Authorization: 'Bearer ' + tok, 'Content-Type': 'application/json' },
    body: JSON.stringify({ is_visible: false }),
  });
  return { status: r.status };
}
"""

_RENAME_JS = r"""
async ({ cid, title }) => {
  const s = await fetch('/api/auth/session', { credentials: 'include' })
    .then(r => (r.ok ? r.json() : null)).catch(() => null);
  const tok = s && s.accessToken;
  if (!tok) return { ok: false, note: 'no access token' };
  const H = { Authorization: 'Bearer ' + tok, 'Content-Type': 'application/json' };
  const p = await fetch('/backend-api/conversation/' + cid, {
    method: 'PATCH', credentials: 'include', headers: H, body: JSON.stringify({ title }),
  });
  if (!p.ok) return { ok: false, note: 'PATCH HTTP ' + p.status };
  const back = await fetch('/backend-api/conversation/' + cid, { credentials: 'include', headers: H })
    .then(r => (r.ok ? r.json() : null)).catch(() => null);
  return back && back.title === title ? { ok: true } : { ok: false, note: 'rename did not stick' };
}
"""


def _try_click(page: Page, candidates: list[str], timeout: int = 3000) -> str | None:
    """Click the first visible candidate selector; return the selector used or None."""
    for sel in candidates:
        try:
            loc = page.locator(sel).first
            loc.wait_for(state="visible", timeout=timeout)
            loc.click()
            return sel
        except Exception:
            continue
    return None


RATE_LIMIT_WAITS_MS = (15000, 30000, 45000, 60000)   # HTTP 429 backoff (2026-09-17)


def _api_get_chat(page: Page, chat_id: str, waits: tuple[int, ...] = RATE_LIMIT_WAITS_MS) -> ChatStatus:
    """GET the conversation via the backend API. A 429 (burst rate limit — hit after ~14
    rapid deletes on 2026-09-17) backs off and retries before it is reported. `waits=()`
    returns the 429 at once (heal_titles: a backstop that defers instead of waiting)."""
    r = page.evaluate(_GET_CHAT_JS, chat_id)
    for wait in waits:
        if not (r and r.get("status") == 429):
            break
        print(f"   backend API 429 (rate limit) — waiting {wait // 1000}s")
        page.wait_for_timeout(wait)
        r = page.evaluate(_GET_CHAT_JS, chat_id)
    return r


# Public names for the scripts that use them: delete_chats.py, reconcile_chats.py, test_chat_lifecycle.py
api_get_chat = _api_get_chat
HIDE_JS = _HIDE_JS
RENAME_JS = _RENAME_JS


def delete_chat(page: Page, url: str) -> DeleteResult:
    """Delete one chat by /c/ URL. Returns {ok, how?, note?, gated?}; never raises."""
    m = CHAT_ID_RE.search(str(url or ""))
    if not m:
        return {"ok": False, "note": "not a /c/ chat url"}
    chat_id = m.group(1)

    # Gate first, via the API (a hidden/deleted chat 404s here regardless of UI state).
    try:
        pre = _api_get_chat(page, chat_id)
    except Exception as e:
        return {"ok": False, "note": "pre-check failed: " + first_line(e)}
    verdict = _gate_verdict(pre)
    if verdict:
        return verdict

    not_open = _open_chat(page, url)
    if not_open:
        return not_open
    by_ui = _delete_in_ui(page, chat_id)
    if by_ui:
        return by_ui
    return _delete_by_api(page, chat_id)


def _gate_verdict(pre: ChatStatus) -> DeleteResult | None:
    """What the pre-check's answer decides: the result to stop with (already gone, an HTTP error, or the title gate's
    refusal, rule 1), or None: the chat may be deleted."""
    if pre.get("status") == 404:
        return {"ok": True, "how": "already-gone"}
    if pre.get("status") != 200:
        note = f" {pre.get('note')}" if pre.get("note") else ""
        return {"ok": False, "note": f"pre-check HTTP {pre.get('status')}{note}"}
    if not pool.TITLE_GATE_RE.match(pre.get("title") or ""):
        return {"ok": False, "gated": True,
                "note": f"TITLE GATE: live title {(pre.get('title') or '')!r} does not "
                        "start with b-roll/social - refusing to delete"}
    return None


def _open_chat(page: Page, url: str) -> DeleteResult | None:
    """Open the chat at its url as given, then give the page 3 s. None once it is open; the result to stop with if the
    goto failed."""
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
    except Exception as e:
        return {"ok": False, "note": "goto failed: " + first_line(e)}
    page.wait_for_timeout(3000)
    return None


def _delete_in_ui(page: Page, chat_id: str) -> DeleteResult | None:
    """UI path: conversation options menu -> Delete -> confirm dialog. The result once a GET proves the chat gone;
    else None, after two Escape presses if the menu was opened."""
    opened = _try_click(page, [
        '[data-testid="conversation-options-button"]',
        'button[aria-label="Open conversation options"]',
        'button[aria-label*="conversation options" i]',
    ])
    if not opened:
        return None
    d = _try_click(page, [
        '[data-testid="delete-chat-menu-item"]',
        '[role="menuitem"]:has-text("Delete")',
        'div[role="menu"] :text-is("Delete")',
    ])
    if d:
        confirmed = _try_click(page, [
            '[data-testid="delete-conversation-confirm-button"]',
            'div[role="dialog"] button:has-text("Delete")',
        ], timeout=5000)
        if confirmed:
            gone = _verify_ui_delete(page, chat_id)
            if gone:
                return gone
    _close_menu(page)
    return None


def _verify_ui_delete(page: Page, chat_id: str) -> DeleteResult | None:
    """After the confirm click: wait for the page to leave the chat, then GET it. The result if the GET says 404; None
    if there was no redirect, the chat is still alive, or anything raised."""
    try:
        page.wait_for_url(lambda u: chat_id not in str(u), timeout=15000)
        # Redirect alone is NOT proof (rule 2) — verify it is really gone.
        try:
            post = _api_get_chat(page, chat_id)
        except Exception:
            post = None
        if post and post.get("status") == 404:
            return {"ok": True, "how": "ui"}
        # Still alive after the UI claimed success — fall to the API path.
    except Exception:
        pass  # no redirect — fall through to the API path
    return None


def _close_menu(page: Page) -> None:
    """Escape twice, each press on its own, to close what the UI path left open."""
    for _ in range(2):
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass


def _delete_by_api(page: Page, chat_id: str) -> DeleteResult:
    """API fallback: the same PATCH the ChatGPT UI issues on delete, asked again after each wait while it answers 429.
    A 404 was already deleted; a 200 is a delete once a GET proves it."""
    try:
        res = page.evaluate(_HIDE_JS, chat_id)
    except Exception as e:
        return {"ok": False, "note": "ui + api both failed: " + first_line(e)}

    for wait in RATE_LIMIT_WAITS_MS:            # 429 on the PATCH itself: back off, retry
        if not (res and res.get("status") == 429):
            break
        print(f"   backend API 429 on delete (rate limit) — waiting {wait // 1000}s")
        page.wait_for_timeout(wait)
        try:
            res = page.evaluate(_HIDE_JS, chat_id)
        except Exception as e:
            return {"ok": False, "note": "api retry failed: " + first_line(e)}
    if res and res.get("status") == 404:
        return {"ok": True, "how": "api", "note": "was already deleted"}
    if res and res.get("status") == 200:
        return _verify_api_delete(page, chat_id)
    return _patch_failed(res)


def _verify_api_delete(page: Page, chat_id: str) -> DeleteResult:
    """After a 200 on the PATCH: only a GET that says 404 makes it a delete (rule 2)."""
    try:
        post = _api_get_chat(page, chat_id)
    except Exception:
        post = None
    if post and post.get("status") == 404:
        return {"ok": True, "how": "api"}
    return {"ok": False,
            "note": "api PATCH returned 200 but the chat is still alive "
                    f"(post-check {post and post.get('status')})"}


def _patch_failed(res: ChatStatus | None) -> DeleteResult:
    """The result when the PATCH's last answer was neither a 200 nor a 404."""
    note = f" {res.get('note')}" if res and res.get("note") else ""
    return {"ok": False,
            "note": f"delete failed (ui selectors missed; api status "
                    f"{res and res.get('status')}{note})"}


def heal_titles(page: Page, reg_path: pool.RegPath = None) -> HealResult:
    """TITLE SELF-REPAIR (2026-07-30 backstop): re-assert the gated title on registry
    entries with VERIFIED-RENAME PROVENANCE only (a recorded `title` that itself passes
    the gate — written only after a read-back-verified rename, so the chat was provably
    ours). Healed gate-skipped entries requeue for deletion. No provenance = never touch.

    429 = STOP, defer the rest (2026-11-09, batch stock-market): this GETs every chat in
    the registry, and with the per-GET 429 backoff (up to 150 s each) one throttled sweep
    held the shared chatgpt profile ~half an hour AFTER its images were done, so Lane 3,
    holding the stage lock, crashed launching the profile. Healing is a backstop: anything
    not healed now is healed by the next sweep, and delete_chat's own live-title gate (it
    keeps the full backoff) still stands between a drifted title and a deletion."""
    reg = pool.status(reg_path)
    groups = [
        (reg.get("chats") or [], False, "active"),
        (reg.get("retired") or [], False, "retired"),
        (reg.get("title_gate_skipped") or [], True, "gate-skipped"),
    ]
    healed = failed = 0
    for c, m, requeue, tag in _with_provenance(groups):
        try:
            live = _api_get_chat(page, m.group(1), waits=())
        except Exception:
            continue
        if live and live.get("status") == 429:
            print("  [heal] backend API 429: healing deferred to the next sweep "
                  f"(healed {healed} so far)")
            return {"healed": healed, "failed": failed, "deferred": True}
        if not _title_drifted(live):
            continue
        r = _rename_back(page, m, c)
        if r and r.get("ok"):
            healed += 1
            _report_healed(c, live, tag, requeue, reg_path)
        else:
            failed += 1
            _report_failed(c, r, tag)
    return {"healed": healed, "failed": failed}


def _with_provenance(groups: list[tuple[list[pool.Chat], bool, str]]
                     ) -> Iterator[tuple[pool.Chat, re.Match[str], bool, str]]:
    """The entries heal_titles may touch, in turn, each with the match of its /c/ id, whether a heal requeues it, and
    its group's tag. Provenance is a recorded title that passes the gate; an entry without one, or without a /c/ url,
    is never touched."""
    for lst, requeue, tag in groups:
        for c in lst:
            title = c.get("title")
            if not title or not pool.TITLE_GATE_RE.match(title):
                continue  # no provenance — never touch
            m = CHAT_ID_RE.search(str(c.get("url") or ""))
            if not m:
                continue
            yield c, m, requeue, tag


def _title_drifted(live: ChatStatus) -> bool:
    """The live GET found the chat (200) with a title the gate no longer matches: the one case to heal."""
    if not live or live.get("status") != 200:
        return False  # gone or unreachable — the sweep handles it
    return not pool.TITLE_GATE_RE.match(live.get("title") or "")  # matched: compliant, nothing to heal


def _rename_back(page: Page, m: re.Match[str], c: pool.Chat) -> RenameResult:
    """Put the entry's recorded title back on the live chat (_RENAME_JS reads it back). An error is a failed rename,
    its first line the note."""
    try:
        return page.evaluate(_RENAME_JS, {"cid": m.group(1), "title": c.get("title")})
    except Exception as e:
        return {"ok": False, "note": first_line(e)}


def _report_healed(c: pool.Chat, live: ChatStatus, tag: str, requeue: bool, reg_path: pool.RegPath) -> None:
    """Say the entry was healed; a gate-skipped one is requeued for deletion, and that is said too."""
    print(f"  [heal] {tag} {c.get('purpose', '?')}: live title "
          f"{(live.get('title') or '')!r} -> {c.get('title')!r}")
    if requeue and pool.requeue_gate_skipped(c["url"], reg_path):
        print("         requeued for deletion (was title_gate_skipped)")


def _report_failed(c: pool.Chat, r: RenameResult, tag: str) -> None:
    print(f"  [heal] FAILED {tag} {c.get('purpose', '?')}: {c.get('url')} "
          f"- {r and r.get('note')}")


def sweep_retired(page: Page, reg_path: pool.RegPath = None) -> dict[str, int]:
    """Delete everything on the registry's `retired` list using an already-open,
    logged-in page. Successes leave the list; transient failures stay queued; title-gate
    refusals move to title_gate_skipped (retry can never succeed). Never raises.
    Heals drifted titles FIRST so a chat we verifiably renamed is never gate-refused
    just because ChatGPT's auto-title overwrote it."""
    try:
        heal_titles(page, reg_path)
    except Exception as e:
        print("  [heal] skipped: " + first_line(e))
    retired = pool.get_retired(reg_path)
    if not retired:
        return {"deleted": 0, "failed": 0, "gated": 0}
    print(f"\n[chat-delete] sweeping {len(retired)} retired chat(s)...")
    deleted = failed = gated = 0
    for c in list(retired):
        r = delete_chat(page, c.get("url", ""))
        if r.get("ok"):
            pool.remove_retired(c["url"], reg_path)
            deleted += 1
            note = f" - {r.get('note')}" if r.get("note") else ""
            print(f"  deleted ({r.get('how')}) {c.get('purpose', '?')}: {c['url']}{note}")
        elif r.get("gated"):
            pool.record_gate_skip(c, r.get("note"), reg_path)
            gated += 1
            print(f"  GATED {c.get('purpose', '?')}: {c['url']} - {r.get('note')}")
            print("     Left alive and OFF the delete queue (recorded in "
                  "title_gate_skipped). Delete manually if it truly is disposable.")
        else:
            failed += 1
            print(f"  FAILED {c.get('purpose', '?')}: {c.get('url')} - {r.get('note')} "
                  "(stays queued for the next sweep)")
        page.wait_for_timeout(1200)
    print(f"[chat-delete] sweep done: {deleted} deleted, {failed} still queued"
          + (f", {gated} REFUSED by the title gate (see title_gate_skipped)" if gated
             else "") + ".")
    return {"deleted": deleted, "failed": failed, "gated": gated}
