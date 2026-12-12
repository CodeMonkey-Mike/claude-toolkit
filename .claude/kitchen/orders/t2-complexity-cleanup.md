# Order T2: four functions back under the complexity limit

_From: Mike, 2026-12-12. The first order on kitchen 0.2.0's models (roadmap K12) and one of the K4 baseline
clean-ups. Run unattended: `python plugins/kitchen/scripts/run_order.py .claude/kitchen/orders/t2-complexity-cleanup.md`.
The session that started it may stop the chef partway on purpose and pick the order up again, to test the pick-up._

## What I want

Four functions in `.claude/code-limits-baseline.json` come under the complexity limit (12), and their entries leave
the baseline. What each function does stays exactly the same.

- `plugins/harness-check/scripts/harness_check.py::run` (13)
- `plugins/harness-check/hooks/scripts/on_edit.py::main` (13)
- `plugins/stop-check/scripts/stop_check.py::check_repo` (16)
- `plugins/stop-check/scripts/stop_check.py::run_check` (20)

## The pieces

Two tickets. They touch different plugins, so they can cook at the same time.

- **H: harness-check.**
  - Edit only: `plugins/harness-check/scripts/harness_check.py`, `plugins/harness-check/hooks/scripts/on_edit.py`,
    the tests in `plugins/harness-check/tests/`, the version in `plugins/harness-check/.claude-plugin/plugin.json`
    (1.1.0 to 1.1.1: a hook runs both files, and `CLAUDE.md` says why that needs a new version), and
    `.claude/code-limits-baseline.json`.
  - The interface doesn't change: the arguments, the PASS or FAIL line, the exit codes, and what the hook reads and
    prints. social-media and linkedin-automation run `harness_check.py` from this folder (`CLAUDE.md`). Show it: run
    it read-only on both with `--root C:/Users/mnede/Documents/Claude/social-media` and
    `--root C:/Users/mnede/Documents/Claude/linkedin-automation`, before and after the change. The results must
    match.
- **S: stop-check.**
  - Edit only: `plugins/stop-check/scripts/stop_check.py`, the tests in `plugins/stop-check/tests/`, the version in
    `plugins/stop-check/.claude-plugin/plugin.json` (0.1.1 to 0.1.2), and `.claude/code-limits-baseline.json`.
  - The hook's behaviour doesn't change: the exit codes, what goes to stderr, the `systemMessage` warning, and when
    the state file is kept or cleared. All four kitchen repos run this hook.

## Rules for this order

- The baseline changes only through `python plugins/code-limits/scripts/code_limits.py --shrink`, run after the
  clean-up. No limit goes up, and no other entry may change. If `--shrink` would change another entry, stop and put
  it on the Waiting line.
- `.claude/basedpyright-baseline.json` may only shrink (`CLAUDE.md`). A refactor that adds a type error fixes it.
- No `claude plugin` command except `claude plugin validate`. After each merge, put "plugin update needed: <name>" on
  the Waiting line; a session runs the update.
- H touches `plugins/harness-check/scripts/`, so its merge waits for the kitchen file's three conditions. S merges on
  the approval alone.
- Anything else a ticket needs goes on the Waiting line.

## Done means

- `python scripts/check.py` passes, including code limits with the four entries gone.
- `claude plugin validate plugins/<name>` passes for each ticket's plugin.
- For each ticket, the taster breaks one branch of each refactored function in its own worktree, shows an existing or
  new test going red, then restores it. A function whose branches no test reaches gets a test in the same ticket.
- H: the taster repeats the before-and-after runs on social-media and linkedin-automation.

## Merge

On `claude[bot]`'s approval, by this repo's kitchen file.
