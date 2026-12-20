"""Pins what gen_batch.main does (roadmap D3, order T16): where the images go, the two b-roll refusals, the folders it
makes, exactly what it hands BatchGenerator, and its exit code. The project's folders (project_folders.folder) and
BatchGenerator are recording fakes, so no Generator ever runs, and every folder is in the test's temp folder."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

import gen_batch
import project_folders

ITEM = {"image_id": "ab12cd34", "slug": "my-slug", "prompt": "a cat on a desk"}
NO_FOLDER = ("ERROR: --prefix broll requires --batch=<id> (SHORTS -> shorts/<id>/render-assets/) or --outdir "
             "(LONGFORM/PERSONA -> the project folder). Refusing to mis-route b-roll.")
Made = tuple[tuple[object, ...], dict[str, object]]


class Project:
    """The project's folders, as the fake project_folders.folder answers them, and every call it got."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.shared_assets: Path | None = None
        self.calls: list[tuple[str, str | None, dict[str, object]]] = []

    def folder(self, key: str, flag: str | None = None, **fmt: object) -> Path | None:
        self.calls.append((key, flag, fmt))
        answers = {"images_base": self.root / "images", "shared_assets": self.shared_assets,
                   "batch_render_assets": self.root / "shorts" / str(fmt.get("batch")) / "render-assets"}
        return answers[key]


class Batches:
    """A recording stand-in for BatchGenerator: what each one was made with, and the items each run got."""

    def __init__(self) -> None:
        self.made: list[Made] = []
        self.ran: list[list[dict[str, object]]] = []
        self.fail = 0

    def __call__(self, *args: object, **kwargs: object) -> Batches:
        self.made.append((args, kwargs))
        return self

    def run(self, items: list[dict[str, object]]) -> dict[str, int]:
        self.ran.append(items)
        return {"ok": len(items) - self.fail, "skip": 0, "fail": self.fail}


@pytest.fixture(autouse=True)
def project(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Project:
    found = Project(tmp_path)
    monkeypatch.setattr(project_folders, "folder", found.folder)
    monkeypatch.chdir(tmp_path)  # a relative `file` item resolves from here when the project names no shared assets
    return found


@pytest.fixture(autouse=True)
def batches(monkeypatch: pytest.MonkeyPatch) -> Batches:
    made = Batches()
    monkeypatch.setattr(gen_batch, "BatchGenerator", made)
    return made


def item_list(tmp_path: Path, items: list[dict[str, str]], encoding: str = "utf-8") -> str:
    path = tmp_path / "items.json"
    path.write_text(json.dumps(items), encoding=encoding)
    return str(path)


def run_main(monkeypatch: pytest.MonkeyPatch, *argv: str) -> object:
    """gen_batch.main with this command line; returns its exit code (it always exits)."""
    monkeypatch.setattr(sys, "argv", ["gen_batch.py", *argv])
    with pytest.raises(SystemExit) as stopped:
        gen_batch.main()
    return stopped.value.code


def made(prefix: str, outdir: Path, purpose: str, batch: str | None = None, fresh: bool = False,
         chat_url: str | None = None, registry: str | None = None, fake: bool = False) -> Made:
    return ((prefix, outdir), {"purpose": purpose, "batch": batch, "fresh": fresh, "chat_url": chat_url,
                               "registry": registry, "fake": fake})


def test_outdir_wins_over_batch(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, project: Project,
                                batches: Batches, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "longform" / "render-assets"
    lst = item_list(tmp_path, [ITEM])
    assert run_main(monkeypatch, "--list", lst, "--prefix", "x-tweets", "--outdir", str(out), "--batch", "b1") == 0
    assert batches.made == [made("x-tweets", out, "x-tweets", batch="b1")]
    assert batches.ran == [[{**ITEM, "_out": out / "x-tweets-ab12cd34-my-slug.png"}]]
    assert project.calls == [("shared_assets", None, {})]
    assert out.is_dir()
    assert capsys.readouterr().out == ""


def test_batch_names_the_batch_render_assets_folder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                                    project: Project, batches: Batches) -> None:
    out = tmp_path / "shorts" / "b1" / "render-assets"
    assert run_main(monkeypatch, "--list", item_list(tmp_path, [ITEM]), "--batch", "b1") == 0
    # shared_assets twice: once to place the items, once more by the b-roll guard
    assert project.calls == [("batch_render_assets", "--outdir", {"batch": "b1"}), ("shared_assets", None, {}),
                             ("shared_assets", None, {})]
    assert batches.made == [made("broll", out, "broll", batch="b1")]
    assert batches.ran == [[{**ITEM, "_out": out / "broll-ab12cd34-my-slug.png"}]]
    assert out.is_dir()


@pytest.mark.parametrize(("prefix", "subdir"), [("x-tweets", "x"), ("yt-posts", "yt"), ("ig-single", "ig"),
                                                ("ig-carousel", "ig"), ("persona", "x")])
def test_neither_uses_images_base_and_the_prefix_subfolder(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path, project: Project, batches: Batches, prefix: str,
        subdir: str) -> None:
    out = tmp_path / "images" / subdir
    assert run_main(monkeypatch, "--list", item_list(tmp_path, [ITEM]), "--prefix", prefix) == 0
    assert project.calls == [("images_base", "--outdir or --batch", {}), ("shared_assets", None, {})]
    assert batches.made == [made(prefix, out, prefix)]
    assert out.is_dir()


def test_the_list_may_start_with_a_byte_order_mark(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                                   batches: Batches) -> None:
    lst = item_list(tmp_path, [ITEM], encoding="utf-8-sig")
    assert Path(lst).read_bytes().startswith(b"\xef\xbb\xbf")
    assert run_main(monkeypatch, "--list", lst, "--prefix", "x-tweets") == 0
    assert batches.ran == [[{**ITEM, "_out": tmp_path / "images" / "x" / "x-tweets-ab12cd34-my-slug.png"}]]


@pytest.mark.parametrize("prefix", ["broll", "BROLL", "broll-v2"])
@pytest.mark.parametrize("with_a_file_item", [False, True])
def test_broll_with_no_folder_is_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, batches: Batches,
                                         prefix: str, with_a_file_item: bool) -> None:
    items = [{"file": str(tmp_path / "elsewhere" / "broll-a.png"), "prompt": "p"}] if with_a_file_item else []
    lst = item_list(tmp_path, [*items, ITEM])
    assert run_main(monkeypatch, "--list", lst, "--prefix", prefix) == NO_FOLDER
    assert batches.made == []
    assert sorted(p.name for p in tmp_path.iterdir()) == ["items.json"]  # no folder made


def test_broll_whose_items_all_name_their_file_passes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                                      batches: Batches) -> None:
    a, b = tmp_path / "clips" / "one" / "broll-a.png", tmp_path / "clips" / "two" / "broll-b.png"
    lst = item_list(tmp_path, [{"file": str(a), "prompt": "pa"}, {"file": str(b), "prompt": "pb", "slug": "bee"}])
    assert run_main(monkeypatch, "--list", lst) == 0
    assert batches.made == [made("broll", tmp_path / "images" / "x", "broll")]
    assert batches.ran == [[
        {"image_id": "file1", "slug": "broll-a", "prompt": "pa", "ref": None, "_out": a},
        {"image_id": "file2", "slug": "bee", "prompt": "pb", "ref": None, "_out": b},
    ]]
    assert a.parent.is_dir() and b.parent.is_dir()


@pytest.mark.parametrize("name", ["sub/broll-x.png", "."])
def test_broll_under_the_shared_assets_is_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                                  project: Project, batches: Batches, name: str) -> None:
    project.shared_assets = tmp_path / "assets"
    fine = {"file": str(tmp_path / "clips" / "broll-ok.png"), "prompt": "p"}
    lst = item_list(tmp_path, [fine, {"file": name, "prompt": "p"}])
    out = (tmp_path / "assets" / name).resolve()
    assert run_main(monkeypatch, "--list", lst, "--batch", "b1") == (
        f"ERROR: refusing to write b-roll under the shared assets tree ({out}). Use --batch or --outdir at the "
        "project folder.")
    assert batches.made == []
    assert sorted(p.name for p in tmp_path.iterdir()) == ["items.json"]  # no folder made


def test_other_prefixes_may_write_under_the_shared_assets(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                                          project: Project, batches: Batches) -> None:
    project.shared_assets = tmp_path / "assets"
    lst = item_list(tmp_path, [{"file": "sub/x-1.png", "prompt": "p"}])
    assert run_main(monkeypatch, "--list", lst, "--prefix", "x-tweets") == 0
    assert batches.ran[0][0]["_out"] == (tmp_path / "assets" / "sub" / "x-1.png").resolve()
    assert (tmp_path / "assets" / "sub").is_dir()


def test_with_no_shared_assets_a_relative_file_lands_here(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                                          batches: Batches) -> None:
    lst = item_list(tmp_path, [{"file": "rel/broll-a.png", "prompt": "p"}])
    assert run_main(monkeypatch, "--list", lst, "--batch", "b1") == 0
    assert batches.ran[0][0]["_out"] == (tmp_path / "rel" / "broll-a.png").resolve()
    assert (tmp_path / "rel").is_dir()


@pytest.mark.parametrize(("prefix", "more", "purpose"), [
    ("broll", ["--purpose", "persona"], "persona"),
    ("x-tweets", ["--purpose", "ig-single"], "ig-single"),
    ("Broll-v2", [], "broll"),
    ("x-tweets", [], "x-tweets"),
])
def test_the_purpose(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, batches: Batches, prefix: str,
                     more: list[str], purpose: str) -> None:
    out = tmp_path / "out"
    lst = item_list(tmp_path, [ITEM])
    assert run_main(monkeypatch, "--list", lst, "--prefix", prefix, "--outdir", str(out), *more) == 0
    assert batches.made == [made(prefix, out, purpose)]


def test_every_option_reaches_the_generator(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                            batches: Batches) -> None:
    out = tmp_path / "shorts" / "b1" / "render-assets"
    lst = item_list(tmp_path, [ITEM])
    assert run_main(monkeypatch, "--list", lst, "--batch", "b1", "--chat-batch", "cb", "--fresh", "--chat-url",
                    "https://chatgpt.com/c/abc", "--registry", "reg.json", "--fake") == 0
    assert batches.made == [made("broll", out, "broll", batch="cb", fresh=True, chat_url="https://chatgpt.com/c/abc",
                                 registry="reg.json", fake=True)]


@pytest.mark.parametrize(("fail", "code"), [(0, 0), (1, 1), (3, 1)])
def test_exit_1_when_an_image_failed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, batches: Batches,
                                     fail: int, code: int) -> None:
    batches.fail = fail
    lst = item_list(tmp_path, [ITEM, {**ITEM, "image_id": "cd34", "slug": "two"}, {**ITEM, "image_id": "ef56"}])
    assert run_main(monkeypatch, "--list", lst, "--prefix", "x-tweets") == code
