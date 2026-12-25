"""Tests for harness_check.py and the PostToolUse hook: every check is seen to FAIL once, not only to pass.

Run:  python -m pytest plugins/harness-check/tests -q
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import TypedDict

import pytest

PLUGIN = Path(__file__).resolve().parents[1]
CHECK = PLUGIN / "scripts" / "harness_check.py"
HOOK = PLUGIN / "hooks" / "scripts" / "on_edit.py"
sys.path.insert(0, str(PLUGIN / "scripts"))
import harness_check as hc  # noqa: E402


def agent(desc_block: str, body: str = "You are a test agent.\n") -> str:
    return f"---\nname: t\n{desc_block}tools: Read\n---\n{body}"


@pytest.fixture(autouse=True)
def fake_home(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty home folder for every test and every child process it starts, so none reads this machine's
    ~/.claude/projects. Set in the environment, because a child takes its home from there: `Path.home()` reads
    USERPROFILE on Windows and HOME elsewhere (Git Bash sets HOME too), so both."""
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    return home


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A folder that is its own project root (it holds the limits file), with one good agent and a small CLAUDE.md."""
    (tmp_path / ".claude" / "agents" / "sub").mkdir(parents=True)
    (tmp_path / ".claude" / "harness-check.json").write_text("{}", encoding="utf-8")
    (tmp_path / ".claude" / "agents" / "good.md").write_text(agent("description: Writes X. Use for Y.\n"), encoding="utf-8")
    (tmp_path / "CLAUDE.md").write_text("# Project\n\nShort.\n", encoding="utf-8")
    return tmp_path


def run_cli(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(CHECK), *args], cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


class ToolInput(TypedDict):
    file_path: str


class ToolCall(TypedDict):
    tool_name: str
    tool_input: ToolInput


def run_hook(event: ToolCall | str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    raw = event if isinstance(event, str) else json.dumps(event)
    return subprocess.run([sys.executable, str(HOOK)], input=raw, cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


# ---- reading a description -------------------------------------------------------------------------------------

@pytest.mark.parametrize("block, expected", [
    ("description: Plain one line.\n", "Plain one line."),
    ("description: >\n  Folded over\n  two lines.\n", "Folded over two lines."),
    ("description: |\n  Literal\n  block.\n", "Literal block."),
    ("description: >-\n  Folded, stripped.\n", "Folded, stripped."),
    ('description: "Quoted: with a colon."\n', "Quoted: with a colon."),
])
def test_description_styles(tmp_path: Path, block: str, expected: str):
    f = tmp_path / "a.md"
    f.write_text(agent(block), encoding="utf-8")
    assert hc.description_of(f) == expected


def test_description_crlf_and_last_key(tmp_path: Path):
    f = tmp_path / "a.md"
    f.write_bytes(b"---\r\nname: t\r\ndescription: >\r\n  Last key,\r\n  CRLF file.\r\n---\r\nBody\r\n")
    assert hc.description_of(f) == "Last key, CRLF file."


def test_no_frontmatter_or_no_description(tmp_path: Path):
    a = tmp_path / "a.md"
    a.write_text("just text\n", encoding="utf-8")
    b = tmp_path / "b.md"
    b.write_text("---\nname: t\ntools: Read\n---\nBody mentions description: here\n", encoding="utf-8")
    assert hc.description_of(a) is None and hc.description_of(b) is None


# ---- the three checks ------------------------------------------------------------------------------------------

def test_clean_project_passes(project: Path):
    r = run_cli("--root", str(project))
    assert r.returncode == 0 and "HARNESS-CHECK PASS 2 file(s)" in r.stdout


def test_long_description_fails_and_names_the_fix(project: Path):
    (project / ".claude" / "agents" / "sub" / "long.md").write_text(agent("description: " + "x" * 201 + "\n"), encoding="utf-8")
    r = run_cli("--root", str(project))
    assert r.returncode == 1
    assert "description is 201 characters, the limit is 200" in r.stdout
    assert "move the rest into the agent's body" in r.stdout and "HARNESS-CHECK FAIL" in r.stdout


def test_exactly_at_the_limit_passes(project: Path):
    (project / ".claude" / "agents" / "edge.md").write_text(agent("description: " + "x" * 200 + "\n"), encoding="utf-8")
    assert run_cli("--root", str(project)).returncode == 0


def test_missing_description_fails(project: Path):
    (project / ".claude" / "agents" / "none.md").write_text("---\nname: t\n---\nBody\n", encoding="utf-8")
    r = run_cli("--root", str(project))
    assert r.returncode == 1 and "no `description:`" in r.stdout


def test_claude_md_over_lines_and_chars(project: Path):
    (project / "CLAUDE.md").write_text("line\n" * 201, encoding="utf-8")
    r = run_cli("--root", str(project))
    assert r.returncode == 1 and "201 lines, the limit is 200" in r.stdout
    (project / "CLAUDE.md").write_text("y" * 40001, encoding="utf-8")
    r = run_cli("--root", str(project))
    assert r.returncode == 1 and "40,001 characters, the limit is 40,000" in r.stdout


def test_nested_claude_md_is_checked(project: Path):
    (project / "pkg").mkdir()
    (project / "pkg" / "CLAUDE.md").write_text("line\n" * 300, encoding="utf-8")
    r = run_cli("--root", str(project))
    assert r.returncode == 1 and "pkg/CLAUDE.md: 300 lines" in r.stdout


def test_files_that_are_not_agents_or_claude_md_are_ignored(project: Path):
    (project / "docs").mkdir()
    (project / "docs" / "notes.md").write_text("z" * 90000, encoding="utf-8")
    (project / ".claude" / "commands").mkdir()
    (project / ".claude" / "commands" / "c.md").write_text("no frontmatter\n", encoding="utf-8")
    assert run_cli("--root", str(project)).returncode == 0


# ---- the limits file -------------------------------------------------------------------------------------------

def test_project_limits_override_the_defaults(project: Path):
    (project / ".claude" / "harness-check.json").write_text(json.dumps(
        {"_about": "a note", "agent_description_max_chars": 20, "claude_md_max_lines": None}), encoding="utf-8")
    (project / "CLAUDE.md").write_text("line\n" * 500, encoding="utf-8")       # lines limit is off
    (project / ".claude" / "agents" / "good.md").write_text(agent("description: " + "x" * 21 + "\n"), encoding="utf-8")
    r = run_cli("--root", str(project))
    assert r.returncode == 1 and "the limit is 20" in r.stdout and "lines" not in r.stdout


@pytest.mark.parametrize("limit, block, line", [
    (1000, "", "no `description:` in the frontmatter. Add one, at most 1000 characters."),
    (1000, "description: " + "é" * 1001 + "\n", "description is 1001 characters, the limit is 1000. Keep what the "
     "agent produces and when to use it; move the rest into the agent's body (below the frontmatter)."),
    (1000, "description: " + "é" * 1000 + "\n", None),                           # characters count, not bytes
    (None, "", None), (None, "description: " + "x" * 201 + "\n", None),         # null: the limit is off
], ids=["none", "too long", "at the limit", "off: none", "off: too long"])
def test_an_agents_whole_line_and_none_when_its_limit_is_off(project: Path, capsys: pytest.CaptureFixture[str],
                                                             limit: int | None, block: str, line: str | None):
    (project / ".claude" / "harness-check.json").write_text(json.dumps({"agent_description_max_chars": limit}),
                                                            encoding="utf-8")
    (project / ".claude" / "agents" / "good.md").write_text(agent(block), encoding="utf-8")
    code = hc.main(["--root", str(project)])
    last = f"{'FAIL 1 problem(s) in' if line else 'PASS'} 2 file(s) checked ({project.resolve()})"
    out = ([f".claude/agents/good.md: {line}"] if line else []) + [f"HARNESS-CHECK {last}"]
    assert (code, capsys.readouterr().out.splitlines()) == (1 if line else 0, out)


@pytest.mark.parametrize("content, needle", [
    ('{"agent_description_max": 200}', 'unknown key "agent_description_max"'),
    ('{"claude_md_max_chars": "big"}', "must be a whole number"),
    ('{"claude_md_max_chars": 0}', "must be a whole number"),
    ("{not json", "not valid JSON"),
])
def test_bad_limits_file_is_an_error_never_a_guess(project: Path, content: str, needle: str):
    (project / ".claude" / "harness-check.json").write_text(content, encoding="utf-8")
    r = run_cli("--root", str(project))
    assert r.returncode == 2 and needle in r.stdout


def test_a_limits_file_that_is_not_utf8_is_a_bad_limits_file(project: Path):
    limits_file = project / ".claude" / "harness-check.json"
    limits_file.write_bytes(b'{"x": "\xff"}')
    r = run_cli("--root", str(project))
    assert (r.returncode, r.stderr, len(r.stdout.splitlines())) == (2, "", 1)
    assert r.stdout.startswith(f"HARNESS-CHECK FAIL bad limits file: {limits_file.resolve()}: not valid UTF-8 (")


# ---- named files, quiet mode, finding the project --------------------------------------------------------------

def test_named_paths_check_only_those_files(project: Path):
    bad = project / ".claude" / "agents" / "bad.md"
    bad.write_text(agent("description: " + "x" * 300 + "\n"), encoding="utf-8")
    good = project / ".claude" / "agents" / "good.md"
    assert run_cli("--root", str(project), str(good)).returncode == 0
    assert run_cli("--root", str(project), str(bad)).returncode == 1


def test_quiet_pass_prints_nothing(project: Path):
    r = run_cli("--root", str(project), "--quiet-pass")
    assert r.returncode == 0 and r.stdout == ""


def test_root_is_found_from_a_file_inside_the_project(project: Path):
    assert hc.find_root(project / ".claude" / "agents" / "good.md") == project.resolve()


def test_memory_index_warns_but_never_fails(project: Path, monkeypatch: pytest.MonkeyPatch,
                                            tmp_path_factory: pytest.TempPathFactory,
                                            capsys: pytest.CaptureFixture[str]):
    home = tmp_path_factory.mktemp("home")
    slug = "".join(c if c.isalnum() else "-" for c in str(project.resolve()))
    mem = home / ".claude" / "projects" / slug / "memory"
    mem.mkdir(parents=True)
    (mem / "MEMORY.md").write_text("m" * 10001, encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: home)
    assert hc.main(["--root", str(project)]) == 0
    out = capsys.readouterr().out
    assert "WARN memory index is 10,001 characters" in out and "HARNESS-CHECK PASS" in out


def plant_memory_index(project: Path, home: Path, chars: int) -> None:
    """A MEMORY.md of `chars` characters for `project`, where Claude Code keeps it under `home`."""
    slug = "".join(c if c.isalnum() else "-" for c in str(project.resolve()))
    mem = home / ".claude" / "projects" / slug / "memory"
    mem.mkdir(parents=True)
    (mem / "MEMORY.md").write_text("m" * chars, encoding="utf-8")


def fake_memory_index(project: Path, home: Path, chars: int, monkeypatch: pytest.MonkeyPatch) -> None:
    """A MEMORY.md of `chars` characters for `project`, under a fake home that `Path.home` now returns."""
    plant_memory_index(project, home, chars)
    monkeypatch.setattr(Path, "home", lambda: home)


@pytest.mark.parametrize("limits, chars, named, warns", [
    ("{}", 10001, False, True),                                      # over the limit: the case the others turn off
    ("{}", 10000, False, False),                                     # exactly at the limit
    ('{"memory_index_warn_chars": null}', 10001, False, False),      # the limit switched off
    ("{}", 10001, True, False),                                      # files named: the memory index is left alone
])
def test_when_the_memory_index_warns(project: Path, monkeypatch: pytest.MonkeyPatch,
                                     tmp_path_factory: pytest.TempPathFactory, capsys: pytest.CaptureFixture[str],
                                     limits: str, chars: int, named: bool, warns: bool):
    (project / ".claude" / "harness-check.json").write_text(limits, encoding="utf-8")
    fake_memory_index(project, tmp_path_factory.mktemp("home"), chars, monkeypatch)
    paths = [str(project / "CLAUDE.md")] if named else []
    assert hc.main(["--root", str(project), *paths]) == 0
    out = capsys.readouterr().out
    assert ("WARN memory index" in out) is warns and "HARNESS-CHECK PASS" in out


def test_a_child_process_reads_the_fake_home_not_this_machines(project: Path, fake_home: Path) -> None:
    plant_memory_index(project, fake_home, 10001)        # a child that reads the real home finds no index for project
    r = run_cli("--root", str(project))
    assert r.returncode == 0 and "WARN memory index is 10,001 characters" in r.stdout, r.stdout


def test_a_named_file_outside_the_root_is_checked_and_shown_by_its_full_path(
        project: Path, tmp_path_factory: pytest.TempPathFactory):
    other = tmp_path_factory.mktemp("other")
    (other / ".claude" / "agents").mkdir(parents=True)
    bad = other / ".claude" / "agents" / "bad.md"
    bad.write_text(agent("description: " + "x" * 300 + "\n"), encoding="utf-8")
    r = run_cli("--root", str(project), str(bad))
    assert r.returncode == 1 and "HARNESS-CHECK FAIL 1 problem(s) in 1 file(s) checked" in r.stdout
    assert r.stdout.startswith(f"{bad.resolve().as_posix()}: description is 300 characters, the limit is 200.")


def test_a_named_path_that_does_not_exist_is_skipped(project: Path):
    r = run_cli("--root", str(project), str(project / ".claude" / "agents" / "missing.md"))
    assert r.returncode == 0 and "HARNESS-CHECK PASS 0 file(s) checked" in r.stdout


def test_named_files_are_checked_once_each_in_sorted_order(project: Path):
    agents = project / ".claude" / "agents"
    for name in ("a.md", "b.md"):
        (agents / name).write_text(agent("description: " + "x" * 201 + "\n"), encoding="utf-8")
    r = run_cli("--root", str(project), str(agents / "b.md"), str(agents / "a.md"), str(agents / "b.md"))
    lines = r.stdout.splitlines()
    assert r.returncode == 1 and len(lines) == 3, r.stdout
    assert lines[0].startswith(".claude/agents/a.md: description is 201 characters")
    assert lines[1].startswith(".claude/agents/b.md: description is 201 characters")
    assert lines[2].startswith("HARNESS-CHECK FAIL 2 problem(s) in 2 file(s) checked")


# ---- a project with no git repo and no limits file (the hook checked nothing there: found 2026-12-09 by the
# ---- end-to-end test in a real session, because every fixture above has a limits file) -------------------------

@pytest.fixture
def bare_project(tmp_path: Path) -> Path:
    (tmp_path / ".claude" / "agents").mkdir(parents=True)
    (tmp_path / ".claude" / "agents" / "bad.md").write_text(agent("description: " + "x" * 300 + "\n"), encoding="utf-8")
    return tmp_path


def test_bare_project_root_is_the_folder_holding_dot_claude(bare_project: Path):
    assert hc.find_root(bare_project / ".claude" / "agents" / "bad.md") == bare_project.resolve()


def test_bare_project_named_file_fails_without_a_root(bare_project: Path):
    r = run_cli(str(bare_project / ".claude" / "agents" / "bad.md"), cwd=bare_project)
    assert r.returncode == 1 and "description is 300 characters" in r.stdout


def test_bare_project_hook_reports(bare_project: Path):
    r = run_hook({"tool_name": "Write", "tool_input": {"file_path": str(bare_project / ".claude" / "agents" / "bad.md")}})
    assert r.returncode == 2 and "description is 300 characters" in r.stderr


def test_a_root_inside_dot_claude_still_sees_an_agent_file(bare_project: Path):
    agents = bare_project / ".claude" / "agents"
    r = run_cli("--root", str(agents), str(agents / "bad.md"))
    assert r.returncode == 1 and "description is 300 characters" in r.stdout


# ---- plugin agents: an .md directly inside an agents/ folder whose parent holds .claude-plugin/plugin.json -----

@pytest.fixture
def plugin_project(project: Path) -> Path:
    """The `project` above plus one plugin, plugins/p, with an agents/ folder (its agents are added by each test)."""
    (project / "plugins" / "p" / ".claude-plugin").mkdir(parents=True)
    (project / "plugins" / "p" / ".claude-plugin" / "plugin.json").write_text('{"name": "p"}', encoding="utf-8")
    (project / "plugins" / "p" / "agents").mkdir()
    return project


def test_plugin_agent_over_the_limit_fails(plugin_project: Path):
    (plugin_project / "plugins" / "p" / "agents" / "a.md").write_text(agent("description: " + "x" * 201 + "\n"), encoding="utf-8")
    r = run_cli("--root", str(plugin_project))
    assert r.returncode == 1 and "description is 201 characters, the limit is 200" in r.stdout
    assert "plugins/p/agents/a.md" in r.stdout


def test_plugin_agent_exactly_at_the_limit_passes(plugin_project: Path):
    (plugin_project / "plugins" / "p" / "agents" / "a.md").write_text(agent("description: " + "x" * 200 + "\n"), encoding="utf-8")
    r = run_cli("--root", str(plugin_project))
    assert r.returncode == 0 and "HARNESS-CHECK PASS 3 file(s)" in r.stdout


def test_plugin_agent_named_as_a_path_and_by_the_hook(plugin_project: Path):
    bad = plugin_project / "plugins" / "p" / "agents" / "a.md"
    bad.write_text(agent("description: " + "x" * 201 + "\n"), encoding="utf-8")
    r = run_cli("--root", str(plugin_project), str(bad))
    assert r.returncode == 1 and "description is 201 characters, the limit is 200" in r.stdout
    r = run_hook({"tool_name": "Write", "tool_input": {"file_path": str(bad)}})
    assert r.returncode == 2 and r.stdout == ""
    assert "description is 201 characters, the limit is 200" in r.stderr


def test_agents_folder_without_a_plugin_json_is_not_checked(project: Path):
    (project / "docs" / "agents").mkdir(parents=True)
    x = project / "docs" / "agents" / "x.md"
    x.write_text(agent("description: " + "x" * 300 + "\n"), encoding="utf-8")
    r = run_cli("--root", str(project))
    assert r.returncode == 0 and "HARNESS-CHECK PASS 2 file(s)" in r.stdout
    r = run_cli("--root", str(project), str(x))
    assert r.returncode == 0 and "HARNESS-CHECK PASS 0 file(s)" in r.stdout


def test_plugin_agent_one_level_deeper_is_not_checked(plugin_project: Path):
    (plugin_project / "plugins" / "p" / "agents" / "sub").mkdir()
    x = plugin_project / "plugins" / "p" / "agents" / "sub" / "x.md"
    x.write_text(agent("description: " + "x" * 300 + "\n"), encoding="utf-8")
    r = run_cli("--root", str(plugin_project))
    assert r.returncode == 0 and "HARNESS-CHECK PASS 2 file(s)" in r.stdout
    assert run_cli("--root", str(plugin_project), str(x)).returncode == 0


def test_is_agent_file_plugin_rule(plugin_project: Path):
    a = plugin_project / "plugins" / "p" / "agents" / "a.md"
    a.write_text(agent("description: Writes X.\n"), encoding="utf-8")
    assert hc.is_agent_file(a.as_posix())
    assert not hc.is_agent_file((plugin_project / "plugins" / "p" / "agents" / "a.txt").as_posix())
    assert not hc.is_agent_file((plugin_project / "plugins" / "q" / "agents" / "a.md").as_posix())


# ---- the hook --------------------------------------------------------------------------------------------------

def test_hook_reports_a_long_description_with_exit_2(project: Path):
    bad = project / ".claude" / "agents" / "bad.md"
    bad.write_text(agent("description: " + "x" * 300 + "\n"), encoding="utf-8")
    r = run_hook({"tool_name": "Write", "tool_input": {"file_path": str(bad)}})
    assert r.returncode == 2 and r.stdout == ""
    assert "description is 300 characters, the limit is 200" in r.stderr


def test_hook_reports_an_oversized_claude_md(project: Path):
    (project / "CLAUDE.md").write_text("line\n" * 201, encoding="utf-8")
    r = run_hook({"tool_name": "Edit", "tool_input": {"file_path": str(project / "CLAUDE.md")}})
    assert r.returncode == 2 and "201 lines" in r.stderr


def test_hook_is_silent_on_a_good_file_and_on_any_other_file(project: Path):
    other = project / "notes.md"
    other.write_text("z" * 90000, encoding="utf-8")
    for f in (project / ".claude" / "agents" / "good.md", project / "CLAUDE.md", other):
        r = run_hook({"tool_name": "Write", "tool_input": {"file_path": str(f)}})
        assert (r.returncode, r.stdout, r.stderr) == (0, "", ""), f


@pytest.mark.parametrize("raw", ["", "not json", "[]", '{"tool_input": {}}', '{"tool_input": {"file_path": "Z:/nope/.claude/agents/x.md"}}'])
def test_hook_never_blocks_on_bad_input(raw: str):
    r = run_hook(raw)
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")


def test_hook_never_blocks_on_undecodable_input():
    env = {**os.environ, "PYTHONIOENCODING": "utf-8:strict"}       # so stdin's bytes are read as strict UTF-8
    r = subprocess.run([sys.executable, str(HOOK)], input=b'{"tool_input": {"file_path": "\xff.md"}}', env=env,
                       capture_output=True)
    assert (r.returncode, r.stdout, r.stderr) == (0, b"", b"")


def test_hook_never_blocks_when_harness_check_is_missing(project: Path, tmp_path_factory: pytest.TempPathFactory):
    lone = tmp_path_factory.mktemp("lone") / "hooks" / "scripts" / "on_edit.py"    # no scripts/harness_check.py
    lone.parent.mkdir(parents=True)
    lone.write_bytes(HOOK.read_bytes())
    bad = project / ".claude" / "agents" / "bad.md"
    bad.write_text(agent("description: " + "x" * 300 + "\n"), encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    r = subprocess.run([sys.executable, str(lone)], input=json.dumps({"tool_input": {"file_path": str(bad)}}),
                       env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")


def run_hook_on(file_path: Path, project_dir: Path | None) -> subprocess.CompletedProcess[str]:
    """The hook on a Write of `file_path`, with CLAUDE_PROJECT_DIR set to `project_dir`, or unset when None."""
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
    if project_dir is not None:
        env["CLAUDE_PROJECT_DIR"] = str(project_dir)
    event = {"tool_name": "Write", "tool_input": {"file_path": str(file_path)}}
    return subprocess.run([sys.executable, str(HOOK)], input=json.dumps(event), env=env, capture_output=True,
                          text=True, encoding="utf-8", errors="replace")


def test_hook_takes_the_limits_of_the_sessions_project_when_the_file_is_inside_it(tmp_path: Path):
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "harness-check.json").write_text('{"agent_description_max_chars": 400}', encoding="utf-8")
    sub = tmp_path / "sub"                     # a project of its own inside the session's, with its own limit
    (sub / ".claude" / "agents").mkdir(parents=True)
    (sub / ".claude" / "harness-check.json").write_text('{"agent_description_max_chars": 250}', encoding="utf-8")
    bad = sub / ".claude" / "agents" / "bad.md"
    bad.write_text(agent("description: " + "x" * 300 + "\n"), encoding="utf-8")
    r = run_hook_on(bad, tmp_path)
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")          # 300 is under the session project's 400
    r = run_hook_on(bad, None)                                           # no session project: the file's own
    assert r.returncode == 2 and "description is 300 characters, the limit is 250" in r.stderr


def test_hook_uses_the_files_own_project_when_it_is_outside_the_sessions(
        bare_project: Path, tmp_path_factory: pytest.TempPathFactory):
    (bare_project / ".claude" / "harness-check.json").write_text('{"agent_description_max_chars": 250}',
                                                                  encoding="utf-8")
    session = tmp_path_factory.mktemp("session")
    (session / ".claude").mkdir()
    (session / ".claude" / "harness-check.json").write_text('{"agent_description_max_chars": 400}', encoding="utf-8")
    r = run_hook_on(bare_project / ".claude" / "agents" / "bad.md", session)
    assert r.returncode == 2 and "description is 300 characters, the limit is 250" in r.stderr


def test_hook_reports_a_bad_limits_file_only_for_an_existing_file_it_checks(project: Path):
    (project / ".claude" / "harness-check.json").write_text("{not json", encoding="utf-8")
    (project / "notes.md").write_text("notes\n", encoding="utf-8")
    r = run_hook_on(project / ".claude" / "agents" / "good.md", project)
    assert r.returncode == 2 and r.stdout == ""
    assert r.stderr.startswith("harness-check (the file you just wrote is over a limit; fix it now):\n"
                               "HARNESS-CHECK FAIL bad limits file: ")
    assert "not valid JSON" in r.stderr
    for f in (project / "notes.md", project / ".claude" / "agents" / "missing.md"):
        r = run_hook_on(f, project)
        assert (r.returncode, r.stdout, r.stderr) == (0, "", ""), f


def test_hook_reports_on_a_stderr_that_cannot_be_reconfigured(bare_project: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.syspath_prepend(str(HOOK.parent))
    import on_edit
    bad = bare_project / ".claude" / "agents" / "bad.md"
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"tool_input": {"file_path": str(bad)}})))
    err = io.StringIO()                                                   # has no reconfigure()
    monkeypatch.setattr(sys, "stderr", err)
    assert on_edit.main() == 2
    assert "description is 300 characters, the limit is 200" in err.getvalue()
