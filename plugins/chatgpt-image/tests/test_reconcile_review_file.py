"""Pins the review file of reconcile_chats.run_reconcile (roadmap D3, order T16, ticket T8c): the full REVIEW list,
written for Mike's pick, only on the machine's own registry (reg_path None) and only when something is on REVIEW. What
it holds, where it goes, that it comes after the report and before the machine line, what a failed write says, and what
raises out of it. The page is conftest's `chat` fake; project_folders.folder stands in, logged as ("folder", key) and
answered from answers["folder", key]; the clock is fixed, each read logged."""
from __future__ import annotations

import builtins
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

import chat_pool
import project_folders
import reconcile_chats

Event = tuple[object, ...]
LIST = getattr(reconcile_chats, "_LIST_JS")
NAME = "chat-review-2026-12-21.json"
RUN = {"started": "2026-12-20T10:00:00.000Z", "ended": "2026-12-20T10:30:00.000Z", "purpose": "city"}
WHY = "created during run city started 2026-12-20T10:00Z"
OLD = {"id": "id-1", "title": "Café notes", "created": "2026-12-20T10:05:00.123456Z"}
NEW = {"id": "id-2", "title": "Notes", "created": "2026-12-20T10:10:00.123456Z"}
ROWS = [{"n": 1, "created": "2026-12-20", "title": "Notes", "id": "id-2", "url": "https://chatgpt.com/c/id-2",
         "why": WHY},
        {"n": 2, "created": "2026-12-20", "title": "Café notes", "id": "id-1", "url": "https://chatgpt.com/c/id-1",
         "why": WHY}]
TEXT = json.dumps({"note": "REVIEW ONLY. Unregistered chats our automation may have created. Nothing here is deleted "
                           "without Mike approving each URL (delete_chats.py --approved-file).",
                   "scanned_at": "<now>", "rows": ROWS}, indent=2, ensure_ascii=False)
SUMMARY = {"live": 2, "dead": 0, "drifted": 0, "orphans": 0, "review": 2, "queued": 0,
           "review_list": [{"id": "id-2", "title": "Notes", "created": "2026-12-20T10:10:00", "why": WHY},
                           {"id": "id-1", "title": "Café notes", "created": "2026-12-20T10:05:00", "why": WHY}],
           "orphan_list": []}
FOLDER: Event = ("folder", "review_dir")
NOW: Event = ("now", timezone.utc)
MACHINE: Event = ("print", "RECONCILE live=2 dead=0 drifted=0 orphans=0 review=2 queued=0")


class Clock:
    """reconcile_chats.datetime with a fixed now, a millisecond before midnight UTC: each read is ("now", tz)."""

    fromisoformat = staticmethod(datetime.fromisoformat)

    def __init__(self, page: Any) -> None:
        self.page = page

    def now(self, tz: object = None) -> object:
        return self.page.act("now", tz) or datetime(2026, 12, 21, 23, 59, 59, 999000, tzinfo=timezone.utc)


class Folder:
    """A review_dir, and the file in it, whose every call is logged and can be scripted."""

    def __init__(self, page: Any) -> None:
        self.page = page

    def __truediv__(self, name: str) -> Folder:
        self.page.act("file", name)
        return self

    @property
    def parent(self) -> Folder:
        return self

    def __str__(self) -> str:
        return "<review file>"

    def mkdir(self, **kwargs: object) -> None:
        self.page.act("mkdir", "review_dir", kwargs)

    def write_text(self, text: str, **kwargs: object) -> None:
        self.page.act("write_text", "review file", text, kwargs)


FILE: Event = ("file", NAME)
MKDIR: Event = ("mkdir", "review_dir", {"parents": True, "exist_ok": True})
ISO: Event = ("pool", "now_iso_z")
WRITE: Event = ("write_text", "review file", TEXT, {"encoding": "utf-8"})
WRITTEN: Event = ("print", "        full review list: <review file>")
STEPS: list[Event] = [FOLDER, NOW, FILE, MKDIR, ISO, WRITE, WRITTEN]


@pytest.fixture
def page(chat: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    """Two chats on REVIEW, the machine's own registry (conftest points it into tmp_path), no review_dir named."""
    def folder(*args: object) -> object:
        return chat.act("folder", *args)

    monkeypatch.setattr(project_folders, "folder", folder)
    monkeypatch.setattr(reconcile_chats, "datetime", Clock(chat))
    monkeypatch.setattr(chat_pool, "set_last_reconcile", chat.passing("set_last_reconcile",
                                                                      chat_pool.set_last_reconcile))
    chat_pool.REG.write_text(json.dumps({"runs": [RUN]}), encoding="utf-8")
    chat.answers["evaluate", LIST] = [{"items": [OLD, NEW]}, {}]
    return chat


@pytest.fixture
def folder(page: Any, monkeypatch: pytest.MonkeyPatch) -> Folder:
    """The project names a review_dir that is a Folder, and pool.now_iso_z is logged too."""
    monkeypatch.setattr(chat_pool, "now_iso_z", page.passing("now_iso_z", lambda: "<now>"))
    made = Folder(page)
    page.answers["folder", "review_dir"] = [made]
    return made


def after_report(page: Any) -> list[Event]:
    """What happens once the last line of the report is out."""
    notes = [i for i, e in enumerate(page.events) if str(e[1]).startswith("        ^ 2 unregistered chat(s)")]
    assert len(notes) == 1
    return page.events[notes[0] + 1:]


def test_it_goes_to_the_review_dir_of_the_project(page: Any, tmp_path: Path) -> None:
    review_dir = tmp_path / "not" / "there yet"
    page.answers["folder", "review_dir"] = [review_dir]
    result = reconcile_chats.run_reconcile(page)
    out = review_dir / NAME
    assert result == {**SUMMARY, "review_file": str(out)}
    assert after_report(page) == [FOLDER, NOW, ("print", f"        full review list: {out}"), MACHINE,
                                  ("pool", "set_last_reconcile", result, None)]
    assert out.read_text(encoding="utf-8") == TEXT
    last = json.loads(chat_pool.REG.read_text(encoding="utf-8"))["last_reconcile"]
    assert json.dumps(last) == json.dumps({"at": "<now>", **SUMMARY, "review_file": str(out)})


def test_it_goes_beside_the_registry_when_the_project_names_no_folder(page: Any, tmp_path: Path) -> None:
    result: Any = reconcile_chats.run_reconcile(page)
    assert result["review_file"] == str(tmp_path / NAME)
    assert (tmp_path / NAME).read_text(encoding="utf-8") == TEXT


def test_each_step_in_its_order(page: Any, folder: Folder) -> None:
    result = reconcile_chats.run_reconcile(page, fix=True)
    assert after_report(page) == [*STEPS, MACHINE, ("print", "\napplying --fix repairs..."),
                                  ("print", "  nothing to repair"), ("pool", "set_last_reconcile", result, None), ISO]
    assert json.dumps(result) == json.dumps({**SUMMARY, "review_file": str(folder), "fixed": {
        "cleared_dead": 0, "queued_orphans": 0, "healed": 0}})


def test_it_holds_every_chat_though_the_summary_is_cut(page: Any, tmp_path: Path) -> None:
    page.answers["evaluate", LIST] = [{"items": [{**OLD, "id": f"id-{n}"} for n in range(203)]}, {}]
    result: Any = reconcile_chats.run_reconcile(page)
    rows = json.loads((tmp_path / NAME).read_text(encoding="utf-8"))["rows"]
    assert (len(result["review_list"]), [(r["n"], r["id"]) for r in rows]) == (
        200, [(n + 1, f"id-{n}") for n in range(203)])


def test_a_registry_given_by_path_writes_none(page: Any, tmp_path: Path) -> None:
    result = reconcile_chats.run_reconcile(page, chat_pool.REG)
    assert result == SUMMARY
    assert after_report(page) == [MACHINE, ("pool", "set_last_reconcile", result, chat_pool.REG)]
    assert [p.name for p in tmp_path.iterdir()] == [chat_pool.REG.name]


def test_nothing_on_review_writes_none(page: Any, tmp_path: Path) -> None:
    """An orphan is not REVIEW: it is in the report and the summary only."""
    page.answers["evaluate", LIST] = [{"items": [{**OLD, "title": "b-roll: x"}]}, {}]
    result: Any = reconcile_chats.run_reconcile(page)
    assert (result["orphans"], result["review"], "review_file" in result) == (1, 0, False)
    assert FOLDER not in page.events and NOW not in page.events
    assert [p.name for p in tmp_path.iterdir()] == [chat_pool.REG.name]


@pytest.mark.parametrize(("key", "steps"), [(("folder", "review_dir"), 1), (("now", timezone.utc), 2)])
@pytest.mark.parametrize("error", [RuntimeError("no such folder"), SystemExit("names a file that does not exist")])
def test_the_folder_and_the_clock_raise_out_of_it(page: Any, folder: Folder, key: Event, steps: int,
                                                  error: BaseException) -> None:
    page.answers[key] = [error]
    with pytest.raises(type(error), match=str(error)):
        reconcile_chats.run_reconcile(page)
    assert after_report(page) == STEPS[:steps]


@pytest.mark.parametrize(("key", "steps"), [(("mkdir", "review_dir"), 4), (("write_text", "review file"), 6)])
def test_a_failed_write_is_said_and_the_run_goes_on(page: Any, folder: Folder, key: Event, steps: int) -> None:
    page.answers[key] = [OSError("disk full\nand more")]
    result = reconcile_chats.run_reconcile(page)
    assert result == SUMMARY
    assert after_report(page) == [*STEPS[:steps], ("print", "        (could not write the review file: disk full)"),
                                  MACHINE, ("pool", "set_last_reconcile", result, None), ISO]


def test_a_failed_write_with_no_message_is_said_by_its_class_name_and_the_run_goes_on(page: Any,
                                                                                      folder: Folder) -> None:
    page.answers["write_text", "review file"] = [RuntimeError("")]
    result = reconcile_chats.run_reconcile(page)
    assert result == SUMMARY
    assert after_report(page) == [*STEPS[:6], ("print", "        (could not write the review file: RuntimeError)"),
                                  MACHINE, ("pool", "set_last_reconcile", result, None), ISO]


def test_a_ctrl_c_in_the_write_raises(page: Any, folder: Folder) -> None:
    """As it is: nothing catches it there. The machine line and the record are lost."""
    page.answers["write_text", "review file"] = [KeyboardInterrupt()]
    with pytest.raises(KeyboardInterrupt):
        reconcile_chats.run_reconcile(page)
    assert after_report(page) == STEPS[:6]


def test_a_written_file_is_recorded_though_its_line_cannot_be_printed(page: Any, folder: Folder,
                                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*values: object, **kwargs: object) -> None:
        page.print(*values, **kwargs)
        if "full review list" in str(values):
            raise OSError("the pipe is closed")

    monkeypatch.setattr(builtins, "print", broken)
    result = reconcile_chats.run_reconcile(page)
    assert result == {**SUMMARY, "review_file": "<review file>"}
    assert after_report(page) == [
        *STEPS, ("print", "        (could not write the review file: the pipe is closed)"), MACHINE,
        ("pool", "set_last_reconcile", result, None), ISO]
