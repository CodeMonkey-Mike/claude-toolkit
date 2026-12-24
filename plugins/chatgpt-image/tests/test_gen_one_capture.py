"""Pins how gen_images.Generator.gen_one finds the render after the send (roadmap D3, order T16): which image it
picks, phase 1 (the live page for 80 s, and the image-cap reply), phase 2a (the backend API for 180 s) and phase 2
(reloading the conversation for 240 s). Every call on the fake page and the clock and every printed line is compared
in order (conftest.py's `world`); the clock only moves when the page waits, so each loop ends exactly where it did."""
from __future__ import annotations

from typing import Any

import pytest

CAP = "You're out of image creations for now. Try again in 15 minutes."
NEW2 = "https://chatgpt.com/backend-api/estuary/content?id=file_new2&sig=b"
U1 = "https://files.oaiusercontent.com/f?id=file_u1"
U2 = "https://files.oaiusercontent.com/f?id=file_u2"
API = "https://files.example/download/api1"
LATER = 1000.0  # an image the conversation made this long after the clock started: well after the send
API_SAYS = "   api-capture: render file_api1 (1024x1024, 6000 bytes) found via the backend API"


def image(steps: Any, image_id: str, after: float = LATER) -> dict[str, object]:
    return {"id": image_id, "size": 6000, "w": 1024, "h": 1024, "t": steps.EPOCH + after}


def other_render(world: Any, src: str = NEW2) -> None:
    world.page.renders[src] = [world.response(src, body=b"S" * 7000)]


def kept_6kb(src: str) -> list[tuple[object, ...]]:
    return [("get", src), ("body", src), ("folders", "reference_dirs"), ("print", "OK my-slug (6 KB)")]


def nothing_in_phase_1(steps: Any) -> list[tuple[object, ...]]:
    return [*steps.sent(), *[e for _ in range(16) for e in steps.quiet()], *steps.hung()]


def nothing_by_the_api(steps: Any) -> list[tuple[object, ...]]:
    return [*nothing_in_phase_1(steps), *[e for _ in range(12) for e in (("evaluate", "conv", "conv-1"),
                                                                       ("wait", 15000))]]


def reloaded(steps: Any, url: str = "https://chatgpt.com/c/conv-1") -> list[tuple[object, ...]]:
    return [*steps.goto_chat(url), ("url", url), *steps.no_dialog(), ("evaluate", "imgs")]


def test_phase_1_looks_every_5_s(world: Any, steps: Any) -> None:
    world.page.evals["imgs"] = [[steps.OLD]] * 4 + [[steps.OLD, steps.NEW]]
    assert world.generator().gen_one(world.item()) is True
    assert world.events == [*steps.sent(), *steps.quiet(), *steps.quiet(), *steps.caught()]


@pytest.mark.parametrize(("second", "kept"), [([1, 2, 3], 3), ([0], 2)])
def test_a_second_look_3_s_later_keeps_a_newer_image(world: Any, steps: Any, second: list[int], kept: int) -> None:
    urls = [steps.OLD, steps.OLD, steps.NEW, NEW2]
    world.page.evals["imgs"] = [[steps.OLD], [steps.OLD], [steps.OLD, steps.NEW], [urls[n] for n in second]]
    assert world.generator().gen_one(world.item()) is True
    assert world.events == [*steps.sent(), *steps.caught(urls[kept])]


@pytest.mark.parametrize(("shown", "picked"), [
    ([U1, "N", U2], "N"),  # a generated (estuary) image wins over uploads
    ([U1, U2], U2),        # with none, the newest unseen image
    (["N", "N2"], "N2"),   # the newest generated image
])
def test_the_newest_unseen_image_is_picked_a_generated_one_first(world: Any, steps: Any, shown: list[str],
                                                                 picked: str) -> None:
    names = {"N": steps.NEW, "N2": NEW2}
    page = [steps.OLD, *[names.get(s, s) for s in shown]]
    world.page.evals["imgs"] = [[steps.OLD], [steps.OLD], page]
    assert world.generator().gen_one(world.item()) is True
    assert world.events == [*steps.sent(), *steps.caught(names.get(picked, picked))]


def test_a_render_finish_refuses_does_not_end_phase_1(world: Any, steps: Any) -> None:
    (world.tmp / "out").mkdir(parents=True, exist_ok=True)
    (world.tmp / "out" / "other.png").write_bytes(steps.RENDER)
    other_render(world)
    world.page.evals["imgs"] = [[steps.OLD], [steps.OLD], [steps.OLD, steps.NEW], [steps.OLD, steps.NEW],
                                [steps.OLD, steps.NEW, NEW2]]
    assert world.generator().gen_one(world.item()) is True
    assert world.events == [*steps.sent(), ("wait", 5000), ("evaluate", "imgs"), ("wait", 3000), ("evaluate", "imgs"),
                            ("get", steps.NEW), ("body", steps.NEW), ("folders", "reference_dirs"),
                            ("print", "FAIL (dup of other.png) my-slug"), ("evaluate", "texts"),
                            ("wait", 5000), ("evaluate", "imgs"), ("wait", 3000), ("evaluate", "imgs"), *kept_6kb(NEW2),
                            ("wait", 2000)]


def test_the_image_cap_reply_ends_the_try(world: Any, steps: Any) -> None:
    reply = "  You're out of image\ncreations for now. " + "x" * 200
    world.page.evals["texts"] = [["earlier reply"], ["earlier reply", "Here you go", reply, CAP]]
    world.page.evals["imgs"] = [[steps.OLD]]
    g = world.generator()
    assert g.gen_one(world.item()) == "limited"
    shown = "You're out of image creations for now. " + "x" * 101  # folded, and cut at 140
    assert world.events == [*steps.sent(), *steps.quiet(), ("print", f'   IMAGE CAP reply: "{shown}"')]
    assert g.limit_wait_s == 15 * 60  # it names no time
    assert not (world.tmp / "out" / "x-tweets-ab12cd34-my-slug.png").exists()


def test_a_cap_reply_from_before_the_send_does_not_count(world: Any, steps: Any) -> None:
    world.page.evals["texts"] = [[CAP]]
    world.page.evals["imgs"] = [[steps.OLD]] * 3 + [[steps.OLD, steps.NEW]]
    g = world.generator()
    assert g.gen_one(world.item()) is True
    assert world.events == [*steps.sent(), *steps.quiet(), *steps.caught()]
    assert g.limit_wait_s is None


def test_after_80_s_the_backend_api_is_asked(world: Any, steps: Any) -> None:
    world.page.evals["imgs"] = [[steps.OLD]]
    world.page.evals["conv"] = [{"images": [image(steps, "file_api1")]}]
    world.page.evals["file"] = [{"url": API}]
    assert world.generator().gen_one(world.item()) is True
    assert world.events == [*nothing_in_phase_1(steps), ("evaluate", "conv", "conv-1"), ("evaluate", "file", "file_api1"),
                            ("print", API_SAYS), *steps.kept(API), ("wait", 1000)]


def test_a_render_the_api_gives_and_finish_refuses_goes_to_the_reload(world: Any, steps: Any) -> None:
    (world.tmp / "out").mkdir(parents=True, exist_ok=True)
    (world.tmp / "out" / "other.png").write_bytes(steps.RENDER)
    other_render(world)
    world.page.evals["imgs"] = [[steps.OLD]] * 18 + [[steps.OLD, NEW2]]
    world.page.evals["conv"] = [{"images": [image(steps, "file_api1")]},
                                {"images": [image(steps, "file_api1"), image(steps, "file_new2")]}]
    world.page.evals["file"] = [{"url": API}]
    assert world.generator().gen_one(world.item()) is True
    assert world.events == [*nothing_in_phase_1(steps), ("evaluate", "conv", "conv-1"), ("evaluate", "file", "file_api1"),
                            ("print", API_SAYS), ("get", API), ("body", API), ("folders", "reference_dirs"),
                            ("print", "FAIL (dup of other.png) my-slug"),
                            *reloaded(steps), ("evaluate", "conv", "conv-1"), *kept_6kb(NEW2), ("wait", 2000)]


def test_nothing_anywhere_fails_after_the_reloads(world: Any, steps: Any) -> None:
    world.page.evals["imgs"] = [[steps.OLD]]
    world.page.evals["conv"] = [{"images": []}]
    assert world.generator().gen_one(world.item()) is False
    rounds = [e for _ in range(13) for e in (*reloaded(steps), ("wait", 15000))]
    assert world.events == [*nothing_by_the_api(steps), *rounds, ("print", "FAIL (timeout) my-slug")]


def test_a_reload_that_leaves_the_conversation_goes_back(world: Any, steps: Any) -> None:
    world.page.urls = [steps.CONV, steps.HOME, steps.HOME, steps.CONV]
    world.page.evals["imgs"] = [[steps.OLD]] * 18 + [[steps.OLD, steps.NEW]]
    world.page.evals["conv"] = [{"images": []}] * 12 + [{"images": [image(steps, "file_new1")]}]
    assert world.generator().gen_one(world.item()) is True
    assert world.events == [*nothing_by_the_api(steps), *steps.goto_chat(steps.CONV), ("url", steps.HOME),
                            ("url", steps.HOME),
                            ("print", f"   reload LEFT the conversation ({steps.HOME}); going back to {steps.CONV}"),
                            *steps.goto_chat(steps.CONV), *steps.no_dialog(), ("evaluate", "imgs"),
                            ("evaluate", "conv", "conv-1"), *steps.kept(), ("wait", 2000)]


@pytest.mark.parametrize("check", [{"images": [{"id": "file_new1", "t": 0}]}, RuntimeError("closed"),
                                   {"error": "conversation HTTP 404"}])
def test_an_image_the_conversation_did_not_make_after_the_send_is_refused(world: Any, steps: Any,
                                                                         check: object) -> None:
    stray = "https://chatgpt.com/backend-api/estuary/content?id=file_" + "s" * 30
    world.page.evals["imgs"] = [[steps.OLD]] * 18 + [[steps.OLD, stray], [steps.OLD, stray, NEW2]]
    world.page.evals["conv"] = [{"images": []}] * 12 + [check, {"images": [image(steps, "file_new2")]}]
    other_render(world)
    assert world.generator().gen_one(world.item()) is True
    assert world.events == [*nothing_by_the_api(steps), *reloaded(steps), ("evaluate", "conv", "conv-1"),
                            ("print", "   REJECT: reloaded-page image file_sssssssssssssssssss is not a render this "
                                      "conversation made after the send (my-slug) - still waiting"),
                            ("wait", 15000), *reloaded(steps), ("evaluate", "conv", "conv-1"), *kept_6kb(NEW2),
                            ("wait", 2000)]


def test_with_no_conversation_url_the_reloads_keep_asking_the_api_for_it(world: Any, steps: Any) -> None:
    world.page.urls = [steps.HOME]
    world.page.evals["imgs"] = [[steps.OLD]] * 19 + [[steps.OLD, steps.NEW]]
    world.page.evals["newest"] = [{"error": "no access token"}, RuntimeError("page closed\nmore"), {"id": "conv-9"}]
    world.page.evals["conv"] = [{"images": [image(steps, "file_new1")]}]
    assert world.generator().gen_one(world.item()) is True
    sent = [*steps.opened(), *steps.baseline(), *steps.typed(), *steps.entered(), ("url", steps.HOME),
            *[e for _ in range(45) for e in (("wait", 1000), ("url", steps.HOME))],
            ("print", "   fresh chat has not published its /c/ URL yet; will resolve via the backend API before any "
                      "reload"), *steps.rebaselined()]
    phase_1 = [e for _ in range(16) for e in steps.quiet()]
    unresolved = ("print", "   could not resolve the conversation URL ({}); staying on the page instead of reloading")
    assert world.events == [*sent, *phase_1, *steps.hung(), ("url", steps.HOME), ("evaluate", "newest"),
                            (unresolved[0], unresolved[1].format("no access token")),
                            *[("wait", 15000)] * 12,
                            ("url", steps.HOME), ("evaluate", "newest"), (unresolved[0], unresolved[1].format("page closed")),
                            ("evaluate", "imgs"), ("wait", 15000),
                            ("url", steps.HOME), ("evaluate", "newest"),
                            ("print", "   conversation id resolved via backend API: https://chatgpt.com/c/conv-9"),
                            ("evaluate", "imgs"), ("evaluate", "conv", "conv-9"), *steps.kept(), ("wait", 2000)]


def test_the_api_reads_use_the_send_time_of_the_send_button(world: Any, steps: Any) -> None:
    world.page.script[("inner_text", "composer")] = [None, "x" * 41, None]
    world.page.evals["imgs"] = [[steps.OLD]]
    # Made 3 s before Enter was pressed: after the send by Enter's clock (5 s of slack), before it by the button's.
    world.page.evals["conv"] = [lambda: {"images": [image(steps, "file_api1", after=float(world.sent_at) - 3)]}]
    world.page.evals["file"] = [{"url": API}]
    world.page.urls = [steps.CONV]
    world.page.script[("press", "Enter")] = [lambda: setattr(world, "sent_at", world.now)]
    assert world.generator().gen_one(world.item()) is False
    button = [("print", "   Enter did not submit; clicking the send button"), ("locator", "send"), ("first", "send"),
              ("click", "send", {"timeout": 5000}), ("wait", 2500), *steps.read(), ("time",)]
    phase_1 = [e for _ in range(16) for e in steps.quiet()]
    rounds = [e for _ in range(13) for e in (*reloaded(steps), ("wait", 15000))]
    assert world.events == [*steps.opened(), *steps.baseline(), *steps.typed(), *steps.entered(), *button,
                            ("url", steps.CONV), *steps.rebaselined(), *phase_1, *steps.hung(),
                            *[e for _ in range(12) for e in (("evaluate", "conv", "conv-1"), ("wait", 15000))],
                            *rounds, ("print", "FAIL (timeout) my-slug")]
