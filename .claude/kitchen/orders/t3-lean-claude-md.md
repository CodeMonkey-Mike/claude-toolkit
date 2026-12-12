# Order T3: a lean CLAUDE.md

_From: Mike, 2026-12-12, roadmap K2 (a lean CLAUDE.md, under 100 lines). Run unattended:
`python plugins/kitchen/scripts/run_order.py .claude/kitchen/orders/t3-lean-claude-md.md`._

## What I want

`CLAUDE.md` stays under 100 lines and holds only what an agent can't learn by reading the repo, plus these parts:

1. **Run, check, verify, and done.** The check command is there today. Add the definition of done in one line:
   "`python scripts/check.py` passes and you show its output", plus the proof the table below asks for.
2. **A proof table:** each kind of change in this repo, and what counts as proof. `.claude/kitchen.md` ("How a
   change here is proved") has the rows today: a new or changed test, a change to a script, a change to an agent,
   skill or hook. Add a row for a script other repos run from this folder (the before-and-after run on a caller,
   read-only), and any other kind of change this repo really has.
3. **A glossary:** 20 to 40 things in this repo, one line each, with the one name to use for each (a plugin, the
   marketplace, the kitchen and its order, ticket, ledger, chef, cook and taster, a baseline, and so on). Take the
   name the code and the files use. Where they call one thing by different names, use the one used most, and list
   the others in the PR body so Mike can correct the choice.
4. **Five plain lines:**
   - When a rule in this file changes a decision, name the rule in your reply.
   - The ask is the slow path: when the answer can be observed (run the test, read the script), find out instead of
     asking. Ask only for design or preference calls, and for anything this file says needs Mike's OK.
   - Report what blocks you instead of claiming success.
   - No tautological tests: a test that can only pass, or that repeats the code's own expression, proves nothing.
   - (The fifth is the definition of done, item 1.)

## The test for each line

Could an agent find this by reading the repo? Then it goes (the folder layout, what a plugin obviously does:
`README.md` lists them). What stays: the command that runs the check, the thing nothing in the code references (such
as which other repos run which scripts from this folder), the command that looks safe and isn't, a mistake made
twice. No IMPORTANT or NEVER in capitals: a rule is a plain sentence.

## Rules for this order

- One ticket. Edit only: `CLAUDE.md`, and `README.md` if a line people need moves there. `.claude/kitchen.md` stays
  as it is.
- **No rule is lost.** A line that says never, don't, only, or "needs Mike's OK" stays, in plain words, unless a hook
  or check already enforces the same rule. Then the PR body names that hook or check. The list of scripts other repos
  run from this folder, and the rule that their paths, arguments and output are an interface, stay.
- This repo is public: the glossary and the PR hold no private names, paths outside the repo, or email addresses
  other than the no-reply one.
- The PR body has two lists:
  - every line that left `CLAUDE.md`, with where an agent finds it now (a file and line) or where it moved;
  - every "don't" line that a hook or check could enforce instead of a sentence, as candidates for roadmap K3 and
    K8. This order builds none of them.
- Anything else goes on the Waiting line.

## Done means

- `CLAUDE.md` is under 100 lines (`wc -l`), and `python scripts/check.py` passes.
- The taster reads the old file and the new one side by side and shows:
  - each rule of the old file is in the new one, or enforced by the hook or check the PR names (it opens that
    hook or check and quotes the line that does it);
  - each removed line is where the PR says (it opens five of them);
  - five glossary names, picked by the taster, are the names the files use (`git grep` counts).

## Merge

On `claude[bot]`'s approval, by this repo's kitchen file.
