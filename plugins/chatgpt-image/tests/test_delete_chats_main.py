"""Pins delete_chats.main (roadmap D3, order T16, ticket T8b), as social-media's cleanup runs it (--dry-run, --fix) and
as Mike does: the command line, the plan it prints, the dry run, the retirements written before --since is read, the
late import of Playwright, the one browser session (the sweep, the approved deletes, the reconcile and the second
sweep) and its close whatever happens, and the exit code. The page is conftest's `chat` fake; the project's folders,
pool.launch_profile, chat_delete.sweep_retired and reconcile_chats.run_reconcile stand in, each call logged as
(name, "page" for the page or what it got, ...) and answered from answers[name, that]; Playwright is a stand-in
module whose import, start and stop are logged."""
from __future__ import annotations

import json
import sys
import types
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

import chat_delete
import chat_pool
import delete_chats
import project_folders
import reconcile_chats

Event = tuple[object, ...]
U1, U2, U3, U4, U5 = (f"https://chatgpt.com/c/id-{n}" for n in range(1, 6))
C1 = {"url": U1, "purpose": "city", "batch": "B-1", "title": "b-roll: city"}
C2 = {"url": U2, "purpose": "evergreen"}
C3 = {"url": U3, "purpose": "a-purpose-longer-than-thirty-characters", "batch": "b-2"}
REGISTRY = {"chats": [C1, C2, C3], "retired": [{"url": U4, "reason": "rotated"}],
            "title_gate_skipped": [{"url": U5, "purpose": "old", "title": "social: old"}]}
HEALABLE = "gate-skipped, healable (title drifted off the verified rename)"
NOW: Event = ("now", timezone.utc)
GOTO: Event = ("goto", "https://chatgpt.com/", {"wait_until": "domcontentloaded", "timeout": 30000})
RECONCILE: Event = ("print", "\n--- reconcile (registry vs live account) ---")
SECOND = ("print", "\n[chat-delete] sweeping what reconcile just queued (adopted orphans / dead slots)...")
NEVER = ("print", "  last reconcile: never run — a live cleanup (or reconcile_chats.py) runs it")
NO_BATCHES = ("print", "  no batches file named (batches_file in .claude/chatgpt-image.json) — batch-completion "
                       "retirement skipped.")


class Clock:
    """delete_chats.datetime with a fixed now: each read is logged as ("now", tz)."""

    fromisoformat = staticmethod(datetime.fromisoformat)

    def __init__(self, events: list[Event]) -> None:
        self.events = events

    def now(self, tz: object = None) -> datetime:
        self.events.append(("now", tz))
        return datetime(2026, 12, 21, 23, 59, 59, 999000, tzinfo=timezone.utc)


class Browser:
    """What pool.launch_profile gives: new_page gives the chat page; both calls are logged and can be scripted."""

    def __init__(self, page: Any) -> None:
        self.page = page

    def new_page(self) -> Any:
        self.page.act("new_page", "browser")
        return self.page

    def close(self) -> None:
        self.page.act("close", "browser")


class Session:
    """What sync_playwright() gives: its start is logged, and its stop with the kind of exception going through."""

    def __init__(self, page: Any) -> None:
        self.page = page

    def __enter__(self) -> str:
        self.page.act("playwright", "start")
        return "the playwright"

    def __exit__(self, kind: type[BaseException] | None, *_: object) -> None:
        self.page.events.append(("playwright", "stop", kind and kind.__name__))


def stand_in(page: Any, name: str) -> Callable[..., object]:
    def call(given: object, *args: object, **kwargs: object) -> object:
        return page.act(name, "page" if given is page else given, *args, *([kwargs] if kwargs else []))
    return call


@pytest.fixture
def page(chat: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    def imported(name: str) -> object:
        if name != "sync_playwright":
            raise AttributeError(name)  # the import system asks for __path__ and the like
        chat.events.append(("import", name))
        return lambda: Session(chat)

    playwright = types.ModuleType("playwright.sync_api")
    setattr(playwright, "__getattr__", imported)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", playwright)
    monkeypatch.setattr(delete_chats, "datetime", Clock(chat.events))
    monkeypatch.setattr(chat_pool, "retire_url", chat.passing("retire_url", chat_pool.retire_url))
    for module, name in [(project_folders, "folder"), (chat_pool, "launch_profile"), (chat_delete, "sweep_retired"),
                         (reconcile_chats, "run_reconcile")]:
        monkeypatch.setattr(module, name, stand_in(chat, name))
    chat.answers["launch_profile", "the playwright"] = [Browser(chat)]
    chat.answers["sweep_retired", "page"] = [{"deleted": 0, "failed": 0, "gated": 0}]
    chat.answers["run_reconcile", "page"] = [{"live": 3}]
    return chat


@pytest.fixture
def reg(tmp_path: Path, page: Any) -> Path:
    """The registry, with its batches file named by the project."""
    path = tmp_path / "reg.json"
    path.write_text(json.dumps(REGISTRY), encoding="utf-8")
    batches = tmp_path / "batches.json"
    batches.write_text(json.dumps([{"batch": "b-1", "status": "completed"}, {"batch": "b-2", "status": "active"}]),
                       encoding="utf-8")
    page.answers["folder", "batches_file"] = [batches]
    return path


def run(monkeypatch: pytest.MonkeyPatch, *argv: object) -> object:
    monkeypatch.setattr(sys, "argv", ["delete_chats.py", *map(str, argv)])
    return delete_chats.main()


def exits(monkeypatch: pytest.MonkeyPatch, *argv: object) -> object:
    with pytest.raises(SystemExit) as stopped:
        run(monkeypatch, *argv)
    return stopped.value.code


def planned(reg: Path | None, verb: str = "Deleting") -> list[Event]:
    return [("pool", "status", reg), ("folder", "batches_file"), ("print", f"  {verb} 3 chat(s):"),
            ("print", f"    {'?':30} — rotated\n      {U4}"), ("print", f"    {'old':30} — {HEALABLE}\n      {U5}"),
            ("print", f"    {'city':30} — batch B-1 completed\n      {U1}"),
            ("print", "  Keeping 2 active chat(s) (evergreen, active batch, or unregistered batch).")]


def retired(reg: Path | None) -> list[Event]:
    return [("pool", "retire_url", U1, "batch B-1 completed", reg),
            ("print", f"  [chat-pool] retired city chat (batch B-1 completed): {U1}")]


def opened() -> list[Event]:
    return [("import", "sync_playwright"), ("playwright", "start"), ("launch_profile", "the playwright"),
            ("new_page", "browser"), GOTO, ("wait", 3000)]


def closed(kind: str | None = None) -> list[Event]:
    return [("close", "browser"), ("playwright", "stop", kind)]


def test_a_dry_run_prints_the_plan_and_touches_nothing(page: Any, reg: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    before = reg.read_bytes()
    assert run(monkeypatch, "--dry-run", "--registry", reg) is None
    assert page.events == [*planned(reg, "Would delete"), NEVER,
                           ("print", "\n  [dry-run] nothing deleted, registry untouched.")]
    assert reg.read_bytes() == before


def test_a_dry_run_with_nothing_to_delete(page: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    chat_pool.REG.write_text(json.dumps({"chats": [C2]}), encoding="utf-8")
    assert run(monkeypatch, "--dry-run", "--retire", "other") is None
    assert page.events == [("pool", "status", None), ("folder", "batches_file"), NO_BATCHES,
                           ("print", "  No chats to delete. (1 active chat(s) kept.)"), NEVER,
                           ("print", "\n  [dry-run] nothing deleted, registry untouched.")]


@pytest.mark.parametrize(("at", "age", "read"), [("2026-12-20T11:00:00.000Z", "37h ago", [NOW]),
                                                 ("2026-12-16T00:00:00Z", "6d ago", [NOW]), (None, "", [])])
def test_a_dry_run_shows_the_last_reconcile(page: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                            at: str | None, age: str, read: list[Event]) -> None:
    review = [{"title": f"t{n}", "id": f"r{n}", "why": "in a run window"} for n in range(22)]
    last = {"at": at, "live": 1, "dead": 2, "drifted": 3, "orphans": 4, "review": 22, "queued": 5,
            "review_list": review}
    chat_pool.REG.write_text(json.dumps({"last_reconcile": last}), encoding="utf-8")
    assert run(monkeypatch, "--dry-run") is None
    assert page.events[:4] == [("pool", "status", None), ("folder", "batches_file"), NO_BATCHES,
                               ("print", "  No chats to delete. (0 active chat(s) kept.)")]
    assert page.events[4:] == [
        *read, ("print", f"  last reconcile ({str(at)[:16]}Z, {age}): live=1 dead=2 drifted=3 orphans=4 review=22 "
                         "queued=5"),
        *[("print", f"    REVIEW  \"t{n}\" https://chatgpt.com/c/r{n} (in a run window)") for n in range(20)],
        ("print", "    ... 2 more on the registry's last_reconcile.review_list"),
        ("print", "    (review items are never auto-deleted: approve per URL with --approved-file <json>)"),
        ("print", "\n  [dry-run] nothing deleted, registry untouched.")]


def shows(page: Any, monkeypatch: pytest.MonkeyPatch, last: object) -> list[Event]:
    """What a dry run prints for this last_reconcile, between its plan and its closing line."""
    chat_pool.REG.write_text(json.dumps({"last_reconcile": last}), encoding="utf-8")
    assert run(monkeypatch, "--dry-run") is None
    return [e for e in page.events[4:-1] if e != NOW]


@pytest.mark.parametrize("last", [{}, None])
def test_an_empty_last_reconcile_was_never_run(page: Any, monkeypatch: pytest.MonkeyPatch, last: object) -> None:
    assert shows(page, monkeypatch, last) == [NEVER]


@pytest.mark.parametrize(("last", "age"), [
    ({"at": "2026-12-21T11:36:00Z"}, "2026-12-21T11:36Z, 12h ago"),  # 12.4 h
    ({"at": "2026-12-20T00:00:00Z"}, "2026-12-20T00:00Z, 48h ago"),  # a millisecond short of 48 h
    ({"at": "2026-12-19T23:59:59.999Z", "review_list": None}, "2026-12-19T23:59Z, 2d ago"),  # 48 h: days from here
    ({"at": "2026-11-21T18:00:00Z"}, "2026-11-21T18:00Z, 30d ago"),  # 30 days and 6 hours
    ({"at": "soon", "review_list": []}, "soonZ, "),
])
def test_a_last_reconcile_with_no_counts_and_nothing_to_review(page: Any, monkeypatch: pytest.MonkeyPatch,
                                                               last: object, age: str) -> None:
    assert shows(page, monkeypatch, last) == [
        ("print", f"  last reconcile ({age}): live=None dead=None drifted=None orphans=None review=None queued=None")]


@pytest.mark.parametrize(("listed", "shown", "more"), [
    (1, 1, []), (20, 20, []), (21, 20, [("print", "    ... 1 more on the registry's last_reconcile.review_list")]),
    (45, 20, [("print", "    ... 25 more on the registry's last_reconcile.review_list")])])
def test_twenty_reviews_are_shown_and_the_rest_counted(page: Any, monkeypatch: pytest.MonkeyPatch, listed: int,
                                                       shown: int, more: list[Event]) -> None:
    said = shows(page, monkeypatch, {"review_list": [{"id": f"r{n}"} for n in range(listed)]})
    assert said[1:] == [
        *[("print", f"    REVIEW  \"None\" https://chatgpt.com/c/r{n} (None)") for n in range(shown)], *more,
        ("print", "    (review items are never auto-deleted: approve per URL with --approved-file <json>)")]


def test_a_live_run_retires_then_sweeps_and_reconciles_in_one_session(page: Any, reg: Path,
                                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    assert run(monkeypatch, "--registry", reg, "--fix") is None
    assert page.events == [*planned(reg), *retired(reg), *opened(), ("sweep_retired", "page", reg), RECONCILE,
                           ("run_reconcile", "page", reg, {"fix": True, "since": None}), *closed()]
    after = json.loads(reg.read_text(encoding="utf-8"))
    assert after["chats"] == [C2, C3]
    assert after["retired"] == [*REGISTRY["retired"], {**C1, "retired_at": "<now>", "reason": "batch B-1 completed"}]


def test_the_default_registry_and_a_retire_on_request(page: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    chat_pool.REG.write_text(json.dumps({"chats": [C2, C3]}), encoding="utf-8")
    assert run(monkeypatch, "--retire", "evergreen", "--retire", "nothing") is None
    why = "retired on request (--retire)"
    assert page.events == [("pool", "status", None), ("folder", "batches_file"), NO_BATCHES,
                           ("print", "  Deleting 1 chat(s):"), ("print", f"    {'evergreen':30} — {why}\n      {U2}"),
                           ("print", "  Keeping 1 active chat(s) (evergreen, active batch, or unregistered batch)."),
                           ("pool", "retire_url", U2, why, None),
                           ("print", f"  [chat-pool] retired evergreen chat ({why}): {U2}"), *opened(),
                           ("sweep_retired", "page", None), RECONCILE,
                           ("run_reconcile", "page", None, {"fix": False, "since": None}), *closed()]


@pytest.mark.parametrize(("fixed", "again"), [
    ({"queued_orphans": 2}, True), ({"cleared_dead": 1}, True), ({"queued_orphans": 1, "cleared_dead": 1}, True),
    ({}, False), (None, False), ({"queued_orphans": 0, "cleared_dead": 0}, False), ("missing", False),
])
def test_what_reconcile_queued_is_swept_in_the_same_session(page: Any, reg: Path, monkeypatch: pytest.MonkeyPatch,
                                                            fixed: object, again: bool) -> None:
    page.answers["run_reconcile", "page"] = [{"live": 3} if fixed == "missing" else {"live": 3, "fixed": fixed}]
    assert run(monkeypatch, "--registry", reg) is None
    tail = [SECOND, ("sweep_retired", "page", reg)] if again else []
    assert page.events[-5 - len(tail):] == [("sweep_retired", "page", reg), RECONCILE,
                                            ("run_reconcile", "page", reg, {"fix": False, "since": None}), *tail,
                                            *closed()]


@pytest.mark.parametrize(("sweeps", "code"), [
    ([{"failed": 1}], 1), ([{"failed": 0}, {"failed": 2}], 1), ([{}], None), ([{"deleted": 4}, {"failed": 0}], None),
    ([{"failed": True}], 1),
])
def test_a_failed_delete_exits_1_after_the_session_closed(page: Any, reg: Path, monkeypatch: pytest.MonkeyPatch,
                                                          sweeps: list[object], code: int | None) -> None:
    page.answers["sweep_retired", "page"] = sweeps
    page.answers["run_reconcile", "page"] = [{"fixed": {"queued_orphans": 1}}]
    if code is None:
        assert run(monkeypatch, "--registry", reg) is None
    else:
        assert exits(monkeypatch, "--registry", reg) == code
    assert page.events[-4:] == [SECOND, ("sweep_retired", "page", reg), *closed()]


def test_a_reconcile_that_could_not_list_the_account_still_exits_0(page: Any, reg: Path,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """As it is: run_reconcile's {"error": ...} adds nothing to the failures."""
    page.answers["run_reconcile", "page"] = [{"error": "no access token"}]
    assert run(monkeypatch, "--registry", reg) is None
    assert page.events[-3:] == [("run_reconcile", "page", reg, {"fix": False, "since": None}), *closed()]


def test_the_approved_file_runs_between_the_sweep_and_the_reconcile(page: Any, reg: Path, tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "approved.json"
    path.write_text(json.dumps([U5, "x"]), encoding="utf-8")
    page.answers["evaluate", "get"] = [{"status": 404}]
    assert exits(monkeypatch, "--approved-file", path, "--registry", reg, "--since", "2026-08-04") == 1
    assert page.events == [*planned(reg), *retired(reg), *opened(), ("sweep_retired", "page", reg), NOW,
                           ("print", f"\n[approved] 2 chat(s) approved by Mike ({path})"), ("evaluate", "get", "id-5"),
                           ("print", f"  already gone: {U5}"), ("print", "  SKIP not a chat url/id: x"),
                           ("print", "[approved] done: 1 deleted, 1 failed/skipped"), RECONCILE,
                           ("run_reconcile", "page", reg,
                            {"fix": False, "since": datetime(2026, 8, 4, tzinfo=timezone.utc)}), *closed()]


@pytest.mark.parametrize(("since", "parsed"), [
    ("2026-08-04", datetime(2026, 8, 4, tzinfo=timezone.utc)),
    ("2026-08-04T10:30", datetime(2026, 8, 4, 10, 30, tzinfo=timezone.utc)),
    ("2026-08-04T10:30+02:00", datetime(2026, 8, 4, 10, 30, tzinfo=timezone.utc)),  # the offset is replaced
])
def test_since_goes_to_the_reconcile_as_utc(page: Any, reg: Path, monkeypatch: pytest.MonkeyPatch, since: str,
                                            parsed: datetime) -> None:
    assert run(monkeypatch, "--registry", reg, "--since", since, "--fix") is None
    # repr, not ==: two aware datetimes at one instant are equal whatever their zones
    assert repr(page.events[-3]) == repr(("run_reconcile", "page", reg, {"fix": True, "since": parsed}))


def test_a_bad_since_raises_after_the_retirements_are_written(page: Any, reg: Path,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError, match="Invalid isoformat string: 'yesterday'"):
        run(monkeypatch, "--registry", reg, "--since", "yesterday")
    assert page.events == [*planned(reg), *retired(reg)]
    assert json.loads(reg.read_text(encoding="utf-8"))["chats"] == [C2, C3]


@pytest.mark.parametrize(("error", "lines", "kind", "shown"), [
    (RuntimeError("Profile in use\nCall log"), 3, "SystemExit", "Profile in use"),
    (RuntimeError(""), 3, "SystemExit", "RuntimeError"), (KeyboardInterrupt(), 0, "KeyboardInterrupt", ""),
])
def test_a_profile_that_cannot_open_stops_inside_the_session(page: Any, reg: Path, monkeypatch: pytest.MonkeyPatch,
                                                             error: BaseException, lines: int, kind: str,
                                                             shown: str) -> None:
    page.answers["launch_profile", "the playwright"] = [error]
    with pytest.raises(BaseException) as stopped:
        run(monkeypatch, "--registry", reg)
    assert type(stopped.value).__name__ == kind and (kind != "SystemExit" or stopped.value.args == (1,))
    said = [("print", "  ERROR: could not open the chatgpt-profile browser (in use by an image-gen run?)."),
            ("print", f"  {shown}"),
            ("print", f"  Retired chats stay queued; re-run later: python \"{Path(delete_chats.__file__).resolve()}\"")]
    assert page.events == [*planned(reg), *retired(reg), *opened()[:3], *said[:lines], ("playwright", "stop", kind)]


@pytest.mark.parametrize(("key", "steps"), [
    (("new_page", "browser"), 4), (GOTO[:2], 5), (("wait", 3000), 6), (("sweep_retired", "page"), 7),
    (("run_reconcile", "page"), 9),
])
def test_the_browser_is_closed_whatever_raised(page: Any, reg: Path, monkeypatch: pytest.MonkeyPatch,
                                               key: Event, steps: int) -> None:
    page.answers[key] = [RuntimeError("Target closed")]
    page.answers["close", "browser"] = [RuntimeError("closed already")]
    with pytest.raises(RuntimeError, match="Target closed"):
        run(monkeypatch, "--registry", reg)
    session = [*opened(), ("sweep_retired", "page", reg), RECONCILE,
               ("run_reconcile", "page", reg, {"fix": False, "since": None})]
    assert page.events == [*planned(reg), *retired(reg), *session[:steps], *closed("RuntimeError")]


@pytest.mark.parametrize(("error", "result"), [(RuntimeError("closed already"), None),
                                               (KeyboardInterrupt(), KeyboardInterrupt)])
def test_a_close_that_raises(page: Any, reg: Path, monkeypatch: pytest.MonkeyPatch, error: BaseException,
                             result: object) -> None:
    page.answers["close", "browser"] = [error]
    if result is None:
        assert run(monkeypatch, "--registry", reg, "--no-reconcile") is None
    else:
        with pytest.raises(KeyboardInterrupt):
            run(monkeypatch, "--registry", reg, "--no-reconcile")
    assert page.events[-3:] == [("sweep_retired", "page", reg), *closed(None if result is None else "KeyboardInterrupt")]


def test_a_failed_count_that_is_not_a_number_raises_where_it_is_added(page: Any, reg: Path,
                                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    page.answers["sweep_retired", "page"] = [{"failed": "1"}]
    with pytest.raises(TypeError, match=r"unsupported operand type\(s\) for \+=: 'int' and 'str'"):
        run(monkeypatch, "--registry", reg, "--approved-file", "none.json")
    assert page.events[-3:] == [("sweep_retired", "page", reg), *closed("TypeError")]
