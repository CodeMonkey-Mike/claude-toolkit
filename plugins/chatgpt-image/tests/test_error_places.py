"""The 28 places in the scripts here that say an error in one line (roadmap D6, order T18), each reached by an error
raised at that spot. One with no message is said by its class name, where the place used to raise an IndexError out of
its own `except`; one with a message is said as it always was, by its first line with the place's own cut, and by
nothing of the lines after it. A row of PLACES is one place: the conftest fake it is reached with (`chat` or `world`),
how, the whole line it prints or result it returns, with <said> where the error goes, and its cut (WHOLE: none)."""
from __future__ import annotations

import contextlib
import json
import sys
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import chat_delete
import chat_pool
import delete_chats
import diag_chatgpt
import gen_conv_api
import gen_images
import gen_page
import gen_send
import project_folders
import reconcile_chats

Place = Callable[[Any, pytest.MonkeyPatch, Exception], list[str]]
URL = "https://chatgpt.com/c/id-1"
LIVE = {"status": 200, "title": "b-roll: city"}
DRIFTED = {"status": 200, "title": "New chat"}
COVERED = RuntimeError("covered")
LINE = "a" * 70 + "b" * 10 + "c" * 20  # a cut at 80 or at 70, from its start or from its end, each leaves another text
SHORT = "hidden"  # far shorter than any cut, so no cut can hide a second line that is said after it
WHOLE = len(LINE)


class Silent(Exception):
    """An error of no known kind, so that only its own name can be what a place says."""


def raising(error: Exception) -> Callable[..., object]:
    def call(*_: object, **__: object) -> object:
        raise error
    return call


def nothing(*_: object, **__: object) -> None:
    """Stands in for a call whose answer is None."""


def printed(fake: Any) -> list[str]:
    return [event[1] for event in fake.events if event[0] == "print"]


# ── chat_delete ─────────────────────────────────────────────────────────────────────────────────────────────────────

def pre_check(chat: Any, _: pytest.MonkeyPatch, error: Exception) -> list[str]:
    chat.answers["evaluate", "get"] = [error]
    return [str(chat_delete.delete_chat(chat, URL))]


def goto(chat: Any, _: pytest.MonkeyPatch, error: Exception) -> list[str]:
    chat.answers["evaluate", "get"] = [LIVE]
    chat.answers["goto", URL] = [error]
    return [str(chat_delete.delete_chat(chat, URL))]


def hide(chat: Any, _: pytest.MonkeyPatch, error: Exception) -> list[str]:
    chat.answers["evaluate", "get"] = [LIVE]  # still there after the delete in the UI, so the API is asked
    chat.answers["evaluate", "hide"] = [error]
    return [str(chat_delete.delete_chat(chat, URL))]


def hide_again(chat: Any, _: pytest.MonkeyPatch, error: Exception) -> list[str]:
    chat.answers["evaluate", "get"] = [LIVE]
    chat.answers["evaluate", "hide"] = [{"status": 429}, error]
    return [str(chat_delete.delete_chat(chat, URL))]


def rename_back(chat: Any, _: pytest.MonkeyPatch, error: Exception) -> list[str]:
    chat_pool.REG.write_text(json.dumps({"chats": [{"url": URL, "title": "b-roll: city", "purpose": "city"}]}),
                             encoding="utf-8")
    chat.answers["evaluate", "get"] = [DRIFTED]
    chat.answers["evaluate", "rename"] = [error]
    assert chat_delete.heal_titles(chat) == {"healed": 0, "failed": 1}
    return printed(chat)


def heal(chat: Any, monkeypatch: pytest.MonkeyPatch, error: Exception) -> list[str]:
    monkeypatch.setattr(chat_delete, "heal_titles", raising(error))
    assert chat_delete.sweep_retired(chat) == {"deleted": 0, "failed": 0, "gated": 0}  # it never raises
    return printed(chat)


# ── chat_pool ───────────────────────────────────────────────────────────────────────────────────────────────────────

def unreadable(chat: Any, monkeypatch: pytest.MonkeyPatch, error: Exception) -> list[str]:
    chat_pool.REG.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(chat_pool, "_warned", set[str]())  # said once per process
    monkeypatch.setattr(chat_pool, "json", types.SimpleNamespace(loads=raising(error)))
    assert chat_pool.load() == {"cap": 25, "chats": [], "retired": []}
    return [line.replace(str(chat_pool.REG), "<registry>") for line in printed(chat)]


def register(chat: Any, _: pytest.MonkeyPatch, error: Exception) -> list[str]:
    chat.answers["evaluate", getattr(chat_pool, "_CONFIRM_JS")] = [error]
    assert chat_pool.confirm_and_register(chat, "city") is None
    return printed(chat)


def probe_clean_up(world: Any, monkeypatch: pytest.MonkeyPatch, error: Exception) -> list[str]:
    world.playwright()
    monkeypatch.setattr(world.page, "goto", nothing)
    world.answers["sweep_retired"] = [error]
    with chat_pool.probe_session("look"):
        pass
    assert [event[0] for event in world.events[-3:]] == ["journal_end", "close", "playwright stop"]  # still closed
    return printed(world)


# ── delete_chats ────────────────────────────────────────────────────────────────────────────────────────────────────

def approved(chat: Any) -> list[str]:
    path = chat_pool.REG.parent / "approved.json"
    path.write_text(json.dumps([URL]), encoding="utf-8")
    assert delete_chats.approved_deletes(chat, str(path)) == (0, 1)
    return printed(chat)


def approved_pre_check(chat: Any, _: pytest.MonkeyPatch, error: Exception) -> list[str]:
    chat.answers["evaluate", "get"] = [error]
    return approved(chat)


def approved_rename(chat: Any, _: pytest.MonkeyPatch, error: Exception) -> list[str]:
    chat.answers["evaluate", "get"] = [DRIFTED]
    chat.answers["evaluate", "rename"] = [error]
    return approved(chat)


def open_profile(world: Any, monkeypatch: pytest.MonkeyPatch, error: Exception) -> list[str]:
    world.playwright()
    world.answers["launch_profile"] = [error]
    monkeypatch.setattr(project_folders, "folder", nothing)
    monkeypatch.setattr(sys, "argv", ["delete_chats.py"])
    with pytest.raises(SystemExit, match="1"):
        delete_chats.main()
    return printed(world)


# ── diag_chatgpt ────────────────────────────────────────────────────────────────────────────────────────────────────

def diagnose(world: Any, monkeypatch: pytest.MonkeyPatch, screenshot: Callable[..., object]) -> list[str]:
    """One run on a page with no composer, so that nothing is typed or sent."""
    def session(_: str) -> contextlib.AbstractContextManager[Any]:
        return contextlib.nullcontext(world.page)

    monkeypatch.setattr(chat_pool, "probe_session", session)
    monkeypatch.setattr(world.page, "on", nothing, raising=False)
    monkeypatch.setattr(world.page, "screenshot", screenshot)
    monkeypatch.setattr(sys, "argv", ["diag_chatgpt.py"])
    world.page.script["wait_for", "composer"] = [COVERED]
    diag_chatgpt.main()
    return printed(world)


def last_message(world: Any, monkeypatch: pytest.MonkeyPatch, error: Exception) -> list[str]:
    world.page.evals["texts"] = [error]
    return diagnose(world, monkeypatch, nothing)


def diag_screenshot(world: Any, monkeypatch: pytest.MonkeyPatch, error: Exception) -> list[str]:
    return diagnose(world, monkeypatch, raising(error))


# ── gen_conv_api, gen_page, gen_send ────────────────────────────────────────────────────────────────────────────────

def conversation(world: Any, _: pytest.MonkeyPatch, error: Exception) -> list[str]:
    world.page.evals["conv"] = [error]
    assert gen_conv_api.api_new_image_url(world.page, URL, 0) is None
    return printed(world)


def download_url(world: Any, _: pytest.MonkeyPatch, error: Exception) -> list[str]:
    world.page.evals.update(conv=[{"images": [{"id": "file_new1", "t": 5}]}], file=[error])
    assert gen_conv_api.api_new_image_url(world.page, URL, 0) is None
    return printed(world)


def newest_conversation(world: Any, _: pytest.MonkeyPatch, error: Exception) -> list[str]:
    world.page.urls = ["https://chatgpt.com/"]
    world.page.evals["newest"] = [error]
    assert gen_conv_api.resolve_conv_url(world.page, None) is None
    return printed(world)


def upload(world: Any, _: pytest.MonkeyPatch, error: Exception) -> list[str]:
    world.page.script["set_input_files", "file"] = [error]
    assert gen_page.upload_ref(world.page, "a.png") is False
    return printed(world)


def send_button(world: Any, _: pytest.MonkeyPatch, error: Exception) -> list[str]:
    world.page.composer, world.page.enter_sends = "x" * 41, False
    world.page.script["click", "send"] = [error]
    assert gen_send.send_prompt(world.page) is None
    return printed(world)


# ── gen_images ──────────────────────────────────────────────────────────────────────────────────────────────────────

def sweep_once(world: Any, monkeypatch: pytest.MonkeyPatch, error: Exception) -> list[str]:
    """The line it prints and the result it returns: two places, one after the other."""
    world.playwright()
    monkeypatch.setattr(world.page, "goto", raising(error))
    result = gen_images.sweep_once()
    return [*printed(world), str(result)]


def screenshot(world: Any, monkeypatch: pytest.MonkeyPatch, error: Exception) -> list[str]:
    monkeypatch.setattr(world.page, "screenshot", raising(error))
    getattr(world.generator(), "_diag_shot")("my-slug", "composer-1")
    return printed(world)


def composer(world: Any, clicks: list[object], clicked: bool) -> list[str]:
    world.page.script["click", "composer"] = clicks
    assert getattr(world.generator(), "_click_composer")(world.item()) is clicked
    return printed(world)


def first_click(world: Any, _: pytest.MonkeyPatch, error: Exception) -> list[str]:
    return composer(world, [error, None], True)


def second_click(world: Any, _: pytest.MonkeyPatch, error: Exception) -> list[str]:
    return composer(world, [COVERED, error], False)


def end_of_run(world: Any, call: str, error: Exception) -> list[str]:
    """The hygiene at the end of a run whose chat holds no image; one step that fails holds up none of the others."""
    g = world.generator()
    g.born_url, g.run_id = URL, "run-1"
    world.answers.update({"count_for_url": [0], call: [error]})
    getattr(g, "_end_of_run")(0, 0)
    assert [event[0] for event in world.events if event[0] != "print"] == [
        "count_for_url", "retire_url", "sweep_retired", "journal_end"]
    return printed(world)


def zero_image_retire(world: Any, _: pytest.MonkeyPatch, error: Exception) -> list[str]:
    return end_of_run(world, "retire_url", error)


def end_sweep(world: Any, _: pytest.MonkeyPatch, error: Exception) -> list[str]:
    return end_of_run(world, "sweep_retired", error)


def journal(world: Any, _: pytest.MonkeyPatch, error: Exception) -> list[str]:
    return end_of_run(world, "journal_end", error)


# ── reconcile_chats ─────────────────────────────────────────────────────────────────────────────────────────────────

def review_file(chat: Any, monkeypatch: pytest.MonkeyPatch, error: Exception) -> list[str]:
    """One chat on REVIEW, and an error as its file is put together (the time in it is the first one read)."""
    run = {"started": "2026-12-20T10:00:00.000Z", "ended": "2026-12-20T10:30:00.000Z", "purpose": "city"}
    chat_pool.REG.write_text(json.dumps({"runs": [run]}), encoding="utf-8")
    found = {"id": "id-1", "title": "Notes", "created": "2026-12-20T10:05:00Z"}
    chat.answers["evaluate", getattr(reconcile_chats, "_LIST_JS")] = [{"items": [found]}, {}]
    chat.answers["now_iso_z", None] = [error, "<now>"]
    monkeypatch.setattr(chat_pool, "now_iso_z", lambda: chat.act("now_iso_z", None))
    monkeypatch.setattr(project_folders, "folder", nothing)
    result: Any = reconcile_chats.run_reconcile(chat)
    assert (result["review"], "review_file" in result) == (1, False)
    assert [path.name for path in Path(chat_pool.REG).parent.iterdir()] == [chat_pool.REG.name]
    return [*printed(chat), str(result)]


PLACES: dict[str, tuple[str, Place, str, int]] = {
    "chat_delete, the pre-check": ("chat", pre_check, "{'ok': False, 'note': 'pre-check failed: <said>'}", WHOLE),
    "chat_delete, the goto": ("chat", goto, "{'ok': False, 'note': 'goto failed: <said>'}", WHOLE),
    "chat_delete, the PATCH": ("chat", hide, "{'ok': False, 'note': 'ui + api both failed: <said>'}", WHOLE),
    "chat_delete, the PATCH after a 429": (
        "chat", hide_again, "{'ok': False, 'note': 'api retry failed: <said>'}", WHOLE),
    "chat_delete, the rename back": ("chat", rename_back, f"  [heal] FAILED active city: {URL} - <said>", WHOLE),
    "chat_delete, the heal": ("chat", heal, "  [heal] skipped: <said>", WHOLE),
    "chat_pool, the registry": (
        "chat", unreadable, "  [chat-pool] WARNING: could not read the chat registry <registry> (<said>): treating it "
                            "as empty", 80),
    "chat_pool, the registration": (
        "chat", register, '  [chat-pool] confirmAndRegister failed for "city": <said>', WHOLE),
    "chat_pool, the probe's clean-up": ("world", probe_clean_up, "  [probe] exit cleanup error: <said>", WHOLE),
    "delete_chats, the pre-check": (
        "chat", approved_pre_check, f"  FAILED pre-check HTTP 0 <said>: {URL}", WHOLE),
    "delete_chats, the rename": (
        "chat", approved_rename, f'  FAILED rename-before-delete (<said>): "New chat" {URL} — left alive', WHOLE),
    "delete_chats, the profile": ("world", open_profile, "  <said>", WHOLE),
    "diag_chatgpt, the last message": ("world", last_message, "eval err: <said>", WHOLE),
    "diag_chatgpt, the screenshot": ("world", diag_screenshot, "screenshot: screenshot failed: <said>", WHOLE),
    "gen_conv_api, the conversation": (
        "world", conversation, "   api-capture: conversation read failed (<said>)", 80),
    "gen_conv_api, the download": ("world", download_url, "   api-capture: download-url failed (<said>)", 80),
    "gen_conv_api, the newest conversation": (
        "world", newest_conversation, "   could not resolve the conversation URL (<said>); staying on the page instead "
                                      "of reloading", WHOLE),
    "gen_images, the one sweep's line": (
        "world", sweep_once, "  [chat-delete] end-of-batch sweep error: <said>", WHOLE),
    "gen_images, the one sweep's result": (
        "world", sweep_once, "{'deleted': 0, 'failed': 0, 'gated': 0, 'error': '<said>'}", WHOLE),
    "gen_images, the screenshot": ("world", screenshot, "   diag screenshot failed: <said>", 80),
    "gen_images, the first click": ("world", first_click, "   composer click timed out (<said>)", 70),
    "gen_images, the second click": ("world", second_click, "   composer still not clickable (<said>)", 70),
    "gen_images, the zero-image retire": (
        "world", zero_image_retire, "  [chat-pool] zero-image retire error: <said>", WHOLE),
    "gen_images, the sweep": ("world", end_sweep, "  [chat-delete] sweep error: <said>", WHOLE),
    "gen_images, the journal": ("world", journal, "  [chat-pool] journal error: <said>", WHOLE),
    "gen_page, the upload": ("world", upload, "   ref upload failed: <said>", WHOLE),
    "gen_send, the send button": ("world", send_button, "   send button click failed: <said>", 80),
    "reconcile_chats, the review file": (
        "chat", review_file, "        (could not write the review file: <said>)", WHOLE),
}


@pytest.mark.parametrize("name", PLACES)
def test_an_error_with_no_message_is_said_by_its_class_name(name: str, request: pytest.FixtureRequest,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    fake, place, line, _ = PLACES[name]
    assert line.replace("<said>", "Silent") in place(request.getfixturevalue(fake), monkeypatch, Silent())


@pytest.mark.parametrize("first", [LINE, SHORT], ids=["a long first line", "a short one"])
@pytest.mark.parametrize("name", PLACES)
def test_an_error_with_a_message_is_said_by_its_first_line_only_as_the_place_cuts_it(
        name: str, first: str, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    fake, place, line, cut = PLACES[name]
    page = request.getfixturevalue(fake)
    said = place(page, monkeypatch, Silent(f"{first}\nCall log: ..."))
    assert line.replace("<said>", first[:cut]) in said
    assert "Call log" not in str([said, page.events])  # `world` logs a second line as a print of its own
