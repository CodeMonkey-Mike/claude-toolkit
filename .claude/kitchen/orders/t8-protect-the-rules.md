# Order T8: the blast-radius rules protect themselves

_From: Mike, 2026-12-13, roadmap K3. Order T7 switched the blast-radius plugin on here (PRs #32 and #33), but
nothing stops an agent from editing `.claude/blast-radius.json` or switching the plugin off in
`.claude/settings.json`. Mike said yes to "ask first" for both, here and in cryptorich-web (its order W6 does the
same there). Run unattended:
`python plugins/kitchen/scripts/run_order.py .claude/kitchen/orders/t8-protect-the-rules.md`._

## What I want

One ticket, one small change:

- In `.claude/blast-radius.json`, add `.claude/blast-radius.json` and `.claude/settings.json` to the `check-files`
  rule's paths. Its `why` becomes one plain sentence naming the checks and the blast-radius rules, so that no agent
  loosens a check or a rule, or switches the plugin off, without Mike.
- Make this the last edit to that file: once it's in, the branch's own rules refuse a cook's further edits to it.

## Rules for this order

- One cook at a time (memory is short on this machine, and cryptorich-web's kitchen is running too).
- Edit only `.claude/blast-radius.json`. No plugin code, no version bump (no agent, skill, hook or script changes).
- No `claude plugin` command except `claude plugin validate`.
- **No test may do the real thing:** nothing that pushes, deletes a branch, or edits `~/.claude`.

## Done means

- `python scripts/check.py` passes, with its output shown.
- **Through the hook:** the taster feeds the hook (the plugin's scripts, as its tests do) JSON tool calls with the
  branch's real `.claude/blast-radius.json`: an Edit and a Write of each of the two files, as `cook` (refused, with
  the rule's name) and as a session with no agent (`ask`); and an edit of one existing `check-files` path, to show the
  old paths still work. Nothing runs.
- **No new false alarms:** replay every Edit and Write call the kitchen made in orders T5 to T7 through the hook as
  the agent that made it (`.claude/kitchen/ledger-runs/` for the chef; the cooks' and tasters' transcripts under
  `~/.claude/projects/C--Users-mnede-Documents-Claude-claude-toolkit/<session>/subagents/`). A refusal of an edit to
  `.claude/blast-radius.json` or `.claude/settings.json` is now meant (T7 wrote them): list each. Any other new
  refusal is a FAIL.

## Merge

On `claude[bot]`'s approval and the CI `check`, by this repo's kitchen file.
