# chat_pool.py — Python port of chat-pool.js (Wave 6 Lane 3 migration, 2026-08-09).
# Shared helper for the ChatGPT image-chat registry (chatgpt-image-chats.json, next to the
# Chrome profile: see REG below).
#
# The registry file keeps the schema chat-pool.js wrote (the JS was deleted 2026-11-27,
# once nothing loaded it): same keys, same "Z"-suffixed ISO-millisecond timestamps,
# 2-space indent, so entries written by either era read the same. Do not "improve"
# the schema.
#
# TITLE CONVENTION + DELETION GATE (Mike, 2026-07-22): every automation-created chat is
# RENAMED at registration to start with "b-roll" (video b-roll purposes) or "social"
# (post images). That leading word is the ULTIMATE deletion gate: chat_delete refuses to
# delete any chat whose live title does not start with b-roll/social, so a human's
# personal chat can never be swept even if the registry is wrong. Do not widen the gate.
#
# Caller pattern (per image in a batch):
#   import chat_pool as pool
#   url = pool.get_active_url(purpose)            # None => open a fresh chatgpt.com/ chat
#   ... navigate (or open fresh) + SEND ...
#   if opened_fresh: pool.confirm_and_register(page, purpose, batch)   # AT BIRTH: right
#       after the first send lands (the conversation exists server-side from then on),
#       NOT after the first successful image. 2026-09-17: registering on success let every
#       post-send failure (capture timeout, dup reject, crash, kill) strand an auto-titled
#       chat the sweep could never see — 68 piled up in six weeks.
#   if saved_ok: pool.record_image(purpose)       # increment ONLY on a successful save
#   # dead/deleted stored chat: pool.mark_dead(purpose) then treat as fresh
#   ... end of run (in a finally): zero-image chat born this run -> retire_url; then
#       chat_delete.sweep_retired(page); journal_end.
#
# RUN JOURNAL (2026-09-17): every browser run records a [started, ended] window under the
# registry's `runs` list (journal_start/journal_end). reconcile_chats.py puts any
# UNREGISTERED live chat created inside a window on its REVIEW list — provenance by
# recorded time, never by title guessing — for Mike's per-URL decision. Never auto-deleted.
#
# ONE WAY TO OPEN THE PROFILE: launch_profile(p) for pipeline code, probe_session(name)
# for ad-hoc probes/diagnostics (registers + retires + sweeps whatever the probe created
# on exit). chatgpt-open-lint.py (beside this file) flags any other chatgpt.com/ open in a
# project.
#
# Retired chats are MOVED to `retired` (never silently dropped) and deleted in the UI by
# chat_delete.sweep_retired; anything missed is swept by delete_chats.py, which social-media's
# cleanup/cleanup.py runs (Python since 2026-09-17; delete-chats.js was deleted 2026-11-27).
#
# MACHINE-WIDE (2026-12-09): these tools moved from social-media/repurpose/ into the
# claude-toolkit repo. Every project on this machine drives the same ChatGPT account through
# the same Chrome profile, so the registry is no longer a file in one repo: it sits next to
# the profile. Its schema did not change.

from __future__ import annotations
import contextlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING
if TYPE_CHECKING:  # types only: nothing here runs, so importing this module stays as it was
    from collections.abc import Generator, Mapping
    from typing import Any, NotRequired, TypedDict
    from playwright.sync_api import BrowserContext, Page, Playwright
    RegPath = str | Path | None  # a registry file (gen_batch passes --registry as a str); None = REG
    Entry = dict[str, Any]  # one record of the registry file (a chat, a run, last_reconcile): parsed JSON
    ManualDelete = TypedDict("ManualDelete", {"url": str, "title": str, "at": str})
    Registered = TypedDict("Registered", {"url": str, "title": str, "unverified": NotRequired[bool]})
    Registry = TypedDict("Registry", {"cap": NotRequired[int], "chats": list[Entry], "retired": list[Entry],
        "title_gate_skipped": NotRequired[list[Entry]], "runs": NotRequired[list[Entry]],
        "last_reconcile": NotRequired[Entry], "manual_deletes": NotRequired[list[ManualDelete]]})

# %LOCALAPPDATA%\Google\Chrome\: the ONE chatgpt profile, and the registry beside it.
CHROME_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Google" / "Chrome"
PROFILE_DIR = str(CHROME_DIR / "chatgpt-profile")  # ONE profile
REG = CHROME_DIR / "chatgpt-image-chats.json"     # in the social-media repo root until 2026-12-09
JOURNAL_MAX = 100                                   # runs / manual_deletes kept (newest)

# The deletion gate: a chat is deletable ONLY if its live title starts with b-roll or
# social. Single source of truth — chat_delete imports this. Do not widen it.
TITLE_GATE_RE = re.compile(r"^(b-roll|social)\b", re.IGNORECASE)


def _now_iso_z() -> str:
    """JS `new Date().toISOString()` shape: 2026-08-09T14:03:22.123Z (the registry is
    shared with the JS stack; keep the timestamp format identical)."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")

_warned: set[str] = set()

def _warn_once(key: str, msg: str) -> None:
    if key not in _warned:
        _warned.add(key)
        print(msg)


def load(reg_path: RegPath = None) -> Registry:
    p = Path(reg_path) if reg_path else REG
    if reg_path is None and not p.exists():
        # Loud, not silent (2026-12-09): the registry moved out of the social-media repo, and a
        # missing one reads as empty, which forgets every chat it listed.
        _warn_once("missing", f"  [chat-pool] no chat registry at {p}: starting an EMPTY one. If this "
                              "machine already has one (it was in the social-media repo root until "
                              "2026-12-09), copy it here first, or the chats it lists are forgotten.")
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        d.setdefault("chats", [])
        d.setdefault("retired", [])
        return d
    except Exception as e:
        if p.exists():
            _warn_once("unreadable", f"  [chat-pool] WARNING: could not read the chat registry {p} "
                                     f"({str(e).splitlines()[0][:80]}): treating it as empty")
        return {"cap": 25, "chats": [], "retired": []}


def save(d: Registry, reg_path: RegPath = None) -> None:
    p = Path(reg_path) if reg_path else REG
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8", newline="\n")


def cap(reg_path: RegPath = None) -> int:
    return load(reg_path).get("cap") or 25


def get_active_url(purpose: str, reg_path: RegPath = None) -> str | None:
    """Active chat URL for a purpose if it still has room (count < cap); else None
    (caller opens fresh)."""
    d = load(reg_path)
    c = next((x for x in d["chats"] if x.get("purpose") == purpose), None)
    if c and (c.get("count") or 0) < (d.get("cap") or 25):
        return c["url"]
    return None


def count_for(purpose: str, reg_path: RegPath = None) -> int:
    c = next((x for x in load(reg_path)["chats"] if x.get("purpose") == purpose), None)
    return (c.get("count") or 0) if c else 0


def _push_retired(d: Registry, chat: Entry, reason: str) -> None:
    if not chat or not chat.get("url"):
        return
    if any(x.get("url") == chat["url"] for x in d["retired"]):
        return
    d["retired"].append({**chat, "retired_at": _now_iso_z(), "reason": reason})


def title_for(purpose: str) -> str:
    """Gated title for a purpose: "b-roll: <purpose>" for video b-roll purposes
    (anything with "broll" in the name), "social: <purpose>" for everything else."""
    prefix = "b-roll" if re.search(r"broll", purpose, re.IGNORECASE) else "social"
    return f"{prefix}: {purpose}"


def register_new_chat(purpose: str, url: str, batch: str | None = None, title: str | None = None,
                      reg_path: RegPath = None) -> None:
    """Replace-then-delete: any existing chat for this purpose moves to `retired`
    (queued for UI deletion) and the fresh one starts at count 0."""
    if not url or not re.search(r"chatgpt\.com/c/", url):
        print(f'  [chat-pool] refusing to register non-/c/ url for "{purpose}": {url}')
        return
    d = load(reg_path)
    for old in [x for x in d["chats"] if x.get("purpose") == purpose]:
        _push_retired(d, old, "rotated: replaced by a fresh chat")
    d["chats"] = [x for x in d["chats"] if x.get("purpose") != purpose]
    entry = {"purpose": purpose, "url": url, "count": 0, "created_at": _now_iso_z()}
    if batch:
        entry["batch"] = batch
    if title:
        entry["title"] = title
    d["chats"].append(entry)
    save(d, reg_path)
    print(f"  [chat-pool] new {purpose} chat registered: {url}" + (f" (batch {batch})" if batch else "")
          + (f' titled "{title}"' if title else ""))


# The in-page registration routine stays LITERAL JS (page.evaluate body) — it is the
# battle-tested code from chat-pool.js confirmAndRegister, moved verbatim so the
# hardening travels with it: API-confirmed conversation id (page.url() lied for ~2
# weeks, found 2026-07-22), the ±age adoption safety (never rename a human's chat),
# the auto-title race wait (2026-07-30), and the read-back-verified rename.
_CONFIRM_JS = r"""
async (wantTitle) => {
  const s = await fetch('/api/auth/session', { credentials: 'include' })
    .then(x => (x.ok ? x.json() : null)).catch(() => null);
  const tok = s && s.accessToken;
  if (!tok) return { error: 'no access token' };
  const H = { Authorization: 'Bearer ' + tok, 'Content-Type': 'application/json' };

  const urlId = (location.pathname.match(/\/c\/([a-z0-9-]+)/i) || [])[1] || null;
  let id = null;
  if (urlId) {
    const g = await fetch('/backend-api/conversation/' + urlId, { credentials: 'include', headers: H });
    if (g.ok) id = urlId;
  }
  if (!id) {
    const l = await fetch('/backend-api/conversations?offset=0&limit=1&order=updated',
      { credentials: 'include', headers: H });
    if (!l.ok) return { error: 'conversations list HTTP ' + l.status, urlId };
    const j = await l.json();
    if (!j.items || !j.items.length) return { error: 'conversations list empty', urlId };
    // SAFETY: only adopt the newest conversation if it was CREATED moments ago (this
    // run's fresh chat). An older chat that merely got updated could be Mike chatting
    // in parallel — renaming that would hijack a human's chat. Fail registration instead.
    const it = j.items[0];
    const ageMin = (Date.now() - new Date(it.create_time).getTime()) / 60000;
    if (!(ageMin >= -5 && ageMin <= 10)) {
      return { error: `newest conversation created ${Math.round(ageMin)}m ago — not this run's fresh chat, refusing to adopt/rename it`, urlId };
    }
    id = it.id;
  }

  // Wait out ChatGPT's ASYNC auto-title before renaming (2026-07-30 race): once it has
  // landed, our rename is the last write and sticks. Bounded; healTitles backstops.
  for (let i = 0; i < 9; i++) {
    const g = await fetch('/backend-api/conversation/' + id, { credentials: 'include', headers: H })
      .then(x => (x.ok ? x.json() : null)).catch(() => null);
    const t = g && g.title;
    if (t && !/^new chat$/i.test(t)) break;
    await new Promise(res => setTimeout(res, 5000));
  }

  // Rename to the gated title, then VERIFY it stuck — with retries. The single
  // immediate read-back shipped five false "rename did not stick" reports on
  // 2026-08-11 whose renames HAD landed (read-after-write lag), orphaning the
  // fresh chat. Retries tolerate the lag; a late auto-title overwrite gets
  // re-PATCHed (our write is then the last one and wins). Worst case ~21s.
  let got = null, verified = false, lastPatch = null;
  for (let a = 0; a < 7; a++) {
    if (a > 0) await new Promise(res => setTimeout(res, a * 1000));
    if (got === null || got !== wantTitle) {
      const p = await fetch('/backend-api/conversation/' + id, {
        method: 'PATCH', credentials: 'include', headers: H, body: JSON.stringify({ title: wantTitle }),
      }).catch(() => null);
      lastPatch = p ? p.status : 'network';
    }
    const back = await fetch('/backend-api/conversation/' + id, { credentials: 'include', headers: H })
      .then(x => (x.ok ? x.json() : null)).catch(() => null);
    got = back ? (back.title || '') : null;
    if (got === wantTitle) { verified = true; break; }
  }
  return { id, urlId, verified, got, lastPatch, mismatched: !!(urlId && urlId !== id) };
}
"""


def confirm_and_register(page: Page, purpose: str, batch: str | None = None,
                         reg_path: RegPath = None) -> Registered | None:
    """Confirm the REAL conversation id via the backend API, rename to the gated title,
    register the confirmed URL. Returns {url, title[, unverified]} or None (loud warn).

    2026-08-11 hardening: if the conversation id is known but the rename could not be
    VERIFIED after retries, the chat is registered ANYWAY with `title_unverified` —
    an unregistered chat is invisible to counting, rotation and cleanup (the orphan
    failure mode from gen_batch's first live run), while a registered-but-unverified
    one is merely re-checked at delete time by chat_delete's live-title gate, which
    is the ultimate safety either way."""
    title = title_for(purpose)
    try:
        r = page.evaluate(_CONFIRM_JS, title)
    except Exception as e:
        print(f'  [chat-pool] confirmAndRegister failed for "{purpose}": {str(e).splitlines()[0]}')
        return None
    if not r or (r.get("error") and not r.get("id")) or not r.get("id"):
        print(f'  [chat-pool] confirmAndRegister failed for "{purpose}": '
              f'{r.get("error") if r else "no result"} — chat NOT registered')
        return None
    if r.get("mismatched"):
        print(f'  [chat-pool] page.url() id {r.get("urlId")} != real conversation id '
              f'{r["id"]} — registered the REAL one')
    url = "https://chatgpt.com/c/" + r["id"]
    register_new_chat(purpose, url, batch, title, reg_path)
    result: Registered = {"url": url, "title": title}
    if not r.get("verified"):
        print(f'  [chat-pool] rename verification EXHAUSTED for "{purpose}" '
              f'(last read: {r.get("got")!r}, last PATCH: {r.get("lastPatch")}) — '
              f'registered WITH title_unverified so the pool still tracks it; '
              f'the delete-time live-title gate remains the safety')
        d = load(reg_path)
        for c in d["chats"]:
            if c.get("purpose") == purpose and c.get("url") == url:
                c["title_unverified"] = True
                c["title_last_read"] = r.get("got")
        save(d, reg_path)
        result["unverified"] = True
    return result


def record_image(purpose: str, reg_path: RegPath = None) -> None:
    """Increment the active chat's count, AFTER a successful image save."""
    d = load(reg_path)
    c = next((x for x in d["chats"] if x.get("purpose") == purpose), None)
    if c:
        c["count"] = (c.get("count") or 0) + 1
        save(d, reg_path)


def mark_dead(purpose: str, reg_path: RegPath = None) -> None:
    """Stored chat unreachable: retire it (through `retired`, never dropped) so a
    fresh one is made."""
    d = load(reg_path)
    dead = [x for x in d["chats"] if x.get("purpose") == purpose]
    if not dead:
        return
    for c in dead:
        _push_retired(d, c, "dead: unreachable in the UI")
    d["chats"] = [x for x in d["chats"] if x.get("purpose") != purpose]
    save(d, reg_path)
    print(f"  [chat-pool] retired dead {purpose} chat")


def retire(purpose: str, reason: str | None = None, reg_path: RegPath = None) -> int:
    """Retire a purpose's active chat(s) on demand (no replacement)."""
    d = load(reg_path)
    hits = [x for x in d["chats"] if x.get("purpose") == purpose]
    if not hits:
        return 0
    for c in hits:
        _push_retired(d, c, reason or "retired")
    d["chats"] = [x for x in d["chats"] if x.get("purpose") != purpose]
    save(d, reg_path)
    print(f"  [chat-pool] retired {purpose} chat ({reason or 'retired'})")
    return len(hits)


def count_for_url(url: str, reg_path: RegPath = None) -> int:
    c = next((x for x in load(reg_path)["chats"] if x.get("url") == url), None)
    return (c.get("count") or 0) if c else 0


def retire_url(url: str, reason: str | None = None, reg_path: RegPath = None) -> bool:
    """Retire ONE specific active chat by URL (no replacement). The end-of-run
    ZERO-IMAGE rule uses it: a chat born this run that holds no image is retired and
    swept — a fresh chat is free, a stranded one is sidebar sprawl."""
    d = load(reg_path)
    hit = next((x for x in d["chats"] if x.get("url") == url), None)
    if not hit:
        return False
    _push_retired(d, hit, reason or "retired")
    d["chats"] = [x for x in d["chats"] if x.get("url") != url]
    save(d, reg_path)
    print(f"  [chat-pool] retired {hit.get('purpose', '?')} chat ({reason or 'retired'}): {url}")
    return True


def queue_orphan(url: str, purpose: str, title: str, reason: str, reg_path: RegPath = None) -> bool:
    """Adopt a gate-titled ORPHAN (a live chat our automation renamed — the prefix is
    written only by confirm_and_register/heal — that no registry list knows) straight
    onto the delete queue. It never becomes the active chat: its count is unknown, so
    rotation would replace it anyway. The sweep's title gate still runs at delete time."""
    if not url or not TITLE_GATE_RE.match(title or ""):
        return False
    d = load(reg_path)
    known = [x.get("url") for x in d["chats"] + d["retired"] + d.get("title_gate_skipped", [])]
    if url in known:
        return False
    _push_retired(d, {"purpose": purpose, "url": url, "count": 0,
                      "created_at": _now_iso_z(), "title": title, "adopted": True}, reason)
    save(d, reg_path)
    print(f"  [chat-pool] orphan queued for deletion ({reason}): {url}")
    return True


# ── run journal (2026-09-17) ──────────────────────────────────────────────────
def journal_start(purpose: str, batch: str | None = None, reg_path: RegPath = None) -> str:
    """Open a run window: automation is DRIVING the profile from now until journal_end.
    reconcile_chats puts an unregistered chat created inside a window on REVIEW."""
    d = load(reg_path)
    runs = d.setdefault("runs", [])
    now = _now_iso_z()
    rid = f"{now}|{purpose}"
    runs.append({"id": rid, "purpose": purpose, "batch": batch, "started": now, "ended": None})
    del runs[:-JOURNAL_MAX]
    save(d, reg_path)
    return rid


def journal_end(rid: str | None, reg_path: RegPath = None, **fields: object) -> None:
    if not rid:
        return
    d = load(reg_path)
    for r in d.get("runs", []):
        if r.get("id") == rid:
            r["ended"] = _now_iso_z()
            r.update({k: v for k, v in fields.items() if v is not None})
            save(d, reg_path)
            return


def run_windows(reg_path: RegPath = None) -> list[tuple[str | None, str | None, Entry]]:
    """[(started, ended|None, run)] for the reconcile REVIEW class."""
    return [(r.get("started"), r.get("ended"), r) for r in load(reg_path).get("runs", [])
            if r.get("started")]


def set_last_reconcile(summary: Mapping[str, object], reg_path: RegPath = None) -> None:
    """Persist the latest reconcile counts (+ the review list) so cleanup's dry-run can
    show them without opening a browser."""
    d = load(reg_path)
    d["last_reconcile"] = {"at": _now_iso_z(), **summary}
    save(d, reg_path)


def record_manual_delete(url: str, title: str, reg_path: RegPath = None) -> None:
    """Audit trail for a chat Mike explicitly approved for deletion (delete_chats.py
    --approved-file): the only path that deletes a chat the registry never recorded."""
    d = load(reg_path)
    lst = d.setdefault("manual_deletes", [])
    lst.append({"url": url, "title": title, "at": _now_iso_z()})
    del lst[:-JOURNAL_MAX]
    save(d, reg_path)


# ── the ONE way to open the shared chatgpt-profile Chrome ────────────────────
def launch_profile(p: Playwright) -> BrowserContext:
    """Playwright (sync) persistent context on the shared chatgpt profile, with the
    stealth args every pipeline script used to copy by hand. One browser per profile:
    a second launch while a gen run holds it fails loudly, by design."""
    ctx = p.chromium.launch_persistent_context(
        PROFILE_DIR, channel="chrome", headless=False, ignore_default_args=["--enable-automation"],
        args=["--disable-blink-features=AutomationControlled"], no_viewport=True)
    ctx.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    return ctx


@contextlib.contextmanager
def probe_session(name: str, reg_path: RegPath = None) -> Generator[Page]:
    """For ad-hoc probes/diagnostics that drive chatgpt.com by hand (the 2026-09-10
    kaspa-lane3-fix probes left 4 untitled chats behind). Yields an authed page on
    chatgpt.com/ inside a journal window; on exit the conversation the probe is ON
    (page.url has /c/) is registered under purpose `probe-<name>` (gated title), retired
    and swept, so a probe cannot strand a chat. A probe that creates several chats must
    confirm_and_register + retire_url each one itself before moving on."""
    from playwright.sync_api import sync_playwright
    import chat_delete  # local import: chat_delete imports this module
    purpose = f"probe-{name}"
    with sync_playwright() as p:
        ctx = launch_profile(p)
        page = ctx.new_page()
        rid = journal_start(purpose, "_probe", reg_path)
        try:
            page.goto("https://chatgpt.com/", wait_until="domcontentloaded")
            yield page
        finally:
            try:
                if "/c/" in page.url:
                    reg = confirm_and_register(page, purpose, "_probe", reg_path)
                    if reg:
                        retire_url(reg["url"], "probe session ended", reg_path)
                else:
                    print(f"  [probe] not on a /c/ conversation at exit ({page.url}); "
                          "nothing to register — if the probe created chats elsewhere, "
                          "reconcile_chats will list them for review")
                chat_delete.sweep_retired(page, reg_path)
            except Exception as e:
                print("  [probe] exit cleanup error: " + str(e).splitlines()[0])
            journal_end(rid, reg_path)
            try:
                ctx.close()
            except Exception:
                pass


def get_retired(reg_path: RegPath = None) -> list[Entry]:
    return load(reg_path)["retired"]


def remove_retired(url: str, reg_path: RegPath = None) -> None:
    d = load(reg_path)
    before = len(d["retired"])
    d["retired"] = [x for x in d["retired"] if x.get("url") != url]
    if len(d["retired"]) != before:
        save(d, reg_path)


def record_gate_skip(chat: Entry, note: str | None, reg_path: RegPath = None) -> None:
    """A retired chat the title gate refused: off the retired queue (retry can never
    succeed) but kept on record for a human."""
    d = load(reg_path)
    d["retired"] = [x for x in d["retired"] if x.get("url") != chat.get("url")]
    skipped = d.setdefault("title_gate_skipped", [])
    if not any(x.get("url") == chat.get("url") for x in skipped):
        skipped.append({**chat, "gate_skipped_at": _now_iso_z(), "gate_note": note})
    save(d, reg_path)


def requeue_gate_skipped(url: str, reg_path: RegPath = None) -> bool:
    """A gate-skipped chat whose live title was HEALED back: requeue for deletion.
    Only heal_titles calls this, only for verified-rename provenance."""
    d = load(reg_path)
    hit = next((x for x in d.get("title_gate_skipped", []) if x.get("url") == url), None)
    if not hit:
        return False
    d["title_gate_skipped"] = [x for x in d.get("title_gate_skipped", []) if x.get("url") != url]
    chat = {k: v for k, v in hit.items() if k not in ("gate_skipped_at", "gate_note")}
    _push_retired(d, chat, "requeued: live title healed back to the gated title")
    save(d, reg_path)
    return True


def status(reg_path: RegPath = None) -> Registry:
    return load(reg_path)
