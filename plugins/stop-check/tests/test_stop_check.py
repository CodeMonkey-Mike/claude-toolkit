"""Tests for stop_check.py: the hook runs as Claude Code runs it (JSON on stdin), and every path is seen to block once.

Run:  python -m pytest plugins/stop-check/tests -q
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parents[1]
HOOK = PLUGIN / "scripts" / "stop_check.py"
sys.path.insert(0, str(PLUGIN / "scripts"))
import stop_check as sc  # noqa: E402

# A check that fails when any file it is given contains the word "bad", and names the file.
FAIL_ON_BAD = ["python", "-c", "import sys\nbad=[f for f in sys.argv[1:] if 'bad' in open(f).read()]\n"
               "print('found bad in', *bad)\nsys.exit(1 if bad else 0)", "{files}"]


def run_hook(mode: str, data: dict[str, object], state: Path) -> subprocess.CompletedProcess[str]:
    env = {**__import__("os").environ, "STOP_CHECK_STATE_DIR": str(state)}
    return subprocess.run([sys.executable, str(HOOK), mode], input=json.dumps(data), capture_output=True, text=True,
                          encoding="utf-8", env=env, timeout=120)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A git repo with a rules file whose one check runs on Python files."""
    root = tmp_path / "repo"
    (root / ".claude").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    rules = {"checks": [{"name": "no bad", "files": ["**/*.py"], "exclude": ["skip/**"], "run": FAIL_ON_BAD}]}
    (root / ".claude" / "stop-check.json").write_text(json.dumps(rules), encoding="utf-8")
    return root


@pytest.fixture
def state(tmp_path: Path) -> Path:
    return tmp_path / "state"


def edit(path: Path, text: str, state: Path, agent: str | None = None, session: str = "s1") -> None:
    """Write the file, then tell the hook, as Claude Code does after an Edit or a Write."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    data: dict[str, object] = {"session_id": session, "hook_event_name": "PostToolUse", "tool_name": "Write",
                               "tool_input": {"file_path": str(path), "content": text}}
    if agent:
        data["agent_id"] = agent
    assert run_hook("record", data, state).returncode == 0


def stop(state: Path, agent: str | None = None, active: bool = False, session: str = "s1"
         ) -> subprocess.CompletedProcess[str]:
    data: dict[str, object] = {"session_id": session, "hook_event_name": "SubagentStop" if agent else "Stop",
                               "stop_hook_active": active}
    if agent:
        data["agent_id"] = agent
    return run_hook("stop", data, state)


# ---------------------------------------------------------------- globs


@pytest.mark.parametrize("glob, path, expected", [
    ("**/*.py", "a.py", True),
    ("**/*.py", "x/y/a.py", True),
    ("*.py", "x/a.py", False),
    ("src/**/*.{ts,tsx}", "src/a/b.tsx", True),
    ("src/**/*.{ts,tsx}", "src/b.ts", True),
    ("src/**/*.{ts,tsx}", "lib/b.ts", False),
    ("src/*.py", "src/a.py", True),
    ("src/*.py", "src/x/a.py", False),
])
def test_glob(glob: str, path: str, expected: bool) -> None:
    assert sc.matches(path, [glob]) is expected


# ---------------------------------------------------------------- the main session


def test_no_edits_passes_without_running_anything(repo: Path, state: Path) -> None:
    r = stop(state)
    assert r.returncode == 0 and r.stderr == ""


def test_clean_edit_passes_and_clears_the_list(repo: Path, state: Path) -> None:
    edit(repo / "a.py", "x = 1\n", state)
    assert stop(state).returncode == 0
    assert not list(state.glob("*.txt"))


def test_failing_check_blocks_and_names_the_file(repo: Path, state: Path) -> None:
    edit(repo / "pkg" / "a.py", "bad = 1\n", state)
    r = stop(state)
    assert r.returncode == 2
    assert "STOP CHECK: 1 check(s) failed" in r.stderr
    assert "== no bad" in r.stderr and "pkg/a.py" in r.stderr


def test_fixed_file_passes_on_the_next_try(repo: Path, state: Path) -> None:
    edit(repo / "a.py", "bad = 1\n", state)
    assert stop(state).returncode == 2
    (repo / "a.py").write_text("good = 1\n", encoding="utf-8")  # fixed, even by a Bash command the hook never saw
    assert stop(state, active=True).returncode == 0


def test_only_matching_files_are_checked(repo: Path, state: Path) -> None:
    edit(repo / "notes.md", "bad\n", state)  # not a .py file
    edit(repo / "skip" / "a.py", "bad\n", state)  # excluded
    assert stop(state).returncode == 0


def test_gives_up_after_max_blocks_and_warns_the_person(repo: Path, state: Path) -> None:
    edit(repo / "a.py", "bad\n", state)
    assert stop(state).returncode == 2
    assert stop(state, active=True).returncode == 2
    assert stop(state, active=True).returncode == 2
    r = stop(state, active=True)  # the fourth try in a row
    assert r.returncode == 0
    assert "still failed after 3 tries" in json.loads(r.stdout)["systemMessage"]
    assert stop(state).returncode == 2  # the next turn checks the same file again


def test_a_fresh_stop_resets_the_count(repo: Path, state: Path) -> None:
    edit(repo / "a.py", "bad\n", state)
    assert stop(state).returncode == 2
    assert stop(state, active=True).returncode == 2
    assert stop(state).returncode == 2  # a new turn, not a retry
    assert stop(state, active=True).returncode == 2
    assert stop(state, active=True).returncode == 2


def test_max_blocks_comes_from_the_rules_file(repo: Path, state: Path) -> None:
    rules = json.loads((repo / ".claude" / "stop-check.json").read_text(encoding="utf-8"))
    rules["max_blocks"] = 1
    (repo / ".claude" / "stop-check.json").write_text(json.dumps(rules), encoding="utf-8")
    edit(repo / "a.py", "bad\n", state)
    assert stop(state).returncode == 2
    assert stop(state, active=True).returncode == 0


# ---------------------------------------------------------------- agents kept apart


def test_a_cooks_edits_are_checked_at_its_own_stop_only(repo: Path, state: Path) -> None:
    edit(repo / "cook.py", "bad\n", state, agent="cook1")
    assert stop(state).returncode == 0  # the main session didn't edit it
    assert stop(state, agent="cook2").returncode == 0  # nor did another cook
    r = stop(state, agent="cook1")
    assert r.returncode == 2 and "cook.py" in r.stderr


def test_sessions_are_kept_apart(repo: Path, state: Path) -> None:
    edit(repo / "a.py", "bad\n", state, session="other")
    assert stop(state, session="s1").returncode == 0


# ---------------------------------------------------------------- what can't be checked


def test_deleted_and_outside_git_files_are_skipped(repo: Path, state: Path, tmp_path: Path) -> None:
    edit(repo / "gone.py", "bad\n", state)
    (repo / "gone.py").unlink()
    edit(tmp_path / "nogit" / "a.py", "bad\n", state)
    assert stop(state).returncode == 0


def test_repo_without_rules_is_skipped(tmp_path: Path, state: Path) -> None:
    root = tmp_path / "plain"
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    edit(root / "a.py", "bad\n", state)
    assert stop(state).returncode == 0


def test_broken_rules_file_blocks(repo: Path, state: Path) -> None:
    (repo / ".claude" / "stop-check.json").write_text("{not json", encoding="utf-8")
    edit(repo / "a.py", "x\n", state)
    r = stop(state)
    assert r.returncode == 2 and "can't be read" in r.stderr


def test_missing_program_fails_rather_than_passing(repo: Path, state: Path) -> None:
    rules = {"checks": [{"name": "ghost", "files": ["**/*.py"], "run": ["no-such-program-xyz", "{files}"]}]}
    (repo / ".claude" / "stop-check.json").write_text(json.dumps(rules), encoding="utf-8")
    edit(repo / "a.py", "x\n", state)
    r = stop(state)
    assert r.returncode == 2 and "isn't on PATH" in r.stderr


def test_command_without_files_runs_once_on_the_repo(repo: Path, state: Path) -> None:
    marker = "import pathlib, sys; sys.exit(1 if pathlib.Path('STOP').exists() else 0)"
    rules = {"checks": [{"name": "whole repo", "files": ["**/*.py"], "run": ["python", "-c", marker]}]}
    (repo / ".claude" / "stop-check.json").write_text(json.dumps(rules), encoding="utf-8")
    edit(repo / "a.py", "x\n", state)
    assert stop(state).returncode == 0
    (repo / "STOP").write_text("", encoding="utf-8")
    edit(repo / "a.py", "y\n", state)
    assert stop(state).returncode == 2


def test_timeout_fails(repo: Path, state: Path) -> None:
    rules = {"checks": [{"name": "slow", "files": ["**/*.py"], "timeout": 1,
                         "run": ["python", "-c", "import time; time.sleep(5)"]}]}
    (repo / ".claude" / "stop-check.json").write_text(json.dumps(rules), encoding="utf-8")
    edit(repo / "a.py", "x\n", state)
    r = stop(state)
    assert r.returncode == 2 and "longer than 1 s" in r.stderr


def test_two_failing_checks_are_both_reported_in_order(repo: Path, state: Path) -> None:
    rules = {"checks": [{"name": "first", "files": ["**/*.py"], "run": FAIL_ON_BAD},
                        {"name": "second", "files": ["**/*.py"], "run": FAIL_ON_BAD}]}
    (repo / ".claude" / "stop-check.json").write_text(json.dumps(rules), encoding="utf-8")
    edit(repo / "a.py", "bad\n", state)
    r = stop(state)
    assert r.returncode == 2 and "STOP CHECK: 2 check(s) failed" in r.stderr
    assert r.stderr.index("== first") < r.stderr.index("== second")


@pytest.mark.parametrize("where", ["rules", "check"])
def test_a_timeout_that_isnt_a_number_fails_the_hook_not_the_agent(repo: Path, state: Path, where: str) -> None:
    check: dict[str, object] = {"name": "no bad", "files": ["**/*.py"], "run": FAIL_ON_BAD}
    rules: dict[str, object] = {"checks": [check]}
    (rules if where == "rules" else check)["timeout"] = "soon"
    (repo / ".claude" / "stop-check.json").write_text(json.dumps(rules), encoding="utf-8")
    edit(repo / "a.py", "bad\n", state)
    r = stop(state)
    assert r.returncode == 0 and "the hook itself failed (ValueError" in r.stderr


def test_broken_input_never_breaks_the_session(state: Path) -> None:
    env_state = {"STOP_CHECK_STATE_DIR": str(state)}
    p = subprocess.run([sys.executable, str(HOOK), "stop"], input="{oops", capture_output=True, text=True,
                       env={**__import__("os").environ, **env_state}, timeout=60)
    assert p.returncode == 0 and "the hook itself failed" in p.stderr


def test_record_ignores_a_tool_without_a_file(state: Path) -> None:
    assert run_hook("record", {"session_id": "s1", "tool_input": {"command": "ls"}}, state).returncode == 0
    assert not state.exists() or not list(state.glob("*.txt"))


# ---------------------------------------------------------------- run_check, called directly

# Adds a line to runs.log, in the folder it runs in, with the files it was given; fails when one of them contains
# "bad", and names it. It writes no newline, so the output of two failed runs shows how they were joined.
LOGGED = ["python", "-c", "import sys\nfiles = sys.argv[1:]\nopen('runs.log', 'a').write(' '.join(files) + '\\n')\n"
          "bad = [f for f in files if 'bad' in open(f).read()]\nsys.stdout.write('bad: ' + ' '.join(bad))\n"
          "sys.exit(1 if bad else 0)"]


def runs(root: Path) -> list[str]:
    return (root / "runs.log").read_text(encoding="utf-8").splitlines()


class FakeRun:
    """Stands in for subprocess.run: gives back the next of `results`, raising it if it is an error, and keeps each
    call's command and keyword arguments."""

    def __init__(self, results: list[subprocess.CompletedProcess[str] | Exception]) -> None:
        self.results = results
        self.calls: list[tuple[list[str], dict[str, object]]] = []

    def __call__(self, argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        self.calls.append((argv, kwargs))
        result = self.results[len(self.calls) - 1]
        if isinstance(result, Exception):
            raise result
        return result


@pytest.mark.parametrize("check, name", [
    ({"name": "empty"}, "empty"),
    ({"name": "empty", "run": []}, "empty"),
    ({}, ""),  # no name either: the name is the command, and there is none
])
def test_a_check_with_no_run_command_fails(tmp_path: Path, check: dict[str, object], name: str) -> None:
    assert sc.run_check(tmp_path, check, ["a.py"], 60) == sc.Failure(
        name, tmp_path, "", 'the check has no "run" command in .claude/stop-check.json.')


def test_a_check_without_a_name_is_named_by_its_command(tmp_path: Path) -> None:
    f = sc.run_check(tmp_path, {"run": ["no-such-program-xyz", "--flag", "{files}"]}, ["a.py"], 60)
    assert f == sc.Failure("no-such-program-xyz --flag {files}", tmp_path, "no-such-program-xyz --flag {files}",
                           "couldn't start `no-such-program-xyz`: it isn't on PATH. This check didn't run, so it "
                           "hasn't passed. Install it, or tell the person.")


def test_the_name_joins_the_command_as_written(tmp_path: Path) -> None:
    """The command's items are made text, but a check without a name is named by joining them as written, so an item
    that isn't text breaks the hook itself (main prints that and lets the agent stop)."""
    f = sc.run_check(tmp_path, {"name": "n", "run": ["no-such-program-xyz", 7]}, ["a.py"], 60)
    assert f is not None and f.command == "no-such-program-xyz 7"
    with pytest.raises(TypeError):
        sc.run_check(tmp_path, {"run": ["no-such-program-xyz", 7]}, ["a.py"], 60)


def test_every_batch_runs_and_the_failed_outputs_are_joined(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sc, "CHUNK", 2)
    files = {"a.py": "bad", "b.py": "ok", "c.py": "ok", "d.py": "ok", "e.py": "ok", "f.py": "bad", "g.py": "ok"}
    for rel, text in files.items():
        (tmp_path / rel).write_text(text, encoding="utf-8")
    f = sc.run_check(tmp_path, {"name": "logged", "run": [*LOGGED, "{files}"]}, list(files), 60)
    assert runs(tmp_path) == ["a.py b.py", "c.py d.py", "e.py f.py", "g.py"]  # a failed batch doesn't stop the rest
    assert f is not None
    assert f.output == "bad: a.py\nbad: f.py"  # the failed batches only, one after the other
    assert f.command == " ".join([*LOGGED, "g.py"])  # the last batch's, which passed, with "python" as written


def test_a_command_without_files_runs_once_and_is_given_none(tmp_path: Path, monkeypatch: pytest.MonkeyPatch
                                                             ) -> None:
    monkeypatch.setattr(sc, "CHUNK", 1)
    for rel in ("a.py", "b.py"):
        (tmp_path / rel).write_text("bad", encoding="utf-8")
    assert sc.run_check(tmp_path, {"name": "once", "run": LOGGED}, ["a.py", "b.py"], 60) is None
    assert runs(tmp_path) == [""]


def test_a_failure_with_no_output_says_so(tmp_path: Path) -> None:
    f = sc.run_check(tmp_path, {"name": "quiet", "run": ["python", "-c", "raise SystemExit(3)"]}, ["a.py"], 60)
    assert f is not None and f.output == "(no output)"


def test_only_the_end_of_a_long_output_goes_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sc, "OUTPUT_TAIL", 5)
    script = "import sys; sys.stdout.write('0123456789'); sys.exit(1)"
    f = sc.run_check(tmp_path, {"name": "long", "run": ["python", "-c", script]}, ["a.py"], 60)
    assert f is not None and f.output == "[...]\n56789"


def test_a_program_that_cant_start_fails_at_that_batch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def found(_program: str) -> str:
        return str(tmp_path / "gone.exe")  # on PATH when looked up, gone when run

    monkeypatch.setattr(sc.shutil, "which", found)
    monkeypatch.setattr(sc, "CHUNK", 1)
    f = sc.run_check(tmp_path, {"name": "gone", "run": ["gone", "{files}"]}, ["a.py", "b.py"], 60)
    assert f is not None
    assert f.command == "gone a.py"  # the batch that couldn't start, not the last one
    assert f.output.startswith("couldn't start it: ")


def test_a_timeout_stops_at_that_batch_and_drops_the_output_so_far(tmp_path: Path,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    def found(_program: str) -> str:
        return "/bin/lint-found"

    fake = FakeRun([subprocess.CompletedProcess(["lint"], 1, "a.py failed", ""), subprocess.TimeoutExpired("lint", 7)])
    monkeypatch.setattr(sc.shutil, "which", found)
    monkeypatch.setattr(sc.subprocess, "run", fake)
    monkeypatch.setattr(sc, "CHUNK", 1)
    f = sc.run_check(tmp_path, {"name": "slow", "run": ["lint", "--strict", "{files}"]}, ["a.py", "b.py", "c.py"], 7)
    assert f == sc.Failure("slow", tmp_path, "lint --strict b.py",
                           "it ran longer than 7 s and was stopped, so it hasn't passed.")
    assert [argv for argv, _ in fake.calls] == [["/bin/lint-found", "--strict", "a.py"],
                                                ["/bin/lint-found", "--strict", "b.py"]]  # c.py's batch never ran
    assert fake.calls[0][1] == {"cwd": tmp_path, "capture_output": True, "text": True, "encoding": "utf-8",
                                "errors": "replace", "timeout": 7, "stdin": subprocess.DEVNULL}


@pytest.mark.parametrize("stdout, stderr, output", [
    ("out ", "err", "out err"),  # stdout first
    (None, "err", "err"),
    ("out", None, "out"),
])
def test_the_output_is_stdout_then_stderr(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stdout: str | None,
                                          stderr: str | None, output: str) -> None:
    monkeypatch.setattr(sc.subprocess, "run", FakeRun([subprocess.CompletedProcess(["python"], 1, stdout, stderr)]))
    f = sc.run_check(tmp_path, {"name": "streams", "run": ["python", "-c", "pass"]}, ["a.py"], 60)
    assert f is not None and f.output == output


# ---------------------------------------------------------------- check_repo, called directly


def write_rules(root: Path, rules: dict[str, object]) -> None:
    (root / ".claude").mkdir(parents=True, exist_ok=True)
    (root / ".claude" / "stop-check.json").write_text(json.dumps(rules), encoding="utf-8")


@pytest.mark.parametrize("repo_wide, timeout_s", [({}, 180), ({"timeout": 9}, 9)])
def test_each_check_runs_in_order_on_its_own_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                   repo_wide: dict[str, object], timeout_s: int) -> None:
    write_rules(tmp_path, {**repo_wide, "checks": [
        "not a check",
        {"name": "no files", "run": ["x"]},
        {"name": "markdown", "files": ["**/*.md"], "run": ["x"]},
        {"name": "py", "files": ["**/*.py"], "exclude": ["skip/**"], "run": ["x"]},
        {"name": "passes", "files": ["**/*.py"], "run": ["x"]},
        {"name": "all excluded", "files": ["skip/**"], "exclude": ["**"], "run": ["x"]},
        {"name": "own timeout", "files": ["*.py", "*.txt"], "timeout": 3, "run": ["x"]},
    ]})
    calls: list[tuple[object, list[str], int]] = []

    def run_check(root: Path, check: dict[str, object], files: list[str], seconds: int) -> sc.Failure | None:
        calls.append((check["name"], files, seconds))
        return None if check["name"] == "passes" else sc.Failure(str(check["name"]), root, "x", "failed")

    monkeypatch.setattr(sc, "run_check", run_check)
    failures = sc.check_repo(tmp_path, ["a.py", "skip/b.py", "notes.txt"])
    assert calls == [("py", ["a.py"], timeout_s), ("passes", ["a.py", "skip/b.py"], timeout_s),
                     ("own timeout", ["a.py", "notes.txt"], 3)]
    assert [f.name for f in failures] == ["py", "own timeout"]


def test_a_repo_without_rules_has_nothing_to_check(tmp_path: Path) -> None:
    assert sc.check_repo(tmp_path, ["a.py"]) == []


def test_rules_without_a_checks_list_are_one_failure(tmp_path: Path) -> None:
    write_rules(tmp_path, {"check": []})
    assert sc.check_repo(tmp_path, ["a.py"]) == [sc.Failure(
        "stop-check rules", tmp_path, "", '.claude/stop-check.json can\'t be read (it needs a "checks" list). '
        "Fix the file.")]


def test_rules_that_cant_be_read_are_one_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def unreadable(_root: Path) -> None:
        raise OSError("denied")

    monkeypatch.setattr(sc, "load_config", unreadable)
    assert sc.check_repo(tmp_path, ["a.py"]) == [sc.Failure(
        "stop-check rules", tmp_path, "", ".claude/stop-check.json can't be read (denied). Fix the file.")]


# ---------------------------------------------------------------- input and rules of the wrong shape, word for word

BROKE = "stop-check: the hook itself failed ({}); nothing was checked.\n"
NOT_INT = "TypeError: int() argument must be a string, a bytes-like object or a real number, not "
PY_FILES: dict[str, object] = {"name": "n", "files": ["*.py"], "run": ["no-such-program-xyz"]}
PASSES: dict[str, object] = {**PY_FILES, "run": ["python", "-c", "pass"]}
SLEEPS: dict[str, object] = {**PY_FILES, "run": ["python", "-c", "import time; time.sleep(30)"]}


@pytest.mark.parametrize("raw, stderr", [
    ("", ""), (" \n", ""), ("{}", ""), ('{"tool_input": ["a.py"], "stop_hook_active": "yes"}', ""),
    ('{"tool_input": {"file_path": "", "notebook_path": null}, "session_id": null}', ""),
    ("[]", BROKE.format("AttributeError: 'list' object has no attribute 'get'")),
    ("null", BROKE.format("AttributeError: 'NoneType' object has no attribute 'get'")),
    ("{oops", BROKE.format("JSONDecodeError: Expecting property name enclosed in double quotes: line 1 column 2 (char 1)")),
])
def test_unusable_input_leaves_no_state(state: Path, monkeypatch: pytest.MonkeyPatch, raw: str, stderr: str) -> None:
    monkeypatch.setenv("STOP_CHECK_STATE_DIR", str(state))
    for mode in ("record", "stop"):
        r = subprocess.run([sys.executable, str(HOOK), mode], input=raw, capture_output=True, text=True, timeout=60)
        assert (r.returncode, r.stdout, r.stderr) == (0, "", stderr)
    assert not state.exists()


@pytest.mark.parametrize("data, name, line", [
    ({"tool_input": {"file_path": "a.py"}}, "nosession__main.txt", "a.py\n"),
    ({"tool_input": {"notebook_path": "a.ipynb"}, "session_id": 5, "agent_id": ["x"]}, "5____x__.txt", "a.ipynb\n"),
    ({"tool_input": {"file_path": 7, "notebook_path": "b"}, "session_id": "s/1", "agent_id": 0}, "s_1__main.txt", "7\n"),
])
def test_record_makes_text_of_what_it_is_given(state: Path, data: dict[str, object], name: str, line: str) -> None:
    r = run_hook("record", data, state)
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")
    assert {f.name: f.read_text(encoding="utf-8") for f in state.iterdir()} == {name: line}


def test_stop_hook_active_counts_by_its_truth(repo: Path, state: Path) -> None:
    edit(repo / "a.py", "bad\n", state)
    tries = [run_hook("stop", {"session_id": "s1", "stop_hook_active": v}, state) for v in (1, "no", None, [0], "x", True)]
    assert [r.returncode for r in tries] == [2, 2, 2, 2, 2, 0]  # null starts the count again; the fourth from it is let go


@pytest.mark.parametrize("rules, code, stderr", [
    ("", 2, "can't be read (Expecting value: line 1 column 1 (char 0)). Fix the file."),
    ([], 2, 'can\'t be read (it needs a "checks" list). Fix the file.'),
    ({"checks": {}}, 2, 'can\'t be read (it needs a "checks" list). Fix the file.'),
    ({"checks": ["stray", None, 5, {}, {**PY_FILES, "files": None}]}, 0, ""),
    ({"checks": [{**PY_FILES, "files": 5}]}, 0, BROKE.format("TypeError: 'int' object is not iterable")),
    ({"checks": [{**PY_FILES, "files": "*"}]}, 2, "couldn't start `no-such-program-xyz`"),  # a glob per letter
    ({"checks": [{**PY_FILES, "files": [5, "*.py"], "exclude": [None]}]}, 2, "couldn't start `no-such-program-xyz`"),
    ({"checks": [{**PY_FILES, "exclude": True}]}, 0, BROKE.format("TypeError: 'bool' object is not iterable")),
    ({"checks": [{**PY_FILES, "run": 5}]}, 0, BROKE.format("TypeError: 'int' object is not iterable")),
    ({"checks": [{**PY_FILES, "run": 5, "name": ""}]}, 0, BROKE.format("TypeError: can only join an iterable")),
    ({"checks": [{**PY_FILES, "run": "\u00a7z", "name": None}]}, 2, "== \u00a7 z (in repo)\n$ \u00a7 z\n"),
    ({"checks": [{**PY_FILES, "timeout": [5]}]}, 0, BROKE.format(NOT_INT + "'list'")),
    ({"checks": [{**PY_FILES, "timeout": "5.5"}]}, 0,
     BROKE.format("ValueError: invalid literal for int() with base 10: '5.5'")),
    ({"checks": [], "timeout": {"s": 5}}, 0, BROKE.format(NOT_INT + "'dict'")),
    ({"checks": [{**SLEEPS, "timeout": "0"}], "timeout": 60}, 2, "it ran longer than 0 s"),  # a number as text is read
    ({"checks": [SLEEPS], "timeout": 0.9}, 2, "it ran longer than 0 s"),  # cut to a whole number
    ({"checks": [{**PASSES, "timeout": None}], "timeout": 0}, 0, ""),  # 0 is no timeout given: the default
    ({"checks": [PY_FILES], "max_blocks": [1]}, 0, BROKE.format(NOT_INT + "'list'")),
    ({"checks": [PY_FILES], "max_blocks": "0"}, 0, ""),  # the first block is one too many
])
def test_rules_of_the_wrong_type(repo: Path, state: Path, rules: object, code: int, stderr: str) -> None:
    text = json.dumps(rules, ensure_ascii=False) if rules != "" else ""  # "\u00a7" is written as UTF-8, not as an escape
    (repo / ".claude" / "stop-check.json").write_text(text, encoding="utf-8")
    edit(repo / "a.py", "x\n", state)
    r = stop(state)
    assert r.returncode == code and (stderr in r.stderr if code else r.stderr == stderr)
