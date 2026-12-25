"""Pins what project_folders answers for a project's settings file of every shape (roadmap D6, order T19): the file is
the calling project's, so it can hold anything. A good value is a path, a missing or empty one is no folder (or stops
the run when a flag could stand in for it), and a wrong one raises where it is used, in Python's own words."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import project_folders

NOT_A_PATH = "argument should be a str or an os.PathLike object where __fspath__ returns a str, not '{}'"
WRONG = [(5, "int"), (1.5, "float"), (True, "bool"), (["a"], "list"), ({"a": 1}, "dict")]


@pytest.fixture(autouse=True)
def nothing_loaded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(project_folders, "_loaded", {})


@pytest.fixture
def project(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """The project's root; its settings file is in force once a test writes it."""
    (tmp_path / ".claude").mkdir()
    monkeypatch.setenv(project_folders.ENV, str(tmp_path / ".claude" / project_folders.FILE_NAME))
    return tmp_path


def settings(project: Path, content: object) -> Path:
    path = project / ".claude" / project_folders.FILE_NAME
    path.write_text(json.dumps(content), encoding="utf-8")
    return path


def raised(call: Any, *args: object, **kwargs: object) -> tuple[type[BaseException], str]:
    with pytest.raises(BaseException) as error:  # a missing folder stops the run with SystemExit
        call(*args, **kwargs)
    return error.type, str(error.value)


@pytest.mark.parametrize(("value", "fmt", "path"), [
    ("pics", {}, "pics"), ("pics/x", {"batch": "b1"}, "pics/x"),
    ("shorts/{batch}/out", {"batch": "b1"}, "shorts/b1/out"),
    ("shorts/{batch}/out", {}, "shorts/{batch}/out"), ("n/{batch}", {"batch": 7}, "n/7"), (".", {}, ".")])
def test_a_text_value_is_a_folder_of_the_project(project: Path, value: str, fmt: dict[str, Any], path: str) -> None:
    settings(project, {"images_base": value})
    assert project_folders.folder("images_base", **fmt) == project / path
    assert project_folders.folder("images_base", "--outdir", **fmt) == project / path


def test_an_absolute_value_stays_and_a_file_outside_dot_claude_is_beside_its_folders(
        project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    elsewhere = project / "elsewhere"
    path = project / "conf" / "mine.json"
    path.parent.mkdir()
    path.write_text("\ufeff" + json.dumps({"a": str(elsewhere), "b": "pics"}), encoding="utf-8")  # a byte-order mark
    monkeypatch.setenv(project_folders.ENV, str(path))
    assert project_folders.folder("a") == elsewhere
    assert project_folders.folder("b") == project / "conf" / "pics"


@pytest.mark.parametrize("content", [{}, *({"images_base": v} for v in (None, "", 0, 0.0, False, [], {}))])
def test_a_missing_or_empty_value_is_no_folder(project: Path, content: object) -> None:
    path = settings(project, content)
    assert project_folders.folder("images_base") is None
    assert project_folders.folder("images_base", batch="b1") is None
    assert project_folders.folders("images_base") == []
    assert raised(project_folders.folder, "images_base", "--outdir") == (
        SystemExit, "ERROR: no images_base folder: pass --outdir, or set \"images_base\" in the project's "
                    f".claude/chatgpt-image.json (the settings file in force is {path}).")


@pytest.mark.parametrize(("value", "kind"), WRONG)
def test_a_folder_that_is_not_text_raises_where_it_is_used(project: Path, value: object, kind: str) -> None:
    settings(project, {"images_base": value})
    not_a_path = (TypeError, NOT_A_PATH.format(kind))
    assert raised(project_folders.folder, "images_base") == not_a_path
    assert raised(project_folders.folder, "images_base", "--outdir") == not_a_path
    assert raised(project_folders.folder, "images_base", batch="b1") == (
        AttributeError, f"'{kind}' object has no attribute 'format'")


@pytest.mark.parametrize(("value", "error"), [("{other}", (KeyError, "'other'")),
                                              ("{", (ValueError, "Single '{' encountered in format string"))])
def test_a_placeholder_that_cannot_be_filled_raises(project: Path, value: str,
                                                    error: tuple[type[Exception], str]) -> None:
    settings(project, {"images_base": value})
    assert raised(project_folders.folder, "images_base", batch="b1") == error
    assert project_folders.folder("images_base") == project / value  # with nothing to fill in, the text as it is


@pytest.mark.parametrize(("value", "paths"), [
    ("ref", ["ref"]), (["ref"], ["ref"]), (["b", "a", "b"], ["b", "a", "b"]), ("a{batch}", ["a{batch}"]),
    ({"one": 1, "two": None}, ["one", "two"])])  # an object gives its keys
def test_a_list_setting_is_each_of_its_folders(project: Path, value: object, paths: list[str]) -> None:
    settings(project, {"reference_dirs": value})
    assert project_folders.folders("reference_dirs") == [project / p for p in paths]


@pytest.mark.parametrize(("value", "message"), [
    (5, "'int' object is not iterable"), (1.5, "'float' object is not iterable"),
    (True, "'bool' object is not iterable"), ([5], NOT_A_PATH.format("int")),
    (["ok", None], NOT_A_PATH.format("NoneType")),
    ([["ok"]], NOT_A_PATH.format("list")), ([{"ok": 1}, 5], NOT_A_PATH.format("dict"))])
def test_a_list_setting_of_the_wrong_shape_raises(project: Path, value: object, message: str) -> None:
    settings(project, {"reference_dirs": value})
    assert raised(project_folders.folders, "reference_dirs") == (TypeError, message)


@pytest.mark.parametrize(("content", "kind"), [([], "list"), ([{"images_base": "x"}], "list"), ("images_base", "str"),
                                               (5, "int"), (None, "NoneType"), (False, "bool"), (1.5, "float")])
def test_settings_that_are_no_object_raise_each_time_they_are_read(project: Path, content: object, kind: str) -> None:
    settings(project, content)
    no_get = (AttributeError, f"'{kind}' object has no attribute 'get'")
    for _ in range(2):  # the second time from what was loaded
        assert raised(project_folders.folder, "images_base") == no_get
        assert raised(project_folders.folder, "images_base", "--outdir", batch="b") == no_get
        assert raised(project_folders.folders, "images_base") == no_get


@pytest.mark.parametrize("text", ["", "{", "images_base: x"])
def test_a_file_that_is_not_json_raises_each_time_and_is_read_again(project: Path, text: str) -> None:
    path = settings(project, {})
    path.write_text(text, encoding="utf-8")
    for call in (project_folders.folder, project_folders.folders):
        assert raised(call, "images_base")[0] is json.JSONDecodeError
    settings(project, {"images_base": "pics"})
    assert project_folders.folder("images_base") == project / "pics"


def test_with_no_settings_file_there_are_no_folders_and_that_is_said_once(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.delenv(project_folders.ENV, raising=False)
    monkeypatch.chdir(tmp_path)
    assert project_folders.folder("images_base") is None and project_folders.folders("reference_dirs") == []
    assert raised(project_folders.folder, "images_base", "--outdir") == (
        SystemExit, "ERROR: no images_base folder: pass --outdir, or set \"images_base\" in the project's "
                    f".claude/chatgpt-image.json (no .claude/chatgpt-image.json was found from {tmp_path} (or set "
                    "CHATGPT_IMAGE_SETTINGS)).")
    assert capsys.readouterr().out == (
        f"  [chatgpt-image] no .claude/chatgpt-image.json found from {tmp_path} (and CHATGPT_IMAGE_SETTINGS is not "
        "set): no project folders, so only the paths on the command line are used. Run from inside the project to use "
        "its folders.\n")
