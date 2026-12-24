# Order T16: old code within the size limits (roadmap D3)

_From: Mike, 2026-12-20 ("another kitchen for the toolkit for d3"; roadmap Track D, D3, with D6's rule 1). Start it
with `python C:/Users/mnede/Documents/Claude/claude-toolkit/plugins/kitchen/scripts/run_order.py
.claude/kitchen/orders/t16-size-limits.md`.
**Kitchens at once: three (Mike, 2026-12-20).** social-media runs order D1-7 (types) and cryptorich-web runs order W8
(size limits) at the same time, each in its own repo._

**After the memory stop (2026-12-20, about 22:00Z):** all three kitchens were stopped when the machine ran out of memory (Mike's longform render was running too). Mike chose: **one cook at a time in this order** (this overrides the kitchen file's 2), and only two kitchens at once for now. A fresh chef picks the order up from the ledger (chef.md, "Picking up a stopped order"): don't plan again. Stop any build, test run or dev server a ticket started once it has its answer.

## What I want

On 2026-12-12 (roadmap K4) the size limits were switched on for new code: 500 lines a file, 80 a function,
complexity 12, nesting 4 (`.claude/code-limits.json`). What old code already broke was held at its size in
`.claude/code-limits-baseline.json`: 50 entries in 20 files. This order brings 47 of them, in 18 files, within the
limits, so their entries leave the baseline. **What the code does stays exactly the same.**

Two files are left out, and their 3 entries stay:
- **`scripts/check.py`** (`main`, complexity 15). It is a check file on the blast-radius list, so the kitchen can't
  edit it. The session does it by hand later if Mike wants.
- **`plugins/chatgpt-image/scripts/test_chat_lifecycle.py`** (`main`, 141 lines, complexity 44). It is a live test
  against real ChatGPT chats that is never run (Mike's rule), so a split of it could never be proved.

**How to split (D6's rule 1, Mike 2026-12-20, in `CLAUDE.md`'s "Code design"):** one job per function and module.
Reading files, calling a service or a browser, and deciding are separate functions. A long `if/elif` on a kind
becomes a handler table where that is the natural fix (rule 2). A new function takes only the values it uses
(rule 4). Don't split mechanically into `part1`/`part2`: each new function has a name that says its one job.

## The pieces

**Test first, always** (roadmap D3, as order C2 did for coin-research's `token_filter.py`):
1. Before a function is split, a test pins what it does today. The test runs that function on small inputs, with
   every network call, browser, CDP session, subprocess (`yt-dlp`, `ffmpeg`, `claude`) and clock stubbed.
2. The test is green on the code as it is, and it is committed with the split.
3. The split keeps it green.

Where a function's existing tests already pin it, say which ones in the PR instead.

A plugin with no `tests/` folder gets one. `scripts/check.py` runs `plugins/<name>/tests/test_*.py` by itself, with no
list to edit.

| Ticket | Files and entries | Merge gate |
|---|---|---|
| T1 | `plugins/watch/scripts/watch.py` (`main` 203 lines, complexity 46) and `setup.py` (`_read_env_key` 14) | none |
| T2 | `plugins/excalidraw-diagram/references/render_excalidraw.py` (`render` 98 lines, complexity 16) | none |
| T3 | `plugins/higgsfield/skills/higgsfield-voice/`: `_batch_generate.py` (`main` 20), `_cdp.py` (`wait_for_new_mp3` 14, nesting 5), `_gen_model.py` (`main` 23) | none |
| T4 | `plugins/kitchen/scripts/ledger.py` (`render` 14) | yes |
| T5 | `plugins/file-placement/scripts/check_file_placement.py`: the file (1,015 lines) split into modules beside it; `tests/test_check_file_placement.py` (628 lines) split the same way | yes |
| T6 | `check_file_placement.py`'s 12 function entries (`path_reason` 30, `scan_old` 30 and nesting 5, `staged_orphans` 29, `main` 28, `load_rules` 25, `rule_orphan_script` 23, `dead_pointers` 20, `rule_temp_folder` 17, `Ctx.loose` 16, `Known._known` 14, `head_texts` 13). After T5 merges | yes |
| T7 | `plugins/chatgpt-image/scripts/gen_images.py`: the file (987 lines) and its 7 function entries; `gen_batch.py` (`main` 18) | yes |
| T8 | the other chatgpt-image scripts: `chat_delete.py` (4 entries), `delete_chats.py` (4), `reconcile_chats.py` (2), `chat_pool.py`, `list_chats_api.py`, `probe_first_prompts.py`, `chatgpt-open-lint.py` (1 each). After T7 merges if both touch a shared module | yes |

- **Two cooks at once** (this repo's kitchen file), on tickets that share no file.
- **The baseline file is shared,** and it's the only expected conflict. A branch that conflicts with master gets a
  merge round:
  1. merge `origin/master` into it;
  2. take master's baseline;
  3. run `--shrink` again;
  4. check that the diff only removes or lowers.

  No rebase and no force push.
- **The merge gate** is the kitchen file's Merge section. A ticket marked "yes" touches a script other repos run from
  this folder, so it waits until no other repo's kitchen is in the middle of an order. The other two kitchens run
  for hours today. So cook, taste, open the PR and get the review for gated tickets as usual, then hold the merge, and
  meanwhile go on with the ungated ones. A gated PR that waits is not a failure. Record it with `decision` and keep
  checking.

## Rules for this order

- **Behaviour stays the same.** That covers the same outputs, files written, exit codes and messages, and the same
  calls to outside programs with the same arguments, in the same order. A real bug found on the way is reported in
  the PR and in "Found along the way", not fixed.
- **Nothing live.** No network. No real run of any plugin script: no `yt-dlp` download, no ffmpeg on a real video, no
  browser, no CDP, no ChatGPT, no Higgsfield, and no `claude` call.
  - **Never run `test_chat_lifecycle.py`, and never run any chatgpt-image delete or reconcile script.** They act on
    Mike's real ChatGPT chats.
  - A pinning test imports the function and stubs what it calls. If a function can't be pinned without a real run,
    put it on the Waiting line and leave its entry.
- **The size baseline only shrinks**, and only through
  `python plugins/code-limits/scripts/code_limits.py --shrink`, run from the worktree's root. It lowers numbers and
  drops entries, never adds. `.claude/code-limits-baseline.json` is on the blast-radius list, so it is never edited
  by hand. The taster reads its diff: removals and lower numbers only.
- **No new entry and no new limit break:** every new function and module meets every limit in full. New code is
  strictly typed: the type baseline is empty and stays empty. Ruff stays clean.
- **What may change:** the ticket's files; new modules beside them in the same folder; new tests in the plugin's
  `tests/` folder; the plugin's `.claude-plugin/plugin.json` version; and `.claude/code-limits-baseline.json` (by
  `--shrink` only).
  - Don't change `ruff.toml`, `pyrightconfig.json`, `.claude/code-limits.json`, `scripts/check.py` or any other
    blast-radius file.
- **A script other repos run by path keeps its path and its command line.** That covers `check_file_placement.py`,
  `ledger.py` and the chatgpt-image scripts (`CLAUDE.md` lists who runs what). Code moved out of one goes into a
  module beside it that the script imports, so the same command, run from any folder, still works. The kitchen's
  `ledger.py` keeps its exact commands and output (its interface changes only with Mike's OK).
  - `CLAUDE.md`'s proof for these: one read-only run on a caller, before and after, with the same output and exit
    code. For file-placement that is its full scan of a caller repo, which only reads. For `ledger.py` it is a
    `render` of a stand-in ledger in a temp folder, never a real kitchen's ledger. chatgpt-image's scripts have no
    read-only run (each one drives the real ChatGPT), so their pinning tests are the proof, and the PR says so.
- **Plugin versions:** follow `CLAUDE.md`'s table. A change to an agent, skill or hook, or to a script a hook runs,
  bumps the plugin's version, and `claude plugin validate plugins/<name>` passes.
  - The chef never runs `claude plugin update`. After the order, the session updates the user-scope copies.

## Done means

- `python scripts/check.py` passes. It's the full run, before each PR.
- After each ticket, its entries are gone from `.claude/code-limits-baseline.json`. At the end, only the 3 entries of
  `scripts/check.py` and `test_chat_lifecycle.py` are left.
- The pinning tests are committed and green. **The taster shows each one can fail:** it changes one line of the
  function's behaviour in its own worktree, shows the test go red, then restores it.
- The taster reads each split against its old code. Every moved line is moved, not changed, or each change is named
  in the PR.

## Merge

On `claude[bot]`'s approval and a passing CI `check`, with the kitchen file's gate for the tickets marked "yes".

## How it ended (2026-12-24)

Finished 2026-12-24 02:52Z (21:52 ET on 12-23). Thirteen tickets merged, PRs #63 to #75. T6, T7 and T8 were dropped
only because each was split into parts that merged (T6a/T6b, T7a/T7b, T8a to T8d). claude[bot] approved every PR in
its first review round.

47 baseline entries in 18 files are gone. `.claude/code-limits-baseline.json` holds exactly the 3 the order leaves:
`scripts/check.py::main` (complexity 15) and `test_chat_lifecycle.py::main` (complexity 44, 141 lines). What the code
does is unchanged: every split came with pinning tests, each shown red by its taster, plus side-by-side runs of the old
code against the new.

Counts: 22 cook rounds (7 of them merge rounds for the shared baseline file), 7 taster fails (5 only because a cook's
REPORT left out a change that is not a pure move; the chef named those in the PR instead of sending the cook back).

The order ran over four days. Memory stops paused it five times (other apps, mostly browsers), and it waited for
cryptorich-web's W8 and W9 to finish, because its gated merges need no other kitchen mid-order. From 2026-12-20 night
on, Mike's rule was one cook at a time.

After the order, the session updated the user-scope plugin copies: watch 0.1.3-mike.4, excalidraw-diagram
0.1.0-mike.4, higgsfield 1.0.2, file-placement 1.0.4, chatgpt-image 1.0.11. file-placement's Stop hook gives the same
result as 1.0.1 in claude-toolkit, social-media and cryptorich-web.

Open for Mike:
- whether `scripts/check.py::main` (complexity 15) is split by hand;
- whether a tasting that fails only on naming should send the cook back (the chef named the changes in the PR);
- kitchen 0.2.4 (2026-12-16: cooks and tasters may ask the ontology tools) was never installed in the user scope.

60 things were found along the way, kept as they are and listed in the ledger. Real bugs among them, pinned by tests
as they are, not fixed:
- `delete_chats.py` exits 0 when the reconcile could not list the account;
- a mistyped chat id gets a 404, prints "already gone" and counts as deleted;
- `run_reconcile` loses its record on an empty-message error;
- `probe_session` leaves the browser open when `journal_end` raises;
- file-placement crashes on a rules file with a null section, in the Stop hook too (a traceback, not its message);
- a commit is blocked for an old orphan script;
- watch reads another repo's `.env` key for the paid Whisper API when run from that repo;
- higgsfield's `wait_for_new_mp3` never raises `rows_before`, so a long voice job can replay the top card every round.
Also: CLAUDE.md's caller list for `check_file_placement.py` misses coin-research and linkedin-automation, files in
watch and excalidraw-diagram are stored CRLF against `.gitattributes`, and pr-review's timing test fails under load.
