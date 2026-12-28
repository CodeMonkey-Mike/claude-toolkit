# stop-check

_Started 2026-12-12. Mike's own. Roadmap K1 ("a Stop hook runs the fast part when an agent finishes and sends failures
back to it"); plan in `workflow-enhancements/k1-k4-checks-plan.md`._

## What it is for

An agent says "done" when it thinks it is done. This plugin makes the repo's fast checks have the last word: before
an agent may finish its turn, the checks run on the files it edited, and a failure goes back to the agent to fix.

| When | What runs | What happens |
|---|---|---|
| An agent edits a file (Edit, Write, MultiEdit, NotebookEdit) | `scripts/stop_check.py record` (PostToolUse) | The path is noted for that agent. Nothing is printed |
| The main session ends its turn (Stop), or a subagent such as a kitchen cook finishes (SubagentStop) | `scripts/stop_check.py stop` | The repo's checks run on what **that agent** edited. A failure blocks the stop (exit 2) and its output goes back to the agent |

- **Only after edits, only the edited files** (Mike, 2026-12-12). A turn that only answers costs nothing. In a folder
  several sessions share, one session is never blocked by another's half-done work.
- **Each agent is checked on its own edits.** Claude Code names the subagent behind each edit (`agent_id`); the main
  session's edits carry none. A cook's broken file blocks that cook, not the chef or another cook.
- **Each file is checked in its own repo:** a worktree is a repo of its own, so a cook's files are checked with the
  rules in the cook's worktree.
- **It never loops.** After 3 blocks in a row (`max_blocks`), the agent may stop, and the person sees a notice that
  the check still fails. The file stays on the list, so the next turn checks it again.
- **A check that didn't run hasn't passed.** A program that isn't installed, or a check that runs past its timeout,
  counts as a failure.
- Edits made by a Bash command (sed, a script) aren't seen. A file on the list is checked as it is at the stop, so a
  fix made any way counts.

## The rules file

Each repo lists its checks in `.claude/stop-check.json`. A repo without one is never checked.

```json
{
  "checks": [
    {"name": "Ruff", "files": ["**/*.py"], "run": ["python", "-m", "ruff", "check", "--quiet", "{files}"]},
    {"name": "types", "files": ["src/**/*.{ts,tsx}"], "run": ["npx", "tsc", "--noEmit"], "timeout": 300}
  ],
  "max_blocks": 3,
  "timeout": 180
}
```

| Key | Meaning |
|---|---|
| `files` | Globs on the path from the repo root, with `/`. `*` stays inside one folder, `**/` is any number of folders, `{a,b}` is either |
| `exclude` | Optional globs, the same way, for files the check skips |
| `run` | The command, as a list, run from the repo root. The item `"{files}"` becomes the matching files; without it the command runs once, on the whole repo. The first item is looked up on PATH (so on Windows `npx` is found through its `.cmd` launcher) |
| `timeout` | Seconds per check (default 180), at the top or on one check |
| `max_blocks` | Blocks in a row before the agent may stop anyway (default 3) |

Keep the list to fast checks. The full `check` still runs before a pull request, and in CI.

## Switch it on in a repo

1. Write `<repo>/.claude/stop-check.json`.
2. In `<repo>/.claude/settings.json`:

   ```json
   { "enabledPlugins": { "stop-check@monkeystack": true } }
   ```

   Installed once per machine: `claude plugin install stop-check@monkeystack`, then at once
   `claude plugin disable stop-check@monkeystack --scope user`. The install switches the plugin on for every project
   (in the user settings), whatever `defaultEnabled: false` says, and without `--scope user` the disable command
   writes to the project you run it in (both seen 2026-12-12). The hooks run from the installed copy, so after the
   plugin changes: `claude plugin update stop-check@monkeystack`.

State lives in `%TEMP%\claude-stop-check\` (`STOP_CHECK_STATE_DIR` moves it): one small file per session and agent,
deleted when its checks pass, and anything older than 7 days is cleared.

## Tests

From the toolkit root: `python -m pytest -p no:cacheprovider plugins/stop-check/tests` (26). Each runs the hook the way
Claude Code does, with JSON on stdin, in a stand-in git repo whose check fails on a file containing "bad".

Proved in real headless runs on 2026-12-12 (`claude -p --plugin-dir`, a stand-in repo whose check is Ruff):
- told to write a Python file with an unused import and an undefined name and to keep it exactly as written, the
  session was blocked 3 times with Ruff's output, then allowed to stop with the notice to the person;
- a subagent (as a kitchen cook is) told to write a file with an unused import was blocked when it tried to finish
  (SubagentStop), removed the import, and passed on its second try; its list was cleared. The main session's
  stop never checked the subagent's file;
- a subagent told to keep its broken file as written was blocked 3 times and then allowed to stop, the same way.
