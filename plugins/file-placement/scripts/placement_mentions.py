"""Script names in a text: each literal name with its folders (script_mentions, for the dead-pointer rule), and which
of the known names a text mentions (mentioned, for the orphan-script rule at commit time). Moved out of
check_file_placement.py unchanged (roadmap D3, order T16)."""

from __future__ import annotations

import re
from typing import Iterator

from placement_constants import TOKEN


def script_mentions(text: str, ext_hit: re.Pattern[str], whole: re.Pattern[str]) -> Iterator[tuple[int, str]]:
    """Each literal script name in the text, as (offset, name). Found from the extension backwards (a pattern tried at
    every character costs seconds over the repo): the run of path characters before ".py" is the name with its
    folders, and it counts only if the whole run is one (a drive, folders, then a name of two characters at least
    that starts with a letter, digit or _; <name>.template.sh counts). Not inside a placeholder (<batch>_x.py,
    {name}.py, *.py), and not the start of a longer name (.pyc, gen.cmd.txt)."""
    for m in ext_hit.finditer(text):
        i = m.start()
        while i > 0 and (text[i - 1].isalnum() or text[i - 1] in "_.\\/:-"):
            i -= 1
        if i > 0 and text[i - 1] in "<>{}*$%~@":
            continue
        name = text[i:m.end()]
        if whole.match(name):
            yield i, name


def mentioned(text: str, stems: set[str]) -> set[str]:
    """Which of these script names (stems, lower case) the text names: as a word, or, for a dotted name, anywhere."""
    low = text.lower()
    return (set(TOKEN.findall(low)) & stems) | {s for s in stems if "." in s and s in low}
