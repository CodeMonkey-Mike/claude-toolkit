# Order T0: smoke test, the README says where the kitchen is on

_From: the kitchen rollout, Phase 1 step 4 (2026-12-11). This is the first order in this repo: one tiny real ticket,
run end to end (cook, taster, PR, `claude[bot]`, merge, fast-forward, clean-up), to prove the toolkit's kitchen works
before a real order. Start the chef in the repo with `claude --agent chef` and give it this file's path._

## What I want

The root `README.md` table, "On in" column, row `kitchen`: it names both repos the kitchen is on, `social-media` (the
pilot) and `claude-toolkit` (since 2026-12-11).

## The pieces

One ticket. Nothing else.

## Rules for this order

- Edit only: `README.md`, and in it only that one table cell. Don't touch any other file.
- It is a doc change, so there is no test to add; the taster's "can fail" line is n/a.

## Done means

- The cell names both repos.
- `python scripts/check.py` passes.

## Merge

On `claude[bot]`'s approval, by this repo's kitchen file.
