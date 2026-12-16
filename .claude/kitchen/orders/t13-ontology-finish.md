# Order T13: finish the ontology plugin

_From: Mike, 2026-12-15. Order T12 (`.claude/kitchen/orders/t12-ontology-plugin.md`, untracked in the main checkout)
built ticket A on `kitchen/t12-a-ontology-core` and was blocked after two failed tastings, with no PR. Both failures
were tracebacks from bad values in `ontology.yaml`, patched one kind at a time. **Mike chose the chef's way out:**
`ontology.yaml` refuses every explicit YAML tag and every anchor and alias up front. T12's ledger was moved aside to
`.claude/kitchen/ledger-<start time>.{json,md}`; read its timeline for both tastings. T12's order is still the brief:
everything it asks holds here, except where this order says otherwise. Run unattended:
`python plugins/kitchen/scripts/run_order.py .claude/kitchen/orders/t13-ontology-finish.md`._

## What I want

Two tickets, as in T12, the second after the first merges.

**A, finish the core.** **Continue on `kitchen/t12-a-ontology-core`** (on GitHub at 1d251fe: three commits, 182
plugin tests, check 13 of 14 with only the known pr-review test failing). Don't start a new branch, and don't rewrite
what's there.
1. **Refuse YAML tags, anchors and aliases.** Loading `ontology.yaml` fails with one plain message, naming the line,
   when the file has any explicit tag (`!!timestamp`, `!!str`, `!foo`, `!<...>`) or any anchor (`&x`) or alias (`*x`).
   No field needs them. Check this before any value is built, so the round-2 crash (a broken character behind
   `!!timestamp`, `onto_yaml.py` construct_date, then `onto_graph.py:88` and `:94`) and a hang from nested aliases
   can't happen. Keep round 2's plain messages for the other bad values.
2. **Two more plain errors**, found in T12's second tasting:
   - `query --file` on a file that isn't UTF-8 (`ontology.py:105`);
   - `build --out` into a folder that doesn't exist (`ontology.py:94`).
3. Write a failing test first for each: one per tag form, an anchor, an alias, nested aliases (finishes quickly),
   and the two errors in 2.
4. The PR opens when the taster passes, with a body that says what the core does, T12's two tastings in a line each,
   and this order's way out.

**B, the rest**, exactly as T12 asks: `glossary` and its part of `check`, the README (written last, so it describes
what A and B built, including that tags, anchors and aliases are refused and why), and the remaining tests.

## Rules for this order

T12's rules, with these changes:
- **The pr-review terminal test**
  (`plugins/pr-review/tests/test_set_claude_token.py::test_terminal_a_paste_before_the_prompt_is_hidden_and_thrown_away`)
  fails every time on this machine, on master too (T12's taster, 3 of 3). It isn't a taster fail for this order:
  CI on the PR is its gate. Don't touch it.
- **The taster's bar for bad input:** the promise is "a plain message for each failure the order or the README
  names", not "no input at all can crash it". A new odd input outside those that still crashes is **not** a FAIL: it
  goes on the taster's "Outside the ticket" line and into Found along the way, unless it is a tag, anchor or alias.
- Anything Mike must decide goes on the Waiting line as a question.

## Done means

T12's "Done means" in full, plus: the taster writes its own `ontology.yaml` with a `!!timestamp` tag on a broken
date, another with an anchor and alias, and shows each refused with a plain message naming the line, no traceback.

## Merge

As T12 says. Order W7 in cryptorich-web follows, with the session wiring the check in by hand.

## How it ended (2026-12-16)

Both tickets merged: A, the core, as PR #52 (T12's branch with tags, anchors and aliases refused, taster PASS on the
first tasting), and B, the glossary, its part of `check` and the README, as PR #53 (one taster fail on a README
sentence, then PASS). Each was approved in its first review round. The first run was stopped by low memory in the
middle of B; a second run picked it up from the ledger. Waiting on Mike: whether the glossary should keep leaving
retired terms out. Seven small things found along the way are in the ledger, not fixed.
