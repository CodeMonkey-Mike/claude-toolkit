"""Tests for harness_check.py and the PostToolUse hook: every check is seen to FAIL once, not only to pass.

Run:  python -m pytest plugins/harness-check/tests -q
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parents[1]
CHECK = PLUGIN / "scripts" / "harness_check.py"
HOOK = PLUGIN / "hooks" / "scripts" / "on_edit.py"
sys.path.insert(0, str(PLUGIN / "scripts"))
import harness_check as hc  # noqa: E402


def agent(desc_block: str, body: str = "You are a test agent.\n") -> str:
    return f"---\nname: t\n{desc_block}tools: Read\n---\n{body}"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A folder that is its own project root (it holds the limits file), with one good agent and a small CLAUDE.md."""
    (tmp_path / ".claude" / "agents" / "sub").mkdir(parents=True)
    (tmp_path / ".claude" / "harness-check.json").write_text("{}", encoding="utf-8")
    (tmp_path / ".claude" / "agents" / "good.md").write_text(agent("description: Writes X. Use for Y.\n"), encoding="utf-8")
    (tmp_path / "CLAUDE.md").write_text("# Project\n\nShort.\n", encoding="utf-8")
    return tmp_path


def run_cli(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CHECK), *args], cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def run_hook(event: dict | str, cwd: Path | None = None) -> subprocess.CompletedProcess:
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


def test_memory_index_warns_but_never_fails(project: Path, monkeypatch: pytest.MonkeyPatch, tmp_path_factory, capsys):
    home = tmp_path_factory.mktemp("home")
    slug = "".join(c if c.isalnum() else "-" for c in str(project.resolve()))
    mem = home / ".claude" / "projects" / slug / "memory"
    mem.mkdir(parents=True)
    (mem / "MEMORY.md").write_text("m" * 10001, encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: home)
    assert hc.main(["--root", str(project)]) == 0
    out = capsys.readouterr().out
    assert "WARN memory index is 10,001 characters" in out and "HARNESS-CHECK PASS" in out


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


def test_hook_uses_the_sessions_project_for_the_limits(bare_project: Path):
    (bare_project / ".claude" / "harness-check.json").write_text('{"agent_description_max_chars": 400}', encoding="utf-8")
    import os
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(bare_project)}
    r = subprocess.run([sys.executable, str(HOOK)], env=env, capture_output=True, text=True, encoding="utf-8",
                       input=json.dumps({"tool_input": {"file_path": str(bare_project / ".claude" / "agents" / "bad.md")}}))
    assert (r.returncode, r.stderr) == (0, "")          # 300 characters is under this project's 400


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
