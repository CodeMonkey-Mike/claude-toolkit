"""Pins the three functions that open the browser for a look (roadmap D3, order T16, ticket T8d): chat_pool's
probe_session, and the main of list_chats_api and of probe_first_prompts. The `look` fixture stands in for everything
outside them: Playwright, the browser and its page in one, the chat_pool, chat_delete, reconcile_chats and gen_images
calls, the clock and what is printed. Each call is one event in one ordered list, compared whole: a call that moves,
goes or gets another argument fails, and so does a value read earlier or a line printed later."""
from __future__ import annotations

import builtins
import functools
import json
import os
import sys
import types
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

import pytest

import chat_delete
import chat_pool
import gen_images
import list_chats_api
import probe_first_prompts
import reconcile_chats

Event = tuple[object, ...]
SITE = "https://chatgpt.com/"
CHAT = "https://chatgpt.com/c/conv-9"
REG = "a registry"  # passed on as it is: nothing here opens it
POOL = ("journal_start", "confirm_and_register", "retire_url", "journal_end")
REAL: dict[str, Callable[..., object]] = {name: getattr(chat_pool, name) for name in (*POOL, "load")}
ASK = getattr(probe_first_prompts, "_FIRST_PROMPTS_JS")
OPENED: list[Event] = [("import", "sync_playwright"), ("start",), ("launch_profile", "the playwright"), ("new_page",)]
STEPS = ["launch_profile", "new_page", "goto", "wait_for_timeout", "list_live", "composer_loaded", "evaluate"]


class Look:
    """The Playwright session, the browser and its page in one. Any call is logged as (its name, its arguments), the
    page itself as "page", and gets the next of answers[name] (the last one repeats): an exception is raised."""

    def __init__(self) -> None:
        self.events: list[Event] = []
        self.answers: dict[str, list[object]] = {
            "launch_profile": [self], "new_page": [self], "url": [CHAT], "journal_start": ["run-1"],
            "confirm_and_register": [{"url": CHAT, "title": "social: probe-look"}], "list_live": [([], [])],
            "load": [{"chats": [], "retired": []}]}

    def act(self, name: str, *args: object, **kwargs: object) -> object:
        self.events.append((name, *("page" if a is self else a for a in args), *([kwargs] if kwargs else [])))
        answers = self.answers.get(name, [None])
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def __getattr__(self, name: str) -> Callable[..., object]:
        if name.startswith("_"):
            raise AttributeError(name)
        return functools.partial(self.act, name)

    @property
    def url(self) -> object:
        return self.act("url")

    def __enter__(self) -> str:
        self.act("start")
        return "the playwright"

    def __exit__(self, kind: type[BaseException] | None, *_: object) -> None:
        self.act("stop", kind and kind.__name__)

    def print(self, *values: object, file: object = None) -> None:
        self.events.append(("print", " ".join(map(str, values)), *(["stderr"] if file is sys.stderr else [])))

    def now(self, tz: object) -> datetime:
        self.act("now", tz)
        return datetime(2026, 12, 23, 9, 30, 0, 250000, tzinfo=timezone.utc)


@pytest.fixture
def look(monkeypatch: pytest.MonkeyPatch) -> Look:
    made = Look()

    def imported(name: str) -> object:
        if name != "sync_playwright":
            raise AttributeError(name)  # the import system asks for __path__ and the like
        made.events.append(("import", name))
        return lambda: made

    playwright = types.ModuleType("playwright.sync_api")
    setattr(playwright, "__getattr__", imported)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", playwright)
    for module, name in [*((chat_pool, name) for name in (*POOL, "launch_profile", "load")),
                         (chat_delete, "sweep_retired"), (reconcile_chats, "list_live"),
                         (gen_images, "composer_loaded")]:
        monkeypatch.setattr(module, name, functools.partial(made.act, name))
    monkeypatch.setattr(list_chats_api, "datetime", made)
    monkeypatch.setattr(builtins, "print", made.print)
    return made


def closed(kind: str | None = None) -> list[Event]:
    return [("close",), ("stop", kind)]


# ── chat_pool.probe_session ─────────────────────────────────────────────────────────────────────────────────────────

ENTERED: list[Event] = [*OPENED, ("journal_start", "probe-look", "_probe", REG),
                        ("goto", SITE, {"wait_until": "domcontentloaded"})]
CLEANED: list[Event] = [("url",), ("confirm_and_register", "page", "probe-look", "_probe", REG),
                        ("retire_url", CHAT, "probe session ended", REG), ("sweep_retired", "page", REG)]
ENDED: Event = ("journal_end", "run-1", REG)
BODY: Event = ("body",)


def probe(look: Look, error: BaseException | None = None) -> None:
    """One probe of the page, as diag_chatgpt does it: `with pool.probe_session(...) as page`."""
    with chat_pool.probe_session("look", REG) as page:
        assert page is look
        look.events.append(BODY)
        if error:
            raise error


def not_on_a_chat(url: str) -> Event:
    return ("print", f"  [probe] not on a /c/ conversation at exit ({url}); nothing to register — if the probe created "
                     "chats elsewhere, reconcile_chats will list them for review")


def test_a_probe_that_ends_on_a_chat_registers_retires_and_sweeps_it(look: Look) -> None:
    probe(look)
    assert look.events == [*ENTERED, BODY, *CLEANED, ENDED, *closed()]


def test_nothing_happens_before_the_with_and_the_default_registry_is_none(look: Look) -> None:
    session = chat_pool.probe_session("x y")
    assert look.events == []
    with session:
        pass
    assert look.events == [
        *OPENED, ("journal_start", "probe-x y", "_probe", None), ENTERED[-1], ("url",),
        ("confirm_and_register", "page", "probe-x y", "_probe", None),
        ("retire_url", CHAT, "probe session ended", None), ("sweep_retired", "page", None),
        ("journal_end", "run-1", None), *closed()]


@pytest.mark.parametrize("answer", [None, {}])
def test_a_chat_that_was_not_registered_is_not_retired_but_the_sweep_runs(look: Look, answer: object) -> None:
    look.answers["confirm_and_register"] = [answer]
    probe(look)
    assert look.events == [*ENTERED, BODY, *CLEANED[:2], CLEANED[3], ENDED, *closed()]


def test_a_probe_that_is_not_on_a_chat_says_the_url_of_a_second_read(look: Look) -> None:
    look.answers["url"] = [SITE, CHAT]
    probe(look)
    assert look.events == [*ENTERED, BODY, ("url",), ("url",), not_on_a_chat(CHAT), CLEANED[3], ENDED, *closed()]


@pytest.mark.parametrize("error", [ValueError("mine"), KeyboardInterrupt("mine"), SystemExit("mine")])
def test_an_error_of_the_probe_comes_out_after_the_clean_up(look: Look, error: BaseException) -> None:
    with pytest.raises(type(error)) as raised:
        probe(look, error)
    assert raised.value is error
    assert look.events == [*ENTERED, BODY, *CLEANED, ENDED, *closed(type(error).__name__)]


def test_a_page_that_does_not_open_is_cleaned_up_without_the_probe(look: Look) -> None:
    look.answers.update(goto=[RuntimeError("net::ERR")], url=["about:blank"])
    with pytest.raises(RuntimeError, match="net::ERR"):
        probe(look)
    assert look.events == [*ENTERED, ("url",), ("url",), not_on_a_chat("about:blank"), CLEANED[3], ENDED,
                           *closed("RuntimeError")]


@pytest.mark.parametrize(("call", "count"), [("launch_profile", 3), ("new_page", 4), ("journal_start", 5)])
def test_an_error_before_the_page_is_opened_cleans_nothing_up(look: Look, call: str, count: int) -> None:
    look.answers[call] = [RuntimeError("no")]
    with pytest.raises(RuntimeError, match="no"):
        probe(look)
    assert look.events == [*ENTERED[:count], ("stop", "RuntimeError")]


@pytest.mark.parametrize(("call", "answer", "said"), [
    ("url", RuntimeError("Target closed\nCall log:"), "Target closed"),
    ("confirm_and_register", ValueError("two\r\nlines"), "two"), ("confirm_and_register", {"title": "t"}, "'url'"),
    ("retire_url", OSError("disk full"), "disk full"), ("sweep_retired", RuntimeError("429"), "429")])
def test_an_error_in_the_clean_up_is_said_and_the_session_still_closes(look: Look, call: str, answer: object,
                                                                       said: str) -> None:
    look.answers[call] = [answer]
    probe(look)
    done = 1 + next(n for n, event in enumerate(CLEANED) if event[0] == call)
    assert look.events == [*ENTERED, BODY, *CLEANED[:done], ("print", f"  [probe] exit cleanup error: {said}"), ENDED,
                           *closed()]


def test_an_error_of_the_second_url_read_is_said_too_and_nothing_is_swept(look: Look) -> None:
    look.answers["url"] = [SITE, RuntimeError("gone")]
    probe(look)
    assert look.events == [*ENTERED, BODY, ("url",), ("url",), ("print", "  [probe] exit cleanup error: gone"), ENDED,
                           *closed()]


@pytest.mark.parametrize("call", ["url", "confirm_and_register", "retire_url", "sweep_retired"])
@pytest.mark.parametrize(("error", "kind", "after"), [
    (RuntimeError(""), ValueError, [("print", "  [probe] exit cleanup error: RuntimeError"), ENDED, ("close",)]),
    (KeyboardInterrupt(), KeyboardInterrupt, [])])
def test_an_error_with_no_message_closes_the_session_and_a_ctrl_c_leaves_it_open(
        look: Look, call: str, error: BaseException, kind: type[BaseException], after: list[Event]) -> None:
    """The error is said by its class name, and the probe's own comes out. As it is: nothing catches the Ctrl-C."""
    look.answers[call] = [error]
    with pytest.raises(kind):
        probe(look, ValueError("mine"))
    done = 1 + next(n for n, event in enumerate(CLEANED) if event[0] == call)
    assert look.events == [*ENTERED, BODY, *CLEANED[:done], *after, ("stop", kind.__name__)]


def test_a_journal_that_cannot_be_closed_raises_and_the_browser_stays_open(look: Look) -> None:
    look.answers["journal_end"] = [OSError("disk full")]
    mine = ValueError("mine")
    with pytest.raises(OSError, match="disk full") as raised:
        probe(look, mine)
    assert raised.value.__context__ is mine
    assert look.events == [*ENTERED, BODY, *CLEANED, ENDED, ("stop", "OSError")]


def test_a_browser_that_does_not_close_is_nothing_but_a_ctrl_c_there_is(look: Look) -> None:
    look.answers["close"] = [RuntimeError(""), KeyboardInterrupt()]
    probe(look)
    assert look.events == [*ENTERED, BODY, *CLEANED, ENDED, *closed()]
    with pytest.raises(KeyboardInterrupt):
        probe(look)
    assert look.events[-2:] == closed("KeyboardInterrupt")


def test_both_imports_come_first_and_playwright_before_chat_delete(look: Look, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "chat_delete", None)
    with pytest.raises(ImportError, match="chat_delete"):
        probe(look)
    assert look.events == [("import", "sync_playwright")]


def test_a_probe_leaves_an_ended_run_and_a_retired_chat_in_the_registry(look: Look, tmp_path: Path,
                                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    for name, real in REAL.items():  # the real registry calls, on a file of the test's own
        monkeypatch.setattr(chat_pool, name, real)
    monkeypatch.setattr(chat_pool, "now_iso_z", lambda: "<now>")
    test_reg = tmp_path / "reg.json"
    look.answers["evaluate"] = [{"id": "conv-9", "verified": True}]
    with chat_pool.probe_session("look", test_reg):
        during = json.loads(test_reg.read_text(encoding="utf-8"))
    run = {"id": "<now>|probe-look", "purpose": "probe-look", "batch": "_probe", "started": "<now>", "ended": None}
    assert during == {"cap": 25, "chats": [], "retired": [], "runs": [run]}
    assert json.loads(test_reg.read_text(encoding="utf-8")) == {
        "cap": 25, "chats": [], "runs": [{**run, "ended": "<now>"}],
        "retired": [{"purpose": "probe-look", "url": CHAT, "count": 0, "created_at": "<now>", "batch": "_probe",
                     "title": "social: probe-look", "retired_at": "<now>", "reason": "probe session ended"}]}


# ── list_chats_api.main ─────────────────────────────────────────────────────────────────────────────────────────────

LISTED: list[Event] = [*OPENED, ("goto", SITE, {"wait_until": "domcontentloaded", "timeout": 60000}),
                       ("wait_for_timeout", 4000), ("list_live", "page")]
REGISTRY = {"chats": [{"url": SITE + "c/a", "purpose": "city"}, {"url": SITE + "c/gone", "purpose": "old"}],
            "retired": [{"url": SITE + "c/b", "purpose": None}]}
LIVE = [{"id": "b", "title": "", "created": "2026-12-01T00:00:00Z", "updated": "2026-12-19T08:00:00Z", "archived": True},
        {"id": "a", "title": "social: city", "created": "2026-12-02T00:00:00Z", "updated": "2026-12-20T10:00:00Z",
         "archived": False},
        {"id": "c", "title": "A title that is longer than the forty-five it shows", "updated": None}]
PRINTED: list[Event] = [
    ("print", "\nConversations: 3  (visible: 2, archived: 1)"), ("print", "Registry matches: 2 of 3\n"),
    ("print", "  social: city                                   visible   2026-12-20  [active: city]"),
    ("print", "  (untitled)                                     archived  2026-12-19  [retired: None]"),
    ("print", "  A title that is longer than the forty-five it  visible     ")]
NOW: Event = ("now", timezone.utc)


def run(monkeypatch: pytest.MonkeyPatch, main: Callable[[], object], *argv: object) -> object:
    monkeypatch.setattr(sys, "argv", ["the script", *map(str, argv)])
    return main()


def written(path: Path) -> str:
    """The file's text, its line ends the system's own."""
    return path.read_bytes().decode("utf-8").replace(os.linesep, "\n")


def test_the_list_as_printed(look: Look, monkeypatch: pytest.MonkeyPatch) -> None:
    look.answers.update(load=[REGISTRY], list_live=[(LIVE, [])])
    assert run(monkeypatch, list_chats_api.main) is None
    assert look.events == [("load", None), *LISTED, *closed(), *PRINTED]


def test_errors_are_warned_first_and_exit_1_comes_after_the_report(look: Look, monkeypatch: pytest.MonkeyPatch,
                                                                   tmp_path: Path) -> None:
    look.answers.update(load=[REGISTRY], list_live=[(LIVE[:1], ["visible: HTTP 429", "archived: x"])])
    out = tmp_path / "out.json"
    with pytest.raises(SystemExit) as stopped:
        run(monkeypatch, list_chats_api.main, "--registry", "some/reg.json", "--json", out)
    assert stopped.value.code == 1
    assert look.events == [
        ("load", Path("some/reg.json")), *LISTED, *closed(), ("print", "WARNING: visible: HTTP 429", "stderr"),
        ("print", "WARNING: archived: x", "stderr"), ("print", "\nConversations: 1  (visible: 0, archived: 1)"),
        ("print", "Registry matches: 1 of 3\n"), PRINTED[3], NOW, ("print", f"\nWrote {out}")]
    assert written(out) == """\
{
  "scanned_at": "2026-12-23T09:30:00.250000Z",
  "chats": [
    {
      "id": "b",
      "title": "",
      "create_time": "2026-12-01T00:00:00Z",
      "update_time": "2026-12-19T08:00:00Z",
      "is_archived": true,
      "bucket": "archived",
      "url": "https://chatgpt.com/c/b",
      "registered": "retired",
      "purpose": null
    }
  ]
}
"""


def test_errors_exit_1_without_a_report_too(look: Look, monkeypatch: pytest.MonkeyPatch) -> None:
    look.answers["list_live"] = [([], ["x"])]
    with pytest.raises(SystemExit) as stopped:
        run(monkeypatch, list_chats_api.main)
    assert stopped.value.code == 1 and look.events[-1] == ("print", "Registry matches: 0 of 0\n")


@pytest.mark.parametrize(("chats", "shown", "more"), [(40, 40, []), (41, 40, ["  ... 1 more (see --json)"]),
                                                      (45, 3, ["  ... 42 more (see --json)"])])
def test_the_first_rows_only_and_how_many_more(look: Look, monkeypatch: pytest.MonkeyPatch, chats: int, shown: int,
                                               more: list[str]) -> None:
    if shown != 40:
        monkeypatch.setattr(list_chats_api, "SHOWN", shown)
    live = [{"id": f"c{n}", "title": f"t{n}", "updated": f"2026-12-{n:02}"} for n in range(chats)]
    look.answers["list_live"] = [(live, [])]
    assert run(monkeypatch, list_chats_api.main) is None
    rows = [str(event[1]) for event in look.events[len(LISTED) + 5:]]
    assert [row.split()[0] for row in rows[:shown]] == [f"t{n}" for n in range(chats - 1, chats - 1 - shown, -1)]
    assert rows[shown:] == more


def test_the_inventory_is_asked_once_after_the_warnings(look: Look, monkeypatch: pytest.MonkeyPatch) -> None:
    look.answers.update(inventory=[([], {"a": 1, "b": 2})], list_live=[(LIVE, ["x"])])
    monkeypatch.setattr(list_chats_api, "inventory", functools.partial(look.act, "inventory"))
    with pytest.raises(SystemExit):
        run(monkeypatch, list_chats_api.main)
    assert look.events[len(LISTED) + 3:] == [
        ("print", "WARNING: x", "stderr"), ("inventory", LIVE, {"chats": [], "retired": []}),
        ("print", "\nConversations: 0  (visible: 0, archived: 0)"), ("print", "Registry matches: 0 of 2\n")]


def test_a_report_that_cannot_be_written_raises_after_the_list_was_printed(look: Look, monkeypatch: pytest.MonkeyPatch,
                                                                           tmp_path: Path) -> None:
    look.answers["list_live"] = [([], ["x"])]
    with pytest.raises(FileNotFoundError):
        run(monkeypatch, list_chats_api.main, "--json", tmp_path / "no folder" / "out.json")
    assert look.events[-2:] == [("print", "Registry matches: 0 of 0\n"), NOW]


# ── probe_first_prompts.main ────────────────────────────────────────────────────────────────────────────────────────

ASKED: list[Event] = [*OPENED, ("goto", SITE, {"wait_until": "domcontentloaded", "timeout": 60000}),
                      ("composer_loaded", "page", 30000)]
PACED: Event = ("wait_for_timeout", 400)
TWO = {"id": "0123456789", "title": "Thumb é", "user_messages": 5, "prompts": ["make a cat", ""]}


@pytest.fixture
def ids(tmp_path: Path) -> Path:
    path = tmp_path / "ids.txt"
    path.write_bytes(b"\xef\xbb\xbf0123456789\r\n\r\n   \r\n  b2 \nc3")
    return path


def test_each_chat_is_asked_printed_and_paced_in_turn(look: Look, monkeypatch: pytest.MonkeyPatch, ids: Path,
                                                      tmp_path: Path) -> None:
    look.answers.update(composer_loaded=[False], evaluate=[
        TWO, {"id": "b2", "error": "HTTP 404"}, {"user_messages": 0, "prompts": []}])
    out = tmp_path / "out.json"
    assert run(monkeypatch, probe_first_prompts.main, "--ids", ids, "--json", out) is None
    assert look.events == [
        *ASKED, ("evaluate", ASK, "0123456789"), ("print", "\n### Thumb é  (01234567…, 5 user msgs)"),
        ("print", "  [1] make a cat"), ("print", "  [2] (image/file-only message)"), PACED,
        ("evaluate", ASK, "b2"), ("print", "\n### b2\n  ERROR HTTP 404"), PACED,
        ("evaluate", ASK, "c3"), ("print", "\n### None  (c3…, 0 user msgs)"), PACED, *closed(),
        ("print", f"\nWrote {out}")]
    assert written(out) == """\
[
  {
    "id": "0123456789",
    "title": "Thumb \\u00e9",
    "user_messages": 5,
    "prompts": [
      "make a cat",
      ""
    ]
  },
  {
    "id": "b2",
    "error": "HTTP 404"
  },
  {
    "user_messages": 0,
    "prompts": []
  }
]
"""


def test_without_ids_or_json_the_session_opens_and_closes(look: Look, monkeypatch: pytest.MonkeyPatch, ids: Path,
                                                          tmp_path: Path) -> None:
    ids.write_text("\n \n", encoding="utf-8")
    assert run(monkeypatch, probe_first_prompts.main, "--ids", ids) is None
    assert look.events == [*ASKED, *closed()]
    assert run(monkeypatch, probe_first_prompts.main, "--ids", ids, "--json", tmp_path / "out.json") is None
    assert written(tmp_path / "out.json") == "[]\n"


@pytest.mark.parametrize(("answer", "error", "said"), [
    (None, "'NoneType' object has no attribute 'get'", []), ({}, "'user_messages'", []),
    ({"title": "t", "user_messages": 1}, "'prompts'", ["\n### t  (01234567…, 1 user msgs)"]),
    ({"title": "t", "user_messages": 1, "prompts": None}, "'NoneType' object is not iterable",
     ["\n### t  (01234567…, 1 user msgs)"])])
def test_an_answer_it_cannot_read_stops_the_run_and_writes_nothing(look: Look, monkeypatch: pytest.MonkeyPatch,
                                                                   ids: Path, tmp_path: Path, answer: object,
                                                                   error: str, said: list[str]) -> None:
    look.answers["evaluate"] = [answer]
    with pytest.raises((AttributeError, KeyError, TypeError)) as raised:
        run(monkeypatch, probe_first_prompts.main, "--ids", ids, "--json", tmp_path / "out.json")
    assert str(raised.value) == error
    assert look.events == [*ASKED, ("evaluate", ASK, "0123456789"), *(("print", line) for line in said),
                           *closed(type(raised.value).__name__)]
    assert not (tmp_path / "out.json").exists()


def test_the_results_that_cannot_be_written(look: Look, monkeypatch: pytest.MonkeyPatch, ids: Path,
                                            tmp_path: Path) -> None:
    look.answers["evaluate"] = [{"error": "x"}]
    with pytest.raises(FileNotFoundError):
        run(monkeypatch, probe_first_prompts.main, "--ids", ids, "--json", tmp_path / "no folder" / "out.json")
    assert look.events[-3:] == [PACED, *closed()]


# ── both mains ──────────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("main", "call"), [*((list_chats_api.main, call) for call in STEPS[:5]),
                                            *((probe_first_prompts.main, STEPS[n]) for n in (0, 1, 2, 5, 6, 3))])
@pytest.mark.parametrize("close", [None, RuntimeError("closed already")])
def test_the_browser_is_closed_on_any_error_and_an_error_of_the_close_comes_out(
        look: Look, monkeypatch: pytest.MonkeyPatch, ids: Path, tmp_path: Path, main: Callable[[], None], call: str,
        close: BaseException | None) -> None:
    look.answers.update({"evaluate": [{"error": "x"}], call: [ValueError("no")], "close": [close]})
    lists = main is list_chats_api.main
    whole = [("load", None), *LISTED] if lists else [*ASKED, ("evaluate", ASK, "0123456789"),
                                                     ("print", "\n### 0123456789\n  ERROR x"), PACED]
    done = 1 + next(n for n, event in enumerate(whole) if event[0] == call)
    with pytest.raises((ValueError, RuntimeError)) as raised:
        run(monkeypatch, main, *([] if lists else ["--ids", ids]), "--json", tmp_path / "out.json")
    opened = call != "launch_profile"
    assert str(raised.value) == ("closed already" if close and opened else "no")
    kind = type(raised.value).__name__
    assert look.events == [*whole[:done], *(closed(kind) if opened else [("stop", kind)])]
    assert not (tmp_path / "out.json").exists()


@pytest.mark.parametrize("main", [list_chats_api.main, probe_first_prompts.main])
def test_a_close_that_raises_after_a_good_run_comes_out(look: Look, monkeypatch: pytest.MonkeyPatch, ids: Path,
                                                        tmp_path: Path, main: Callable[[], None]) -> None:
    look.answers.update(evaluate=[{"error": "x"}], close=[RuntimeError("closed already")])
    argv: list[object] = [] if main is list_chats_api.main else ["--ids", ids]
    with pytest.raises(RuntimeError, match="closed already"):
        run(monkeypatch, main, *argv, "--json", tmp_path / "out.json")
    assert look.events[-2:] == closed("RuntimeError") and not (tmp_path / "out.json").exists()


def test_the_input_is_read_before_playwright_is_imported(look: Look, monkeypatch: pytest.MonkeyPatch, ids: Path,
                                                         tmp_path: Path) -> None:
    monkeypatch.setitem(sys.modules, "playwright.sync_api", None)
    with pytest.raises(ImportError, match="playwright"):
        run(monkeypatch, list_chats_api.main)
    assert look.events == [("load", None)]
    with pytest.raises(FileNotFoundError):
        run(monkeypatch, probe_first_prompts.main, "--ids", tmp_path / "none.txt")
    with pytest.raises(ImportError, match="playwright"):
        run(monkeypatch, probe_first_prompts.main, "--ids", ids)
    assert look.events == [("load", None)]
