# harness-check

_Started 2026-12-09. Mike's own. It came out of `workflow-enhancements/trim-the-harness.md`._

## What it is for

Some files are read by **every** Claude Code session in a project, on every turn: the `description:` of each agent,
every `CLAUDE.md`, and the memory index. They grow one line at a time and nobody notices. In social-media the 30
agent descriptions had reached 18,494 characters (about 4,300 tokens a turn) before anyone measured them.

This plugin gives each of those files a limit and checks it in two places:

| When | What runs | What happens on a failure |
|---|---|---|
| A session writes or edits an agent file or a `CLAUDE.md` | The hook, `hooks/scripts/on_edit.py` | The session is told at once what is over the limit and how to fix it |
| At commit, or by hand | `scripts/harness_check.py` | It prints each problem and exits 1 |

The plugin has **no skill and no command**, on purpose: switching it on adds nothing to a session's context. The
hook prints nothing unless a limit is broken.

## What it checks

| Check | Default limit | On a failure |
|---|---|---|
| Each agent's `description:` (any `.md` under a `.claude/agents/` folder, and each plugin agent: an `.md` directly inside an `agents/` folder whose parent folder holds `.claude-plugin/plugin.json`) | 200 characters, and it must exist | Fails |
| Every `CLAUDE.md` in the project | 40,000 characters and 200 lines | Fails |
| The project's memory index (`MEMORY.md` under `~/.claude/projects/`) | 10,000 characters | Warns only |

- **A description says two things:** what the agent produces, and when to use it. The rest goes in the agent's body,
  which loads only when that agent runs. An agent never reads its own description (tested 2026-12-09: the same agent
  with a 20-character and a 3,572-character description loads the same number of tokens).
- **40,000 characters** is where Claude Code cuts a `CLAUDE.md` off when it loads part-way through a session.
  **200 lines** is the target the Claude Code docs give.
- **The 200 for descriptions is our own number**, not a Claude Code limit.

## The limits file (one per project, optional)

`.claude/harness-check.json` in the project. Every key is optional; `null` switches a limit off; a key that starts
with `_` is a note. Only the check reads this file: it is never loaded into a session.

```json
{
  "_about": "Why these numbers, for the next reader.",
  "agent_description_max_chars": 200,
  "claude_md_max_chars": 40000,
  "claude_md_max_lines": 200,
  "memory_index_warn_chars": 10000
}
```

A key the check does not know, or a value that is not a whole number above 0, is an error (exit 2), never a guess: a
typo must not silently put a limit back to its default.

## Switch it on in a project

1. In the project's `.claude/settings.json`:

   ```json
   { "enabledPlugins": { "harness-check@mike-tools": true } }
   ```

   That is the hook. It works from the next session started in that project.
2. To check at commit too, call the script from the project's pre-commit hook. A project beside this repo:

   ```sh
   python "${CLAUDE_TOOLKIT_DIR:-../claude-toolkit}/plugins/harness-check/scripts/harness_check.py" --root . || exit 1
   ```

   A commit hook should **skip with a message, not block**, when the toolkit is not on the machine. social-media
   does that in `scripts/check-harness.py`.
3. Add `.claude/harness-check.json` only if the defaults do not fit.

## Run it by hand

```
python plugins/harness-check/scripts/harness_check.py --root <project>
python plugins/harness-check/scripts/harness_check.py --root <project> path/to/agent.md   (only these files)
```

One machine line at the end: `HARNESS-CHECK PASS ...` or `HARNESS-CHECK FAIL ...`. Exit 0, 1, or 2 for a bad limits
file.

## Tests

`python -m pytest plugins/harness-check/tests -q` (42 tests). Every check is seen to fail once, including the hook.

## Needs

Python 3.10 or later, as `python` on the PATH (the hook's command line uses that name; on macOS or Linux change it
to `python3` in `hooks/hooks.json`). Nothing else.
