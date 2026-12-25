"""Pins what the scripts do with two more things from outside that can have any shape (roadmap D6, order T19): what the
page's JavaScript gives back about a conversation's images, and the file of chats Mike approved for deletion. Next to
test_conv_api.py and test_delete_chats_approved.py, these are the shapes and the error words those two don't hold."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import delete_chats
import gen_conv_api

CONV_URL = "https://chatgpt.com/c/abc-123"
IMAGE = {"id": "file_a", "t": 1000.0}
NOT_ANSWERS = [(["error"], "list"), ("error", "str"), (5, "int"), (True, "bool"), (1.5, "float")]


class ApiPage:
    """A page whose evaluate gives the next of its answers."""

    def __init__(self, *answers: object) -> None:
        self.answers = list(answers)

    def evaluate(self, script: str, arg: object) -> object:
        return self.answers.pop(0)


def new_url(*answers: object) -> object:
    page: Any = ApiPage(*answers)
    return gen_conv_api.api_new_image_url(page, CONV_URL, 1000.0)


@pytest.mark.parametrize(("answer", "kind"), NOT_ANSWERS)
def test_an_answer_that_is_no_object_raises_and_says_nothing(answer: object, kind: str,
                                                             capsys: pytest.CaptureFixture[str]) -> None:
    for answers in ((answer,), ({"images": [IMAGE]}, answer)):  # the conversation's, then the download's
        with pytest.raises(AttributeError) as raised:
            new_url(*answers)
        assert str(raised.value) == f"'{kind}' object has no attribute 'get'"
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("error", [5, ["no token"], {"a": 1}, True])
def test_an_error_that_is_not_text_is_said_as_it_is(error: object, capsys: pytest.CaptureFixture[str]) -> None:
    assert new_url({"error": error, "images": [IMAGE]}) is None
    assert new_url({"images": [IMAGE]}, {"error": error, "url": None}) is None
    assert capsys.readouterr().out == (f"   api-capture: {error}\n   api-capture: no download url ({error})\n")


@pytest.mark.parametrize("empty", [None, "", 0, False, [], {}])
def test_an_empty_error_is_no_error(empty: object, capsys: pytest.CaptureFixture[str]) -> None:
    assert new_url({"error": empty, "images": [IMAGE]}, {"error": empty, "url": "u"}) == "u"
    assert new_url({"error": empty}) is None
    assert capsys.readouterr().out == ("   api-capture: render file_a (NonexNone, None bytes) found via the backend "
                                       "API\n")


@pytest.mark.parametrize("url", [5, ["u"], {"u": 1}, True])
def test_a_download_url_that_is_not_text_is_given_back_as_it_is(url: object) -> None:
    assert new_url({"images": [IMAGE]}, {"error": "said beside it", "url": url}) == url


@pytest.mark.parametrize(("images", "error", "message"), [
    (5, TypeError, "'int' object is not iterable"), ("ab", AttributeError, "'str' object has no attribute 'get'"),
    ([None], AttributeError, "'NoneType' object has no attribute 'get'"),
    ([{"id": "a", "t": "soon"}], TypeError, "'>=' not supported between instances of 'str' and 'float'")])
def test_images_of_the_wrong_shape_raise(images: object, error: type[Exception], message: str) -> None:
    with pytest.raises(error) as raised:
        new_url({"images": images})
    assert (raised.type, str(raised.value)) == (error, message)


def approve(tmp_path: Path, content: object) -> object:
    """approved_deletes on a file with this content, its text in UTF-8 as it is. No page: nothing in it may get as far
    as one."""
    path = tmp_path / "approved.json"
    path.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
    no_page: Any = None
    return delete_chats.approved_deletes(no_page, str(path), tmp_path / "reg.json")


@pytest.mark.parametrize("empty", [None, 0, 0.0, False, "", [], {}])
def test_an_empty_approval_is_no_chat(tmp_path: Path, empty: object, capsys: pytest.CaptureFixture[str]) -> None:
    assert approve(tmp_path, {"approved": empty}) == (0, 0)
    assert approve(tmp_path, empty) == (0, 0)
    assert capsys.readouterr().out == 2 * (f"\n[approved] 0 chat(s) approved by Mike ({tmp_path / 'approved.json'})\n"
                                           "[approved] done: 0 deleted, 0 failed/skipped\n")


@pytest.mark.parametrize(("content", "items"), [
    ({"approved": {"one": 1, "2": None}}, ["one", "2"]), ("ab", ["a", "b"]), ({"approved": "c"}, ["c"]),
    (["the “cat” chat"], ["the “cat” chat"]),  # ” ends in byte 0x9d, which Windows' own cp1252 can't read
    ([["a"], {"url": "x"}, 1.5, True, False, 0, {}, []],
     ["['a']", "{'url': 'x'}", "1.5", "True", "False", "0", "{}", "[]"])])
def test_what_is_no_list_of_chats_is_gone_through_as_it_is(tmp_path: Path, content: object, items: list[str],
                                                           capsys: pytest.CaptureFixture[str]) -> None:
    assert approve(tmp_path, content) == (0, len(items))
    head, *skipped, done = capsys.readouterr().out.strip().splitlines()
    assert head.startswith(f"[approved] {len(items)} chat(s) approved by Mike (")
    assert skipped == [f"  SKIP not a chat url/id: {item}" for item in items]
    assert done == f"[approved] done: 0 deleted, {len(items)} failed/skipped"


@pytest.mark.parametrize(("content", "kind"), [(5, "int"), (1.5, "float"), (True, "bool"), ({"approved": 5}, "int"),
                                               ({"approved": True}, "bool"), ({"approved": 0.5}, "float")])
def test_an_approval_with_no_length_raises(tmp_path: Path, content: object, kind: str,
                                           capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(TypeError) as raised:
        approve(tmp_path, content)
    assert str(raised.value) == f"object of type '{kind}' has no len()"
    assert capsys.readouterr().out == ""
