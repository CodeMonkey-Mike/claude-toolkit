# error_line.py — how the scripts here say an error in one line (roadmap D6, order T18). Each place that prints or
# notes an error calls first_line, and keeps its own wording and its own cut ([:80] and the like).

from __future__ import annotations


def first_line(error: BaseException) -> str:
    """The first line of the error's message, or the name of its class when it has no message."""
    lines = str(error).splitlines()
    return lines[0] if lines else type(error).__name__
