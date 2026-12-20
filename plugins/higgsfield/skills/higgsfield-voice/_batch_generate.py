#!/usr/bin/env python
"""
_batch_generate.py: batch Seed Speech generation over CDP for the CURRENTLY-SELECTED voice.
SPENDS CREDITS: only with Mike's OK. Python port of _batch-generate.js (2026-11-23).

    python _batch_generate.py <chunks.json> <audioDir> [SCRIPT.md]
        chunks.json = [{ "file": "chunk-04.mp3", "text": "...TTS-ready text..." }, ...]

Writes each result to <audioDir>/_manifest.json as it goes: [{file, ok, url, err}].
Does NOT download: capture the URLs, then curl them (cloudfront paths are stable / unsigned).

SAFETY GATES (both abort BEFORE spending any credits):
  1. SCRIPT gate: if a SCRIPT.md is passed (3rd arg or HF_SCRIPT env), every chunk's text MUST match
     the canonical script (verify_tts.py). Added 2026-07-16 after tts-chunks.json was hand-authored
     from a stale draft and 10 chunks got voiced with wrong text. Exit 3.
  2. VOICE gate: aborts if the selected voice is not MIKE-CLONE (override: HF_VOICE). Exit 2.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from _cdp import DOM_AUDIO_JS, click_generate, connect, run, wait_for_new_mp3, watch_mp3s
from verify_tts import check

if TYPE_CHECKING:  # types only: nothing here runs, so importing this module stays as it was
    from collections.abc import Callable, Mapping, Sequence

    from playwright.sync_api import Page
    from verify_tts import Chunk

    Row = dict[str, object]  # one entry of _manifest.json

MP3_RE = re.compile(r"\.mp3(\?|$)", re.IGNORECASE)

# The selected-voice label lives in the LEFT composer panel (2026-10 layout: "Selected Voice" card,
# x<480); the older layout had it bottom-right (x>820, y>650). History cards (x~500) also print voice
# names, so geometry matters. Card text is lowercase in the DOM (CSS-uppercased) -> compare upper-cased.
READ_VOICE_JS = """() => { let fallback = '?';
  for (const e of document.querySelectorAll('*')) {
    const t = (e.innerText || '').trim();
    if (/^(MIKE-CLONE|YULI-1|ANA-2|MIKE)$/i.test(t) && e.children.length === 0) {
      const r = e.getBoundingClientRect();
      if (r.width < 4 || r.height < 4) continue;
      if (r.left < 480 && r.top < 650) return t.toUpperCase();   // left composer panel = the selected voice
      if (r.left > 820 && r.top > 650) fallback = t.toUpperCase(); // legacy layout
    }
  }
  return fallback; }"""


def read_args() -> tuple[str, Path, str | None, str]:
    """The command line and the environment: (chunks.json, the audio folder, SCRIPT.md or None, the expected voice).
    Too few arguments: the usage line, exit 1."""
    if len(sys.argv) < 3:
        print("usage: python _batch_generate.py <chunks.json> <audioDir> [SCRIPT.md]", file=sys.stderr)
        sys.exit(1)
    script_path = (sys.argv[3] if len(sys.argv) > 3 else None) or os.environ.get("HF_SCRIPT") or None
    expect_voice = (os.environ.get("HF_VOICE") or "MIKE-CLONE").upper()
    return sys.argv[1], Path(sys.argv[2]), script_path, expect_voice


def script_gate(script_path: str | None, chunks: Sequence[Chunk]) -> None:
    """GATE 1, before the browser: every chunk's text matches SCRIPT.md, else each mismatch and exit 3 (no credits
    spent). No SCRIPT.md: a warning, and no gate."""
    if not script_path:
        print("WARNING: no SCRIPT.md passed - running WITHOUT the script-match gate. "
              "Prefer: python _batch_generate.py <chunks.json> <audioDir> <SCRIPT.md>")
        return
    res = check(script_path, chunks)
    if not res["ok"]:
        print("SCRIPT GATE FAILED - tts-chunks do NOT match " + script_path + " (no credits spent):", file=sys.stderr)
        for m in res["mismatches"]:
            print("  chunk " + str(m["n"]) + ": " + m["reason"], file=sys.stderr)
        sys.exit(3)
    print("SCRIPT GATE OK - " + str(len(chunks)) + " chunks match " + script_path)


def voice_gate(page: Page, expect_voice: str) -> None:
    """GATE 2: the voice selected on the page is `expect_voice`, else exit 2 before anything is typed."""
    voice = page.evaluate(READ_VOICE_JS)
    print("VOICE:", voice)
    if voice != expect_voice:
        print("WRONG VOICE - aborting", file=sys.stderr)
        sys.exit(2)


def watch_takes(page: Page) -> dict[str, bool]:
    """The mp3 URLs seen so far: the network from now on, seeded with the mp3s the page holds already, so that only
    a new take counts as new."""
    seen = watch_mp3s(page, MP3_RE)
    for u in page.evaluate(DOM_AUDIO_JS):
        if ".mp3" in u.lower():
            seen.setdefault(u, True)
    return seen


def fill_prompt(page: Page, chunk: Mapping[str, str]) -> None:
    """Replace the prompt field's text (the textarea, else the contenteditable) with the chunk's "text". The key is
    read once the field is cleared, as it always was: a chunk with no "text" fails there."""
    h = page.query_selector("textarea") or page.query_selector('[contenteditable="true"]')
    assert h is not None, "no prompt field (textarea or contenteditable) on the page"
    h.click()
    page.wait_for_timeout(150)
    page.keyboard.press("Control+A")
    page.keyboard.press("Delete")
    page.wait_for_timeout(120)
    page.keyboard.type(chunk["text"], delay=8)
    page.wait_for_timeout(300)


def generate_chunk(page: Page, seen: dict[str, bool], chunk: Mapping[str, str], record: Callable[[Row], None]) -> None:
    """Click GENERATE for the filled prompt, wait up to 70 s for the new take, and record the chunk's row. The chunk's
    "file" is read only for the row, as it always was: a chunk with no "file" fails after GENERATE."""
    before = set(seen)
    if not click_generate(page):
        record({"file": chunk["file"], "ok": False, "err": "no-generate-btn"})
        return

    # 2026-10-17: the Audio page no longer mounts an <audio> element for a fresh generation; the
    # result appears as a NEW History card and its mp3 only loads when the row's Play is clicked
    # (wait_for_new_mp3 handles both).
    url = wait_for_new_mp3(page, seen, before, 70)
    if url:
        seen.setdefault(url, True)
    row: Row = ({"file": chunk["file"], "ok": True, "url": url} if url
                else {"file": chunk["file"], "ok": False, "err": "timeout"})
    print(("OK  " if url else "FAIL") + " " + chunk["file"] + (" " + url if url else ""))
    record(row)
    page.wait_for_timeout(700)


def main() -> None:
    chunks_file, audio_dir, script_path, expect_voice = read_args()
    chunks = json.loads(Path(chunks_file).read_text(encoding="utf-8"))
    manifest_path = audio_dir / "_manifest.json"
    audio_dir.mkdir(parents=True, exist_ok=True)  # before any credit is spent: the manifest must be writable
    script_gate(script_path, chunks)  # no browser, no credits until this passes
    manifest: list[Row] = []

    def record(row: Row) -> None:
        manifest.append(row)
        manifest_path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")

    with connect() as (_browser, _ctx, page):
        page.wait_for_timeout(500)
        voice_gate(page, expect_voice)
        seen = watch_takes(page)
        for c in chunks:
            fill_prompt(page, c)
            generate_chunk(page, seen, c, record)

    print("DONE " + str(sum(1 for m in manifest if m["ok"])) + "/" + str(len(chunks)))


if __name__ == "__main__":
    run(main)
