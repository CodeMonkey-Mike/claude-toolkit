# Order T1: harness-check reads plugin agents, and the toolkit checks its own

_From: Mike, 2026-12-11, the toolkit's first real order (the kitchen rollout's "first real jobs"). Mike watches this
run live. Start the chef in the repo with `claude --agent chef` and give it this file's path._

## What I want

1. harness-check's limit on agent descriptions also covers agents that live in a plugin. Today it reads only
   `.claude/agents/` folders, so this repo's own `chef`, `cook` and `taster` are never checked (`CLAUDE.md` says
   so).
2. This repo's `python scripts/check.py` runs harness-check over this repo, so every pull request checks them.

## The pieces

Two tickets. T2 starts only after T1 is merged, because it needs T1's change on master.

- **T1: harness-check reads plugin agents.**
  - Edit only: `plugins/harness-check/scripts/harness_check.py`, the tests in `plugins/harness-check/tests/`,
    `plugins/harness-check/README.md`, and the version in `plugins/harness-check/.claude-plugin/plugin.json`
    (1.0.0 to 1.1.0: a hook runs this script, and `CLAUDE.md` says why that needs a new version).
  - A plugin agent is an `.md` file directly inside an `agents/` folder whose parent folder holds
    `.claude-plugin/plugin.json`. An `agents/` folder anywhere else is still not an agent folder.
  - Both ways the script runs must see them: the scan of the whole project, and the list of files the hook passes.
  - Tests: a plugin agent with a 201-character description fails, and one with exactly 200 passes; an
    `agents/*.md` with no `plugin.json` beside its folder isn't checked; `.claude/agents/` works as before.
  - The interface doesn't change: the arguments, the PASS or FAIL line and the exit codes. social-media and
    linkedin-automation run this script from this folder (`CLAUDE.md`). Show it: run it read-only on both with
    `--root C:/Users/mnede/Documents/Claude/social-media` and `--root C:/Users/mnede/Documents/Claude/linkedin-automation`,
    before and after the change. The results must match.
  - Update the script's docstring and the README to say plugin agents count.
- **T2: the toolkit checks itself.**
  - Edit only: `scripts/check.py` (one more item: harness-check over this repo) and `CLAUDE.md` (the words "but
    harness-check doesn't read plugin agents yet" go).
  - The three kitchen agents pass today: chef 197 characters, cook 152, taster 187. No agent's description changes
    in this order.

## Rules for this order

- No `claude plugin` command except `claude plugin validate`. After T1 merges, put "plugin update needed:
  harness-check" on the Waiting line; a session runs the update.
- T1 touches `plugins/harness-check/scripts/`, so its merge waits for the kitchen file's three conditions.
- Anything else a ticket needs goes on the Waiting line.

## Done means

- `python scripts/check.py` passes.
- T1: `claude plugin validate plugins/harness-check` passes. The taster shows the 201-character test red by breaking
  the new rule in its own worktree, then restores it, and repeats the before-and-after runs on social-media and
  linkedin-automation.
- T2: `--list` shows the new item. The taster shows it fail by making one agent's description longer than 200
  characters in its own worktree, then restores it.

## Merge

On `claude[bot]`'s approval, by this repo's kitchen file.
