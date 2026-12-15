# Order T11: the last chatgpt-image files leave the type baseline

_From: Mike, 2026-12-15 ("can you do the remaining type fixes on the toolkit"; roadmap Track D, D1). Order T10
typed 593 of the toolkit's 878 old errors (PRs #42 to #46). Mike capped that run at about 500, so its tickets B and C
waited. This order is those two tickets. Start it with
`python plugins/kitchen/scripts/run_order.py .claude/kitchen/orders/t11-type-chatgpt-image.md`._

## What I want

Every file left in `.claude/basedpyright-baseline.json` reaches zero strict type errors, and the baseline ends with no
file in it. Today, on master 0a8fbf3 (285 errors in 10 files, all in `plugins/chatgpt-image/scripts/`):

| Errors | File | Ticket in T10 |
|---|---|---|
| 155 | `gen_images.py` | B |
| 21 | `gen_batch.py` | B |
| 11 | `generate_image.py` | B |
| 5 | `diag_chatgpt.py` | B |
| 2 | `generate_asset.py` | B |
| 2 | `probe_first_prompts.py` | B |
| 34 | `reconcile_chats.py` | C |
| 25 | `delete_chats.py` | C |
| 22 | `test_chat_lifecycle.py` | C |
| 8 | `list_chats_api.py` | C |

**What every script does stays exactly the same.** This order adds types and nothing else.

## The pieces

- **B, the generators (196 errors).** T10's cook already did this work, but no taster ever checked it. It's on GitHub
  as `kitchen/t10-b-chatgpt-generators` (48e415a types, f04739a the baseline), built on A's branch before A merged.
  Its worktree, `.claude/worktrees/agent-adac3919ab37684da`, was kept. Carry that work on: merge `origin/master` into
  it (or start a fresh branch from master and bring the work over), prove it as T10's rules ask, and open its PR. Once
  the work is safe on the new branch, remove the old worktree and its local branches.
- **C, the chat tools (89 errors).** Nothing has been cooked yet. No C file imports a B file, and no B file imports a
  C file, so B and C may cook side by side.
- Both bump `chatgpt-image`'s version, so whichever PR merges second first merges `origin/master` into its branch.
  It then runs `--writebaseline` again (the baseline and `plugin.json` are the expected conflicts).

## Rules for this order

T10's rules, unchanged. They're repeated here because T10's order file sits in the repo's history:

- **Types only:** annotations on parameters, returns and variables, type aliases, `TypedDict`s, and imports from
  `typing`.
  - Where a type alone can't clear an error, make the smallest code change that keeps the behaviour, and name it in
    the PR body with its line. T10 already made these fixes, so reuse them:
    - `sys.stdout.reconfigure` gets the `isinstance(stream, io.TextIOWrapper)` guard;
    - a private name used from another module gets a public alias beside its definition;
    - an `assert x is not None` goes only where the code already guarantees the value is set.
- **Nothing that silences the checker:** no `# type: ignore`, no `# pyright: ignore`, and no config change.
  - `Any` and `cast` only where the value really has no known type at that point (parsed JSON, an untyped library).
    Name each one in the PR body.
  - The registry records stay `Entry = dict[str, Any]`, as T10's A left them (the ledger's T10 decision says why).
- **A real bug the types reveal is not fixed.** It goes in the PR body and in the ledger's "Found along the way", for
  Mike. T10 already reported the `str(e).splitlines()[0]` IndexError in these scripts' handlers, so don't report it
  again. Just leave it as it is.
- **The baselines only shrink.** Each ticket ends with `python -m basedpyright --writebaseline`, run only once the
  check is otherwise clean; its diff shows only removals.
  - `ruff.toml`, `pyrightconfig.json` and `.claude/code-limits.json` don't change.
  - If types push a file past its recorded size in `.claude/code-limits-baseline.json`, keep it within (shorter
    annotations, a type alias). Never raise it.
- **What may change:** only the `.py` files listed above, the type baseline, and
  `plugins/chatgpt-image/.claude-plugin/plugin.json`'s version (each ticket bumps it from whatever master has).
- **Nothing live:** no network, and no real run of any script except `python scripts/check.py` and the tests it
  runs. **Never run `test_chat_lifecycle.py` or any other `chatgpt-image` script:** they drive Mike's live ChatGPT
  account. Typing them is fine; running them is not.
- **The known flaky test:** `plugins/pr-review/tests/test_set_claude_token.py`'s terminal test fails on this machine
  under load (T10's tasters, and once even when run alone), but it passes in CI. It isn't a taster fail for this
  order; CI on the PR is its gate.

## Done means

- `python scripts/check.py` passes (apart from the flaky test above, which CI decides), and
  `claude plugin validate plugins/chatgpt-image` passes.
- `.claude/basedpyright-baseline.json` has no file left in it.
- **The behaviour is unchanged, shown by code.** For each changed file, the taster:
  1. parses the old and new versions with Python's `ast`;
  2. strips the types: argument and return annotations; `x: T = v` back to `x = v`; a bare `x: T` dropped;
     `cast(T, v)` back to `v`; imports used only for types; type aliases and `TypedDict` classes;
  3. compares the two.

  Every file comes out identical, or each difference is one the PR body names.
- The taster puts one wrong annotation into each ticket's files, shows the check go red, then restores it.
- No `chatgpt-image` script gets a run: any run of them is live. The `ast` comparison is their proof.

## Merge

Merge on `claude[bot]`'s approval and a passing CI `check`, as this repo's kitchen file says. `chatgpt-image`'s
scripts are run by other repos, so the kitchen file's merge gate applies. Mike runs one kitchen at a time, so no other
order should be running. After the order, the session updates `chatgpt-image` on this machine.

## How it ended (2026-12-15)

B and C merged as PRs #48 and #49. Seven errors were left: other files used private names from `chat_delete.py` and
`chat_pool.py`. The "What may change" line above didn't list those two files, so the chef stopped and asked. That
line was the session's wording, not Mike's. Mike had asked for all the remaining type fixes, so the session made the
last change itself, by hand, in the same PR as this file:
- `chat_delete.py` got public aliases;
- `chat_pool.py`'s `_now_iso_z` became `now_iso_z`, because that file is at the 500-line limit.

The type baseline ended empty.
