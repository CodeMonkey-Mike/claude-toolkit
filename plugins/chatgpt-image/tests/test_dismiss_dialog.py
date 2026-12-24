"""Pins what gen_images.dismiss_dialog does (roadmap D3, order T16): every call on the page, in order and with its
arguments, what it prints and what it returns. The page is a fake with a dialog that closes on one chosen move (an
Escape press, a click on one of its buttons, or a reload); no browser starts."""
from __future__ import annotations

import re
from typing import Any

import pytest

import gen_images

DIALOG = 'div[role="dialog"][data-state="open"], div[role="dialog"]'
BUTTON = 'div[role="dialog"] button'
PATTERNS = ("skip", "no thanks", "close", "dismiss", "done", "prefer")
FLAGS = re.IGNORECASE | re.UNICODE
SAID = "   modal dialog present -> dismissing\n"
Call = tuple[object, ...]


class Dialog:
    """What the page shows and every call it was given. `labels` are the dialog's buttons; it closes on the
    `closes_on_escape`-th Escape, on a click on the button labelled `closes_on_click`, or on a reload."""

    def __init__(self, open_: bool = True, labels: tuple[str, ...] = (), closes_on_escape: int = 0,
                 closes_on_click: str = "", closes_on_reload: bool = False) -> None:
        self.open, self.labels = open_, labels
        self.closes_on_escape, self.closes_on_click, self.closes_on_reload = (
            closes_on_escape, closes_on_click, closes_on_reload)
        self.escapes = 0
        self.raises: dict[str, Exception] = {}  # a call's name -> what it raises
        self.calls: list[Call] = []

    def record(self, *call: object) -> None:
        self.calls.append(call)
        if call[0] in self.raises:
            raise self.raises[str(call[0])]


class Button:
    def __init__(self, dialog: Dialog, selector: str, has_text: re.Pattern[str] | None) -> None:
        self.dialog, self.selector, self.has_text = dialog, selector, has_text

    @property
    def first(self) -> Button:
        self.dialog.record("first")
        return self

    def matching(self) -> list[str]:
        if self.selector == DIALOG:
            return ["dialog"] if self.dialog.open else []
        found = self.has_text
        return [label for label in self.dialog.labels if found is None or found.search(label)]

    def count(self) -> int:
        self.dialog.record("count")
        return len(self.matching())

    def click(self, **kwargs: object) -> None:
        self.dialog.record("click", kwargs)
        if self.matching()[0] == self.dialog.closes_on_click:
            self.dialog.open = False


class Keyboard:
    def __init__(self, dialog: Dialog) -> None:
        self.dialog = dialog

    def press(self, key: str) -> None:
        self.dialog.record("press", key)
        if key == "Escape":
            self.dialog.escapes += 1
            self.dialog.open = self.dialog.open and self.dialog.escapes != self.dialog.closes_on_escape


class Page:
    def __init__(self, dialog: Dialog) -> None:
        self.dialog = dialog
        self.keyboard = Keyboard(dialog)

    def locator(self, selector: str, has_text: re.Pattern[str] | None = None) -> Button:
        if has_text is None:
            self.dialog.record("locator", selector)
        else:
            self.dialog.record("locator", selector, has_text.pattern, has_text.flags)
        return Button(self.dialog, selector, has_text)

    def wait_for_timeout(self, ms: int) -> None:
        self.dialog.record("wait", ms)

    def reload(self) -> None:
        self.dialog.record("reload")
        self.dialog.open = self.dialog.open and not self.dialog.closes_on_reload

    def wait_for_load_state(self, state: str) -> None:
        self.dialog.record("load_state", state)


def dismiss(dialog: Dialog) -> bool:
    page: Any = Page(dialog)
    return gen_images.dismiss_dialog(page)


def is_open() -> list[Call]:
    return [("locator", DIALOG), ("count",)]


def escapes(n: int) -> list[Call]:
    return [c for _ in range(n) for c in [("press", "Escape"), ("wait", 700), *is_open()]]


def named(pattern: str, clicked: bool = False) -> list[Call]:
    """One of the six named buttons: looked for, and if it is there, clicked, waited on and the dialog looked at."""
    looked: list[Call] = [("locator", BUTTON, pattern, FLAGS), ("first",), ("count",)]
    return looked + ([("click", {"timeout": 4000}), ("wait", 700), *is_open()] if clicked else [])


def all_named(clicked: tuple[str, ...] = ()) -> list[Call]:
    return [c for p in PATTERNS for c in named(p, p in clicked)]


def first_button(clicked: bool) -> list[Call]:
    looked: list[Call] = [("locator", BUTTON), ("first",), ("count",)]
    return looked + ([("click", {"timeout": 4000}), ("wait", 700)] if clicked else [])


RELOAD = [("reload",), ("load_state", "domcontentloaded"), ("wait", 3000)]


def test_no_dialog_is_one_look(capsys: pytest.CaptureFixture[str]) -> None:
    dialog = Dialog(open_=False)
    assert dismiss(dialog) is False
    assert dialog.calls == is_open()
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("n", [1, 2, 3])
def test_closed_by_an_escape(n: int, capsys: pytest.CaptureFixture[str]) -> None:
    dialog = Dialog(labels=("Skip",), closes_on_escape=n)
    assert dismiss(dialog) is True
    assert dialog.calls == is_open() + escapes(n)
    assert capsys.readouterr().out == SAID


@pytest.mark.parametrize(("label", "pattern"), [("Skip", "skip"), ("No thanks", "no thanks"), ("CLOSE", "close"),
                                                ("Dismiss", "dismiss"), ("Done", "done"),
                                                ("I prefer this response", "prefer")])
def test_closed_by_a_named_button(label: str, pattern: str) -> None:
    dialog = Dialog(labels=(label,), closes_on_click=label)
    assert dismiss(dialog) is True
    tried = PATTERNS[:PATTERNS.index(pattern)]
    assert dialog.calls == is_open() + escapes(3) + [c for p in tried for c in named(p)] + named(pattern, True)


def test_each_named_button_is_tried_in_order_until_one_closes_it() -> None:
    dialog = Dialog(labels=("Close", "Skip", "Done", "Prefer A"), closes_on_click="Done")
    assert dismiss(dialog) is True
    assert dialog.calls == (is_open() + escapes(3) + named("skip", True) + named("no thanks") + named("close", True)
                            + named("dismiss") + named("done", True))


def test_then_the_first_button(capsys: pytest.CaptureFixture[str]) -> None:
    dialog = Dialog(labels=("Got it", "Later"), closes_on_click="Got it")
    assert dismiss(dialog) is True
    assert dialog.calls == is_open() + escapes(3) + all_named() + first_button(True) + is_open() + is_open()
    assert capsys.readouterr().out == SAID


@pytest.mark.parametrize("labels", [(), ("Keep",)])
def test_then_a_reload(labels: tuple[str, ...]) -> None:
    dialog = Dialog(labels=labels, closes_on_reload=True)
    assert dismiss(dialog) is True
    assert dialog.calls == (is_open() + escapes(3) + all_named() + first_button(bool(labels)) + is_open() + RELOAD
                            + is_open())


def test_a_dialog_that_never_closes() -> None:
    dialog = Dialog(labels=("Keep", "Skip"))
    assert dismiss(dialog) is False
    assert dialog.calls == (is_open() + escapes(3) + all_named(("skip",)) + first_button(True) + is_open() + RELOAD
                            + is_open())


def test_a_click_that_raises_is_ignored() -> None:
    dialog = Dialog(labels=("Skip",), closes_on_reload=True)
    dialog.raises["click"] = RuntimeError("element is not visible")
    assert dismiss(dialog) is True
    assert dialog.calls == (is_open() + escapes(3) + all_named(("skip",)) + first_button(True) + is_open() + RELOAD
                            + is_open())


@pytest.mark.parametrize(("raising", "skipped"), [("reload", [("load_state", "domcontentloaded")]),
                                                  ("load_state", [])])
def test_a_reload_that_raises_is_ignored(raising: str, skipped: list[Call]) -> None:
    dialog = Dialog()
    dialog.raises[raising] = RuntimeError("navigation failed")
    assert dismiss(dialog) is False
    reload = [c for c in RELOAD if c not in skipped]
    assert dialog.calls == is_open() + escapes(3) + all_named() + first_button(False) + is_open() + reload + is_open()


@pytest.mark.parametrize(("raising", "calls"), [
    ("press", is_open() + [("press", "Escape")]),
    ("wait", is_open() + [("press", "Escape"), ("wait", 700)]),
    ("first", is_open() + escapes(3) + [("locator", BUTTON, "skip", FLAGS), ("first",)]),
])
def test_any_other_error_gives_false(raising: str, calls: list[Call], capsys: pytest.CaptureFixture[str]) -> None:
    dialog = Dialog(labels=("Skip",))
    dialog.raises[raising] = RuntimeError("target closed")
    assert dismiss(dialog) is False
    assert dialog.calls == calls
    assert capsys.readouterr().out == SAID


def test_an_error_on_the_first_look_gives_false(capsys: pytest.CaptureFixture[str]) -> None:
    dialog = Dialog()
    dialog.raises["count"] = RuntimeError("target closed")
    assert dismiss(dialog) is False
    assert dialog.calls == is_open()
    assert capsys.readouterr().out == ""
