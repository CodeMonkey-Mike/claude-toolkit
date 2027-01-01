"""Pins what gen_images.Generator.run does (roadmap D3, order T16): fake mode, and the browser session around each
item (its chat, gen_one, the image-cap wait, the one retry, the registration and count on success, the tally, the
machine lines), with the end-of-run hygiene in its `finally`. Playwright is a stand-in whose start and stop are logged
(conftest.py's `world`); so are the browser chat_pool launches, and every pool call. Also holds the class as callers
see it: its methods, its attributes, and that a subclass's overrides are the ones run uses."""
from __future__ import annotations

import inspect
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

import gen_batch
import gen_images

ROUTE = "**/*estuary/content*"
Events = list[tuple[object, ...]]


def reg(world: Any) -> Path:
    return world.tmp / "reg.json"


def header(world: Any, n: int) -> Events:
    return [("cap", reg(world)), ("count_for", "x-tweets", reg(world)),
            ("print", f'gen_images: {n} images | purpose="x-tweets" | cap=30 | current count=3')]


def started(world: Any, purpose: str = "x-tweets", batch: str | None = None) -> Events:
    return [("playwright start",), ("launch_profile", "the playwright"), ("new_page",),
            ("journal_start", purpose, batch, reg(world))]


def opened_fresh(world: Any, purpose: str = "x-tweets") -> Events:
    return [("get_active_url", purpose, reg(world)), ("route", ROUTE), ("goto", "https://chatgpt.com/"),
            ("load_state", "domcontentloaded"), ("locator", "composer"), ("first", "composer"),
            ("wait_for", "composer", {"timeout": 30000}), ("wait", 2500), ("unroute", ROUTE),
            ("print", "  opened a FRESH chat (registers at its first send)")]


def on_the_pool_chat(world: Any, steps: Any) -> Events:
    return [("get_active_url", "x-tweets", reg(world)), ("route", ROUTE), ("goto", steps.CONV),
            ("load_state", "domcontentloaded"), ("locator", "composer"), ("first", "composer"),
            ("wait_for", "composer", {"timeout": 12000}), ("wait", 2500), ("unroute", ROUTE),
            ("count_for", "x-tweets", reg(world)), ("cap", reg(world)),
            ("print", f"  reusing pool chat (3/30): {steps.CONV}")]


def emitted(world: Any, r: object, image_id: str = "ab12cd34", slug: str = "my-slug") -> Events:
    out = world.tmp / "out" / f"x-tweets-{image_id}-{slug}.png"
    if r is True:
        return [("print", f"IMG OK purpose=x-tweets id={image_id} slug={slug} bytes={out.stat().st_size} out={out}")]
    if r == "skip":
        return [("print", f"IMG SKIP purpose=x-tweets id={image_id} slug={slug} (exists)")]
    return [("print", f"IMG FAIL purpose=x-tweets id={image_id} slug={slug} reason=no-capture")]


def ended(world: Any, ok: int, fail: int, born: str | None = None) -> Events:
    looked = [("count_for_url", born, reg(world))] if born else []
    return [*looked, ("sweep_retired", world.page, reg(world)),
            ("journal_end", "run-1", reg(world), {"ok": ok, "fail": fail, "born": born}), ("close",),
            ("playwright stop",)]


def done(world: Any, made: int, n: int) -> Events:
    return [("count_for", "x-tweets", reg(world)), ("cap", reg(world)), ("print", ""),
            ("print", f"Done: {made}/{n} | x-tweets chat now 3/30")]


def gen_done(ok: int, skip: int, fail: int) -> Events:
    return [("print", f"GEN DONE ok={ok} skip={skip} fail={fail}")]


def looked(world: Any, slug: str = "my-slug") -> Events:
    """A failed image: the page is read for a usage-limit notice, and with none it is screenshot."""
    shot = f"<%Y%m%d-%H%M%S>-x-tweets-{slug}-failed.png"
    return [("evaluate", "notices"), ("screenshot", shot), ("locator", "body"),
            ("inner_text", "body", {"timeout": 3000}),
            ("print", f"   diag screenshot: {gen_images.DIAG_DIR / shot}"), ("print", "   diag page text: ")]


class Scripted(gen_images.Generator):
    """gen_one gives the next scripted result (an exception is raised; True writes the file first)."""
    results: list[Any]

    def gen_one(self, item: gen_images.Item) -> Any:
        print(f"(gen_one {item['slug']})")
        r = self.results.pop(0)
        if isinstance(r, BaseException):
            raise r
        if r is True:
            self.out_path(item).write_bytes(b"made")
        if r == "limited":
            self.limit_wait_s = 700
        return r


def scripted(world: Any, *results: object, **kwargs: Any) -> Any:
    g = world.generator(Scripted, **kwargs)
    g.results = list(results)
    world.playwright()
    return g


def test_fake_mode_makes_placeholders_and_opens_no_browser(world: Any) -> None:
    g = world.generator(fake=True)
    g.page = None
    (world.tmp / "out" / "x-tweets-cd-two.png").write_bytes(b"old")
    assert g.run([world.item(), world.item(image_id="cd", slug="two")]) == {"ok": 1, "skip": 1, "fail": 0}
    made = world.tmp / "out" / "x-tweets-ab12cd34-my-slug.png"
    assert world.events == [
        ("print", 'gen_images: 2 images | purpose="x-tweets" | ** FAKE SANDBOX MODE — no browser, placeholder '
                  'renders **'),
        ("print", "OK my-slug (FAKE sandbox render)"), *emitted(world, True), ("print", "PROGRESS 50%"),
        ("print", "SKIP (exists) two"), *emitted(world, "skip", "cd", "two"), ("print", "PROGRESS 100%"),
        *gen_done(1, 1, 0)]
    assert Image.open(made).size == (1024, 1024)
    assert g.page is None


def test_a_browser_run_end_to_end(world: Any, steps: Any) -> None:
    world.playwright()
    g = world.generator()
    (world.tmp / "out" / "x-tweets-cd-two.png").write_bytes(b"old")
    assert g.run([world.item(), world.item(image_id="cd", slug="two")]) == {"ok": 1, "skip": 1, "fail": 0}
    assert world.events == [
        *header(world, 2), *started(world), *opened_fresh(world), *steps.sent(),
        ("confirm_and_register", world.page, "x-tweets", None, reg(world)), *steps.caught(),
        ("record_image", "x-tweets", reg(world)), *emitted(world, True), ("print", "PROGRESS 50%"),
        ("print", "SKIP (exists) two"), *emitted(world, "skip", "cd", "two"),
        *done(world, 2, 2), *ended(world, 1, 0, steps.BORN), *gen_done(1, 1, 0)]
    assert (g.page, g.run_id, g.navigated_url, g.pending_fresh, g.born_url) == (
        world.page, "run-1", steps.BORN, False, steps.BORN)


def test_one_retry_then_the_tally(world: Any, steps: Any) -> None:
    world.answers["get_active_url"] = [steps.CONV]
    g = scripted(world, False, True, False, False, "skip")
    items = [world.item(), world.item(image_id="b", slug="two"), world.item(image_id="c", slug="three")]
    assert g.run(items) == {"ok": 1, "skip": 1, "fail": 1}
    chat = [("get_active_url", "x-tweets", reg(world))]
    assert world.events == [
        *header(world, 3), *started(world),
        *on_the_pool_chat(world, steps), ("print", "(gen_one my-slug)"), *looked(world), ("print", "   retry once..."),
        ("print", "(gen_one my-slug)"), ("record_image", "x-tweets", reg(world)), *emitted(world, True),
        ("print", "PROGRESS 33%"),
        *chat, ("print", "(gen_one two)"), *looked(world, "two"), ("print", "   retry once..."),
        ("print", "(gen_one two)"), *looked(world, "two"),
        *emitted(world, False, "b", "two"), ("print", "PROGRESS 66%"),
        *chat, ("print", "(gen_one three)"), *emitted(world, "skip", "c", "three"), ("print", "PROGRESS 100%"),
        *done(world, 2, 3), *ended(world, 1, 1), *gen_done(1, 1, 1)]


@pytest.mark.parametrize(("answer", "after"), [
    ({"url": "https://chatgpt.com/c/late"}, ("https://chatgpt.com/c/late", False)), (None, (None, True))])
def test_a_chat_still_pending_after_a_success_is_registered_then(world: Any, answer: object,
                                                                 after: tuple[object, bool]) -> None:
    world.answers["confirm_and_register"] = [answer]
    g = scripted(world, True, batch="b1")
    assert g.run([world.item()]) == {"ok": 1, "skip": 0, "fail": 0}
    assert world.events == [
        *header(world, 1), *started(world, batch="b1"), *opened_fresh(world), ("print", "(gen_one my-slug)"),
        ("confirm_and_register", world.page, "x-tweets", "b1", reg(world)), ("record_image", "x-tweets", reg(world)),
        *emitted(world, True), ("print", "PROGRESS 100%"), *done(world, 1, 1), *ended(world, 1, 0),
        *gen_done(1, 0, 0)]
    assert (g.navigated_url, g.pending_fresh, g.born_url) == (*after, None)


def test_the_image_cap_is_waited_out_and_the_item_sent_again(world: Any, steps: Any) -> None:
    world.answers["get_active_url"] = [steps.CONV]
    g = scripted(world, "limited", True)
    assert g.run([world.item()]) == {"ok": 1, "skip": 0, "fail": 0}
    assert world.events == [
        *header(world, 1), *started(world), *on_the_pool_chat(world, steps), ("print", "(gen_one my-slug)"), ("time",),
        ("print", "IMG LIMIT purpose=x-tweets slug=my-slug waiting 11 min (until <%H:%M>), then re-sending the same "
                  "prompt"),
        ("sleep", 300), ("print", "   image cap: 6 min left"), ("sleep", 300), ("print", "   image cap: 1 min left"),
        ("sleep", 100), ("get_active_url", "x-tweets", reg(world)), ("print", "(gen_one my-slug)"),
        ("record_image", "x-tweets", reg(world)), *emitted(world, True), ("print", "PROGRESS 100%"),
        *done(world, 1, 1), *ended(world, 1, 0), *gen_done(1, 0, 0)]
    assert (g.limit_wait_s, g.limit_waited_s) == (None, 700)


def test_a_limit_notice_on_the_page_is_waited_out_and_the_chat_loaded_again(world: Any, steps: Any) -> None:
    """2027-01-01: the page took no message, and no reply said why. No retry is spent on it, and no screenshot."""
    world.answers["get_active_url"] = [steps.CONV]
    world.page.evals["notices"] = ["New chat You have no more usage left. Try again in 2 minutes. Get Plus"]
    g = scripted(world, False, True)
    assert g.run([world.item()]) == {"ok": 1, "skip": 0, "fail": 0}
    assert world.events == [
        *header(world, 1), *started(world), *on_the_pool_chat(world, steps), ("print", "(gen_one my-slug)"),
        ("evaluate", "notices"),
        ("print", '   USAGE LIMIT on the page: "New chat You have no more usage left. Try again in 2 minutes. Get Plus"'),
        ("time",),
        ("print", "IMG LIMIT purpose=x-tweets slug=my-slug waiting 3 min (until <%H:%M>), then re-sending the same "
                  "prompt"),
        ("sleep", 180), *on_the_pool_chat(world, steps), ("print", "(gen_one my-slug)"),
        ("record_image", "x-tweets", reg(world)), *emitted(world, True), ("print", "PROGRESS 100%"),
        *done(world, 1, 1), *ended(world, 1, 0), *gen_done(1, 0, 0)]


@pytest.mark.parametrize("error", [RuntimeError("boom"), KeyboardInterrupt()])
@pytest.mark.parametrize(("first", "ok", "fail"), [((True,), 1, 0), ((False, False), 0, 1)])
def test_an_item_that_raises_ends_the_run_with_the_counts_so_far(world: Any, steps: Any, error: BaseException,
                                                                 first: tuple[bool, ...], ok: int, fail: int) -> None:
    world.answers["get_active_url"] = [steps.CONV]
    g = scripted(world, *first, error)
    with pytest.raises(type(error)):
        g.run([world.item(), world.item(image_id="b", slug="two")])
    once: Events = [("print", "(gen_one my-slug)")]
    one = once if ok else [*once, *looked(world), ("print", "   retry once..."), *once, *looked(world)]
    recorded = [("record_image", "x-tweets", reg(world))] if ok else []
    assert world.events == [
        *header(world, 2), *started(world), *on_the_pool_chat(world, steps), *one, *recorded,
        *emitted(world, first[-1]), ("print", "PROGRESS 50%"), ("get_active_url", "x-tweets", reg(world)),
        ("print", "(gen_one two)"), *ended(world, ok, fail)]


class Overrides(gen_images.Generator):
    """Every method run calls through self, overridden and logged."""

    def out_path(self, item: Any) -> Path:
        return Path(item["_out"])

    def ensure_chat(self) -> None:
        print("(ensure_chat)")

    def gen_one(self, item: gen_images.Item) -> Any:
        print(f"(gen_one {item['slug']})")
        return True

    def gen_one_fake(self, item: gen_images.Item) -> Any:
        print(f"(gen_one_fake {item['slug']})")
        return False

    def _after_limit(self, item: gen_images.Item, r: Any) -> Any:
        print(f"(_after_limit {item['slug']} {r})")
        return r

    def _emit(self, item: gen_images.Item, r: Any) -> None:
        print(f"(_emit {item['slug']} {r})")


def test_run_uses_a_subclass_s_methods(world: Any) -> None:
    world.playwright()
    there = world.tmp / "else" / "there.png"
    there.parent.mkdir()
    there.write_bytes(b"old")
    items = [world.item(_out=str(world.tmp / "else" / "new.png")), world.item(slug="two", _out=str(there))]
    assert world.generator(Overrides).run(items) == {"ok": 1, "skip": 1, "fail": 0}
    assert world.events == [
        *header(world, 2), *started(world), ("print", "(ensure_chat)"), ("print", "(gen_one my-slug)"),
        ("print", "(_after_limit my-slug True)"), ("record_image", "x-tweets", reg(world)),
        ("print", "(_emit my-slug True)"), ("print", "PROGRESS 50%"), ("print", "SKIP (exists) two"),
        ("print", "(_emit two skip)"), *done(world, 2, 2), *ended(world, 1, 0), *gen_done(1, 1, 0)]


def test_fake_mode_uses_a_subclass_s_methods_and_counts_no_failure(world: Any) -> None:
    g = world.generator(Overrides, fake=True)
    assert g.run([world.item(_out="unused.png")]) == {"ok": 0, "skip": 0, "fail": 0}
    assert world.events == [
        ("print", 'gen_images: 1 images | purpose="x-tweets" | ** FAKE SANDBOX MODE — no browser, placeholder '
                  'renders **'),
        ("print", "(gen_one_fake my-slug)"), ("print", "(_emit my-slug False)"), ("print", "PROGRESS 100%"),
        *gen_done(0, 0, 0)]


def test_gen_batch_s_generator_writes_where_each_item_says(world: Any, steps: Any) -> None:
    world.playwright()
    g = world.generator(gen_batch.BatchGenerator, fresh=True)
    out = world.tmp / "batch" / "broll-1.png"
    out.parent.mkdir()
    assert g.run([world.item(_out=out)]) == {"ok": 1, "skip": 0, "fail": 0}
    assert out.read_bytes() == steps.RENDER
    assert world.events == [
        *header(world, 1), *started(world), *opened_fresh(world)[1:], *steps.sent(),  # its own ensure_chat: no pool
        ("confirm_and_register", world.page, "x-tweets", None, reg(world)), *steps.caught(),
        ("record_image", "x-tweets", reg(world)),
        ("print", f"IMG OK purpose=x-tweets id=ab12cd34 slug=my-slug bytes=6000 out={out}"),
        ("print", "PROGRESS 100%"), *done(world, 1, 1), *ended(world, 1, 0, steps.BORN), *gen_done(1, 0, 0)]


METHODS = ["out_path", "open_fresh", "ensure_chat", "gen_one", "gen_one_fake", "run", "_emit", "_after_limit",
           "_register_born_chat", "_end_of_run", "_click_composer", "_diag_shot", "_assistant_texts"]


def test_the_class_as_callers_see_it(tmp_path: Path) -> None:
    assert [m for m in METHODS if not callable(getattr(gen_images.Generator, m, None))] == []
    assert str(inspect.signature(gen_images.Generator.__init__)) == (
        "(self, prefix: 'str', images_base: 'str | Path | None' = None, registry: 'pool.RegPath' = None, "
        "batch: 'str | None' = None, fake: 'bool' = False, sweep: 'bool' = True, outdir: 'str | Path | None' = None) "
        "-> 'None'")
    g = gen_images.Generator("ig-single", registry=tmp_path / "r.json", batch="b", fake=True, sweep=False,
                             outdir=tmp_path / "o")
    assert vars(g) == {
        "prefix": "ig-single", "purpose": "ig-single", "reg": tmp_path / "r.json", "batch": "b", "fake": True,
        "sweep": False, "outdir": tmp_path / "o", "page": None, "navigated_url": None, "pending_fresh": False,
        "born_url": None, "run_id": None, "limit_wait_s": None, "limit_waited_s": 0, "_route": ROUTE}
    assert (tmp_path / "o").is_dir()
