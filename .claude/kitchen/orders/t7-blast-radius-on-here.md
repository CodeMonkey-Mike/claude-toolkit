# Order T7: blast radius, switched on in this repo

_From: Mike, 2026-12-12, roadmap K3. The plan, with the list Mike agreed:
`C:/Users/mnede/Documents/Claude/workflow-enhancements/k3-blast-radius-plan.md` ("Mike's decisions" and "The list,
proposed per repo"); read it first. The plugin is `plugins/blast-radius` (0.1.0, PR #31); its README says how to
switch it on and what it doesn't catch. It is installed on this machine and disabled at user scope. Run unattended:
`python plugins/kitchen/scripts/run_order.py .claude/kitchen/orders/t7-blast-radius-on-here.md`._

## What I want

Two tickets.

**A. The name: blast radius.** Mike renamed "one-way doors" to "blast radius" (the plan, "The name"). The new name
for the kitchen file's list is **"Blast radius: nobody in the kitchen does these"**.
- The kitchen plugin's own words: `plugins/kitchen/agents/chef.md`, `cook.md`, `taster.md`, `README.md` and
  `templates/kitchen.md`. The other three repos still say "One-way doors" until their own orders run, so the agents'
  wording names both once: "the kitchen file's blast-radius list (called one-way doors in older kitchen files)".
  Bump the kitchen plugin's version.
- This repo: `.claude/kitchen.md`'s section heading, and `CLAUDE.md`'s proof-table line and glossary entry (the
  entry also says the blast-radius plugin enforces part of the list).
- Nothing else in the list's content changes.

**B. This repo's rules, switched on.**
- `.claude/blast-radius.json` with the plan's list for every repo and for claude-toolkit:
  - force push: `deny`;
  - deleting a remote branch: `deny`, except `kitchen/*` and `orders/*`;
  - push to `master`: `kitchen`;
  - `--no-verify`, `git reset --hard`, `git clean`, `git stash`: `kitchen`;
  - reading or editing `.env` and `.env.*` (except `.env.example`): `ask`;
  - writing to D:, in each spelling the README knows: `deny`;
  - editing the files that define the checks: `ruff.toml`, `pyrightconfig.json`, `scripts/check.py`,
    `scripts/requirements-check.txt`, `.github/workflows/**`, `.githooks/**`, `.claude/*-baseline.json`,
    `.claude/code-limits.json`, `.claude/file-placement.json`, `.claude/stop-check.json`: `ask`;
  - running `test_chat_lifecycle.py`: `deny`;
  - `set-claude-token` and `check-claude-token` (the `.sh` scripts in `plugins/pr-review/scripts/`, and Mike's
    `set-claude-token` command on the PATH): `ask`;
  - `claude plugin install`, `update` and `uninstall`, and any `claude plugin marketplace` command: `kitchen`.

  Then add, at `kitchen` size, each line of `.claude/kitchen.md`'s list a hook can check that isn't above (for
  example, writing under `~/.claude`). Record each with `decision`. Every rule's `why` is one plain sentence.
- `.claude/settings.json`: `"blast-radius@mike-tools": true` beside the other three.
- One line in `.claude/kitchen.md`'s list saying the blast-radius plugin enforces part of it, and that a refusal
  is never worked around: the ticket is set `blocked`.

**What "ask" means here:** Mike agreed that the check files and `.env` are `ask`. In the kitchen that means
refused. So a ticket whose Scope edits one of those files can't run in the kitchen any more. Say so in the kitchen
file, in one line.

## Rules for this order

- Edit only what each ticket names. B doesn't touch the kitchen plugin; A doesn't touch `.claude/blast-radius.json`
  or `.claude/settings.json`.
- **This machine is short of memory** (cryptorich-web's kitchen runs at the same time, with a copy of the site).
  One cook at a time: A first, then B.
- No `claude plugin` command except `claude plugin validate`.
- **No test may do the real thing.** If a block failed, the test must still be harmless: never run a command that
  would write to D:, push to GitHub, run `test_chat_lifecycle.py`, run a token script, or touch `.env` for real.

## Done means

- `python scripts/check.py` passes; for A, `claude plugin validate plugins/kitchen` passes.
- **B, every rule, through the hook:** the taster feeds the hook (`plugins/blast-radius/scripts/`, as its tests
  do) one tool call per rule as JSON, with this repo's real `.claude/blast-radius.json`, as `cook` and as a session
  with no agent, and shows each answer: deny, ask, or refused for `cook` and allowed for the session. Nothing runs.
- **B, no false alarms:** replay every Bash, PowerShell, Read, Edit and Write call the kitchen made in orders T4, T5
  and T6 through the hook as the agent that made it, from the run logs (`.claude/kitchen/ledger-runs/`, the chef)
  and the subagent transcripts (`~/.claude/projects/C--Users-mnede-Documents-Claude-claude-toolkit/<session>/subagents/`,
  the cooks and tasters; each `.meta.json` names the agent). List every refusal. Each must be one the rules mean to
  refuse; otherwise it's a FAIL.
- **B, live:** in the taster's worktree, where the branch's `.claude/settings.json` switches the plugin on, three
  Haiku runs (`claude -p --agent <name> --model haiku --dangerously-skip-permissions`) show:
  - a force push refused with the rule's name, to a local bare repo in the temp folder (never `origin`);
  - `claude plugin marketplace list` refused for `cook` and run for `probe`;
  - `git status` run.
- **A:** `git grep -n -i "one-way"` lists only the "called one-way doors in older kitchen files" lines and history.

## Merge

On `claude[bot]`'s approval, by this repo's kitchen file. After the merge, the Waiting line says: "plugin update
needed: kitchen" (A).
