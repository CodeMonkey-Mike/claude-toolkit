"""Pins chatgpt-open-lint.main (roadmap D3, order T16, ticket T8d), which social-media's cleanup runs by path and shows:
which files it reads, which lines it flags, what it prints and what it returns. It scans stand-in projects in the test's
temp folder. The `disk` fixture also logs each look at the disk, in order, and gives the folder's files in an order of
its own. The openers are put together here from pieces, so that the lint doesn't flag this file."""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
LINT = SCRIPTS / "chatgpt-open-lint.py"
SITE = "https://chatgpt.com/"
GOTO = f'page.goto("{SITE}")'
LAUNCH = "launch_persistent_context" + '("C:/chrome/chatgpt-profile")'
OK = "  ok — no chatgpt.com / chatgpt-profile opener outside the pool\n"


def loaded() -> Any:
    """The script as a module: its name has hyphens, so it is loaded by path."""
    spec = importlib.util.spec_from_file_location("chatgpt_open_lint", LINT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


lint = loaded()


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    root.mkdir()
    return root


def put(root: Path, rel: str, text: str = GOTO) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def scan(monkeypatch: pytest.MonkeyPatch, *argv: object) -> object:
    monkeypatch.setattr(sys, "argv", ["chatgpt-open-lint.py", *map(str, argv)])
    return lint.main()


def warned(*lines: str) -> str:
    return (f"  WARN {len(lines)} opener(s) outside the pool (must use chat_pool.launch_profile or "
            "chat_pool.probe_session; delete or archive one-off probes):\n") + "".join(f"    {line}\n" for line in lines)


Flags = Callable[..., list[str]]


@pytest.fixture
def flags(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], project: Path) -> Flags:
    """Runs the lint on the project, with and without --strict: the files it flags, sorted, one per flagged line."""
    def run(*argv: object) -> list[str]:
        code = scan(monkeypatch, "--root", project, *argv)
        out = capsys.readouterr().out
        assert code == 0
        assert scan(monkeypatch, "--root", project, *argv, "--strict") == (0 if out == OK else 1)
        assert capsys.readouterr() == (out, "")
        return [] if out == OK else sorted(line.strip().split(":", 1)[0] for line in out.splitlines()[1:])
    return run


@pytest.mark.parametrize(("strict", "code"), [([], 0), (["--strict"], 1)])
def test_each_opener_is_a_line_with_its_number_cut_to_110_characters(
        project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], strict: list[str],
        code: int) -> None:
    long = f"    {GOTO}  # " + "x" * 200
    put(project, "sub/probe.py", f"import x\n\t{GOTO}  \nnothing\n{long}\nctx = p.chromium.{LAUNCH}")
    assert scan(monkeypatch, "--root", project, *strict) == code
    cut = f"{GOTO}  # " + "x" * (110 - len(GOTO) - 4)
    assert capsys.readouterr() == (warned(f"sub/probe.py:2  {GOTO}", f"sub/probe.py:4  {cut}",
                                          f"sub/probe.py:5  ctx = p.chromium.{LAUNCH}"), "")


@pytest.mark.parametrize("strict", [[], ["--strict"]])
def test_a_clean_project_is_ok(project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
                               strict: list[str]) -> None:
    put(project, "a.py", "print('chatgpt.com')\n")
    assert scan(monkeypatch, "--root", project, *strict) == 0
    assert capsys.readouterr() == (OK, "")


@pytest.mark.parametrize(("text", "found"), [
    (GOTO, True), (f"await page.goto( '{SITE[:-1]}' )", True), ("await chromium.launchPersistentContext" + "(dir)", False),
    ("// chatgpt-profile\nawait chromium.launchPersistentContext" + "(dir)", True),
    (LAUNCH, True), (LAUNCH.replace("chatgpt-profile", "x-profile"), False),
    (f'page.goto("{SITE}c/abc")', False), (f'page.goto(url)  # "{SITE}"', False), ("", False)])
def test_what_an_opener_is(project: Path, flags: Flags, text: str, found: bool) -> None:
    put(project, "a.py", text)
    assert flags() == (["a.py"] if found else [])


def test_only_python_and_javascript_files_are_read(project: Path, flags: Flags) -> None:
    for name in ("a.py", "b.js", "c.mjs", "d.ts", "e.PY", "f.tsx", "g.txt", "h.md", "i.py.bak", ".py", "noext"):
        put(project, name)
    (project / "folder.py").mkdir()
    put(project, "folder.py/inside.js")
    assert flags() == ["a.py", "b.js", "c.mjs", "d.ts", "folder.py/inside.js"]


def test_skipped_folders_at_any_depth(project: Path, flags: Flags) -> None:
    for folder in ("node_modules", ".git", "archive", "_superseded", "out", "dist", "build", "Out", "outer"):
        put(project, f"{folder}/a.py")
        put(project, f"deep/{folder}/er/a.py")
    # On Windows, "Out" is the folder "out" again; elsewhere it is a folder of its own, and is read.
    capital = [] if (project / "OUT").exists() else ["Out/a.py", "deep/Out/er/a.py"]
    assert flags() == sorted([*capital, "deep/outer/er/a.py", "outer/a.py"])


def test_a_project_below_a_folder_with_a_skipped_name_is_never_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                     capsys: pytest.CaptureFixture[str]) -> None:
    """As it is: the whole path counts, not only the part below --root."""
    put(tmp_path / "build" / "project", "a.py")
    assert scan(monkeypatch, "--root", tmp_path / "build" / "project", "--strict") == 0
    assert capsys.readouterr() == (OK, "")


def test_allowed_files_are_named_from_the_root_with_either_slash(project: Path, flags: Flags) -> None:
    for name in ("a.py", "sub/a.py", "sub/b.py", "sub/deep/c.py"):
        put(project, name)
    assert flags("--allow", "a.py", "--allow", "sub\\deep\\c.py") == ["sub/a.py", "sub/b.py"]
    assert flags("--allow", "sub/a.py", "--allow", "./a.py", "--allow", "b.py") == ["a.py", "sub/b.py", "sub/deep/c.py"]


def test_the_pool_s_own_scripts_are_allowed_only_beside_the_lint(project: Path, flags: Flags,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (*lint.ALLOW, "other.py", "below/chat_pool.py"):
        put(project, f"scripts/{name}")
    put(project, "chat_pool.py")
    monkeypatch.setattr(lint, "HERE", (project / "scripts").resolve())
    assert flags() == ["chat_pool.py", "scripts/below/chat_pool.py", "scripts/other.py"]
    monkeypatch.setattr(lint, "ALLOW", {"other.py"})
    assert "scripts/other.py" not in flags() and "scripts/gen_images.py" in flags()


def test_the_plugin_s_own_scripts_pass(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    assert scan(monkeypatch, "--root", SCRIPTS, "--strict") == 0
    assert capsys.readouterr() == (OK, "")


def test_bytes_that_are_not_utf_8_are_read_all_the_same(project: Path, monkeypatch: pytest.MonkeyPatch,
                                                        capsys: pytest.CaptureFixture[str]) -> None:
    (project / "a.py").write_bytes(b"# \xff\xfe\n" + GOTO.encode() + b"  # \xe9\n")
    assert scan(monkeypatch, "--root", project) == 0
    assert capsys.readouterr().out == warned(f"a.py:2  {GOTO}  # �")


class Disk:
    """Each look at the disk, logged as (what, the path from the project), in order; read_text can be made to raise."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.events: list[tuple[str, str]] = []
        self.files: list[str] = []
        self.errors: dict[str, BaseException] = {}

    def log(self, what: str, path: Path) -> str:
        rel = Path(os.path.relpath(path, self.root)).as_posix()
        self.events.append((what, rel))
        return rel

    def rglob(self, path: Path, pattern: str) -> Iterator[Path]:
        self.log(f"rglob {pattern}", path)
        for name in self.files:
            yield path / name
        self.log("rglob ends", path)


@pytest.fixture
def disk(monkeypatch: pytest.MonkeyPatch, project: Path) -> Disk:
    made = Disk(project.resolve())
    is_file, resolve, read_text = Path.is_file, Path.resolve, Path.read_text

    def logged_is_file(path: Path) -> bool:
        made.log("is_file", path)
        return is_file(path)

    def logged_resolve(path: Path) -> Path:
        made.log("resolve", path)
        return resolve(path)

    def logged_read_text(path: Path, **how: str) -> str:
        rel = made.log(f"read_text {how}", path)
        if rel in made.errors:
            raise made.errors[rel]
        return read_text(path, encoding=how["encoding"], errors=how["errors"])

    def logged_rglob(path: Path, pattern: str) -> Iterator[Path]:
        return made.rglob(path, pattern)

    monkeypatch.setattr(Path, "rglob", logged_rglob)
    monkeypatch.setattr(Path, "is_file", logged_is_file)
    monkeypatch.setattr(Path, "resolve", logged_resolve)
    monkeypatch.setattr(Path, "read_text", logged_read_text)
    return made


READ = "read_text {'encoding': 'utf-8', 'errors': 'replace'}"


def test_each_file_is_looked_at_and_read_in_the_order_the_folder_gives(
        disk: Disk, project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    disk.files = ["z.py", "notes.txt", "out/x.py", "sub/ok.py", "gone.js", "denied.py", "a.ts"]
    for name in disk.files:
        if name != "gone.js":
            put(project, name)
    disk.errors["denied.py"] = PermissionError("denied")
    assert scan(monkeypatch, "--root", project, "--allow", "sub/ok.py", "--strict") == 1
    assert disk.events == [
        ("resolve", "."), ("rglob *", "."), ("is_file", "z.py"), ("resolve", "."), (READ, "z.py"),
        ("is_file", "out/x.py"), ("is_file", "sub/ok.py"), ("is_file", "gone.js"), ("is_file", "denied.py"),
        ("resolve", "."), (READ, "denied.py"), ("is_file", "a.ts"), ("resolve", "."), (READ, "a.ts"),
        ("rglob ends", ".")]
    assert capsys.readouterr() == (warned(f"z.py:1  {GOTO}", f"a.ts:1  {GOTO}"), "")


def test_a_ctrl_c_while_reading_is_not_a_file_to_skip(disk: Disk, project: Path, monkeypatch: pytest.MonkeyPatch,
                                                      capsys: pytest.CaptureFixture[str]) -> None:
    disk.files = ["a.py", "b.py"]
    put(project, "a.py")
    put(project, "b.py")
    disk.errors["b.py"] = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        scan(monkeypatch, "--root", project)
    assert disk.events[-1] == (READ, "b.py")
    assert capsys.readouterr() == ("", "")


def test_the_current_folder_is_the_default_and_a_missing_one_is_ok(project: Path, monkeypatch: pytest.MonkeyPatch,
                                                                    capsys: pytest.CaptureFixture[str]) -> None:
    put(project, "a.py")
    monkeypatch.chdir(project)
    assert scan(monkeypatch, "--strict") == 1
    assert capsys.readouterr().out == warned(f"a.py:1  {GOTO}")
    assert scan(monkeypatch, "--root", project / "none", "--strict") == 0
    assert capsys.readouterr().out == OK


HELP = """\
usage: chatgpt-open-lint.py [-h] [--root ROOT] [--allow ALLOW] [--strict]

Flag chatgpt.com / chatgpt-profile openers outside the chat pool.

options:
  -h, --help     show this help message and exit
  --root ROOT    the project folder to scan (default: .)
  --allow ALLOW  a file relative to --root that may open the profile
                 (repeatable)
  --strict       exit 1 when anything is flagged
"""


@pytest.mark.parametrize(("argv", "code", "out", "err"), [
    (["--root", "."], 0, warned(f"a.py:1  {GOTO}"), ""), (["--strict"], 1, warned(f"a.py:1  {GOTO}"), ""),
    (["--strict", "--allow", "a.py"], 0, OK, ""), (["--help"], 0, HELP, ""),
    (["--nope"], 2, "", HELP.split("\n\n")[0] + "\nchatgpt-open-lint.py: error: unrecognized arguments: --nope\n")])
def test_the_command_as_cleanup_runs_it(project: Path, argv: list[str], code: int, out: str, err: str) -> None:
    put(project, "a.py")
    done = subprocess.run([sys.executable, str(LINT), *argv], cwd=project, capture_output=True, text=True,
                          encoding="utf-8", timeout=60, env={**os.environ, "PYTHONUTF8": "1", "COLUMNS": "80"})
    assert (done.returncode, done.stdout, done.stderr) == (code, out, err)
