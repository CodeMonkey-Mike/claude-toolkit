"""error_line.first_line, the one way the scripts here say an error in one line (roadmap D6, order T18): the first line
of its message, whatever that line is, and the name of its class only when it has no message at all."""
from __future__ import annotations

import pytest

from error_line import first_line


class Refused(Exception):
    pass


@pytest.mark.parametrize(("error", "line"), [
    (RuntimeError("Target closed\nCall log:\n  - waiting"), "Target closed"), (ValueError("two\r\nlines"), "two"),
    (OSError("disk full"), "disk full"), (Refused("no\n"), "no"), (RuntimeError("  spaced  \nout"), "  spaced  "),
    (KeyError("id"), "'id'"), (RuntimeError("one", "two"), "('one', 'two')"),
    (RuntimeError("\nafter an empty line"), ""), (RuntimeError("\n"), ""), (RuntimeError(" "), " "),
])
def test_an_error_with_a_message_gives_its_first_line(error: Exception, line: str) -> None:
    assert first_line(error) == line == str(error).splitlines()[0]  # what each place said before there was a helper


@pytest.mark.parametrize(("error", "name"), [
    (RuntimeError(), "RuntimeError"), (RuntimeError(""), "RuntimeError"), (TimeoutError(), "TimeoutError"),
    (Refused(), "Refused"), (AssertionError(), "AssertionError"),
])
def test_an_error_without_a_message_gives_the_name_of_its_class(error: Exception, name: str) -> None:
    assert first_line(error) == name
