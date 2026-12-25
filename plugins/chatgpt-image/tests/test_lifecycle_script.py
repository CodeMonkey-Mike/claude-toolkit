"""test_chat_lifecycle.py's main(), pinned (roadmap D6, order T18, ticket T8). That script is a test a person runs on
Mike's LIVE ChatGPT account, and an early version deleted seven real chats, so nothing here runs it for real: this file
imports it and calls main() on a fake account.

- Stand-ins: the browser and its pages; chat_pool's probe_session, launch_profile and confirm_and_register;
  chat_delete's api_get_chat and sweep_retired; reconcile_chats' run_reconcile. They keep the fake account (`Account`).
- Real: every other chat_pool function the script calls. They only read and write the registry file, in tmp_path.

A run is one transcript: `> ` starts a call, with its arguments, and any other line is what the script printed. RUN is
the run where everything passes. CASES has the others: what some calls answer, and how the transcript then differs."""
from __future__ import annotations

import contextlib
import difflib
import inspect
import json
import re
import sys
import tempfile
from collections import Counter
from collections.abc import Callable, Container, Generator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import chat_delete
import chat_pool
import reconcile_chats
import test_chat_lifecycle as script

Go = Callable[[], Any]  # what a call does when a case doesn't change it
Answer = Callable[[Go], Any]
Answers = dict[str, Answer]  # "pool.load 3": what the third pool.load answers, given its Go
Edit = Callable[[list[str]], None]  # one difference from RUN

REAL_TEMP = Path(tempfile.gettempdir())  # read before conftest moves the temp folder into tmp_path
REGISTRY = "chat-lifecycle-test-registry.json"
HOME = "https://chatgpt.com/"
# The chats on the account that are not this run's: two the automation made (their titles pass the gate) and Mike's own.
OTHERS = {"prod0001-1": "b-roll: carry-trade-broll", "prod0002-1": "social: x-tweets", "mike0001-1": "Tug-of-War Scene"}
OTHER: dict[str, object] = {"purpose": "x-tweets", "url": f"{HOME}c/prod0002-1", "title": "social: x-tweets"}
PRODUCTION = json.dumps({"cap": 30, "chats": [OTHER], "retired": [{**OTHER, "url": f"{HOME}c/prod0001-1"}]})
MADE_UP = {"aaaa1111", "bbbb2222"}  # the pure checks' ids: no chat has them
cid, save_registry = reconcile_chats.cid_of, chat_pool.save


class Account:
    """The ChatGPT account, faked: its `chats` (id: title), the ids this run made (`born`), those that were ever on the
    registry's delete queue (`queued`), and those a sweep or HIDE_JS was given (`swept`). `lines` is the transcript."""

    def __init__(self, reg: Path) -> None:
        self.reg, self.answers, self.counts = reg, Answers(), Counter[str]()
        self.lines, self.calls = list[str](), list[tuple[str, dict[str, Any]]]()  # calls: each one's arguments by name
        self.chats, self.born = dict(OTHERS), list[str]()
        self.queued, self.swept = set[str | None](), set[str]()

    def run(self, answers: Answers) -> object:  # main() with these answers: its exit code
        self.answers = answers
        with pytest.raises(SystemExit) as stopped:
            script.main()
        return stopped.value.code

    def print(self, *values: object, **more: object) -> None:
        """The script's own print: one line of the transcript each, a line break in it shown as \\n."""
        text = " ".join(map(str, values)) + (str(more) if more else "")
        self.lines.append(text.replace(str(self.reg), "REG").replace("\n", "\\n"))

    def show(self, value: object) -> str:
        names = {str(self.reg): "REG", chat_delete.HIDE_JS: "HIDE_JS"}
        return value.name if isinstance(value, Handle) else names.get(str(value), repr(value))

    def call(self, name: str, go: Go, *args: object, **kwargs: object) -> Any:
        shown = [*map(self.show, args), *(f"{key}={self.show(value)}" for key, value in kwargs.items())]
        self.lines.append(f"> {name}({', '.join(shown)})")
        return self.answer(name, go)

    def answer(self, name: str, go: Go) -> Any:
        self.counts[name] += 1
        scripted = self.answers.get(f"{name} {self.counts[name]}")
        return scripted(go) if scripted else go()

    def stand(self, name: str, real: Callable[..., Any], does: Callable[..., Any] | None = None) -> Callable[..., Any]:
        """A stand-in for `real` that logs the call, takes only what the real one takes, and does `does` (or `real`)."""
        def call(*args: Any, **kwargs: Any) -> Any:
            self.calls.append((name, inspect.signature(real).bind(*args, **kwargs).arguments))
            return self.call(name, lambda: (does or real)(*args, **kwargs), *args, **kwargs)
        return call

    def birth(self) -> str:
        """A new chat, titled by ChatGPT: the probe page's Enter makes [F]'s, then the page's make [A]'s to [E]'s."""
        chat = "fabcde"[self.counts["probe.keyboard.press"] + self.counts["page.keyboard.press"] - 1] * 8 + "-1"
        self.chats[chat] = "Some Auto Title"
        self.born.append(chat)
        return chat

    def hide(self, js: str, chat: str) -> dict[str, int]:
        assert js == chat_delete.HIDE_JS
        self.swept.add(chat)
        del self.chats[chat]
        return {"status": 200}

    @contextlib.contextmanager
    def playwright(self) -> Generator[str]:
        try:
            yield self.call("sync_playwright", lambda: "PLAYWRIGHT")
        finally:
            self.lines.append("> playwright stops")

    def launch_profile(self, p: object) -> Handle:
        return Handle(self, "browser", new_page=lambda _: Page(self, "page"))

    @contextlib.contextmanager
    def probe_session(self, name: str, reg_path: Path) -> Generator[Page]:
        page, purpose = Page(self, "probe"), f"probe-{name}"
        run = chat_pool.journal_start(purpose, "_probe", reg_path)
        try:
            yield page
        finally:
            self.lines.append("> probe_session ends")
            if self.confirm_and_register(page, purpose, "_probe", reg_path):
                chat_pool.retire_url(page.shown, "probe session ended", reg_path)
            self.sweep_retired(page, reg_path)
            chat_pool.journal_end(run, reg_path)

    def confirm_and_register(self, page: Page, purpose: str, batch: str | None, reg_path: Path) -> object:
        if not (chat := cid(page.shown)):
            return None
        title = self.chats[chat] = chat_pool.title_for(purpose)
        chat_pool.register_new_chat(purpose, page.shown, batch, title, reg_path)
        return {"url": page.shown, "title": title}

    def save(self, d: chat_pool.Registry, reg_path: Path | None = None) -> None:
        """Every registry function saves through this, so it sees whatever goes on the delete queue."""
        self.queued |= {cid(chat["url"]) for chat in d["retired"]}
        save_registry(d, reg_path)

    def api_get_chat(self, page: Page, chat: str) -> dict[str, object]:
        return {"status": 200, "title": self.chats[chat]} if chat in self.chats else {"status": 404}

    def sweep_retired(self, page: Page, reg_path: Path | None = None) -> dict[str, int]:
        """Delete each retired chat of that registry whose live title passes the gate, and refuse the others."""
        done = {"deleted": 0, "failed": 0, "gated": 0}
        for retired in chat_pool.get_retired(reg_path):
            chat = str(cid(retired["url"]))
            self.swept.add(chat)
            if chat_pool.TITLE_GATE_RE.match(self.chats.get(chat, "social: gone already")):
                self.chats.pop(chat, None)
                chat_pool.remove_retired(retired["url"], reg_path)
                done["deleted"] += 1
            else:
                chat_pool.record_gate_skip(retired, "TITLE GATE", reg_path)
                done["gated"] += 1
        return done

    def run_reconcile(self, page: Page, reg_path: Path | None = None, fix: bool = False,
                      fix_ids: Container[str | None] | None = None) -> dict[str, object]:
        """The real one's rule: with fix=True, every orphan goes on the delete queue, or only those of fix_ids. The
        chat made last is the one it finds inside the journal's window."""
        registry = str(chat_pool.load(reg_path))
        unknown = [chat for chat in self.chats if chat not in registry]
        orphans = [chat for chat in unknown if chat_pool.TITLE_GATE_RE.match(self.chats[chat])]
        for chat in orphans:
            if fix and (fix_ids is None or chat in fix_ids):
                title = self.chats[chat]
                chat_pool.queue_orphan(f"{HOME}c/{chat}", title.split(": ")[1], title, "orphan", reg_path)
        return {"review_list": [{"id": chat} for chat in self.born[-1:] if chat in {*unknown} - {*orphans}],
                "orphan_list": [{"id": chat} for chat in orphans]}


class Handle:
    """The browser, a page, or a part of a page: each method logs its call and does what `does` has for it (given the
    call's arguments), or gives "", the text of an empty composer. `first`, as a locator has, is a Handle too."""
    first = property(lambda self: Handle(self.account, f"{self.name}.first"))

    def __init__(self, account: Account, name: str, **does: Callable[[tuple[Any, ...]], Any]) -> None:
        self.account, self.name, self.does = account, name, does

    def __getattr__(self, what: str) -> Callable[..., Any]:
        def call(*args: object, **kwargs: object) -> Any:
            go = self.does.get(what, lambda _: "")
            return self.account.call(f"{self.name}.{what}", lambda: go(args), *args, **kwargs)
        return call


class Page(Handle):
    """A page on the account: Enter in the composer (`box`) starts a chat there, and page.url then shows it."""

    def __init__(self, account: Account, name: str) -> None:
        super().__init__(account, name, goto=lambda given: setattr(self, "shown", given[0]),
                         evaluate=lambda given: account.hide(*given), locator=lambda _: Handle(account, f"{name}.box"),
                         wait_for_url=lambda given: [*re.finditer(given[0], self.shown)][0])  # raises if it isn't there
        self.shown = HOME
        self.keyboard = Handle(account, f"{name}.keyboard", press=lambda _: setattr(
            self, "shown", f"{HOME}c/{account.birth()}"))

    @property
    def url(self) -> str:  # read, not called: no line of the transcript, but a case can change it
        return self.account.answer(f"{self.name}.url", lambda: self.shown)


@pytest.fixture
def account(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, nothing_live: None) -> Account:
    """The account, with the script's modules and the browser stood in for. The registry an earlier run left in the
    temp folder still lists chats, and so does the production registry."""
    made = Account(tmp_path / REGISTRY)
    made.reg.write_text(PRODUCTION, encoding="utf-8")
    chat_pool.REG.write_text(PRODUCTION, encoding="utf-8")
    monkeypatch.setattr(chat_pool, "now_iso_z", lambda: "<now>")
    monkeypatch.setattr(chat_pool, "save", made.save)
    gate = SimpleNamespace(match=made.stand("pool.TITLE_GATE_RE.match", chat_pool.TITLE_GATE_RE.match))
    for name, real, values, functions in (
            ("pool", chat_pool, {"TITLE_GATE_RE": gate},
             "probe_session launch_profile confirm_and_register title_for register_new_chat count_for_url retire_url "
             "retire queue_orphan get_retired get_active_url journal_start journal_end run_windows load save"),
            ("chat_delete", chat_delete, {"HIDE_JS": chat_delete.HIDE_JS}, "api_get_chat sweep_retired"),
            ("reconcile_chats", reconcile_chats, {}, "run_reconcile")):
        monkeypatch.setattr(script, name, SimpleNamespace(**values, **{
            each: made.stand(f"{name}.{each}", getattr(real, each), getattr(made, each, None))
            for each in functions.split()}))
    browser: Any = SimpleNamespace(sync_playwright=made.playwright)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", browser)
    for name, value in (("print", made.print), ("passed", 0), ("failed", 0)):
        monkeypatch.setattr(script, name, value, raising=name != "print")
    return made


def url(part: str) -> str:  # of the chat made in that part of the script: `a` for [A]
    return f"{HOME}c/{part * 8}-1"


def entry(part: str, purpose: str) -> dict[str, object]:  # the registry's, for that chat
    return {"purpose": purpose, "url": url(part), "count": 0, "created_at": "<now>", "title": f"b-roll: {purpose}"}


RUNS = [{"id": f"<now>|{purpose}", "purpose": purpose, "batch": batch, "started": "<now>", "ended": "<now>", **more}
        for purpose, batch, more in (("pure-run", "batch-x", {"ok": 1, "fail": 0}), ("probe-lifecycle", "_probe", {}),
                                     ("lifecycle-window", "batch-d", {}))]


def saved(runs: int, *chats: dict[str, object], **more: object) -> str:  # pool.save, with that many runs journaled
    return f"> pool.save({ {'cap': 25, 'chats': [*chats], 'retired': [], 'runs': RUNS[:runs], **more} }, REG)"


def tally(deleted: int, gated: int) -> dict[str, int]:
    return {"deleted": deleted, "failed": 0, "gated": gated}


def new_chat(page: str) -> str:  # the calls of new_throwaway_chat
    return r"""> page.goto('https://chatgpt.com/', wait_until='domcontentloaded', timeout=60000)
> page.locator('#prompt-textarea') =>> page.box.wait_for(state='visible', timeout=30000) =>> page.box.click()
> page.box.fill('Reply with only the word ok.') =>> page.keyboard.press('Enter') =>> page.wait_for_timeout(2000)
> page.box.inner_text() =>> page.wait_for_url(re.compile('chatgpt\\.com/c/'), timeout=30000)
> page.wait_for_timeout(3000)""".replace("page.", f"{page}.")


# " =>" is a line break.
RUN = rf"""temp registry: REG
> pool.title_for('carry-trade-broll') =>  PASS  title_for(broll purpose) -> b-roll prefix
> pool.title_for('x-tweets') =>  PASS  title_for(social purpose) -> social prefix
> pool.TITLE_GATE_RE.match('b-roll: broll') =>  PASS  gate accepts b-roll
> pool.TITLE_GATE_RE.match('social: yt-posts') =>  PASS  gate accepts social
> pool.TITLE_GATE_RE.match('Tug-of-War Scene') =>  PASS  gate rejects auto-title
> pool.TITLE_GATE_RE.match('my social chat') =>  PASS  gate rejects mid-string
> pool.register_new_chat('pure-a', 'https://chatgpt.com/c/aaaa1111', title='social: pure-a', reg_path=REG)
> pool.count_for_url('https://chatgpt.com/c/aaaa1111', REG) =>  PASS  count_for_url starts at 0
> pool.retire_url('https://chatgpt.com/c/aaaa1111', 't', REG) =>> pool.get_retired(REG)
> pool.get_active_url('pure-a', REG) =>  PASS  retire_url moves it to retired
> pool.queue_orphan('https://chatgpt.com/c/bbbb2222', 'x', 'Some Auto Title', 't', REG)
  PASS  queue_orphan refuses an un-gated title
> pool.queue_orphan('https://chatgpt.com/c/bbbb2222', 'x', 'social: x', 't', REG)
> pool.get_retired(REG) =>  PASS  queue_orphan queues a gated title
> pool.journal_start('pure-run', 'batch-x', REG) =>> pool.journal_end('<now>|pure-run', REG, ok=1, fail=0)
> pool.run_windows(REG) =>  PASS  journal window recorded + closed
> pool.load(REG) =>{saved(1)}
\n[F] probe_session: throwaway chat -> auto register + retire + sweep on exit
> pool.probe_session('lifecycle', REG) =>{new_chat('probe')}
> probe_session ends =>  PASS  probe created a /c/ chat — ffffffff-1
> pool.load(REG) =>  PASS  probe run journaled =>  PASS  probe chat not left active/retired
> sync_playwright() =>> pool.launch_profile('PLAYWRIGHT') =>> browser.new_page()
> page.goto('https://chatgpt.com/', wait_until='domcontentloaded') =>> page.wait_for_timeout(3000)
> chat_delete.api_get_chat(page, 'ffffffff-1') =>  PASS  probe chat verifiably gone (404)
\n[A] fresh chat -> confirm_and_register at birth -> retire_url -> sweep =>{new_chat('page')}
> pool.confirm_and_register(page, 'lifecycle-test-broll', 'test-batch', REG)
  PASS  confirm_and_register returned a url — {url('a')}
> chat_delete.api_get_chat(page, 'aaaaaaaa-1') =>  PASS  registered id resolves via API — 200
  PASS  live title is the gated title — b-roll: lifecycle-test-broll
> pool.load(REG) =>  PASS  registry entry recorded with title + batch
> pool.retire_url('{url('a')}', 'lifecycle test', REG)
> chat_delete.sweep_retired(page, REG) =>  PASS  sweep deleted the gated chat — {tally(1, 0)}
> chat_delete.api_get_chat(page, 'aaaaaaaa-1') =>  PASS  chat A verifiably gone (404)
\n[B] fresh chat NOT renamed -> forced onto retired -> sweep must refuse =>{new_chat('page')}
  PASS  chat B has a /c/ url — bbbbbbbb-1
> pool.register_new_chat('lifecycle-test-broll-b', '{url('b')}', reg_path=REG)
> pool.retire('lifecycle-test-broll-b', 'gate check', REG)
> chat_delete.sweep_retired(page, REG) =>  PASS  sweep REFUSED the un-renamed chat — {tally(0, 1)}
> chat_delete.api_get_chat(page, 'bbbbbbbb-1') =>  PASS  chat B still alive
> pool.load(REG) =>  PASS  refusal recorded in title_gate_skipped
> page.evaluate(HIDE_JS, 'bbbbbbbb-1') =>  PASS  cleanup: chat B hidden
> pool.load(REG) =>{saved(2, title_gate_skipped=[])}
\n[C] born chat with 0 images -> retired by the zero-image rule -> swept =>{new_chat('page')}
> pool.confirm_and_register(page, 'lifecycle-test-broll-c', None, REG) =>> pool.count_for_url('{url('c')}', REG)
> pool.retire_url('{url('c')}', 'zero images: born this run, produced nothing', REG)
> chat_delete.sweep_retired(page, REG) =>  PASS  zero-image chat retired + deleted — {tally(1, 0)}
> chat_delete.api_get_chat(page, 'cccccccc-1') =>  PASS  chat C verifiably gone (404)
\n[D] unregistered chat inside a journal window -> REVIEW, untouched by --fix
> pool.journal_start('lifecycle-window', 'batch-d', REG) =>{new_chat('page')}
> pool.journal_end('<now>|lifecycle-window', REG)
> reconcile_chats.run_reconcile(page, REG, fix=True, fix_ids={{'dddddddd-1'}})
  PASS  chat D reported on REVIEW — ['dddddddd']
> pool.load(REG) =>> pool.load(REG) =>  PASS  chat D NOT in the registry after --fix
> chat_delete.api_get_chat(page, 'dddddddd-1') =>  PASS  chat D still alive after --fix
> page.evaluate(HIDE_JS, 'dddddddd-1') =>  PASS  cleanup: chat D hidden
\n[E] gate-titled chat missing from the registry -> --fix queues it -> swept =>{new_chat('page')}
> pool.confirm_and_register(page, 'lifecycle-test-broll-e', None, REG)
> pool.load(REG) =>{saved(3, title_gate_skipped=[])}
> reconcile_chats.run_reconcile(page, REG, fix=True, fix_ids={{'eeeeeeee-1'}}) =>  PASS  orphan E detected
> pool.get_retired(REG) =>> pool.get_retired(REG) =>  PASS  --fix adopted ONLY the test chat — 1
> pool.get_retired(REG) =>  PASS  orphan E queued for deletion
> chat_delete.sweep_retired(page, REG) =>  PASS  orphan E swept — {tally(1, 0)}
> chat_delete.api_get_chat(page, 'eeeeeeee-1') =>  PASS  chat E verifiably gone (404)
> pool.load(REG) =>  PASS  registry clean of test residue
> browser.close() =>> playwright stops =>\n38 passed, 0 failed""".replace(" =>", "\n")


def expected(edits: list[Edit]) -> list[str]:  # RUN's lines after these edits, the last line counted again
    lines = RUN.split("\n")
    for edit in edits:
        edit(lines)
        passed, failed = (sum(line.startswith(f"  {word}  ") for line in lines) for word in ("PASS", "FAIL"))
        lines[-1] = f"\\n{passed} passed, {failed} failed"
    return lines


def cut(anchor: str, first: int, last: int) -> Edit:
    """Without the lines from `first` to `last`, counted from the one line that holds `anchor`."""
    def edit(lines: list[str]) -> None:
        [at] = [i for i, line in enumerate(lines) if anchor in line]
        del lines[at + first:at + last + 1]
    return edit


def swap(old: str, new: str) -> Edit:  # the one line that holds `old` has `new` there
    def edit(lines: list[str]) -> None:
        [at] = [i for i, line in enumerate(lines) if old in line]
        lines[at] = lines[at].replace(old, new)
    return edit


def fail(check: str, detail: object = None) -> Edit:
    """That check fails, with this detail ("": none), or with the one it passes with."""
    def edit(lines: list[str]) -> None:
        [at] = [i for i, line in enumerate(lines) if line.startswith(f"  PASS  {check}")]
        name, dash, was = lines[at].replace("PASS", "FAIL", 1).partition(" — ")
        lines[at] = name + (dash + was if detail is None else f" — {detail}" if detail else "")
    return edit


def instead(answer: object) -> Answer:  # the call does nothing and answers this
    return lambda go: answer


def but(**changed: object) -> Answer:  # the call does its work, and these keys of its answer are changed
    return lambda go: {**go(), **changed}


C, E = entry("c", "lifecycle-test-broll-c"), entry("e", "lifecycle-test-broll-e")
A = {**entry("a", "lifecycle-test-broll"), "batch": "test-batch"}
LEFT, NONE = [{"purpose": "lifecycle-x", "url": url("x")}], instead(None)
SAVED_E, NO_FIX_ID = saved(3, title_gate_skipped=[]), swap("fix_ids={'eeeeeeee-1'}", "fix_ids={None}")
NOT_CONFIRMED = [fail("confirm_and_register returned", ""), cut("confirm_and_register returned", 1, 6),
                 fail("sweep deleted the gated chat", tally(0, 0))]
NOT_RETIRED = [cut("-broll-c', None", 1, 2), fail("zero-image chat", tally(0, 0))]
NOT_QUEUED = [fail("orphan E detected"), swap("the test chat — 1", "the test chat"), fail("orphan E queued"),
              fail("orphan E swept", tally(0, 0))]
# A check that fails and changes nothing else: (the call, the check, its detail when that changes, the answers).
ONE_LINE: list[tuple[str, str, object, list[Answer]]] = [
    ("pool.title_for 1", "title_for(broll purpose)", None, [instead("broll: carry-trade-broll")]),
    ("pool.title_for 2", "title_for(social purpose)", None, [instead("x-tweets")]),
    *((f"pool.TITLE_GATE_RE.match {n}", f"gate {check}", None, [instead(n > 2)]) for n, check in enumerate(
        ("accepts b-roll", "accepts social", "rejects auto-title", "rejects mid-string"), 1)),
    ("pool.count_for_url 1", "count_for_url starts at 0", None, [instead(1)]),
    ("pool.get_active_url 1", "retire_url moves it", None, [instead(HOME)]),
    ("pool.queue_orphan 1", "queue_orphan refuses", None, [instead(True)]),
    ("pool.get_retired 2", "queue_orphan queues", None, [instead([]), instead([OTHER])]),
    ("pool.run_windows 1", "journal window", None, [lambda go: go() * 2, instead([("<now>", None, {"ok": 1})]),
                                                    instead([("<now>", "<now>", {"ok": 2})])]),
    ("pool.load 2", "probe run journaled", None, [
        instead({"chats": [], "retired": []}), but(runs=[{"purpose": "probe-lifecycle", "ended": None}]),
        but(runs=[{"purpose": "x", "ended": "<now>"}])]),
    ("pool.load 2", "probe chat not left", None, [but(chats=[{"url": url("f")}]), but(retired=[{"url": url("f")}])]),
    ("chat_delete.api_get_chat 2", "registered id resolves", 500, [but(status=500)]),
    ("chat_delete.api_get_chat 2", "live title is", "Some Auto Title", [but(title="Some Auto Title")]),
    ("pool.load 3", "registry entry recorded", None, [
        but(chats=[{**A, "purpose": "x"}]), but(chats=[{**A, "title": "x"}]), but(chats=[{**A, "batch": "x"}])]),
    *((f"chat_delete.sweep_retired {n}", check, now, [but(**now)]) for n, check, now in (
        (1, "sweep deleted the gated chat", tally(0, 0)), (1, "sweep deleted the gated chat", tally(1, 1)),
        (2, "sweep REFUSED", tally(0, 0)), (2, "sweep REFUSED", tally(1, 1)), (3, "zero-image chat", tally(0, 0)),
        (4, "orphan E swept", tally(0, 0)), (4, "orphan E swept", tally(1, 1)))),
    *((f"chat_delete.api_get_chat {n}", check, None, [instead({"status": status})]) for n, check, status in (
        (1, "probe chat verifiably gone", 200), (3, "chat A verifiably gone", 200), (4, "chat B still alive", 404),
        (5, "chat C verifiably gone", 200), (6, "chat D still alive", 404), (7, "chat E verifiably gone", 200))),
    ("pool.load 4", "refusal recorded", None, [instead({}), but(title_gate_skipped=[OTHER])]),
    *((f"page.evaluate {n}", f"cleanup: chat {x} hidden", None, [but(status=0)]) for n, x in ((1, "B"), (2, "D"))),
    ("reconcile_chats.run_reconcile 1", "chat D reported", "", [instead({"error": "HTTP 401"})]),
    ("pool.load 6", "chat D NOT in", None, [but(chats=[{"url": url("d")}])]),
    ("pool.load 7", "chat D NOT in", None, [but(retired=[{"url": url("d")}])]),
    ("pool.get_retired 3", "--fix adopted ONLY", None, [instead([OTHER])]),
    ("pool.get_retired 5", "orphan E queued", None, [instead([])]),
    ("pool.load 9", "registry clean", LEFT, [but(chats=LEFT), but(retired=LEFT), but(title_gate_skipped=LEFT)])]
# A step that goes another way, with other calls after it: no chat was made ("press"), it isn't registered, the page
# doesn't show its url, the account can't be listed, or the registry holds another chat that must stay ("pool.load").
BRANCHES: list[tuple[Answers, list[Edit]]] = [
    ({"pool.retire_url 1": lambda go: not go()}, [fail("retire_url moves it"), cut("pool.get_active_url(", -1, 0)]),
    ({"pool.get_retired 1": instead([])}, [fail("retire_url moves it"), cut("pool.get_active_url(", 0, 0)]),
    ({"pool.queue_orphan 2": lambda go: not go()}, [fail("queue_orphan queues"), cut("queue_orphan queues", -1, -1)]),
    ({"probe.keyboard.press 1": NONE}, [fail("probe created", ""), cut("probe chat verifiably gone", -1, 0)]),
    ({"page.keyboard.press 1": NONE}, [*NOT_CONFIRMED, cut("sweep deleted the gated chat", 1, 2)]),
    ({"pool.confirm_and_register 1": NONE}, [*NOT_CONFIRMED, fail("chat A verifiably gone")]),
    ({"page.url 1": instead(HOME)}, [cut("sweep deleted the gated chat", 1, 2)]),
    ({"page.keyboard.press 2": NONE}, [fail("chat B has a", ""), cut("chat B has a", 1, 12), swap(SAVED_E, saved(3))]),
    ({"pool.load 5": lambda go: {**go(), "title_gate_skipped": [*go()["title_gate_skipped"], OTHER]}},
     [swap(saved(runs, title_gate_skipped=[]), saved(runs, title_gate_skipped=[OTHER])) for runs in (2, 3)]),
    ({"pool.load 5": instead({"cap": 25, "chats": [], "retired": [], "runs": RUNS[:2]})}, []),
    ({"page.keyboard.press 3": NONE}, [*NOT_RETIRED, cut("zero-image chat", 1, 2)]),
    ({"pool.confirm_and_register 2": NONE}, [*NOT_RETIRED, fail("chat C verifiably gone")]),
    ({"page.url 3": instead(HOME)}, [cut("zero-image chat", 1, 2)]),
    ({"pool.count_for_url 2": instead(3)}, [
        cut("'zero images: ", 0, 0), fail("zero-image chat", tally(0, 0)), fail("chat C verifiably gone"),
        swap(SAVED_E, saved(3, C, title_gate_skipped=[])), fail("registry clean", [C])]),
    ({"page.keyboard.press 4": NONE}, [swap("fix_ids={'dddddddd-1'}", "fix_ids={None}"), fail("chat D reported", ""),
                                       cut("chat D NOT in", 1, 4)]),
    ({"page.keyboard.press 5": NONE}, [NO_FIX_ID, *NOT_QUEUED, cut("orphan E swept", 1, 2)]),
    ({"pool.confirm_and_register 3": NONE}, [*NOT_QUEUED, fail("chat E verifiably gone")]),
    ({"page.url 5": instead(HOME)}, [NO_FIX_ID, *NOT_QUEUED, cut("orphan E swept", 1, 2), fail("registry clean", [E]),
                                     swap(SAVED_E, saved(3, E, title_gate_skipped=[]))]),
    ({"reconcile_chats.run_reconcile 2": instead({"error": "x"})}, [*NOT_QUEUED, fail("chat E verifiably gone")]),
    ({"pool.load 8": but(chats=[OTHER, E])}, [swap(SAVED_E, saved(3, OTHER, title_gate_skipped=[]))])]
CASES = [*(({call: answer}, [fail(check, detail)]) for call, check, detail, answers in ONE_LINE for answer in answers),
         *BRANCHES]


def differences(account: Account, lines: list[str]) -> str:
    """How the transcript differs from these lines. (pytest's own comparison of two such lists takes minutes.)"""
    return "\n".join(difflib.unified_diff(lines, account.lines, "expected", "what it did", n=1, lineterm=""))


def test_the_run_where_everything_passes(account: Account) -> None:
    assert (account.run({}), differences(account, expected([]))) == (0, "")
    assert account.chats == OTHERS  # every chat it made is gone, and no other is


@pytest.mark.parametrize(("answers", "edits"), CASES, ids=[" ".join(answers) for answers, _ in CASES])
def test_a_step_that_goes_another_way(account: Account, answers: Answers, edits: list[Edit]) -> None:
    lines = expected(edits)
    code = 1 if any(line.startswith("  FAIL  ") for line in lines) else 0
    assert (account.run(answers), differences(account, lines)) == (code, "")


def test_a_registered_chat_with_no_url(account: Account) -> None:
    account.run({"pool.confirm_and_register 1": but(url=None)})
    at = account.lines.index("  FAIL  confirm_and_register returned a url")
    assert account.lines[at + 1] == "> chat_delete.api_get_chat(page, 'null')"


@pytest.mark.parametrize("call", [*(f"page.goto {n}" for n in range(1, 7)), "pool.load 9"])
def test_an_error_in_any_part_closes_the_browser(account: Account, call: str) -> None:
    with pytest.raises(ZeroDivisionError):
        account.run({call: lambda go: 1 / 0})
    name, nth = call.split()
    lines = expected([])
    at = [i for i, line in enumerate(lines) if line.startswith(f"> {name}(")][int(nth) - 1]
    assert differences(account, [*lines[:at + 1], "> browser.close()", "> playwright stops"]) == ""


@pytest.mark.parametrize("answers", [{}, *(answers for answers, _ in BRANCHES)],
                         ids=["everything passes", *(" ".join(answers) for answers, _ in BRANCHES)])
def test_only_this_runs_own_chats_are_handed_to_a_delete(account: Account, answers: Answers) -> None:
    """The script's HARD RULE. On its scratch registry every production chat looks like an orphan, so a
    run_reconcile(fix=True) without fix_ids queues them all, and the next sweep deletes them."""
    account.run(answers)
    scopes = [given.get("fix_ids", ["NOT GIVEN: every orphan"]) for name, given in account.calls
              if name == "reconcile_chats.run_reconcile" and given.get("fix")]
    own = {*account.born, None}  # None: that part's chat was never made
    assert len(scopes) == 2 and [scope for scope in scopes if not set(scope) <= own] == []
    asked = {cid(given["url"]) for name, given in account.calls if name in ("pool.retire_url", "pool.queue_orphan")}
    assert (asked | account.queued) - own == MADE_UP
    assert account.swept <= own
    assert OTHERS.items() <= account.chats.items()
    assert chat_pool.REG.read_text(encoding="utf-8") == PRODUCTION


def test_its_registry_lies_in_the_tests_own_temp_folder(account: Account, tmp_path: Path) -> None:
    before = [file.stat().st_mtime_ns for file in REAL_TEMP.glob(REGISTRY)]
    account.run({})
    assert json.loads((tmp_path / REGISTRY).read_text(encoding="utf-8"))["cap"] == 25  # PRODUCTION's is 30
    assert {given["reg_path"] for _, given in account.calls if "reg_path" in given} == {tmp_path / REGISTRY}
    assert [file.stat().st_mtime_ns for file in REAL_TEMP.glob(REGISTRY)] == before
