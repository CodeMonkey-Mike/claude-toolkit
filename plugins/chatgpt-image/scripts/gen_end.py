# gen_end.py — what an image run leaves tidy when it ends, for gen_images' Generator.run.
#   - End of run, in a `finally` (crash/kill-proof): a chat born this run that holds
#     zero images is retired; chat_delete.sweep_retired runs (a sweep failure never
#     blocks the run); the run's journal window closes (reconcile_chats reads it).
# Moved out of gen_images.py (roadmap D6, order T19), where Generator._end_of_run calls it. The one sweep after a
# whole batch, sweep_once, is still there: it opens chatgpt.com, and only the files chatgpt-open-lint.py lists may.

from __future__ import annotations
from typing import TYPE_CHECKING
import chat_delete
import chat_pool as pool
from error_line import first_line
if TYPE_CHECKING:  # types only: nothing here runs, so importing this module needs no Playwright
    from playwright.sync_api import Page


def end_of_run(page: Page | None, reg: pool.RegPath, *, run_id: str | None, born_url: str | None, sweep: bool,
               ok: int, fail: int) -> None:
    """End-of-run hygiene, called from a `finally` so a crash, a timeout or a kill
    cannot skip it:
    1. ZERO-IMAGE RULE: a chat born this run that holds no image is retired (a
       fresh chat is free; a stranded one is sidebar sprawl).
    2. Sweep the retired queue (rotated / dead / zero-image chats) while the
       browser is open. A sweep failure never blocks the run — anything missed
       stays queued for delete_chats.py (cleanup).
    3. Close the run's journal window (reconcile_chats' REVIEW class reads it)."""
    try:
        if born_url and pool.count_for_url(born_url, reg) == 0:
            pool.retire_url(born_url, "zero images: born this run, produced nothing", reg)
    except Exception as e:
        print("  [chat-pool] zero-image retire error: " + first_line(e))
    if sweep:
        try:
            assert page is not None, "no browser page"
            chat_delete.sweep_retired(page, reg)
        except Exception as e:
            print("  [chat-delete] sweep error: " + first_line(e))
    try:
        pool.journal_end(run_id, reg, ok=ok, fail=fail, born=born_url)
    except Exception as e:
        print("  [chat-pool] journal error: " + first_line(e))
