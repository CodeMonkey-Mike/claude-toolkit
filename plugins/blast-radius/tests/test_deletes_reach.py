"""Tests for what a delete reaches (scripts/path_match.py), through the hook's decision: `/` and `/*`, every alternative
of a `{a,b}` glob, and, for a glob with `**/`, what the deleted folder holds on disk, looked for within a bound. Each
has harmless twins that must pass. The folders are in pytest's temp folder; a command is only text here, never run.

Run:  python -m pytest -q -p no:cacheprovider plugins/blast-radius/tests
"""
from __future__ import annotations

import importlib
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
br = importlib.import_module("blast_radius")
pm = importlib.import_module("path_match")

ROOT = "C:/work/repo"  # not on disk
PEM = "**/keys/*.pem"


def rule(*globs: str, excepts: Sequence[str] = (), on: str = "write") -> dict[str, Any]:
    return {"name": "r", "size": "deny", "why": "No.", "paths": list(globs), "except": list(excepts), "on": on}


def refused(command: str, *rules: dict[str, Any], root: str | Path = ROOT, tool: str = "Bash",
            others: Sequence[Path] = ()) -> bool:
    """Is the command refused in a repo at `root`? `others`: the repo's other checkouts."""
    data = {"tool_name": tool, "tool_input": {"command": command}, "cwd": str(root)}
    a = br.decide(data, {"rules": list(rules)}, str(root), [str(o) for o in others])
    assert a.warnings == []
    return a.decision == "deny"


def files(root: Path, *names: str) -> Path:
    for name in names:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("x", encoding="utf-8")
    return root


def link(at: Path, to: Path) -> None:
    """A junction on Windows, where a symbolic link needs a right that not every account has; else a symbolic link."""
    if sys.platform == "win32":
        import _winapi
        _winapi.CreateJunction(str(to), str(at))
    else:
        at.symlink_to(to, target_is_directory=True)


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every folder the hook reads on disk, in order."""
    seen: list[str] = []
    scandir = os.scandir

    def counted(folder: str) -> Any:
        seen.append(folder)
        return scandir(folder)

    monkeypatch.setattr(os, "scandir", counted)
    return seen


class Clock:
    """Stands in for the clock the looking goes by: each reading is `step` seconds after the one before."""

    def __init__(self, step: float) -> None:
        self.now, self.step = 0.0, step

    def __call__(self) -> float:
        self.now += self.step
        return self.now


# ---------------------------------------------------------------- the root above every drive


@pytest.mark.parametrize("glob", ["secrets/**", "D:/vault/**"])
@pytest.mark.parametrize("tool, command", [
    ("Bash", "rm -rf /"),
    ("Bash", "rm -rf /*"),
    ("Bash", "rm -rf -- /"),
    ("Bash", "rm -rf --no-preserve-root /"),
    ("Bash", "rm -rf docs /"),
    ("Bash", "rm -rf /*/"),
    ("Bash", "mv / old"),
    ("PowerShell", "Remove-Item / -Recurse -Force"),
    ("PowerShell", "Remove-Item \\ -Recurse"),
    ("PowerShell", "Remove-Item -Path \\* -Recurse"),
])
def test_a_delete_of_the_root_reaches_every_drive(tool: str, command: str, glob: str) -> None:
    assert refused(command, rule(glob), tool=tool)


@pytest.mark.parametrize("command", [
    "ls /", "ls /*", "echo /", "cat /dev/null", "echo x > /dev/null", "cp a.txt /", "rm -rf /tmp/x", "rm -rf /tmp",
    "rm -rf /tmp/*", "rm -rf /t*", "rm -f /*.log", "rm -rf /e", "rm -rf ./build", "rm -rf ./*.log",
    "rm -rf /c*",  # Git Bash's own /cmd: its root doesn't list the drives
])
def test_the_root_named_and_not_deleted_or_a_folder_in_it_is_allowed(command: str) -> None:
    assert not refused(command, rule("secrets/**", "D:/vault/**", on="any"))


# ---------------------------------------------------------------- every alternative of {a,b}


@pytest.mark.parametrize("command, glob", [
    ("rm -rf src", "{src,app}/secret/**"),
    ("rm -rf app", "{src,app}/secret/**"),
    ("rm -rf app/", "{src,app}/secret/**"),
    ("mv app old", "{src,app}/secret/**"),
    ("rm -rf ap*", "{src,app}/secret/**"),
    ("rm a*/secret/x", "{src,app}/secret/*"),
    ("rm -rf one", "{one,two,three}/secret/**"),
    ("rm -rf two", "{one,two,three}/secret/**"),
    ("rm -rf three", "{one,two,three}/secret/**"),
    ("rm -rf a/x", "{a,b}/{x,y}/secret/**"),
    ("rm -rf a/y", "{a,b}/{x,y}/secret/**"),
    ("rm -rf b/x", "{a,b}/{x,y}/secret/**"),
    ("rm -rf b/y", "{a,b}/{x,y}/secret/**"),
    ("rm -rf b", "{a,b}/{x,y}/secret/**"),
    ("rm -rf lib/new", "lib/{old/one,new/two}/*.ts"),
    ("rm -rf /d/vault", "D:/{safe,vault}/inner/**"),
])
def test_a_delete_reaches_every_alternative_of_a_glob(command: str, glob: str) -> None:
    assert refused(command, rule(glob))


@pytest.mark.parametrize("command, glob", [
    ("rm -rf appx", "{src,app}/secret/**"),
    ("rm -rf sr", "{src,app}/secret/**"),
    ("rm -rf app/public", "{src,app}/secret/**"),
    ("rm -rf secret", "{src,app}/secret/**"),
    ("rm -rf x", "{a,b}/{x,y}/secret/**"),
    ("rm -rf a/z", "{a,b}/{x,y}/secret/**"),
    ("rm -rf z*", "{src,app}/secret/**"),
    ("ls app", "{src,app}/secret/**"),
    ("touch app", "{src,app}/secret/**"),
    ("sed -i s/a/b/ a*/secret/x", "{src,app}/secret/x"),  # not a delete: the first alternative only, as before
])
def test_a_folder_beside_every_alternative_is_allowed(command: str, glob: str) -> None:
    assert not refused(command, rule(glob, on="any"))


def test_a_glob_with_too_many_alternatives_is_read_in_part() -> None:
    """Ten groups of two are 1024 paths: the first ones count, the last one isn't reached."""
    glob = "/".join(["{a,b}"] * 10) + "/secret/**"
    assert refused("rm -rf " + "/".join("a" * 10), rule(glob))
    assert not refused("rm -rf " + "/".join("b" * 10), rule(glob))


# ---------------------------------------------------------------- **/: what the folder holds on disk


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return files(tmp_path / "repo", "deep/keys/a.pem", "deep/keys/readme.md", "deep/notes.txt", "app/.env",
                 "a/x/y/b.txt", "a/z/c.txt", "docs/guide/intro.md", "docs/keys/readme.md", "keys-old/a.pem",
                 "build/out.js", "sample/.env.example", "mixed/.env.example", "mixed/sub/.env.local", "Web/Keys/B.PEM")


@pytest.mark.parametrize("tool, command, glob", [
    ("Bash", "rm -rf deep/keys", PEM),
    ("Bash", "rm -rf deep", PEM),
    ("Bash", "rm -rf ./deep/", PEM),
    ("Bash", "rm -rf docs deep", PEM),
    ("Bash", "mv deep old", PEM),
    ("Bash", "rm -rf web", PEM),
    ("PowerShell", "Remove-Item -Recurse .\\deep", PEM),
    ("Bash", "rm -rf app", "**/.env"),
    ("Bash", "rm -rf a/x", "a/**/b.txt"),
    ("Bash", "rm -rf A/X", "A/**/b.txt"),
    ("Bash", "rm -rf a/x", "{z,a}/**/{c,b}.txt"),
    ("Bash", "rm -rf deep", "**/keys"),  # the glob names the folder itself
])
def test_a_delete_of_a_folder_that_holds_a_path_the_glob_names(repo: Path, tool: str, command: str,
                                                               glob: str) -> None:
    assert refused(command, rule(glob), root=repo, tool=tool)


def test_the_folder_is_looked_through_wherever_the_rule_reaches(repo: Path, tmp_path: Path) -> None:
    """In another checkout, and under an absolute glob; but outside every checkout a relative glob names nothing."""
    beside = files(tmp_path / "beside", "far/keys/a.pem")
    loose = files(tmp_path / "loose", "far/keys/a.pem")
    assert refused(f"rm -rf '{beside / 'far'}'", rule(PEM), root=repo, others=[beside])
    assert refused(f"rm -rf '{loose / 'far'}'", rule(f"{tmp_path}/**/keys/*.pem"), root=repo)
    assert not refused(f"rm -rf '{loose / 'far'}'", rule(PEM), root=repo)


@pytest.mark.parametrize("command", [
    "rm -rf docs", "rm -rf docs/keys", "rm -rf keys-old", "rm -rf build", "rm -rf ./build", "rm -rf a",
    "rm -rf nowhere", "rm -rf deep/nowhere",
    "rm deep/notes.txt", "rm deep/keys/readme.md",
    "ls deep", "cat deep/notes.txt", "cp -r deep/keys out", "touch deep", "mkdir -p deep",
])
def test_a_folder_that_holds_nothing_the_glob_names_is_allowed(repo: Path, command: str) -> None:
    assert not refused(command, rule(PEM, "**/.env", on="any"), root=repo)


def test_a_path_an_except_glob_names_doesnt_count(repo: Path) -> None:
    env = rule("**/.env.*", excepts=["**/.env.example"])
    assert not refused("rm -rf sample", env, root=repo)
    assert refused("rm -rf sample", rule("**/.env.*"), root=repo)
    assert refused("rm -rf mixed", env, root=repo)  # it holds an .env.local as well


# ---------------------------------------------------------------- the bound


def test_the_looking_stops_when_its_time_is_up(tmp_path: Path, reads: list[str],
                                               monkeypatch: pytest.MonkeyPatch) -> None:
    files(tmp_path, "deep/1/2/3/4/5/6/7/8/9/keys/a.pem")
    monkeypatch.setattr(pm, "perf_counter", Clock(0.0), raising=False)
    assert refused("rm -rf deep", rule(PEM), root=tmp_path)
    assert len(reads) == 11  # deep, 1 to 9, keys
    reads.clear()
    monkeypatch.setattr(pm, "perf_counter", Clock(0.05), raising=False)
    assert not refused("rm -rf deep", rule(PEM), root=tmp_path)  # what it was before the hook looked on disk
    assert 1 <= len(reads) <= 4


def test_the_time_is_up_inside_one_big_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    files(tmp_path, *(f"big/{n:03}.txt" for n in range(100)))
    clock = Clock(0.01)
    monkeypatch.setattr(pm, "perf_counter", clock, raising=False)
    assert not refused("rm -rf big", rule(PEM), root=tmp_path)
    assert 0.2 <= clock.now < 0.25


def test_the_time_is_up_among_empty_folders(tmp_path: Path, reads: list[str],
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    for n in range(15):
        (tmp_path / "big" / str(n)).mkdir(parents=True)
    monkeypatch.setattr(pm, "perf_counter", Clock(0.01), raising=False)
    assert not refused("rm -rf big", rule(PEM), root=tmp_path)
    assert 2 <= len(reads) <= 5  # listing `big` takes 15 of the 20 readings that make 0.2 s


def test_every_rule_and_path_of_one_call_share_the_time(tmp_path: Path, reads: list[str],
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    files(tmp_path, *(f"f{n}/{sub}/x.txt" for n in range(5) for sub in "abcdefgh"), "last/keys/a.pem")
    monkeypatch.setattr(pm, "perf_counter", Clock(0.02), raising=False)
    rules = [rule(PEM), rule("**/.env"), rule("**/secret/**")]
    assert not refused("rm -rf f0 f1 f2 f3 f4 last", *rules, root=tmp_path)
    first = list(reads)
    assert 1 <= len(first) <= 10  # 0.2 s are ten readings of this clock; three rules on six folders are 141 reads
    assert refused("rm -rf last", *rules, root=tmp_path)  # the next call has its own time


def test_a_drives_root_is_never_looked_through(monkeypatch: pytest.MonkeyPatch) -> None:
    looked: list[str] = []

    def nothing(folder: str) -> Any:
        looked.append(folder)
        raise PermissionError(folder)

    monkeypatch.setattr(os, "scandir", nothing)
    rules = [rule(PEM), rule("C:/**/keys/*.pem"), rule("D:/vault/**/*.pem")]
    for path in ("/", "/*", "/c", "C:/", "/d", "D:/", "D:\\\\", "E:/", "/e/"):
        refused(f"rm -rf {path}", *rules)
        refused(f"Remove-Item -Recurse {path}", *rules, tool="PowerShell")
    assert looked == []
    refused("rm -rf keep", *rules)  # a folder in the repo is looked through, so the list above can fill
    assert looked == ["c:/work/repo/keep"] * 2  # once for each rule that reaches it


def test_it_looks_only_when_that_can_change_the_answer(repo: Path, reads: list[str]) -> None:
    assert refused("rm -rf .", rule(PEM), root=repo)  # the names alone tell
    assert not refused("rm -rf docs", rule("a/**/b.txt", "src/**", "*/keys/*.pem"), root=repo)
    assert not refused(f"rm -rf '{repo.parent}/loose'", rule(PEM), root=repo)  # outside every checkout
    assert not refused("ls deep; touch deep; cp -r deep out", rule(PEM, on="any"), root=repo)
    assert reads == []


def test_a_link_is_not_followed(repo: Path, tmp_path: Path, reads: list[str]) -> None:
    vault = files(tmp_path / "vault", "keys/a.pem")
    link(repo / "docs" / "vault", vault)
    link(repo / "docs" / "again", repo / "docs")
    link(repo / "shortcut", vault)
    assert not refused("rm -rf docs", rule(PEM), root=repo)
    assert len(reads) == 3  # docs, guide and keys, each once
    assert not refused("rm -rf shortcut", rule(PEM), root=repo)  # deleting a link leaves what it leads to
    assert len(reads) == 3
