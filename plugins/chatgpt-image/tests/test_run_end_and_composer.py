"""Pins two of gen_images.Generator's steps where no other test here did (roadmap D6, order T19): what a run leaves
tidy when it ends (_end_of_run), and the click on the composer with its second chance (_click_composer). Held already:
a run that ends with images or with no chat born (test_gen_run.py), each place's words for an error
(test_error_places.py), and the click that works at once, the second time or never, with its screenshots
(test_gen_one_send.py). Every call and every printed line is compared in order (conftest.py's `world`)."""
from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

import gen_images

if TYPE_CHECKING:
    from conftest import Steps, World

Events = list[tuple[object, ...]]
BORN = "https://chatgpt.com/c/born-1"
POOL_CHAT = "https://chatgpt.com/c/pool-1"
COVERED = RuntimeError("covered\nCall log: ...")


# ── the end of a run ────────────────────────────────────────────────────────────────────────────────────────────────

def end(world: World, page: object, sweep: bool = True) -> Events:
    """The end of a run in which one chat was born, one image made and two failed; every call and line of it."""
    g = world.generator(sweep=sweep)
    g.born_url, g.run_id = BORN, "run-1"
    setattr(g, "page", page)
    assert getattr(g, "_end_of_run")(1, 2) is None
    return world.events


def looked(world: World) -> Events:
    return [("count_for_url", BORN, world.tmp / "reg.json")]


def retired(world: World) -> Events:
    return [("retire_url", BORN, "zero images: born this run, produced nothing", world.tmp / "reg.json")]


def swept(world: World) -> Events:
    return [("sweep_retired", world.page, world.tmp / "reg.json")]


def journaled(world: World) -> Events:
    return [("journal_end", "run-1", world.tmp / "reg.json", {"ok": 1, "fail": 2, "born": BORN})]


def test_a_chat_born_this_run_with_no_image_is_retired_before_the_sweep(world: World) -> None:
    world.answers["count_for_url"] = [0]
    assert end(world, world.page) == [*looked(world), *retired(world), *swept(world), *journaled(world)]


@pytest.mark.parametrize("has_page", [True, False])
def test_with_no_sweep_asked_for_the_chat_is_retired_and_the_run_journaled(world: World, has_page: bool) -> None:
    world.answers["count_for_url"] = [0]
    page = world.page if has_page else None  # only the sweep needs one
    assert end(world, page, sweep=False) == [*looked(world), *retired(world), *journaled(world)]


def test_a_run_with_no_browser_page_says_so_instead_of_the_sweep(world: World) -> None:
    assert end(world, None) == [
        *looked(world), ("print", "  [chat-delete] sweep error: no browser page"), *journaled(world)]


def test_when_every_step_fails_each_is_said_and_the_run_still_ends(world: World) -> None:
    world.answers.update(count_for_url=[OSError("locked\nby Chrome")], sweep_retired=[RuntimeError("429")],
                         journal_end=[OSError("disk full")])
    assert end(world, world.page) == [
        *looked(world), ("print", "  [chat-pool] zero-image retire error: locked"),
        *swept(world), ("print", "  [chat-delete] sweep error: 429"),
        *journaled(world), ("print", "  [chat-pool] journal error: disk full")]


# ── the click on the composer ───────────────────────────────────────────────────────────────────────────────────────

class OwnShot(gen_images.Generator):
    """A subclass with a screenshot of its own."""

    def _diag_shot(self, slug: object, tag: str) -> None:
        print(f"(shot {slug} {tag})")


def click(world: World, clicks: list[object], navigated_url: str | None = None) -> bool:
    world.page.script["click", "composer"] = clicks
    g = world.generator(OwnShot)
    g.navigated_url = navigated_url
    return getattr(g, "_click_composer")(world.item())


def clicked(steps: type[Steps]) -> Events:
    return steps.opened()[2:-1]


def covered(steps: type[Steps], cooldown_s: int = 60) -> Events:
    """The first click fails: a screenshot, and the cool-down."""
    return [*clicked(steps), ("print", "   composer click timed out (covered)"), ("print", "(shot my-slug composer-1)"),
            ("print", f"   cooling down {cooldown_s}s, then reloading the chat once"), ("wait", cooldown_s * 1000)]


def again(steps: type[Steps], url: str) -> Events:
    """The chat loaded again, and the second click works."""
    return [*steps.goto_chat(url), *steps.no_dialog(), *clicked(steps),
            ("print", "   composer click OK after the cool-down")]


@pytest.mark.parametrize(("navigated_url", "page_url", "asked", "reloaded"), [
    pytest.param(POOL_CHAT, "https://chatgpt.com/", False, POOL_CHAT, id="the chat it went to"),
    pytest.param(None, "https://chatgpt.com/", True, "https://chatgpt.com/", id="a fresh chat, no /c/ url yet"),
    pytest.param("https://chatgpt.com/c/local-chatgpt:1", BORN, True, BORN, id="a placeholder for its url")])
def test_the_chat_loaded_again_is_the_one_it_was_on(world: World, steps: type[Steps], navigated_url: str | None,
                                                    page_url: str, asked: bool, reloaded: str) -> None:
    world.page.urls = [page_url]
    assert click(world, [COVERED, None], navigated_url) is True
    assert world.events == [*covered(steps), *([("url", page_url)] if asked else []), *again(steps, reloaded)]


def test_a_chat_that_does_not_load_again_is_a_failed_click(world: World, steps: type[Steps]) -> None:
    world.page.script["goto", POOL_CHAT] = [RuntimeError("net::ERR_ABORTED\nCall log: ...")]
    assert click(world, [COVERED, None], POOL_CHAT) is False
    assert world.events == [
        *covered(steps), ("goto", POOL_CHAT), ("print", "   composer still not clickable (net::ERR_ABORTED)"),
        ("print", "(shot my-slug composer-2)"), ("print", "FAIL (composer not clickable) my-slug: prompt NOT sent")]


def test_the_cool_down_is_as_long_as_gen_images_says(world: World, steps: type[Steps]) -> None:
    world.monkeypatch.setattr(gen_images, "COMPOSER_COOLDOWN_MS", 5000)
    assert click(world, [COVERED, None], POOL_CHAT) is True
    assert world.events == [*covered(steps, 5), *again(steps, POOL_CHAT)]


def test_with_no_page_there_is_nothing_to_click(world: World) -> None:
    g = world.generator(OwnShot)
    g.page = None
    with pytest.raises(AssertionError):
        getattr(g, "_click_composer")(world.item())
    assert world.events == []
