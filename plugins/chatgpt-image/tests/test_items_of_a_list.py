"""Pins what gen_batch and gen_images do with the items of a --list file (roadmap D6, order T19): the file is somebody
else's JSON, so an item can lack a field or hold anything in it. Each wrong value raises where it is used, in Python's
own words, or is passed on as it is; nothing is refused earlier than that."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import gen_batch
import project_folders

NOT_A_PATH = "argument should be a str or an os.PathLike object where __fspath__ returns a str, not '{}'"
NOT_AN_OBJECT = "string indices must be integers, not 'str'"
A_LIST = "list indices must be integers or slices, not str"
NOT_PAIRS = "dictionary update sequence element #0 has length 1; 2 is required"


@pytest.fixture
def shared(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """The project's shared assets, where a relative `file` lands. The working folder is the test's own too: what a
    broken script makes from a relative path stays out of the repo."""
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "assets"

    def named(key: str, flag: str | None = None, **_: object) -> Path | None:
        return folder if key == "shared_assets" else None

    monkeypatch.setattr(project_folders, "folder", named)
    return folder


def normalized(raw: object) -> Any:
    normalize: Any = gen_batch.normalize_items  # the tests hand it malformed lists on purpose
    return normalize(raw, Path("out"), "x-tweets")


@pytest.mark.parametrize("item", [
    {"image_id": "ab12", "slug": "s", "prompt": "p"},
    {"slug": "s", "ref": ["a", 5], "image_id": "ab12", "note": {"n": 1}},
    {"_out": "elsewhere", "slug": "s", "prompt": None, "image_id": "ab12", "ref": 5}])
def test_an_item_is_copied_whole_with_its_out_path(shared: Path, item: dict[str, object]) -> None:
    before = dict(item)
    got, = normalized([item])
    assert got == {**item, "_out": Path("out") / "x-tweets-ab12-s.png"}
    assert list(got) == list({**item, "_out": None})  # its fields in their order, a new one last
    assert got is not item and item == before


@pytest.mark.parametrize(("image_id", "slug", "name"), [(5, None, "5-None"), ("", ["a"], "-['a']"),
                                                        (None, 1.5, "None-1.5")])
def test_an_id_and_a_slug_go_into_the_file_name_as_they_are(shared: Path, image_id: object, slug: object,
                                                            name: str) -> None:
    got, = normalized([{"image_id": image_id, "slug": slug}])
    assert got["_out"] == Path("out") / f"x-tweets-{name}.png"


def test_a_file_item_gets_an_id_and_a_slug_where_it_has_none(shared: Path) -> None:
    here = shared.parent / "clips" / "broll-a.png"
    got = normalized([
        {"file": str(here), "prompt": "p"}, {"file": "sub/x.png", "prompt": None, "image_id": 0, "slug": "", "note": 1},
        {"file": "../y.v2.png", "prompt": 5, "image_id": 7, "slug": ["s"], "ref": {"r": 1}, "_out": "elsewhere"}])
    assert got == [
        {"image_id": "file1", "slug": "broll-a", "prompt": "p", "ref": None, "_out": here},
        {"image_id": "file2", "slug": "x", "prompt": None, "ref": None, "_out": (shared / "sub" / "x.png").resolve()},
        {"image_id": 7, "slug": ["s"], "prompt": 5, "ref": {"r": 1}, "_out": (shared.parent / "y.v2.png").resolve()}]
    assert list(got[2]) == ["image_id", "slug", "prompt", "ref", "_out"]


@pytest.mark.parametrize(("item", "error", "message"), [
    ({}, KeyError, "'image_id'"), ({"slug": "s", "prompt": "p"}, KeyError, "'image_id'"),
    ({"image_id": "a", "prompt": "p"}, KeyError, "'slug'"), ({"file": "x.png"}, KeyError, "'prompt'"),
    ({"file": 5, "prompt": "p"}, TypeError, NOT_A_PATH.format("int")),
    ({"file": 5}, TypeError, NOT_A_PATH.format("int")),
    ({"file": None, "prompt": "p"}, TypeError, NOT_A_PATH.format("NoneType")),
    ({"file": ["a.png"], "prompt": "p"}, TypeError, NOT_A_PATH.format("list")),
    ({"file": {"a": 1}, "prompt": "p"}, TypeError, NOT_A_PATH.format("dict")),
    ({"file": True, "prompt": "p"}, TypeError, NOT_A_PATH.format("bool")),
    ("a cat on a desk", ValueError, NOT_PAIRS), ("a file", TypeError, NOT_AN_OBJECT), ("", TypeError, NOT_AN_OBJECT),
    (["a"], ValueError, NOT_PAIRS), (["file"], TypeError, A_LIST), ([], TypeError, A_LIST),
    ([["image_id", "a"], ["slug", "s"]], TypeError, A_LIST),
    ([5], TypeError, "cannot convert dictionary update sequence element #0 to a sequence"),
    (5, TypeError, "argument of type 'int' is not iterable"),
    (None, TypeError, "argument of type 'NoneType' is not iterable"),
    (True, TypeError, "argument of type 'bool' is not iterable")])
def test_an_item_of_the_wrong_shape_raises(shared: Path, item: object, error: type[Exception], message: str) -> None:
    with pytest.raises(error) as raised:
        normalized([{"image_id": "a", "slug": "s"}, item])
    assert (raised.type, str(raised.value)) == (error, message)


@pytest.mark.parametrize("raw", [[], {}, ""])
def test_an_empty_list_has_no_items(shared: Path, raw: object) -> None:
    assert normalized(raw) == []


@pytest.mark.parametrize(("raw", "error", "message"), [
    (5, TypeError, "'int' object is not iterable"), (None, TypeError, "'NoneType' object is not iterable"),
    ({"image_id": "a", "slug": "s"}, ValueError, NOT_PAIRS), ({"file": "a.png"}, TypeError, NOT_AN_OBJECT),
    ("abc", ValueError, NOT_PAIRS)])
def test_a_list_that_is_none_raises(shared: Path, raw: object, error: type[Exception], message: str) -> None:
    with pytest.raises(error) as raised:
        normalized(raw)
    assert (raised.type, str(raised.value)) == (error, message)


def test_a_batch_item_s_out_path_is_its_own(tmp_path: Path) -> None:
    out_path: Any = gen_batch.BatchGenerator("broll", tmp_path / "out", fake=True).out_path
    assert out_path({"_out": tmp_path / "a.png"}) == tmp_path / "a.png"
    assert out_path({"_out": "b.png", "slug": "s"}) == Path("b.png")
    with pytest.raises(KeyError) as lacking:
        out_path({"image_id": "a", "slug": "s"})
    assert str(lacking.value) == "'_out'"
    with pytest.raises(TypeError) as wrong:
        out_path({"_out": 5})
    assert str(wrong.value) == NOT_A_PATH.format("int")


@pytest.mark.parametrize("text", ["", "{", "[{'image_id': 1}]"])
@pytest.mark.parametrize("prefix", ["broll", "x-tweets"])
def test_a_list_that_is_not_json_stops_gen_batch(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, shared: Path,
                                                 text: str, prefix: str) -> None:
    path = tmp_path / "items.json"
    path.write_text(text, encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["gen_batch.py", "--list", str(path), "--prefix", prefix, "--outdir",
                                      str(tmp_path / "out"), "--fake"])
    with pytest.raises(json.JSONDecodeError):
        gen_batch.main()
    assert [p.name for p in tmp_path.iterdir()] == ["items.json"]


def test_each_item_s_folder_is_made_and_nothing_in_the_image_s_place(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                                                     shared: Path) -> None:
    ran: list[Any] = []

    def run(items: list[Any]) -> dict[str, int]:
        ran.extend(items)
        return {"fail": 0}

    def generator(*_: object, **__: object) -> SimpleNamespace:
        return SimpleNamespace(run=run)

    path = tmp_path / "items.json"
    path.write_text(json.dumps([{"file": "clips/a.png", "prompt": "p"}, {"image_id": 5, "slug": "s"}]), encoding="utf-8")
    monkeypatch.setattr(gen_batch, "BatchGenerator", generator)
    monkeypatch.setattr(sys, "argv", ["gen_batch.py", "--list", str(path), "--prefix", "x", "--outdir", str(tmp_path / "o")])
    with pytest.raises(SystemExit) as stopped:
        gen_batch.main()
    assert stopped.value.code == 0
    assert [item["_out"] for item in ran] == [(shared / "clips" / "a.png").resolve(), tmp_path / "o" / "x-5-s.png"]
    assert sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*")) == [
        "assets", "assets/clips", "items.json", "o"]


@pytest.mark.parametrize("outdir", ["assets/clips", "{tmp}/clips/../assets/clips"])
def test_broll_is_kept_out_of_the_shared_assets_however_the_outdir_is_written(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path, shared: Path, outdir: str) -> None:
    """An item with no `file` goes under --outdir as it was typed, so the guard itself has to resolve the path."""
    made: list[object] = []

    def run(items: list[Any]) -> dict[str, int]:
        return {"fail": 0}

    def generator(*args: object, **_: object) -> SimpleNamespace:
        made.append(args)
        return SimpleNamespace(run=run)

    path = tmp_path / "items.json"
    path.write_text(json.dumps([{"image_id": "a", "slug": "s", "prompt": "p"}]), encoding="utf-8")
    monkeypatch.setattr(gen_batch, "BatchGenerator", generator)
    monkeypatch.setattr(sys, "argv", ["gen_batch.py", "--list", str(path), "--prefix", "broll", "--outdir",
                                      outdir.format(tmp=tmp_path)])
    with pytest.raises(SystemExit) as stopped:
        gen_batch.main()
    image = shared.resolve() / "clips" / "broll-a-s.png"
    assert stopped.value.code == (f"ERROR: refusing to write b-roll under the shared assets tree ({image}). Use --batch "
                                  "or --outdir at the project folder.")
    assert made == []
    assert [p.name for p in tmp_path.rglob("*")] == ["items.json"]  # no folder made, and no image


@pytest.mark.parametrize(("prompt", "kind"), [(5, "int"), (None, "NoneType"), (["a cat"], "list"), ({"a": 1}, "dict"),
                                              (True, "bool"), (1.5, "float"), ([], "list")])
def test_a_prompt_that_is_not_text_raises_where_it_would_be_typed(world: Any, steps: Any, prompt: object,
                                                                  kind: str) -> None:
    with pytest.raises(AttributeError) as raised:
        world.generator().gen_one(world.item(prompt=prompt))
    assert str(raised.value) == f"'{kind}' object has no attribute 'split'"
    assert world.events == [*steps.opened(), *steps.baseline()]


@pytest.mark.parametrize(("field", "seen"), [("prompt", True), ("slug", False), ("image_id", False)])
def test_an_item_without_a_field_raises_where_it_is_read(world: Any, steps: Any, field: str, seen: bool) -> None:
    item = world.item()
    del item[field]
    with pytest.raises(KeyError) as raised:
        world.generator().gen_one(item)
    assert str(raised.value) == f"'{field}'"
    assert world.events == ([*steps.opened(), *steps.baseline()] if seen else [])


def test_an_empty_prompt_is_typed_as_it_is(world: Any, steps: Any) -> None:
    assert world.generator().gen_one(world.item(prompt="")) is True
    assert world.events == [*steps.sent(""), *steps.caught()]


@pytest.mark.parametrize("ref", [None, "", [], {}, 0, False])
def test_an_empty_reference_is_no_reference(world: Any, steps: Any, ref: object) -> None:
    assert world.generator().gen_one(world.item(ref=ref)) is True
    assert world.events == [*steps.sent(), *steps.caught()]


@pytest.mark.parametrize("ref", [5, True, {"a": 1}, [None]])
def test_a_reference_that_is_not_text_is_a_failed_upload(world: Any, steps: Any, ref: object) -> None:
    given = ref[0] if isinstance(ref, list) else ref
    world.page.script["set_input_files", "file"] = [TypeError("not a file")]
    assert world.generator().gen_one(world.item(ref=ref)) is False
    assert world.events == [*steps.opened(), *steps.attached(given)[:-2],
                            ("print", "   ref upload failed: not a file"),
                            ("print", "FAIL (reference upload) my-slug: prompt NOT sent")]


@pytest.mark.parametrize("slug", [5, None, ["s"]])
def test_a_slug_that_is_not_text_is_said_as_it_is(world: Any, slug: object) -> None:
    g = world.generator()
    (world.tmp / "out" / f"x-tweets-ab12cd34-{slug}.png").write_bytes(b"old")
    assert g.gen_one(world.item(slug=slug)) == "skip"
    assert world.events == [("print", f"SKIP (exists) {slug}")]


def test_a_covered_composer_is_screenshot_under_a_slug_that_is_not_text(world: Any) -> None:
    world.page.script["click", "composer"] = [RuntimeError("covered")]
    assert world.generator().gen_one(world.item(slug=5)) is False
    shots = [event[1] for event in world.events if event[0] == "screenshot"]
    assert [Path(str(shot)).name for shot in shots] == ["<%Y%m%d-%H%M%S>-x-tweets-5-composer-1.png",
                                                        "<%Y%m%d-%H%M%S>-x-tweets-5-composer-2.png"]
    assert world.events[-1] == ("print", "FAIL (composer not clickable) 5: prompt NOT sent")
