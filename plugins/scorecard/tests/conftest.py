"""Stand-ins for the scorecard's tests: a git repo with merged pull requests, a kitchen ledger, and no GitHub."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import score_sources  # noqa: E402


class StandIn:
    """A results folder and one repo, `shop`. merge() makes a real branch and merge, and what gh would say of it."""

    def __init__(self, base: Path) -> None:
        self.results, self.repo = base / "results", base / "shop"
        self.results.mkdir()
        self.kitchen = self.repo / ".claude" / "kitchen"
        self.kitchen.mkdir(parents=True)
        self.github: list[dict[str, Any]] = []
        self.settings: dict[str, Any] = {"since": "2026-12-01", "repos": [
            {"name": "shop", "folder": "../shop", "github": "someone/shop"}]}
        self.save_settings()
        self.git("init", "-q", "-b", "main")
        self.commit({"app.py": "one = 1\ntwo = 2\nthree = 3\n"}, "start")

    def save_settings(self) -> None:
        (self.results / "scorecard.json").write_text(json.dumps(self.settings), encoding="utf-8")

    def git(self, *args: str) -> str:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env |= {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CEILING_DIRECTORIES": str(self.repo.parent)}
        for who in ("AUTHOR", "COMMITTER"):
            env |= {f"GIT_{who}_NAME": "Test", f"GIT_{who}_EMAIL": "test@example.com"}
        return subprocess.run(["git", "-C", str(self.repo), *args], env=env, check=True, capture_output=True,
                              encoding="utf-8").stdout.strip()

    def commit(self, files: dict[str, str], message: str) -> None:
        for name, content in files.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8", newline="\n")
        self.git("add", "--", *files)
        self.git("commit", "-q", "-m", message)

    def merge(self, number: int, title: str, files: dict[str, str], *, branch: str = "", body: str = "",
              day: int = 0, author: str = "me") -> None:
        branch = branch or f"session/{number}"
        self.git("checkout", "-q", "-b", branch)
        self.commit(files, title)
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", f"Merge #{number}", branch)
        self.say_merged(number, title, branch=branch, body=body, day=day, author=author)

    def say_merged(self, number: int, title: str = "A change", *, branch: str = "", body: str = "", day: int = 0,
                   author: str = "me", base: str = "main") -> None:
        """What gh says of a merge, with the last commit as its merge: enough where no line is traced."""
        self.github.append({"number": number, "title": title, "body": body, "headRefName": branch or f"session/{number}",
                            "baseRefName": base,
                            "mergedAt": f"2026-12-{day or number:02d}T12:00:00Z", "author": {"login": author},
                            "mergeCommit": {"oid": self.git("rev-parse", "HEAD")}})

    def ledger(self, tickets: list[dict[str, Any]], *, name: str = "ledger.json", order: str = "o1-shop") -> None:
        full = [{"id": "T1", "title": "a ticket", "state": "merged", "branch": "", "pr": "", "after": [], "note": "",
                 "counts": {"cook_round": 1, "taster_fail": 0, "bot_round": 0}, "history": [], **t} for t in tickets]
        data = {"title": "Order", "order": f".claude/kitchen/orders/{order}.md", "started": "2026-12-01 08:00:00Z",
                "updated": "2026-12-20 08:00:00Z", "finished": "", "tickets": full}
        (self.kitchen / name).write_text(json.dumps(data), encoding="utf-8")

    def rows(self, kind: str) -> list[dict[str, Any]]:
        path = self.results / "verdicts.jsonl"
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        return [r for r in map(json.loads, lines) if r["type"] == kind]


@pytest.fixture
def shop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> StandIn:
    stand_in = StandIn(tmp_path)

    def fake_gh(*args: str) -> str:
        assert args[:4] == ("pr", "list", "--repo", "someone/shop") and "merged:>=2026-12-01" in args, args
        return json.dumps(stand_in.github)

    monkeypatch.setattr(score_sources, "gh", fake_gh)
    return stand_in


@pytest.fixture
def run(capsys: pytest.CaptureFixture[str]) -> Callable[..., tuple[int, str, str]]:
    """The command as a person runs it: its exit code, output and errors."""
    import scorecard

    def call(*args: str | Path | int) -> tuple[int, str, str]:
        code = scorecard.main([str(a) for a in args])
        out = capsys.readouterr()
        return code, out.out, out.err
    return call
