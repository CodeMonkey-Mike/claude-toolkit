"""The file-placement tests' fixtures: the rules file (the frozen copy of social-media's, every rule
enforced) and the small, clean stand-in repo each test plants its files in. How the tests work:
test_check_file_placement.py's docstring."""

from __future__ import annotations

from pathlib import Path
from types import ModuleType
from typing import Iterator

import pytest

from file_placement_testkit import git, load_check, put, write_rules


@pytest.fixture
def rules(tmp_path: Path) -> Path:
    p = tmp_path / "rules.json"               # outside the stand-in, so the rules file's own text isn't scanned
    write_rules(p)
    return p


@pytest.fixture
def repo(tmp_path: Path, rules: Path) -> Path:
    """A small, clean stand-in for social-media."""
    r = tmp_path / "social-media"
    r.mkdir()
    git(r, "init", "-q")
    put(r, ".gitignore", "*.log\n__pycache__/\nschedule-tweets/tmp/\nx-reply-guy/tmp/\n")
    put(r, "video-creation/.gitignore", "cache/*\n!cache/README.md\n")
    put(r, "CLAUDE.md", "Run `python scripts/zz_tool.py` for the thing.\n")
    put(r, "scripts/zz_tool.py", "import zz_helper\n")
    put(r, "scripts/zz_helper.py", "X = 1\n")
    put(r, "repurpose/README.md", "# repurpose\n")
    put(r, "repurpose/scripts/zz_writer.py", "print('the playbook runs me')\n")
    put(r, "playbooks/repurpose.md", "Step 1: `python repurpose/scripts/zz_writer.py`.\n")
    put(r, "x-reply-guy/requirements.txt", "playwright\n")
    put(r, "schedule-tweets/index.html", "<html></html>\n")
    put(r, "persona/persona.json", "{}\n")
    put(r, "video-creation/SKILL.md", "# video\n")
    put(r, "video-creation/cache/README.md", "the shared tool cache\n")
    git(r, "add", "-A")
    git(r, "commit", "-qm", "clean")
    return r


@pytest.fixture
def stand_in() -> tuple[str, ...]:
    """What the stand-in repo tracks, in git's order (added 2026-12-21, roadmap D3: the traces of the orphan and pointer
    rules list the files they read)."""
    return (".gitignore", "CLAUDE.md", "persona/persona.json", "playbooks/repurpose.md", "repurpose/README.md",
            "repurpose/scripts/zz_writer.py", "schedule-tweets/index.html", "scripts/zz_helper.py",
            "scripts/zz_tool.py", "video-creation/.gitignore", "video-creation/SKILL.md",
            "video-creation/cache/README.md", "x-reply-guy/requirements.txt")


@pytest.fixture
def check() -> Iterator[ModuleType]:
    """The check as a module (added 2026-12-20, roadmap D3). Its load_rules writes a rules file's fix messages into the
    one FIX every load shares, so they are put back after each test."""
    module = load_check()
    saved = dict(module.FIX)
    yield module
    module.FIX.clear()
    module.FIX.update(saved)
