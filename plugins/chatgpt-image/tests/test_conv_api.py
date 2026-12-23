"""Pins what gen_images.api_new_image_url does (roadmap D3, order T16): which backend-API reads it asks the page for,
in what order and with what argument, what it prints, and what it returns. The page is a fake whose evaluate answers
by the JS string it is given; no browser starts."""
from __future__ import annotations

from typing import Any

import pytest

import gen_images

# The two JS strings the function sends, read off the module (private names: what it passes is what is pinned).
CONV_JS: str = getattr(gen_images, "_CONV_IMAGES_JS")
FILE_JS: str = getattr(gen_images, "_FILE_URL_JS")
CONV_URL = "https://chatgpt.com/c/abc-123?model=gpt-4o"
SEND = 1000.0
Call = tuple[tuple[object, ...], dict[str, object]]


class ApiPage:
    """A page whose evaluate answers the conversation read and the download-url read; an Exception answer raises."""

    def __init__(self, conversation: object = None, download: object = None) -> None:
        self.answers = {CONV_JS: conversation, FILE_JS: download}
        self.calls: list[Call] = []

    def evaluate(self, *args: object, **kwargs: object) -> object:
        self.calls.append((args, kwargs))
        answer = self.answers[str(args[0])]
        if isinstance(answer, Exception):
            raise answer
        return answer


def new_url(page: ApiPage, conv_url: str | None = CONV_URL, after_ts: float = SEND) -> str | None:
    fake: Any = page
    return gen_images.api_new_image_url(fake, conv_url, after_ts)


def image(image_id: str, t: object, **more: object) -> dict[str, object]:
    return {"id": image_id, "t": t, **more}


def read_conv(conv_id: str = "abc-123") -> Call:
    return ((CONV_JS, conv_id), {})


def read_file(file_id: str) -> Call:
    return ((FILE_JS, file_id), {})


@pytest.mark.parametrize("conv_url", [None, "", "https://chatgpt.com/", "https://chatgpt.com/g/project"])
def test_no_conversation_id_reads_nothing(conv_url: str | None, capsys: pytest.CaptureFixture[str]) -> None:
    page = ApiPage()
    assert new_url(page, conv_url) is None
    assert page.calls == []
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(("conv_url", "conv_id"), [
    ("https://chatgpt.com/c/abc-123", "abc-123"),
    ("https://chatgpt.com/c/abc-123/", "abc-123"),
    ("https://chatgpt.com/c/abc-123?model=x", "abc-123"),
    ("https://chatgpt.com/g/g-xyz/c/def-456", "def-456"),
])
def test_the_conversation_id_is_read_off_the_url(conv_url: str, conv_id: str) -> None:
    page = ApiPage(conversation={"images": []})
    assert new_url(page, conv_url) is None
    assert page.calls == [read_conv(conv_id)]


@pytest.mark.parametrize(("error", "shown"), [
    (RuntimeError("page closed\nCall log: ..."), "page closed"),
    (RuntimeError("x" * 100), "x" * 80),
])
def test_a_conversation_read_that_raises(error: Exception, shown: str, capsys: pytest.CaptureFixture[str]) -> None:
    page = ApiPage(conversation=error)
    assert new_url(page) is None
    assert page.calls == [read_conv()]
    assert capsys.readouterr().out == f"   api-capture: conversation read failed ({shown})\n"


@pytest.mark.parametrize(("answer", "shown"), [
    ({"error": "no token"}, "no token"),
    ({"error": "conversation HTTP 404", "images": [image("file_a", SEND)]}, "conversation HTTP 404"),
    (None, "None"),
    ([], "None"),
    (0, "None"),
])
def test_an_error_or_empty_answer(answer: object, shown: str, capsys: pytest.CaptureFixture[str]) -> None:
    page = ApiPage(conversation=answer)
    assert new_url(page) is None
    assert page.calls == [read_conv()]
    assert capsys.readouterr().out == f"   api-capture: {shown}\n"


def test_a_truthy_answer_that_is_not_a_dict_raises() -> None:
    # Today's behaviour, pinned so the move keeps it: `(r or {}).get(...)` on a non-dict raises. The JS always answers
    # an object, so it never happens live; reported, not fixed.
    with pytest.raises(AttributeError):
        new_url(ApiPage(conversation=["not", "a", "dict"]))


@pytest.mark.parametrize("answer", [{}, {"images": []}, {"images": [image("file_old", SEND - 5.01)]},
                                    {"images": [image("file_none", None), image("file_no_t", 0)]},
                                    {"images": [{"id": "file_missing_t"}]}])
def test_no_image_made_after_the_send(answer: object, capsys: pytest.CaptureFixture[str]) -> None:
    page = ApiPage(conversation=answer)
    assert new_url(page) is None
    assert page.calls == [read_conv()]
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(("images", "chosen"), [
    ([image("file_edge", SEND - 5)], "file_edge"),
    ([image("file_old", SEND - 60), image("file_new", SEND + 30), image("file_mid", SEND + 10)], "file_new"),
    ([image("file_first", SEND + 30), image("file_second", SEND + 30), image("file_before", SEND)], "file_second"),
])
def test_the_newest_image_since_the_send_is_read(images: list[dict[str, object]], chosen: str) -> None:
    page = ApiPage(conversation={"images": images}, download={"url": "https://files/x.png"})
    assert new_url(page) == "https://files/x.png"
    assert page.calls == [read_conv(), read_file(chosen)]


@pytest.mark.parametrize(("error", "shown"), [
    (RuntimeError("download blocked\nmore"), "download blocked"),
    (RuntimeError("y" * 90), "y" * 80),
])
def test_a_download_url_read_that_raises(error: Exception, shown: str, capsys: pytest.CaptureFixture[str]) -> None:
    page = ApiPage(conversation={"images": [image("file_a", SEND)]}, download=error)
    assert new_url(page) is None
    assert page.calls == [read_conv(), read_file("file_a")]
    assert capsys.readouterr().out == f"   api-capture: download-url failed ({shown})\n"


@pytest.mark.parametrize(("answer", "shown"), [
    ({"error": "download HTTP 403"}, "download HTTP 403"),
    ({"url": None, "name": None}, "None"),
    ({"url": ""}, "None"),
    (None, "None"),
    ([], "None"),
])
def test_an_answer_without_a_url(answer: object, shown: str, capsys: pytest.CaptureFixture[str]) -> None:
    page = ApiPage(conversation={"images": [image("file_a", SEND)]}, download=answer)
    assert new_url(page) is None
    assert capsys.readouterr().out == f"   api-capture: no download url ({shown})\n"


def test_a_truthy_download_answer_that_is_not_a_dict_raises() -> None:
    # As above: today's behaviour, pinned; never happens live.
    with pytest.raises(AttributeError):
        new_url(ApiPage(conversation={"images": [image("file_a", SEND)]}, download="https://files/x.png"))


def test_success_says_what_it_found(capsys: pytest.CaptureFixture[str]) -> None:
    images = [image("file_render", SEND + 40, size=2048000, w=1024, h=1536)]
    page = ApiPage(conversation={"images": images}, download={"url": "https://files/render.png", "name": "r.png"})
    assert new_url(page) == "https://files/render.png"
    assert page.calls == [read_conv(), read_file("file_render")]
    assert capsys.readouterr().out == ("   api-capture: render file_render (1024x1536, 2048000 bytes) "
                                       "found via the backend API\n")


def test_success_with_no_size_given(capsys: pytest.CaptureFixture[str]) -> None:
    page = ApiPage(conversation={"images": [image("file_bare", SEND)]}, download={"url": "u"})
    assert new_url(page) == "u"
    assert capsys.readouterr().out == "   api-capture: render file_bare (NonexNone, None bytes) found via the backend API\n"


# The tests below were added after the move (round 2 of T16-T7a): the split of api_new_image_url changed two answers
# the live JS never gives and no round-1 test held them, so they stayed green. They pin what origin/master does.

@pytest.mark.parametrize("images", [[{"t": SEND}], [image("file_old", SEND + 10), {"t": SEND + 20, "w": 1024}]])
def test_a_newest_record_without_an_id_is_a_failed_download_read(
        images: list[dict[str, object]], capsys: pytest.CaptureFixture[str]) -> None:
    # The record's "id" is the download read's argument, read inside its try: a KeyError there is a failed read.
    page = ApiPage(conversation={"images": images}, download={"url": "https://files/x.png"})
    assert new_url(page) is None
    assert page.calls == [read_conv()]
    assert capsys.readouterr().out == "   api-capture: download-url failed ('id')\n"


@pytest.mark.parametrize(("images", "kind"), [(None, "NoneType"), (0, "int"), (0.0, "float"), (False, "bool")])
def test_a_falsy_images_value_that_is_not_a_list_raises(
        images: object, kind: str, capsys: pytest.CaptureFixture[str]) -> None:
    # The answer's "images" is iterated as it is: a falsy value that can't be iterated raises, nothing is printed.
    page = ApiPage(conversation={"images": images}, download={"url": "https://files/x.png"})
    with pytest.raises(TypeError, match=f"^'{kind}' object is not iterable$"):
        new_url(page)
    assert page.calls == [read_conv()]
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("images", ["", {}])
def test_a_falsy_images_value_that_iterates_empty_is_no_image(
        images: object, capsys: pytest.CaptureFixture[str]) -> None:
    # What the fix of the two tests above must keep: an empty iterable is "no image yet", quietly.
    page = ApiPage(conversation={"images": images}, download={"url": "https://files/x.png"})
    assert new_url(page) is None
    assert page.calls == [read_conv()]
    assert capsys.readouterr().out == ""
