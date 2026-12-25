"""Pins what gen_images.Generator.gen_one does up to and including the send (roadmap D3, order T16): the skip check,
the composer's click, the reference upload, typing the prompt until the composer holds it, Enter and the send button,
the wait for the conversation's /c/ URL, the re-baseline and the birth registration. Every call on the fake page, on
chat_pool, on the clock and on random, and every printed line, is compared in order (conftest.py's `world`)."""
from __future__ import annotations

from typing import Any

import pytest

import gen_images

CAP = "You're out of image creations for now. Try again in 15 minutes."
UP = "https://chatgpt.com/backend-api/estuary/content?id=file_up1"  # an uploaded reference, shown once the message is


def out_file(world: Any) -> Any:
    return world.tmp / "out" / "x-tweets-ab12cd34-my-slug.png"


def retyping(attempt: int, got: int, want: int = 5) -> tuple[str, str]:
    return ("print", f"   composer text != prompt after typing (attempt {attempt}: got {got} chars, want {want}); "
                     "clearing and retyping")


def test_the_prompt_is_typed_sent_and_its_render_kept(world: Any, steps: Any) -> None:
    g = world.generator()
    assert g.gen_one(world.item()) is True
    assert world.events == [*steps.sent(), *steps.caught()]
    assert out_file(world).read_bytes() == steps.RENDER


def test_an_existing_file_is_skipped_before_the_page_is_looked_at(world: Any) -> None:
    g = world.generator()
    g.page = None
    out_file(world).write_bytes(b"old")
    assert g.gen_one(world.item()) == "skip"
    assert world.events == [("print", "SKIP (exists) my-slug")]


def test_with_no_page_and_no_file_it_stops_on_the_page_check(world: Any) -> None:
    g = world.generator()
    g.page = None
    with pytest.raises(AssertionError):
        g.gen_one(world.item())
    assert world.events == []


class NoComposer(gen_images.Generator):
    def _click_composer(self, item: dict[str, Any]) -> bool:
        print(f"(no composer for {item['slug']})")
        return False


def test_a_composer_that_takes_no_click_sends_nothing(world: Any, steps: Any) -> None:
    g = world.generator(NoComposer)
    assert g.gen_one(world.item()) is False
    assert world.events == [*steps.no_dialog(), ("print", "(no composer for my-slug)")]


COVERED = RuntimeError("covered\nCall log: ...")  # what a click on a composer under something else gives


def clicked(steps: Any) -> list[tuple[object, ...]]:
    """A click on the composer, dialogs looked for first: gen_one's own, and the second one after the reload."""
    return steps.opened()[:-1]


def diag(world: Any, tag: str, text: str) -> list[tuple[object, ...]]:
    """The look at a covered composer: a screenshot, the page's text, and the line printed for each."""
    shot = str(world.tmp / "pc" / "diag" / f"<%Y%m%d-%H%M%S>-x-tweets-my-slug-{tag}.png")
    return [("screenshot", shot), ("locator", "body"), ("inner_text", "body", {"timeout": 3000}),
            ("print", f"   diag screenshot: {shot}"),
            ("print", f"   diag page text: {text}")]


def reloaded(steps: Any) -> list[tuple[object, ...]]:
    """The cool-down, the chat loaded again, and the second click."""
    return [("print", "   cooling down 60s, then reloading the chat once"), ("wait", 60000), ("url", steps.CONV),
            *steps.goto_chat(steps.CONV), *clicked(steps)]


@pytest.fixture
def diag_dir(world: Any) -> Any:
    """Where the screenshots go: a folder of this test's, not there yet (the real one is in this PC's temp folder).
    The page logs the whole path it is told to save to: a screenshot anywhere else could end up in a public repo."""
    def screenshot(path: str) -> None:
        world.log("screenshot", path)

    folder = world.tmp / "pc" / "diag"
    world.monkeypatch.setattr(gen_images, "DIAG_DIR", folder)
    world.monkeypatch.setattr(world.page, "screenshot", screenshot)
    return folder


def test_a_covered_composer_is_screenshot_and_its_second_click_can_work(world: Any, steps: Any, diag_dir: Any) -> None:
    world.page.script[("click", "composer")] = [COVERED, None]
    world.page.script[("inner_text", "body")] = ["  Too   many\n\trequests " + "z" * 400]
    g = world.generator()
    assert g.gen_one(world.item()) is True
    assert world.events == [*clicked(steps), ("print", "   composer click timed out (covered)"),
                            *diag(world, "composer-1", "Too many requests " + "z" * 282),  # 300 characters
                            *reloaded(steps), ("print", "   composer click OK after the cool-down"),
                            *steps.sent()[len(clicked(steps)):], *steps.caught()]
    assert diag_dir.is_dir()


def test_a_composer_covered_twice_is_screenshot_twice_and_sends_nothing(world: Any, steps: Any, diag_dir: Any) -> None:
    world.page.script[("click", "composer")] = [COVERED]
    world.page.script[("inner_text", "body")] = ["Too many requests", RuntimeError("detached")]
    g = world.generator()
    g.purpose = "city"  # gen_batch's own, not its prefix: the screenshot is named after the prefix
    assert g.gen_one(world.item()) is False
    assert world.events == [*clicked(steps), ("print", "   composer click timed out (covered)"),
                            *diag(world, "composer-1", "Too many requests"), *reloaded(steps),
                            ("print", "   composer still not clickable (covered)"),
                            *diag(world, "composer-2", "(body text unreadable)"),
                            ("print", "FAIL (composer not clickable) my-slug: prompt NOT sent")]
    assert diag_dir.is_dir()


@pytest.mark.usefixtures("diag_dir")
@pytest.mark.parametrize(("error", "said"), [("y" * 100 + "\nCall log: ...", "y" * 80),
                                             ("disk full\nCall log: ...", "disk full"),
                                             ("y" * 80 + "z" * 20, "y" * 80)])  # the start of the line, not its end
def test_a_screenshot_that_raises_is_said_and_the_second_click_still_comes(world: Any, steps: Any, error: str,
                                                                           said: str) -> None:
    def screenshot(path: str) -> None:
        raise RuntimeError(error)

    world.monkeypatch.setattr(world.page, "screenshot", screenshot)
    world.page.script[("click", "composer")] = [COVERED, None]
    g = world.generator()
    assert g.gen_one(world.item()) is True
    assert world.events == [*clicked(steps), ("print", "   composer click timed out (covered)"),
                            ("print", f"   diag screenshot failed: {said}"), *reloaded(steps),
                            ("print", "   composer click OK after the cool-down"),
                            *steps.sent()[len(clicked(steps)):], *steps.caught()]


@pytest.mark.usefixtures("diag_dir")
def test_a_plain_exception_is_caught_from_the_page_text_and_from_the_screenshot(world: Any) -> None:
    """Exception itself, none of its kinds: an `except` narrowed to one of them would let it out."""
    def screenshot(path: str) -> None:
        raise Exception("disk full")

    shoot = getattr(world.generator(), "_diag_shot")
    world.page.script[("inner_text", "body")] = [Exception("detached")]
    shoot("my-slug", "composer-1")
    assert world.events == diag(world, "composer-1", "(body text unreadable)")
    world.monkeypatch.setattr(world.page, "screenshot", screenshot)
    shoot("my-slug", "composer-1")
    assert world.events[-1] == ("print", "   diag screenshot failed: disk full")


@pytest.mark.usefixtures("diag_dir")
def test_a_page_gone_at_the_first_click_is_said_instead_of_a_screenshot(world: Any, steps: Any) -> None:
    def gone() -> None:
        g.page = None
        raise COVERED

    world.page.script[("click", "composer")] = [gone, COVERED]
    g = world.generator()
    assert g.gen_one(world.item()) is False
    failed = ("print", "   diag screenshot failed: no browser page")
    assert world.events == [*clicked(steps), ("print", "   composer click timed out (covered)"), failed,
                            *reloaded(steps), ("print", "   composer still not clickable (covered)"), failed,
                            ("print", "FAIL (composer not clickable) my-slug: prompt NOT sent")]


def test_a_reference_that_does_not_attach_sends_nothing(world: Any, steps: Any) -> None:
    world.page.script[("set_input_files", "file")] = [RuntimeError("no file input\nCall log: ...")]
    g = world.generator()
    assert g.gen_one(world.item(ref="C:/refs/a.png")) is False
    assert world.events == [*steps.opened(), *steps.attached("C:/refs/a.png")[:5],
                            ("print", "   ref upload failed: no file input"),
                            ("print", "FAIL (reference upload) my-slug: prompt NOT sent")]


def test_the_reference_is_attached_before_the_baseline(world: Any, steps: Any) -> None:
    ref = str(world.tmp / "refs" / "a.png")  # not on disk: finish skips it
    g = world.generator()
    assert g.gen_one(world.item(ref=ref)) is True
    assert world.events == [*steps.opened(), *steps.attached(ref), *steps.sent()[len(steps.opened()):],
                            *steps.caught()]


def test_a_prompt_the_composer_lost_is_typed_again(world: Any, steps: Any) -> None:
    world.page.script[("inner_text", "composer")] = ["a ca", None]
    g = world.generator()
    assert g.gen_one(world.item()) is True
    assert world.events == [*steps.opened(), *steps.baseline(), *steps.typed(), retyping(1, 4), *steps.typed(),
                            *steps.entered(), ("url", steps.CONV), *steps.rebaselined(), *steps.caught()]


def test_a_composer_that_never_holds_the_prompt_sends_nothing(world: Any, steps: Any) -> None:
    world.page.script[("inner_text", "composer")] = [RuntimeError("element detached")]  # a read that raises: ""
    g = world.generator()
    assert g.gen_one(world.item()) is False
    tries = [e for n in (1, 2, 3) for e in (*steps.typed(), retyping(n, 0))]
    assert world.events == [*steps.opened(), *steps.baseline(), *tries,
                            ("print", "FAIL (composer never held the full prompt) my-slug")]


def test_the_prompt_is_typed_as_written_and_compared_with_its_spaces_folded(world: Any, steps: Any) -> None:
    g = world.generator()
    assert g.gen_one(world.item(prompt="a  cat\n")) is True
    assert world.events == [*steps.sent("a  cat\n"), *steps.caught()]


def test_when_enter_does_not_send_the_send_button_does(world: Any, steps: Any) -> None:
    world.page.script[("inner_text", "composer")] = [None, "x" * 41, None]
    g = world.generator()
    assert g.gen_one(world.item()) is True
    assert world.events == [*steps.opened(), *steps.baseline(), *steps.typed(), *steps.entered(),
                            ("print", "   Enter did not submit; clicking the send button"),
                            ("locator", "send"), ("first", "send"), ("click", "send", {"timeout": 5000}),
                            ("wait", 2500), *steps.read(), ("time",),
                            ("url", steps.CONV), *steps.rebaselined(), *steps.caught()]


@pytest.mark.parametrize("held", ["x" * 41, "x" * 20 + "\n\n  " + "x" * 20])
def test_a_message_that_never_goes_fails(world: Any, steps: Any, held: str) -> None:
    world.page.script[("inner_text", "composer")] = [None, held]
    world.page.script[("click", "send")] = [RuntimeError("y" * 100 + "\nCall log: ...")]
    g = world.generator()
    assert g.gen_one(world.item()) is False
    assert world.events == [*steps.opened(), *steps.baseline(), *steps.typed(), *steps.entered(),
                            ("print", "   Enter did not submit; clicking the send button"),
                            ("locator", "send"), ("first", "send"), ("click", "send", {"timeout": 5000}),
                            ("print", "   send button click failed: " + "y" * 80),
                            ("wait", 2500), *steps.read(), ("print", "FAIL (message never submitted) my-slug")]


@pytest.mark.parametrize("held", ["x" * 40, "  " + "x" * 20 + "\n\n" + "x" * 19 + "  "])
def test_forty_characters_left_in_the_composer_count_as_sent(world: Any, steps: Any, held: str) -> None:
    world.page.script[("inner_text", "composer")] = [None, held]
    g = world.generator()
    assert g.gen_one(world.item()) is True
    assert world.events == [*steps.sent(), *steps.caught()]


def test_a_look_at_the_composer_that_raises_counts_as_sent(world: Any, steps: Any) -> None:
    world.page.script[("inner_text", "composer")] = [None, RuntimeError("detached")]
    g = world.generator()
    assert g.gen_one(world.item()) is True
    assert world.events == [*steps.sent(), *steps.caught()]


def test_the_conversation_url_is_waited_for(world: Any, steps: Any) -> None:
    world.page.urls = [steps.HOME, "https://chatgpt.com/c/local-1234", steps.CONV]
    g = world.generator()
    assert g.gen_one(world.item()) is True
    assert world.events == [*steps.opened(), *steps.baseline(), *steps.typed(), *steps.entered(),
                            ("url", steps.HOME), ("wait", 1000), ("url", "https://chatgpt.com/c/local-1234"),
                            ("wait", 1000), ("url", steps.CONV), *steps.rebaselined(), *steps.caught()]


def test_a_conversation_url_that_never_comes(world: Any, steps: Any) -> None:
    world.page.urls = [steps.HOME]
    g = world.generator()
    assert g.gen_one(world.item()) is True
    waited = [e for _ in range(45) for e in (("wait", 1000), ("url", steps.HOME))]
    assert world.events == [*steps.opened(), *steps.baseline(), *steps.typed(), *steps.entered(),
                            ("url", steps.HOME), *waited,
                            ("print", "   fresh chat has not published its /c/ URL yet; will resolve via the backend "
                                      "API before any reload"),
                            *steps.rebaselined(), *steps.caught()]


def test_what_the_page_shows_3_s_after_the_send_is_never_the_render(world: Any, steps: Any) -> None:
    world.page.evals["imgs"] = [[steps.OLD], [steps.OLD, UP], [steps.OLD, steps.NEW, UP]]
    g = world.generator()
    assert g.gen_one(world.item()) is True
    assert world.events == [*steps.sent(), *steps.caught(steps.NEW)]


def test_a_fresh_chat_is_registered_after_the_re_baseline(world: Any, steps: Any) -> None:
    g = world.generator()
    g.pending_fresh = True
    assert g.gen_one(world.item()) is True
    assert world.events == [*steps.sent(), ("confirm_and_register", world.page, "x-tweets", None, world.tmp / "reg.json"),
                            *steps.caught()]
    assert (g.navigated_url, g.pending_fresh, g.born_url) == (steps.BORN, False, steps.BORN)


def test_a_registration_that_fails_leaves_the_chat_pending(world: Any, steps: Any) -> None:
    world.answers["confirm_and_register"] = [None]
    g = world.generator(batch="b1")
    g.pending_fresh = True
    assert g.gen_one(world.item()) is True
    assert world.events == [*steps.sent(), ("confirm_and_register", world.page, "x-tweets", "b1", world.tmp / "reg.json"),
                            ("print", "   birth registration failed; will retry after the first successful image "
                                      "(reconcile_chats lists it for review if both fail)"),
                            *steps.caught()]
    assert (g.navigated_url, g.pending_fresh, g.born_url) == (None, True, None)


class SwapsThePage(gen_images.Generator):
    """Its registration puts another page on self.page, as a subclass may."""
    other: Any = None

    def _register_born_chat(self) -> None:
        super()._register_born_chat()
        self.page = self.other


def test_gen_one_works_the_page_it_started_with_while_the_reply_check_reads_self_page(world: Any, steps: Any) -> None:
    other = type(world)(world.tmp / "other", world.monkeypatch)  # a second page, logging to its own list
    other.page.evals["texts"] = [[CAP]]
    world.page.evals["imgs"] = [[steps.OLD]]
    g = world.generator(SwapsThePage)
    g.other, g.pending_fresh = other.page, True
    assert g.gen_one(world.item()) == "limited"
    assert world.events == [*steps.sent(), ("confirm_and_register", world.page, "x-tweets", None, world.tmp / "reg.json"),
                            ("wait", 5000), ("evaluate", "imgs"), ("print", f'   IMAGE CAP reply: "{CAP}"')]
    assert other.events == [("evaluate", "texts")]
    assert g.limit_wait_s == 15 * 60 + 60
