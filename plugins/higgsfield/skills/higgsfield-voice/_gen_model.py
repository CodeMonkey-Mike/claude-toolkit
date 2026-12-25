#!/usr/bin/env python
"""
_gen_model.py: generate chunks on a NON-default TTS model of the Audio page (Seed Audio 1.0 /
ElevenLabs v3 / ...), one at a time. SPENDS CREDITS: only with Mike's OK.
Python port of _gen-model.js (2026-11-23).

    python _gen_model.py "<model name>" <chunks.json> <outDir> ["voice details"]
        chunks.json = [{file, text}]; for Seed Audio 1.0 the text is prefixed with the voice handle
        (e.g. "@ana-2 ").

Each result is taken from `higgsfield generate list --json` (the CLI lists Text-to-Speech jobs with
their mp3 URLs): after each Generate it waits for a NEW completed job id, downloads that mp3 into
<outDir>, and records it in <outDir>/_manifest.json.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING

from _cdp import IS_VIS, OPEN_MODEL_SELECTOR_JS, click_generate, connect, run
from verify_tts import need_text

if TYPE_CHECKING:  # types only: nothing here runs, so importing this module stays as it was
    from collections.abc import Callable, Container
    from typing import NotRequired, TypedDict, TypeGuard

    from playwright.sync_api import Page

    Row = dict[str, object]  # one entry of _manifest.json

    class Job(TypedDict, total=False):
        """What is read here of one job in the CLI's listing. Any field may be missing."""
        id: object  # only compared and copied
        job_type: object  # this one and the next two: only searched for TTS_RE's words, as JSON
        display_name: object
        model: object
        status: str | None
        result_url: str | None

    class Take(TypedDict):
        """What is read here of a finished job: its mp3's URL, and its id when it has one."""
        result_url: str
        id: NotRequired[object]

TTS_RE = re.compile(r"speech|audio|tts|voice", re.IGNORECASE)  # TTS V2, Seed Audio 1.0, ElevenLabs vN
MODEL_SHOWN_JS = """([m, v]) => { const isVis = eval(v);
  return [...document.querySelectorAll('*')].some(e => (e.innerText||'').trim() === m && e.children.length === 0
    && isVis(e) && e.getBoundingClientRect().left < 620); }"""
MODEL_BOX_JS = """([t, v]) => { const isVis = eval(v);
  for (const e of document.querySelectorAll('*')) {
    if ((e.innerText||'').trim() !== t || e.children.length > 1 || !isVis(e)) continue;
    const r = e.getBoundingClientRect(); return { x: r.left + r.width/2, y: r.top + r.height/2 }; }
  return null; }"""
TYPED_JS = """() => ({ script: (document.querySelector('[contenteditable="true"]')||{}).innerText,
  details: (document.querySelector('textarea')||{}).value })"""


def is_job_list(value: object) -> TypeGuard[list[Job]]:
    """Whether `value` is a list of JSON objects. That is all it looks at: a job whose status or result_url is no text
    passes, and fails where that is used."""
    return isinstance(value, list) and all(isinstance(x, dict) for x in value)


def jobs_listed(answer: object) -> list[Job]:
    """The jobs in the CLI's JSON answer: the answer itself, or its "items", or else its "jobs"; an object with neither
    lists none. A TypeError when what is found there is no list of jobs."""
    found: object = (answer.get("items") or answer.get("jobs") or []) if isinstance(answer, dict) else answer
    if not is_job_list(found):
        raise TypeError("the CLI's answer holds no list of jobs")
    return found


def list_tts() -> list[Job] | None:
    """The account's TTS jobs, newest first, from the higgsfield CLI. None when the CLI call fails."""
    try:
        out = subprocess.run("higgsfield generate list --json", shell=True, capture_output=True, check=True).stdout
        return [x for x in jobs_listed(json.loads(out.decode("utf-8", errors="replace")))
                if TTS_RE.search(json.dumps([x.get("job_type"), x.get("display_name"), x.get("model")]))]
    except Exception:
        return None


def download(url: str, dest: str | Path) -> None:
    """Save the take's mp3. The JS version shelled out to `curl -s -o`; same request, no shell."""
    req = urllib.request.Request(url, headers={"User-Agent": "curl/8.0"})
    with urllib.request.urlopen(req, timeout=120) as res:
        Path(dest).write_bytes(res.read())


def read_args() -> tuple[str, str, Path, str | None]:
    """The command line: (the model's name, chunks.json, the output folder, the voice details or None). Too few
    arguments: the usage line, exit 1."""
    if len(sys.argv) < 4:
        print('usage: python _gen_model.py "<model name>" <chunks.json> <outDir> ["voice details"]', file=sys.stderr)
        sys.exit(1)
    return sys.argv[1], sys.argv[2], Path(sys.argv[3]), (sys.argv[4] if len(sys.argv) > 4 else None)


def pick_model(page: Page, model: str) -> None:
    """Pick `model` in the composer, unless its left panel shows it already. Not in the selector: exit 2."""
    if page.evaluate(MODEL_SHOWN_JS, [model, IS_VIS]):
        return
    page.evaluate(OPEN_MODEL_SELECTOR_JS, IS_VIS)
    page.wait_for_timeout(2000)
    box = page.evaluate(MODEL_BOX_JS, [model, IS_VIS])
    if not box:
        print("MODEL NOT FOUND", model, file=sys.stderr)
        sys.exit(2)
    page.mouse.click(box["x"], box["y"])
    page.wait_for_timeout(2500)


def type_prompt(page: Page, text: str, details: str | None) -> None:
    """Type `text` into the script box (the contenteditable; none: exit 3), and the voice details into the "Voice
    details" box (Seed Audio 1.0's only textarea) when both are there. Prints what the page then holds."""
    ce = page.query_selector('[contenteditable="true"]')
    if not ce:
        print("no script box", file=sys.stderr)
        sys.exit(3)
    ce.click()
    page.keyboard.press("Control+A")
    page.keyboard.press("Delete")
    page.keyboard.type(text, delay=6)
    page.wait_for_timeout(300)
    ta = page.query_selector("textarea")
    if details and ta:
        ta.click()
        page.keyboard.press("Control+A")
        page.keyboard.press("Delete")
        page.keyboard.type(details, delay=4)
        page.wait_for_timeout(300)
    typed = page.evaluate(TYPED_JS)
    print("typed:", json.dumps(typed, ensure_ascii=False, separators=(",", ":"))[:160])


def has_mp3(job: Job) -> TypeGuard[Take]:
    """Whether the job has its mp3 URL."""
    return bool(job.get("result_url"))


def finished_job(jobs: list[Job] | None, before: Container[object]) -> Take | None:
    """The first job not in `before` whose status says completed and that has its mp3 URL. None: no jobs."""
    return next((x for x in (jobs or [])
                 if x.get("id") not in before and re.search("completed", x.get("status") or "", re.I)
                 and has_mp3(x)), None)


def wait_for_job(page: Page, before: Container[object]) -> Take | None:
    """Ask the CLI every 2 s, up to 90 times, for the new take's finished job. None when it never came."""
    for _ in range(90):
        page.wait_for_timeout(2000)
        job = finished_job(list_tts(), before)
        if job:
            return job
    return None


def ids_before(page: Page, file: str) -> list[object]:
    """The ids of the jobs the CLI lists before GENERATE is clicked for `file`, none of which is its take. A failed call
    is tried once more, 2 s later. Failed again: a RuntimeError, as an old take could then pass for the new one."""
    jobs = list_tts()
    if jobs is None:
        page.wait_for_timeout(2000)
        jobs = list_tts()
    if jobs is None:
        raise RuntimeError("stopped before GENERATE, because `higgsfield generate list` failed twice, and without it "
                           f"an old take can pass for the new one: {file}")
    return [x.get("id") for x in jobs]


def generate_chunk(page: Page, out_dir: Path, file: str, record: Callable[[Row], None]) -> None:
    """Click GENERATE for the typed prompt, wait for its job, download the take into `out_dir` as `file`, and record
    its row."""
    before = ids_before(page, file)
    if not click_generate(page, min_height=0):
        record({"file": file, "ok": False, "err": "no-generate-btn"})
        return
    job = wait_for_job(page, before)
    if not job:
        record({"file": file, "ok": False, "err": "timeout"})
        print("FAIL", file)
        return
    download(job["result_url"], out_dir / file)
    print("OK  ", file, job["result_url"])
    record({"file": file, "ok": True, "url": job["result_url"], "id": job.get("id")})
    page.wait_for_timeout(800)


def main() -> None:
    model, chunks_file, out_dir, details = read_args()
    chunks = json.loads(Path(chunks_file).read_text(encoding="utf-8"))
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest: list[Row] = []

    def record(row: Row) -> None:
        manifest.append(row)
        (out_dir / "_manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")

    with connect() as (_browser, _ctx, page):
        pick_model(page, model)
        print("model:", model)
        for n, c in enumerate(chunks, 1):
            type_prompt(page, need_text(c["text"], "text", n, c.get("file")), details)
            # no "file", or one that is not a text: fails here, before GENERATE spends credits
            generate_chunk(page, out_dir, need_text(c["file"], "file", n), record)

    print("DONE", str(sum(1 for m in manifest if m["ok"])) + "/" + str(len(chunks)))


if __name__ == "__main__":
    run(main)
