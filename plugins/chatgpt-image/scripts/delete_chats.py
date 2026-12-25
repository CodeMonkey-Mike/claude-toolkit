# delete_chats.py — delete no-longer-needed ChatGPT image chats (registry:
# chat_pool.REG, machine-wide) and RECONCILE the registry against the live account in
# the SAME browser session. Python port of delete-chats.js (2026-09-17; the JS twin
# was deleted 2026-11-27). Spawned by social-media's cleanup/cleanup.py after its
# file targets; also a CLI.
#
# Sources of the deletion plan:
#   1. `retired`        chats the gen scripts rotated out / marked dead / born empty but
#                       failed to delete in their own end-of-run sweep
#   2. gate-skipped     entries WITH verified-rename provenance (ChatGPT's auto-title
#                       overwrote our rename): the sweep heals + requeues + deletes them
#   3. batch completed  a chat whose `batch` is completed/archived in the project's batches
#                       file ("batches_file" in .claude/chatgpt-image.json; social-media:
#                       batches.json) is retired and deleted. No `batch` = evergreen purpose
#                       (rotation-only); a `batch` matching no entry is kept, and so is every
#                       chat when the project names no batches file
#   4. --retire <p>     a purpose's active chat, on request (one-offs without a batch)
#   5. --approved-file  chats MIKE explicitly approved, by URL (the pick-list flow): the
#                       ONLY path that deletes a chat the registry never recorded. Each
#                       is renamed to a gated title first (so chat_delete's live-title
#                       gate still stands), deleted, verified 404, and logged under the
#                       registry's `manual_deletes`. Never run from cleanup.
#
# After the sweep, reconcile_chats.run_reconcile lists the whole account and reports
# DEAD / DRIFTED / ORPHAN / REVIEW (see that file); --fix lets it apply the safe repairs
# (cleanup passes --fix), and any orphan it queues is swept in the same session. REVIEW
# items are never touched: unregistered chats need Mike's per-URL approval.
#
# The two hard rules of chat_delete (live-title gate + verified 404) apply to every path.
#
# Usage: python delete_chats.py [--dry-run] [--retire <purpose>]...
#                                [--approved-file <json>] [--no-reconcile]
#                                [--fix] [--since YYYY-MM-DD] [--registry <p>]
#   --dry-run   print the plan + the last reconcile summary; no browser, registry untouched
# Opens the shared chatgpt-profile Chrome on a live run — do NOT run while an image-gen
# batch is in flight (a locked profile fails loudly; everything stays queued).

from __future__ import annotations
import argparse
import io
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chat_pool as pool          # noqa: E402
import chat_delete                # noqa: E402
import reconcile_chats            # noqa: E402
import project_folders            # noqa: E402
from error_line import first_line

if TYPE_CHECKING:  # types only: nothing here runs, so importing this module stays as it was
    from collections.abc import Collection
    from playwright.sync_api import Page

    class Planned(pool.Chat):
        """A chat of the plan: a copy, with why it is deleted."""
        why: str

    # build_plan: (every chat to delete, with its why), (active chats to retire first, why), the active chats kept
    Plan = tuple[list[Planned], list[tuple[pool.Chat, str]], list[pool.Chat]]

if isinstance(sys.stdout, io.TextIOWrapper) and isinstance(sys.stderr, io.TextIOWrapper):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

TERMINAL = {"completed", "archived"}

if TYPE_CHECKING:  # types only, for the functions split out below (order T16): parsed JSON, and the browser session
    from playwright.sync_api import BrowserContext, Playwright


def batch_status_map() -> dict[str, object]:
    batches = project_folders.folder("batches_file")
    if batches is None:
        print("  no batches file named (batches_file in .claude/chatgpt-image.json) — "
              "batch-completion retirement skipped.")
        return {}
    try:
        raw = json.loads(batches.read_text(encoding="utf-8"))
        arr = raw if isinstance(raw, list) else raw.get("batches") or []
        return {str(b["batch"]).lower(): b.get("status") for b in arr if b.get("batch")}
    except Exception:
        print(f"  WARNING: could not read {batches.name} — batch-completion retirement "
              "skipped.")
        return {}


def build_plan(reg: pool.Registry, statuses: dict[str, object], retire_purposes: set[str]) -> Plan:
    plan = _previously_retired(reg.get("retired") or []) + _healable(reg.get("title_gate_skipped") or [])
    to_retire: list[tuple[pool.Chat, str]] = []
    for c in reg.get("chats") or []:
        why = _retire_reason(c, statuses, retire_purposes)
        if why is not None:
            to_retire.append((c, why))
            plan.append({**c, "why": why})
    retiring = {c.get("url") for c, _ in to_retire}
    kept = [c for c in reg.get("chats") or [] if c.get("url") not in retiring]
    return plan, to_retire, kept


def _previously_retired(retired: list[pool.Chat]) -> list[Planned]:
    """The plan's first source: each chat already on the retired list, as a copy with its reason as the why."""
    plan: list[Planned] = []
    for c in retired:
        plan.append({**c, "why": c.get("reason") or "previously retired"})
    return plan


def _healable(skipped: list[pool.Chat]) -> list[Planned]:
    """The plan's second source: each gate-skipped chat whose recorded title passes the gate (our verified rename,
    which the sweep heals back before it deletes), as a copy with its why."""
    plan: list[Planned] = []
    for c in skipped:
        if c.get("title") and "title" in c and pool.TITLE_GATE_RE.match(c["title"]):
            plan.append({**c, "why": "gate-skipped, healable (title drifted off the "
                                     "verified rename)"})
    return plan


def _retire_reason(c: pool.Chat, statuses: dict[str, object], retire_purposes: set[str]) -> str | None:
    """The plan's third source: why an active chat retires now (its batch is completed or archived, or its purpose was
    asked for with --retire), or None: it is kept."""
    st = statuses.get(str(c.get("batch")).lower()) if c.get("batch") else None
    if c.get("batch") and "batch" in c and st in TERMINAL:
        return f"batch {c['batch']} {st}"
    elif c.get("purpose") in retire_purposes:
        return "retired on request (--retire)"
    return None


def print_last_reconcile(lr: pool.LastReconcile | None) -> None:
    if not lr:
        print("  last reconcile: never run — a live cleanup (or reconcile_chats.py) "
              "runs it")
        return
    at = reconcile_chats.ts(lr.get("at"))
    age = ""
    if at:
        h = (datetime.now(timezone.utc) - at).total_seconds() / 3600
        age = f"{h:.0f}h ago" if h < 48 else f"{h / 24:.0f}d ago"
    print(f"  last reconcile ({str(lr.get('at'))[:16]}Z, {age}): live={lr.get('live')} "
          f"dead={lr.get('dead')} drifted={lr.get('drifted')} orphans={lr.get('orphans')} "
          f"review={lr.get('review')} queued={lr.get('queued')}")
    rl = lr.get("review_list") or []
    for r in rl[:20]:
        print(f"    REVIEW  \"{r.get('title')}\" https://chatgpt.com/c/{r.get('id')} "
              f"({r.get('why')})")
    if len(rl) > 20:
        print(f"    ... {len(rl) - 20} more on the registry's last_reconcile.review_list")
    if rl:
        print("    (review items are never auto-deleted: approve per URL with "
              "--approved-file <json>)")


def approved_deletes(page: Page, path: str, reg_path: pool.RegPath = None) -> tuple[int, int]:
    """Delete exactly the chats Mike approved. File: {"approved": [url|id, ...]} or a
    bare list. Rename-to-gated first (an explicit, logged write), then the standard
    verified delete."""
    items = _read_approved(path)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    gated = f"social: approved-delete {stamp}"
    ok = fail = 0
    listed = _listed(items)
    print(f"\n[approved] {len(listed)} chat(s) approved by Mike ({path})")
    for u in listed:
        if _delete_approved_item(page, u, stamp, gated, reg_path):
            ok += 1
        else:
            fail += 1
    print(f"[approved] done: {ok} deleted, {fail} failed/skipped")
    return ok, fail


def _read_approved(path: str) -> object:
    """What the approved file lists, as parsed: its "approved" when the file holds an object, else the whole file."""
    raw: object = json.loads(Path(path).read_text(encoding="utf-8"))
    return raw.get("approved") if isinstance(raw, dict) else raw


def _listed(items: object) -> Collection[object]:
    """The approved items, to count and go through: a list's own, an object's keys or a text's characters; none when
    there is nothing. A number has no length: the error is the one len() gives."""
    if not items:
        return []
    if not isinstance(items, (list, dict, str)):
        raise TypeError(f"object of type {type(items).__name__!r} has no len()")
    return items


def _delete_approved_item(page: Page, u: object, stamp: str, gated: str, reg_path: pool.RegPath) -> bool:
    """One approved item, from its chat id to the delete: True when the chat is gone, False when it was skipped, failed
    a check, or its delete failed. Only a delete that was tried is followed by the pace."""
    cid = _chat_id(u)
    if not cid:
        print(f"  SKIP not a chat url/id: {u}")
        return False
    url = f"https://chatgpt.com/c/{cid}"
    pre = _pre_check(page, cid)
    if pre.get("status") == 404:
        print(f"  already gone: {url}")
        return True
    if pre.get("status") != 200:
        print(f"  FAILED pre-check HTTP {pre.get('status')} {pre.get('note') or ''}: {url}")
        return False
    title = pre.get("title") or ""
    if not pool.TITLE_GATE_RE.match(title):
        r = _rename_to_gated(page, cid, gated)
        if not (r and r.get("ok")):
            print(f"  FAILED rename-before-delete ({r and r.get('note')}): "
                  f"\"{title}\" {url} — left alive")
            return False
    deleted = _delete_and_record(page, url, title, stamp, gated, reg_path)
    page.wait_for_timeout(2500)      # pace: a burst of deletes trips the API's 429
    return deleted


def _chat_id(u: object) -> str | None:
    """The chat id of one approved item: from its /c/ url, else the item itself when it is a bare id."""
    return reconcile_chats.cid_of(str(u)) or (str(u) if re.fullmatch(r"[a-z0-9-]{8,}", str(u))
                                         else None)


def _pre_check(page: Page, cid: str) -> chat_delete.ChatStatus:
    """The chat's live state before anything is done to it. An error is status 0, its first line the note."""
    try:
        return chat_delete.api_get_chat(page, cid)
    except Exception as e:
        return {"status": 0, "note": first_line(e)}


def _rename_to_gated(page: Page, cid: str, gated: str) -> chat_delete.RenameResult | None:
    """Rename the chat to the gated title. When the rename's own read-back says no, read the chat again after 3, 6 and
    10 s: a gated title there counts as renamed ({"ok": True}). Else the rename's answer (an error: ok False, its
    first line the note)."""
    r: chat_delete.RenameResult | None
    try:
        r = page.evaluate(chat_delete.RENAME_JS, {"cid": cid, "title": gated})
    except Exception as e:
        r = {"ok": False, "note": first_line(e)}
    if not (r and r.get("ok")):
        # The PATCH usually landed; the single read-back lags (2026-09-17: five
        # "did not stick" under a 429 storm were all renamed). Re-read with backoff.
        for wait in (3000, 6000, 10000):
            page.wait_for_timeout(wait)
            back = chat_delete.api_get_chat(page, cid)
            if back.get("status") == 200 and pool.TITLE_GATE_RE.match(back.get("title") or ""):
                r = {"ok": True}
                break
    return r


def _delete_and_record(page: Page, url: str, title: str, stamp: str, gated: str, reg_path: pool.RegPath) -> bool:
    """The standard verified delete. Done: logged under the registry's manual_deletes with the chat's own title, True.
    Not done: queued for the next sweep under the gated title, False."""
    res = chat_delete.delete_chat(page, url)
    if res.get("ok"):
        pool.record_manual_delete(url, title, reg_path)
        print(f"  deleted ({res.get('how')}) \"{title}\": {url}")
        return True
    # Renamed but not deleted: queue it so the next sweep finishes the job.
    pool.queue_orphan(url, "approved-delete", gated,
                      f"approved by Mike {stamp}, delete failed once", reg_path)
    print(f"  FAILED \"{title}\": {url} - {res.get('note')} (queued for the next sweep)")
    return False


def main() -> None:
    args = _parser().parse_args()
    reg_path = Path(args.registry) if args.registry else None

    reg = pool.status(reg_path)
    statuses = batch_status_map()
    plan, to_retire, kept = build_plan(reg, statuses, set(args.retire))
    _print_plan(plan, kept, args.dry_run)

    if args.dry_run:
        print_last_reconcile(reg.get("last_reconcile"))
        print("\n  [dry-run] nothing deleted, registry untouched.")
        return

    for c, why in to_retire:
        pool.retire_url(c["url"], why, reg_path)

    since = None
    if args.since:
        since = datetime.fromisoformat(args.since).replace(tzinfo=timezone.utc)

    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = _open_profile(p)
        failed = _browser_session(browser, reg_path, args.approved_file, args.no_reconcile, args.fix, since)
    if failed:
        sys.exit(1)


def _parser() -> argparse.ArgumentParser:
    """The command line (social-media's cleanup passes --dry-run or --fix)."""
    ap = argparse.ArgumentParser(description="Delete spent ChatGPT image chats and "
                                             "reconcile the registry (one browser session).")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--retire", action="append", default=[], metavar="PURPOSE",
                    help="also queue this purpose's active chat")
    ap.add_argument("--approved-file", default=None,
                    help="JSON of chat URLs/ids Mike explicitly approved for deletion")
    ap.add_argument("--no-reconcile", action="store_true")
    ap.add_argument("--fix", action="store_true",
                    help="let the reconcile pass apply its safe repairs (cleanup does)")
    ap.add_argument("--since", default=None,
                    help="YYYY-MM-DD: reconcile REVIEW widened to chats created since")
    ap.add_argument("--registry", default=None, help="alternate registry path (tests)")
    return ap


def _print_plan(plan: list[Planned], kept: list[pool.Chat], dry_run: bool) -> None:
    """The plan as printed: each chat to delete (its purpose, why and url), then how many active chats are kept."""
    if not plan:
        print(f"  No chats to delete. ({len(kept)} active chat(s) kept.)")
    else:
        print(f"  {'Would delete' if dry_run else 'Deleting'} {len(plan)} chat(s):")
        for p in plan:
            print(f"    {(p.get('purpose') or '?'):30} — {p['why']}\n      {p.get('url')}")
        print(f"  Keeping {len(kept)} active chat(s) (evergreen, active batch, or "
              "unregistered batch).")


def _open_profile(p: Playwright) -> BrowserContext:
    """The shared chatgpt-profile browser. One that will not open (an image-gen run holds it) is said, and the run
    exits 1, still inside the Playwright session."""
    try:
        return pool.launch_profile(p)
    except Exception as e:
        print("  ERROR: could not open the chatgpt-profile browser (in use by an "
              "image-gen run?).")
        print("  " + first_line(e))
        print(f"  Retired chats stay queued; re-run later: python \"{Path(__file__).resolve()}\"")
        sys.exit(1)


def _browser_session(browser: BrowserContext, reg_path: pool.RegPath, approved_file: str | None,
                     no_reconcile: bool, fix: bool, since: datetime | None) -> int:
    """The work in the one browser session: the sweep, the approved deletes, the reconcile and the sweep of what it
    queued. The browser is closed whatever happens (an Exception from the close is swallowed). Returns how many
    failed."""
    failed = 0
    try:
        page = browser.new_page()
        # Land on the chatgpt.com origin first: the title-gate pre-check fetches a
        # RELATIVE url, which has no origin on about:blank (Mike 2026-07-28).
        page.goto("https://chatgpt.com/", wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(3000)
        r = chat_delete.sweep_retired(page, reg_path)
        failed += r.get("failed", 0)
        if approved_file:
            failed += approved_deletes(page, approved_file, reg_path)[1]
        if not no_reconcile:
            print("\n--- reconcile (registry vs live account) ---")
            summary = reconcile_chats.run_reconcile(page, reg_path, fix=fix,
                                                    since=since)
            fx = summary.get("fixed") or {}
            if fx.get("queued_orphans") or fx.get("cleared_dead"):
                print("\n[chat-delete] sweeping what reconcile just queued "
                      "(adopted orphans / dead slots)...")
                failed += chat_delete.sweep_retired(page, reg_path).get("failed", 0)
    finally:
        try:
            browser.close()
        except Exception:
            pass
    return failed


if __name__ == "__main__":
    main()
