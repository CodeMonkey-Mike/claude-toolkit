"""Pins what gen_images.Generator.gen_one does with a render it found (its `finish`, roadmap D3, order T16): the fetch
with four tries, the 5000-byte floor, the refusal of a capture that equals a reference file (the item's own, then
every image under the project's reference folders), the refusal of a duplicate of a sibling PNG, and the write. The
render is found at phase 1's first look; what finish does shows in the events and in the files."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

NEW2 = "https://chatgpt.com/backend-api/estuary/content?id=file_new2&sig=b"
LOOK = [("wait", 5000), ("evaluate", "imgs"), ("wait", 3000), ("evaluate", "imgs")]


def out_file(world: Any) -> Path:
    return world.tmp / "out" / "x-tweets-ab12cd34-my-slug.png"


def write(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def retrying(n: int) -> tuple[str, str]:
    return ("print", f"   fetch of the render failed (attempt {n}/4) - retrying")


def then_new2(world: Any, steps: Any) -> list[tuple[object, ...]]:
    """NEW is refused; phase 1 looks again, and NEW2 (other bytes) is kept."""
    world.page.renders[NEW2] = [world.response(NEW2, body=b"S" * 7000)]
    world.page.evals["imgs"] = [[steps.OLD], [steps.OLD], [steps.OLD, steps.NEW], [steps.OLD, steps.NEW],
                                [steps.OLD, steps.NEW, NEW2]]
    return [("evaluate", "texts"), *LOOK, ("get", NEW2), ("body", NEW2), ("folders", "reference_dirs"),
            ("print", "OK my-slug (6 KB)"), ("wait", 2000)]


def refused(steps: Any, line: str) -> list[tuple[object, ...]]:
    return [*LOOK, ("get", steps.NEW), ("body", steps.NEW), ("folders", "reference_dirs"), ("print", line)]


def test_the_fetch_is_tried_up_to_four_times(world: Any, steps: Any) -> None:
    world.page.renders[steps.NEW] = [RuntimeError("socket hang up"), world.response(steps.NEW, ok=False),
                                     world.response(steps.NEW, body=b"s" * 100), world.response(steps.NEW)]
    assert world.generator().gen_one(world.item()) is True
    assert world.events == [*steps.sent(), *LOOK, ("get", steps.NEW), retrying(1), ("wait", 4000),
                            ("get", steps.NEW), retrying(2), ("wait", 4000),
                            ("get", steps.NEW), ("body", steps.NEW), retrying(3), ("wait", 4000),
                            *steps.kept(), ("wait", 2000)]
    assert out_file(world).read_bytes() == steps.RENDER


def test_four_failed_fetches_keep_what_an_earlier_one_got_and_refuse_it(world: Any, steps: Any) -> None:
    tail = then_new2(world, steps)
    world.page.renders[steps.NEW] = [world.response(steps.NEW, body=b"s" * 100),
                                     world.response(steps.NEW, ok=False, body=steps.RENDER),
                                     RuntimeError("socket hang up"), world.response(steps.NEW, ok=False)]
    assert world.generator().gen_one(world.item()) is True
    assert world.events == [*steps.sent(), *LOOK, ("get", steps.NEW), ("body", steps.NEW), retrying(1),
                            ("wait", 4000), ("get", steps.NEW), retrying(2), ("wait", 4000),
                            ("get", steps.NEW), retrying(3), ("wait", 4000), ("get", steps.NEW), retrying(4),
                            ("wait", 4000), *tail]
    assert out_file(world).read_bytes() == b"S" * 7000


@pytest.mark.parametrize(("size", "kb"), [(5000, 4), (10240, 10)])
def test_5000_bytes_or_more_are_kept(world: Any, steps: Any, size: int, kb: int) -> None:
    world.page.renders[steps.NEW] = [world.response(steps.NEW, body=b"k" * size)]
    assert world.generator().gen_one(world.item()) is True
    assert world.events == [*steps.sent(), *LOOK, *steps.kept(steps.NEW, kb), ("wait", 2000)]
    assert out_file(world).read_bytes() == b"k" * size


def test_4999_bytes_are_not_a_render(world: Any, steps: Any) -> None:
    tail = then_new2(world, steps)
    world.page.renders[steps.NEW] = [world.response(steps.NEW, body=b"k" * 4999)]
    assert world.generator().gen_one(world.item()) is True
    tries = [e for n in (1, 2, 3, 4) for e in (("get", steps.NEW), ("body", steps.NEW), retrying(n), ("wait", 4000))]
    assert world.events == [*steps.sent(), *LOOK, *tries, *tail]


def test_a_capture_equal_to_the_items_reference_is_refused(world: Any, steps: Any) -> None:
    refs = world.tmp / "refs"
    missing, small, same = str(refs / "gone.png"), str(write(refs / "small.png", b"x")), str(write(refs / "a.png",
                                                                                                 steps.RENDER))
    tail = then_new2(world, steps)
    assert world.generator().gen_one(world.item(ref=[missing, small, same])) is True
    upload = [("locator", "files"), ("count", "files"),
              *[e for i, r in enumerate([missing, small, same], 1) for e in (
                  ("locator", "file"), ("first", "file"), ("wait_for", "file", {"state": "attached", "timeout": 8000}),
                  ("set_input_files", "file", r, {"timeout": 8000}), ("wait", 4000),
                  ("print", f"   attached reference {i}/3: {Path(r).name}"))], ("wait", 5000)]
    assert world.events == [*steps.opened(), *upload, *steps.sent()[len(steps.opened()):],
                            *refused(steps, "   REJECT: captured a reference file (a.png), not a render (my-slug) - "
                                            "still waiting"), *tail]


def test_any_image_under_the_reference_folders_is_refused(world: Any, steps: Any) -> None:
    refs = world.tmp / "reference"
    write(refs / "notes.txt", steps.RENDER)            # not an image
    write(refs / "small.png", b"x")                    # another size
    (refs / "folder.png").mkdir()                      # never read: its size differs
    write(refs / "deep" / "er" / "logo.WEBP", steps.RENDER)
    world.answers["folders"] = [[world.tmp / "no-such-folder", refs]]
    tail = then_new2(world, steps)
    assert world.generator().gen_one(world.item()) is True
    assert world.events == [*steps.sent(), *refused(steps, "   REJECT: captured a reference file (logo.WEBP), not a "
                                                           "render (my-slug) - still waiting"), *tail]


@pytest.mark.parametrize("suffix", [".png", ".jpg", ".jpeg", ".webp", ".PNG"])
def test_each_image_kind_counts_as_a_reference(world: Any, steps: Any, suffix: str) -> None:
    write(world.tmp / "reference" / f"r{suffix}", steps.RENDER)
    world.answers["folders"] = [[world.tmp / "reference"]]
    tail = then_new2(world, steps)
    assert world.generator().gen_one(world.item()) is True
    assert world.events == [*steps.sent(), *refused(steps, f"   REJECT: captured a reference file (r{suffix}), not a "
                                                           "render (my-slug) - still waiting"), *tail]


def test_the_items_own_reference_is_named_before_the_folders(world: Any, steps: Any) -> None:
    own = str(write(world.tmp / "refs" / "own.png", steps.RENDER))
    write(world.tmp / "reference" / "folder.png", steps.RENDER)
    world.answers["folders"] = [[world.tmp / "reference"]]
    tail = then_new2(world, steps)
    assert world.generator().gen_one(world.item(ref=own)) is True
    assert world.events == [*steps.opened(), *steps.attached(own), *steps.sent()[len(steps.opened()):],
                            *refused(steps, "   REJECT: captured a reference file (own.png), not a render (my-slug) - "
                                            "still waiting"), *tail]


def test_a_duplicate_of_a_sibling_png_is_refused(world: Any, steps: Any) -> None:
    write(world.tmp / "out" / "a-smaller.png", b"x")
    write(world.tmp / "out" / "b-same.jpg", steps.RENDER)  # not a PNG
    write(world.tmp / "out" / "c-same.png", steps.RENDER)
    tail = then_new2(world, steps)
    assert world.generator().gen_one(world.item()) is True
    assert world.events == [*steps.sent(), *refused(steps, "FAIL (dup of c-same.png) my-slug"), *tail]


def test_a_reference_is_refused_before_a_sibling(world: Any, steps: Any) -> None:
    write(world.tmp / "out" / "same.png", steps.RENDER)
    write(world.tmp / "reference" / "ref.png", steps.RENDER)
    world.answers["folders"] = [[world.tmp / "reference"]]
    tail = then_new2(world, steps)
    assert world.generator().gen_one(world.item()) is True
    assert world.events == [*steps.sent(), *refused(steps, "   REJECT: captured a reference file (ref.png), not a "
                                                           "render (my-slug) - still waiting"), *tail]


@pytest.mark.parametrize(("dup_there", "line"), [(True, "FAIL (dup of copy.png) my-slug"),
                                                 (False, "OK my-slug (5 KB)")])
def test_the_siblings_are_those_of_self_outdir_after_the_references(world: Any, steps: Any, dup_there: bool,
                                                                      line: str) -> None:
    moved = world.tmp / "moved"
    moved.mkdir()
    if dup_there:
        write(moved / "copy.png", steps.RENDER)
    g = world.generator()

    def reference_dirs() -> list[Path]:  # the reference folders are asked for; outdir changes meanwhile
        g.outdir = moved
        return []
    world.answers["folders"] = [reference_dirs]
    tail = then_new2(world, steps) if dup_there else [("wait", 2000)]
    assert g.gen_one(world.item()) is True
    assert world.events == [*steps.sent(), *refused(steps, line), *tail]
    assert out_file(world).read_bytes() == (b"S" * 7000 if dup_there else steps.RENDER)  # out path: from the start
    assert sorted(p.name for p in moved.iterdir()) == (["copy.png"] if dup_there else [])
