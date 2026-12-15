"""headless_agent.py: start a Claude Code agent headless (`claude -p --agent <name>`) from Python.

The ONE copy for every pipeline that spawns agents: social-media's longform graph (`common.py`) and livestream batch
orchestrator (`batch_graph.py`), and linkedin-automation's job radar (`find_jobs.py`). Until 2026-12-09 each of the
three carried its own copy of this code, with a comment asking to keep the three identical.

    sys.path.insert(0, "<claude-toolkit>/plugins/headless-agent/scripts")
    from headless_agent import agent_cmd, claude_cmd, headless_env, run_with_fallbacks

    def once(model):                       # one run; model None = the model in the agent's own definition
        cmd = agent_cmd(claude_cmd(), agent, prompt, model=model)
        p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=headless_env(), cwd=project_root)
        return p.returncode, p.stdout + p.stderr

    rc, out = run_with_fallbacks(once, agent=agent)

The caller still owns the run itself (its log file, its heartbeat, where a long prompt goes) and checks the agent's
result on disk: nothing here trusts what the agent says in chat.

What each part is for. Every rule came from a run that failed without it:

  claude_cmd()          The claude program to start. npm's `claude.CMD` shim runs under cmd.exe, and cmd.exe cuts a
                        multi-line argument at its first newline (2026-10-01: every agent got only line one of its
                        prompt), so the real claude.exe behind the shim is used whenever it exists. When `claude` is
                        not on PATH at all (2026-10-22: an npm self-update left only temp-named launchers), the two
                        known install places are tried.
  needs_one_line(base)  True when only the cmd.exe shim is left. Then a multi-line prompt must be flattened with
                        one_line(), or put in a file the agent reads.
  headless_env()        The child's environment: a Claude Code session refuses to start inside another one unless
                        CLAUDECODE and CLAUDE_CODE_ENTRYPOINT are cleared (2026-09-10), and Python children print UTF-8.
  agent_cmd(...)        The full command line for one agent run.
  run_with_fallbacks()  The retry rules, in this order, each at most once, only after a run that exited non-zero:
                          1. "API Error: 529 Overloaded" is server load and passes: wait 60 s, run again on the same
                             model (2026-10-27: a builder died 3 minutes in and sat unbuilt for an hour).
                          2. The weekly Fable allowance is out: run again with --model opus. The flag beats the
                             agent's own model line, so no agent definition is ever edited (2026-09-14: both
                             advisors of a livestream batch died in 6 seconds).
  FABLE_LIMIT_RE, API_OVERLOAD_RE   The CLI messages those two rules match.
"""

import os
import re
import shutil
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

# The CLI's message when the weekly Fable allowance is out (seen live 2026-09-14):
#   "You've reached your Fable limit. Switch to another model, or manage usage credits at claude.ai/settings/usage..."
# Matched loosely ("Fable" and "limit" on one line, either order), so a reworded message ("weekly limit for Fable",
# "Fable usage limit reached") still triggers the one Opus run.
FABLE_LIMIT_RE = re.compile(r"\bFable\b[^\n]{0,40}\blimit\b|\blimit\b[^\n]{0,40}\bFable\b", re.I)
FABLE_FALLBACK_MODEL = "opus"

# The CLI's message when the API is overloaded (seen live 2026-10-27):
#   "API Error: 529 Overloaded. This is a server-side issue, usually temporary"
API_OVERLOAD_RE = re.compile(r"API Error:\s*529\b|\b529 Overloaded\b|overloaded_error", re.I)
API_OVERLOAD_WAIT_S = 60


def claude_exe_fallback() -> Optional[str]:
    """The real claude.exe in one of its two install places, for when `claude` is not on PATH."""
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    appdata = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
    for p in (appdata / "npm" / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe",
              home / ".local" / "bin" / "claude.exe"):
        if p.is_file():
            return str(p)
    return None


def claude_found() -> bool:
    """Whether a claude program can be started at all (a caller with an optional agent step skips it when not)."""
    return bool(shutil.which("claude") or claude_exe_fallback())


def claude_cmd() -> List[str]:
    """The command that starts claude, as a list: the program, or `cmd.exe /c <shim>` as the last resort."""
    exe = shutil.which("claude") or claude_exe_fallback() or "claude"
    if exe.lower().endswith((".cmd", ".bat")):
        real = Path(exe).parent / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
        if real.is_file():
            return [str(real)]
        return ["cmd.exe", "/c", exe]
    return [exe]


def needs_one_line(base: List[str]) -> bool:
    """True when `base` (from claude_cmd()) is the cmd.exe shim, which would cut a prompt at its first newline."""
    return bool(base) and base[0].lower() == "cmd.exe"


def one_line(prompt: str) -> str:
    """The prompt's non-empty lines joined by spaces."""
    return " ".join(x.strip() for x in prompt.splitlines() if x.strip())


def headless_env() -> Dict[str, str]:
    """os.environ for a headless agent: the two variables that stop a nested session cleared, UTF-8 for Python."""
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
    for k in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT"):
        env.pop(k, None)
    return env


def agent_cmd(base: List[str], agent: str, prompt: str, model: Optional[str] = None) -> List[str]:
    """`<base> -p --agent <agent> --dangerously-skip-permissions --output-format text [--model <model>] <prompt>`.

    `base` is claude_cmd() (passed in, so a caller decides once whether the prompt needs one_line() or a file, and a
    test can stand a fake program in). The prompt goes in as it is."""
    return [*base, "-p", "--agent", agent, "--dangerously-skip-permissions", "--output-format", "text",
            *(["--model", model] if model else []), prompt]


def run_with_fallbacks(spawn_once: Callable[[Optional[str]], Tuple[int, str]], agent: str = "the agent",
                       say: Callable[[str], None] = print, sleep: Callable[[float], None] = time.sleep,
                       wait_s: float = API_OVERLOAD_WAIT_S) -> Tuple[int, str]:
    """Run `spawn_once(model)` with the two retry rules and return its last (returncode, output).

    `spawn_once` runs the agent once: model None = the agent's own model, else that --model. `say` prints a line
    about each retry (a caller passes its own prefix)."""
    rc, out = spawn_once(None)
    if rc != 0 and API_OVERLOAD_RE.search(out or ""):
        say(f"API overloaded (529), respawning {agent} once in {wait_s:g}s")
        sleep(wait_s)
        rc, out = spawn_once(None)
    if rc != 0 and FABLE_LIMIT_RE.search(out or ""):
        say(f"Fable allowance exhausted, respawning {agent} with --model {FABLE_FALLBACK_MODEL}")
        rc, out = spawn_once(FABLE_FALLBACK_MODEL)
    return rc, out
