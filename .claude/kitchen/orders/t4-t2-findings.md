# Order T4: what T2's tasters found

_From: the session Mike left in charge, 2026-12-12, picked from order T2's "Found along the way". Run unattended:
`python plugins/kitchen/scripts/run_order.py .claude/kitchen/orders/t4-t2-findings.md`._

## What I want

1. harness-check's tests prove what they claim and don't depend on this machine:
   - `test_hook_uses_the_sessions_project_for_the_limits` (in `plugins/harness-check/tests/test_harness_check.py`)
     stays green when the hook ignores `CLAUDE_PROJECT_DIR`, because the hook finds the same project through its
     limits file. Make it go red when the hook ignores the variable, or remove it if a newer test (T2's, near line
     395) already proves that. Say which in the PR. Its local `import os` goes either way.
   - The tests that run the script over a whole project (`run_cli` without named files, such as those near lines 80
     and 161) read the real `~/.claude/projects` for the memory index. They get a fake home, the way T2's
     `fake_memory_index` does, so no test reads this machine's home folder.
   - `plugins/harness-check/README.md` says "(42 tests)"; there are 55 now. Drop the number, so it can't go stale.
2. The chef opens a pull request with `--head <the ticket's branch>`. Every repo's kitchen file gives a
   `gh pr create` command without it, and the chef runs it from the main checkout, which is on the default branch.
   T2's chef had to add it itself. Fix it once, in `plugins/kitchen/agents/chef.md`, not in each repo's kitchen file.
3. This repo's `.claude/kitchen.md` says the check command runs "every plugin's tests and the file-placement scan, in
   under two minutes". `scripts/check.py --list` shows what it really runs (also Ruff, strict types, code limits and
   harness-check), and it took about 131 seconds in T2. Say what it runs, in a way that doesn't go stale.

## The pieces

Two tickets; they touch different files and can cook at the same time.

- **A: harness-check's tests and README** (item 1). Edit only: `plugins/harness-check/tests/` and
  `plugins/harness-check/README.md`. No change to the scripts, so no new version.
- **K: the kitchen** (items 2 and 3). Edit only: `plugins/kitchen/agents/chef.md`, the version in
  `plugins/kitchen/.claude-plugin/plugin.json` (0.2.0 to 0.2.1: Claude Code loads the chef from its plugin cache), and
  `.claude/kitchen.md`.

## Rules for this order

- No `claude plugin` command except `claude plugin validate`. After K merges, put "plugin update needed: kitchen" on
  the Waiting line.
- `plugins/kitchen/scripts/` is not touched: `ledger.py` and `run_order.py` are an interface.
- Anything else goes on the Waiting line.

## Done means

- `python scripts/check.py` passes.
- A: the taster makes the hook ignore `CLAUDE_PROJECT_DIR` in its own worktree and shows a test go red, then restores
  it; and shows no test reads the real home (for example by pointing `HOME` and `USERPROFILE` at an empty folder for
  one run, or by the fake-home fixture's own test).
- K: `claude plugin validate plugins/kitchen` passes; the taster quotes the chef's new line and checks that `gh pr
  create --help` takes `--head`.

## Merge

On `claude[bot]`'s approval, by this repo's kitchen file.
