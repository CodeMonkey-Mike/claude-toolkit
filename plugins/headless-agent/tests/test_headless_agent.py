"""Tests for headless_agent.py: each retry rule is seen to fire and to stay quiet, and a fake claude program proves
the whole path end to end (no real agent is started).

Run:  python -m pytest plugins/headless-agent/tests -q
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "scripts"))
import headless_agent as ha  # noqa: E402

REAL_FABLE_MESSAGE = ("You've reached your Fable limit. Switch to another model, or manage usage credits at "
                      "claude.ai/settings/usage?from=cc_cli_limit_message, to continue.")
REAL_529_MESSAGE = "API Error: 529 Overloaded. This is a server-side issue, usually temporary - try again in a moment."

# A stand-in for the claude CLI: refuses like the exhausted Fable allowance unless run with --model opus.
FAKE_CLI = '''import sys
argv = sys.argv[1:]
agent = argv[argv.index("--agent") + 1] if "--agent" in argv else "?"
model = argv[argv.index("--model") + 1] if "--model" in argv else None
if model == "opus":
    print(f"OPUS RAN {agent} with {len(argv[-1].splitlines())} prompt line(s)")
    sys.exit(0)
print(%r)
sys.exit(1)
''' % REAL_FABLE_MESSAGE


# ── the two messages ─────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", [REAL_FABLE_MESSAGE, "weekly limit for Fable reached", "Fable usage limit reached"])
def test_fable_pattern_matches_the_limit_message(text: str):
    assert ha.FABLE_LIMIT_RE.search(text)


@pytest.mark.parametrize("text", ["coverage plan written", "rate limit on Envato, retrying",
                                  "Fable agent finished.\nNo limit was hit."])
def test_fable_pattern_ignores_ordinary_output(text: str):
    assert not ha.FABLE_LIMIT_RE.search(text)


@pytest.mark.parametrize("text", [REAL_529_MESSAGE, '{"type": "overloaded_error"}', "got a 529 Overloaded back"])
def test_overload_pattern_matches(text: str):
    assert ha.API_OVERLOAD_RE.search(text)


def test_overload_pattern_ignores_other_errors():
    assert not ha.API_OVERLOAD_RE.search("API Error: 500 Internal Server Error")


# ── the retry rules ──────────────────────────────────────────────────────────────────────────────────────────────────

class Script:
    """A spawn_once that returns the given (rc, output) pairs in turn and records the model of every call."""

    def __init__(self, *results: tuple[int, str]):
        self.results, self.models, self.slept, self.said = list(results), [], [], []

    def __call__(self, model: str | None) -> tuple[int, str]:
        self.models.append(model)
        return self.results.pop(0)

    def run(self, **kw: float):
        return ha.run_with_fallbacks(self, agent="clip-strategist", say=self.said.append, sleep=self.slept.append, **kw)


def test_success_runs_once():
    s = Script((0, "done"))
    assert s.run() == (0, "done")
    assert s.models == [None] and not s.slept and not s.said


def test_fable_limit_reruns_once_on_opus():
    s = Script((1, REAL_FABLE_MESSAGE), (0, "opus done"))
    assert s.run() == (0, "opus done")
    assert s.models == [None, "opus"]
    assert "clip-strategist" in s.said[0] and "--model opus" in s.said[0]


def test_overload_waits_then_reruns_once_on_the_same_model():
    s = Script((1, REAL_529_MESSAGE), (0, "done"))
    assert s.run() == (0, "done")
    assert s.models == [None, None] and s.slept == [ha.API_OVERLOAD_WAIT_S] == [60]


def test_overload_then_fable_limit_uses_both_rules_in_order():
    s = Script((1, REAL_529_MESSAGE), (1, REAL_FABLE_MESSAGE), (0, "opus done"))
    assert s.run() == (0, "opus done")
    assert s.models == [None, None, "opus"]


def test_each_rule_fires_at_most_once():
    s = Script((1, REAL_529_MESSAGE), (1, REAL_529_MESSAGE))
    assert s.run() == (1, REAL_529_MESSAGE)
    assert s.models == [None, None]
    s = Script((1, REAL_FABLE_MESSAGE), (1, REAL_FABLE_MESSAGE))
    assert s.run() == (1, REAL_FABLE_MESSAGE)
    assert s.models == [None, "opus"]


def test_other_failures_are_not_retried():
    s = Script((1, "Error: something else broke"))
    assert s.run() == (1, "Error: something else broke")
    assert s.models == [None]


def test_a_successful_run_is_never_retried_even_if_it_mentions_the_messages():
    s = Script((0, "I read about the Fable limit and an API Error: 529 Overloaded in the docs."))
    s.run()
    assert s.models == [None]


def test_the_wait_can_be_changed():
    s = Script((1, REAL_529_MESSAGE), (0, "done"))
    s.run(wait_s=5)
    assert s.slept == [5] and "5s" in s.said[0]


# ── finding the claude program ───────────────────────────────────────────────────────────────────────────────────────

def _exe(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("", encoding="utf-8")
    return path


def _stub_which(monkeypatch: pytest.MonkeyPatch, which: Callable[[str], str | None]) -> None:
    monkeypatch.setattr(ha.shutil, "which", which)


def test_the_cmd_shim_is_swapped_for_the_real_exe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    shim = _exe(tmp_path / "npm" / "claude.CMD")
    real = _exe(tmp_path / "npm" / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe")
    _stub_which(monkeypatch, lambda name: str(shim))
    assert ha.claude_cmd() == [str(real)]
    assert not ha.needs_one_line(ha.claude_cmd())


def test_the_shim_alone_runs_under_cmd_exe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    shim = _exe(tmp_path / "npm" / "claude.cmd")
    _stub_which(monkeypatch, lambda name: str(shim))
    assert ha.claude_cmd() == ["cmd.exe", "/c", str(shim)]
    assert ha.needs_one_line(ha.claude_cmd())


def test_a_plain_program_on_path_is_used_as_it_is(monkeypatch: pytest.MonkeyPatch):
    _stub_which(monkeypatch, lambda name: "/usr/local/bin/claude")
    assert ha.claude_cmd() == ["/usr/local/bin/claude"]


@pytest.mark.parametrize("where", ["npm", "local"])
def test_not_on_path_falls_back_to_the_install_places(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, where: str):
    _stub_which(monkeypatch, lambda name: None)
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    exe = _exe(tmp_path / "roaming" / "npm" / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
               if where == "npm" else tmp_path / "home" / ".local" / "bin" / "claude.exe")
    assert ha.claude_cmd() == [str(exe)]
    assert ha.claude_found()


def test_nothing_found(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    _stub_which(monkeypatch, lambda name: None)
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    assert not ha.claude_found()
    assert ha.claude_cmd() == ["claude"]


# ── the command line and the environment ────────────────────────────────────────────────────────────────────────────

def test_agent_cmd():
    assert ha.agent_cmd(["claude"], "a", "do it") == [
        "claude", "-p", "--agent", "a", "--dangerously-skip-permissions", "--output-format", "text", "do it"]
    assert ha.agent_cmd(["cmd.exe", "/c", "x.cmd"], "a", "p", model="opus")[-3:] == ["--model", "opus", "p"]


def test_one_line():
    assert ha.one_line("first line\n\n  second line  \n") == "first line second line"


def test_headless_env_clears_the_nesting_guard(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "cli")
    env = ha.headless_env()
    assert "CLAUDECODE" not in env and "CLAUDE_CODE_ENTRYPOINT" not in env
    assert env["PYTHONIOENCODING"] == "utf-8" and env["PYTHONUNBUFFERED"] == "1"
    assert env["PATH"]


# ── end to end, on a fake claude ─────────────────────────────────────────────────────────────────────────────────────

def test_a_refused_fable_agent_reruns_on_opus_with_its_whole_prompt(tmp_path: Path):
    fake = tmp_path / "fake_claude.py"
    fake.write_text(FAKE_CLI, encoding="utf-8")
    base = [sys.executable, str(fake)]
    seen = []

    def once(model: str | None):
        cmd = ha.agent_cmd(base, "coverage-strategist", "line one\nline two", model=model)
        p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=ha.headless_env())
        seen.append(p.stdout)
        return p.returncode, p.stdout + p.stderr

    rc, out = ha.run_with_fallbacks(once, agent="coverage-strategist", say=lambda m: None)
    assert rc == 0 and "OPUS RAN coverage-strategist with 2 prompt line(s)" in out
    assert "reached your Fable limit" in seen[0]
