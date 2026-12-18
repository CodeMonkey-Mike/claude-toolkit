# Order T15: "Make it a check" (roadmap K8)

_From: Mike, 2026-12-17 ("continue on to K8"). The roadmap item: `C:/Users/mnede/Documents/Claude/workflow-enhancements/ROADMAP.md`,
K8 ("Make it a check"); read it and its "Why" links' notes if you need the idea's source. Model plugins for the
shape: `plugins/kitchen` (agents), `plugins/higgsfield` (skills with `argument-hint`), `plugins/ontology` (a script
with tests, a README, the marketplace entry). Run unattended:
`python plugins/kitchen/scripts/run_order.py .claude/kitchen/orders/t15-make-it-a-check.md`.
**Kitchens at once: two (Mike, 2026-12-17, "open up another kitchen").** social-media's order S12 runs at the same
time, in its own repo; start right away. Memory is short on this machine: one cook at a time here too._

## The idea, in one paragraph

When Mike corrects an agent ("don't do X", "always Y"), a sentence in a CLAUDE.md is the weakest fix: the next agent
may not read it or may not follow it. The strongest fix is a check that fails: a type, a lint rule, a test, a
check-script rule or a hook rule. `/make-it-a-check <the correction>` turns the correction into the cheapest such
check, proves it can fail, and removes the prose it replaces. A small log of mistakes per repo makes repeats
visible: anything that appears twice becomes a check.

## What I want

One plugin, `plugins/make-it-a-check` 0.1.0, off by default like every plugin here, in the marketplace:

1. **The command:** a skill `make-it-a-check` (`argument-hint: "<the correction, in Mike's words>"`). It hands the
   work to a fresh subagent, the plugin's agent `check-maker` (`agents/check-maker.md`), so the session's own context
   doesn't anchor it. The agent, in the repo it is run in:
   - finds where the mistake happens (the file, the rule, the past example if the correction names one);
   - picks the **cheapest hard form**, in this order, and says why the cheaper ones don't fit: a type; a lint rule in
     the repo's existing linter config; a test next to the code; a rule in the repo's check script; a blast-radius
     rule (`.claude/blast-radius.json`) for an action rather than code. It never adds a new tool or dependency for
     this (if only a new tool would do, it stops and says so);
   - writes it, then **plants the mistake once and shows the check fail** (the output), restores it and shows it pass;
   - deletes or shortens the prose rule it replaces (CLAUDE.md, the kitchen file, a skill), leaving at most a pointer
     to the check;
   - logs the mistake (below), and returns a short report: the correction, the check, red then green, the prose
     removed, the log line;
   - follows the repo's own way of changing code (its CLAUDE.md: branch in a worktree, PR), and never pushes to the
     default branch or merges.
   - When the correction is a judgment no check can hold (tone, taste), it says so, adds no fake check, and logs it as
     `prose` with the reason.
2. **The mistake log:** one Markdown file per repo, `docs/agent-mistakes.md` by default; a repo can name another path
   in `.claude/make-it-a-check.json` (`{"log": "..."}`), for repos whose file-placement rules keep `docs/` closed. One
   table row per mistake: date, what happened (one line), the kind of fix (`type`, `lint`, `test`, `check`, `hook`,
   `prose`), and the check's file. A script `scripts/mistakes.py` does the bookkeeping, so the format never drifts:
   - `add --what "..." --kind <kind> [--check <path>]` appends a row (creates the file with its header);
   - `count` prints how many checks have been added (rows whose kind isn't `prose`), the running count in the roadmap;
   - `repeats` lists mistakes logged twice or more whose rows are all `prose`: the "twice becomes a check" list. Two
     rows are the same mistake when the agent says so with `--same-as <row number>` (no fuzzy matching).
3. **On here:** switch the plugin on in this repo's `.claude/settings.json`, with this repo's log where its
   file-placement rules allow it. Note the blast radius: `.claude/settings.json` is `ask`, so with prompts off the cook
   can't edit it. If so, leave that one line to the session and say so in the report (the order still passes).
4. README (what it is, the order of hard forms, the log, how to switch it on), the marketplace entry, and one line in
   this repo's CLAUDE.md where the tools are listed.

## Rules for this order

- One cook at a time (memory is short on this machine).
- No `claude plugin` command except `claude plugin validate`.
- The live proofs run in stand-in repos in the temp folder, made by full path (never `cd <dir> && ...`, the blast
  radius's known hole), with no remote: nothing is pushed.
- No new dependency for the plugin itself: Python standard library for `mistakes.py`, pytest for its tests.

## Done means

- `python scripts/check.py` passes, and `claude plugin validate plugins/make-it-a-check` passes.
- **`mistakes.py`'s tests** cover `add` (new file and existing), `count` (prose rows don't count), `repeats`
  (`--same-as`), and a custom log path; each test fails once on a planted bug in the code it tests, shown, then
  restored.
- **Live, a hard check:** a stand-in repo (a few Python files, a ruff config, a CLAUDE.md with the line "Never use
  print() in lib/; use the logger"). A headless run with the plugin loaded (`claude -p --plugin-dir
  <this worktree>/plugins/make-it-a-check --model sonnet --dangerously-skip-permissions`) is asked
  `/make-it-a-check "don't use print in lib/, use the logger"`. Show: the check it added (expected: ruff's `T201` for
  `lib/` in the ruff config, or say why not), the check failing on a planted `print()` and passing without it, the
  CLAUDE.md line gone or a pointer, the log row, `mistakes.py count` = 1.
- **Live, a judgment:** the same stand-in, asked `/make-it-a-check "write commit messages in a friendlier tone"`. Show:
  no check added, a `prose` row with the reason, `count` still 1.
- **Live, a repeat:** a second `prose` row for the same mistake with `--same-as`, and `repeats` lists it.

## Merge

On `claude[bot]`'s approval and the CI `check`, by this repo's kitchen file.

## How it ended (2026-12-18)

Two tickets, merged as PR #58 (4076076, `mistakes.py`, the mistake log's script, with 63 tests) and PR #59 (d09e927,
make-it-a-check 0.1.0: the `/make-it-a-check` skill, the `check-maker` agent, the README, the marketplace entry, and
this repo's log at `.claude/agent-mistakes.md`). Each was approved by `claude[bot]` on the first review. Over the
whole order: 5 cook rounds (4 on A, 1 on B), 3 taster fails (all on A), 0 review rounds; the chef ran 02:46Z to
04:58Z, at the same time as social-media's orders S12 and D1-4 (the first night with two kitchens).

A's third fail was the chef's own doing: its round-3 ticket asked for "every refusal has a test", a list with no end,
the same mistake as S12's "anything else". Round 4 closed it into six named items and passed. Both tasters repeated
B's three live headless runs (a lint check, a judgment, a repeat) and saw the check go red and green themselves.

The one step the kitchen couldn't do (`.claude/settings.json` is `ask`) was done by the session, as item 3 of this
order says: the plugin is installed at user scope, off there, and switched on here in this PR.

Found, not fixed:
- Claude Code 2.1.352 doesn't load a plugin given with `--plugin-dir` when its `plugin.json` says `defaultEnabled:
  false`; a headless proof also needs `--settings '{"enabledPlugins": {"<name>@inline": true}}'`. This order's command
  and `plugins/stop-check/README.md:77` don't have the flag;
- `plugins/make-it-a-check/agents/check-maker.md:40`: step 6 doesn't say to delete a backup copy the agent makes before
  planting (one run left `/tmp/pricing.bak`);
- `plugins/make-it-a-check/README.md:208` says the CLAUDE.md line was shortened to a pointer; one run deleted it
  instead (both allowed), so "removed or shortened to a pointer" would hold for both; and `README.md:27-28` leaves out
  that a config that is JSON but not one object is also refused;
- `plugins/make-it-a-check/scripts/mistakes.py:101-102`: the fallback when git can't run has no test; `:232`'s
  `DAY.fullmatch` adds nothing the date round trip doesn't already refuse;
- `plugins/pr-review/tests/test_set_claude_token.py:267` failed once under the full parallel check and passed alone
  and on rerun: flaky under load (known on this machine since 2026-12-15).
