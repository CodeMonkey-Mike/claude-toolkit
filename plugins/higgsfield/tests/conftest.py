"""The higgsfield-voice tests' shared fakes. Nothing here starts a browser, runs the higgsfield CLI or touches the
network: a fake page records every call made on it, a fake connect() yields that page, and a stub stands in for each
function a script imports from _cdp or verify_tts.

The scripts import _cdp and verify_tts by bare name, as they do when run from their own folder, so the skill's folder
goes on sys.path here, before pytest imports a test file.
"""
from __future__ import annotations

import sys
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "higgsfield-voice"))

Call = tuple[Any, ...]


class FakeKeyboard:
    """page.keyboard: each press and type goes into the page's calls."""

    def __init__(self, calls: list[Call]) -> None:
        self.calls = calls

    def press(self, key: str) -> None:
        self.calls.append(("press", key))

    def type(self, text: str, delay: float | None = None) -> None:
        self.calls.append(("type", text, delay))


class FakeMouse:
    """page.mouse: each click goes into the page's calls."""

    def __init__(self, calls: list[Call]) -> None:
        self.calls = calls

    def click(self, x: float, y: float) -> None:
        self.calls.append(("mouse.click", x, y))


class FakeElement:
    """What page.query_selector(selector) found: its click goes into the page's calls, named by that selector."""

    def __init__(self, calls: list[Call], selector: str) -> None:
        self.calls = calls
        self.selector = selector

    def click(self) -> None:
        self.calls.append(("click", self.selector))


class FakePage:
    """A Playwright page that records every call made on it, in order, in `calls`.

    - evaluate(js, *arg) answers from `answers[js]`: a list used in order, whose last answer repeats. A script the
      test gave no answers for raises KeyError, so the test fails.
    - query_selector(selector) finds an element when the selector is in `elements`, else None.
    - wait_for_timeout(ms) returns at once, then runs `after_wait[n]` on the n-th wait (1 = the first), as a page
      event (a network response) would while the script waits.
    """

    def __init__(self) -> None:
        self.calls: list[Call] = []
        self.answers: dict[str, list[Any]] = {}
        self.elements: set[str] = set()
        self.after_wait: dict[int, Callable[[], object]] = {}
        self.waits = 0
        self.keyboard = FakeKeyboard(self.calls)
        self.mouse = FakeMouse(self.calls)

    def evaluate(self, js: str, *arg: Any) -> Any:
        self.calls.append(("evaluate", js, *arg))
        queue = self.answers[js]
        return queue.pop(0) if len(queue) > 1 else queue[0]

    def query_selector(self, selector: str) -> FakeElement | None:
        self.calls.append(("query_selector", selector))
        return FakeElement(self.calls, selector) if selector in self.elements else None

    def wait_for_timeout(self, ms: float) -> None:
        self.calls.append(("wait", ms))
        self.waits += 1
        event = self.after_wait.get(self.waits)
        if event:
            event()


class FakeConnection:
    """Stands in for _cdp.connect: yields (None, None, page), and logs "enter" and "exit" in `events`, so a test sees
    whether the script attached at all, and that it let go on the way out (an exit inside the block included)."""

    def __init__(self, page: FakePage) -> None:
        self.page = page
        self.events: list[str] = []

    @contextmanager
    def __call__(self) -> Generator[tuple[None, None, FakePage]]:
        self.events.append("enter")
        try:
            yield None, None, self.page
        finally:
            self.events.append("exit")


class Stub:
    """Stands in for a function: records each call's (args, kwargs) in `calls`, runs `effect` with the same arguments
    when there is one, then answers from `answers` in order (the last answer repeats)."""

    def __init__(self, *answers: Any) -> None:
        self.calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
        self.answers = list(answers)
        self.effect: Callable[..., object] | None = None

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        self.calls.append((args, kwargs))
        if self.effect:
            self.effect(*args, **kwargs)
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]


class PrintedLines:
    """Stands in for sys.stdout: keeps each line printed, with the text the file `watched` held as it was printed
    (None: no file yet), so a test sees whether a line came before or after a write of that file."""

    def __init__(self, watched: Path) -> None:
        self.watched = watched
        self.lines: list[tuple[str, str | None]] = []
        self.part = ""

    def write(self, text: str) -> int:
        *ended, self.part = (self.part + text).split("\n")
        for line in ended:
            self.lines.append((line, self.watched.read_text(encoding="utf-8") if self.watched.exists() else None))
        return len(text)

    def flush(self) -> None:
        """Nothing is held back: each line is kept as it ends."""


@pytest.fixture
def page() -> FakePage:
    """A fresh fake page: no answers, no elements."""
    return FakePage()


@pytest.fixture
def connection(page: FakePage) -> FakeConnection:
    """A fake connect() that yields the test's `page`."""
    return FakeConnection(page)


@pytest.fixture
def stub() -> type[Stub]:
    """Make a stub: stub(answer, ...)."""
    return Stub


@pytest.fixture
def logged(page: FakePage) -> Callable[[str], Callable[..., None]]:
    """Make a stub's effect that logs (name,) in the test's page calls, so each call of that stub takes its place
    among them: stub.effect = logged("click_generate")."""

    def effect_for(name: str) -> Callable[..., None]:
        def log(*_: Any, **__: Any) -> None:
            page.calls.append((name,))
        return log

    return effect_for


@pytest.fixture
def printed(monkeypatch: pytest.MonkeyPatch) -> Callable[[Path], PrintedLines]:
    """Send stdout to a PrintedLines for the rest of the test: lines = printed(the file to watch)."""

    def watch(watched: Path) -> PrintedLines:
        lines = PrintedLines(watched)
        monkeypatch.setattr(sys, "stdout", lines)
        return lines

    return watch
