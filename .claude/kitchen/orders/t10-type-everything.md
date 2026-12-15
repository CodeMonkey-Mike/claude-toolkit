# Order T10: every Python file leaves the type baseline

_From: Mike, 2026-12-14 (roadmap Track D, D1). The repo was switched to strict types on 2026-12-12, but the old code
wasn't converted: 878 errors in 35 files sit in `.claude/basedpyright-baseline.json`. coin-research's same order (C4)
is done: 896 errors in about 2 h 40 min, 6 PRs. Type all of it now. Start it with
`python plugins/kitchen/scripts/run_order.py .claude/kitchen/orders/t10-type-everything.md`._

## What I want

Every file in `.claude/basedpyright-baseline.json` reaches zero strict type errors, and the baseline ends with no file
in it. Today:

| Errors | File |
|---|---|
| 163 | `plugins/chatgpt-image/scripts/gen_images.py` |
| 149 | `plugins/file-placement/tests/test_check_file_placement.py` |
| 123 | `plugins/chatgpt-image/scripts/chat_pool.py` |
| 45 | `plugins/higgsfield/skills/higgsfield-voice/_cdp.py` |
| 44 | `plugins/headless-agent/tests/test_headless_agent.py` |
| 34 | `plugins/chatgpt-image/scripts/test_chat_lifecycle.py` |
| 34 | `plugins/chatgpt-image/scripts/reconcile_chats.py` |
| 33 | `plugins/chatgpt-image/scripts/chat_delete.py` |
| 28 | `plugins/kitchen/tests/test_ledger.py` |
| 25 | `plugins/chatgpt-image/scripts/delete_chats.py` |
| 23 | `plugins/chatgpt-image/scripts/gen_batch.py` |
| 22 | `plugins/file-placement/scripts/check_file_placement.py` |
| 18 | `plugins/chatgpt-image/scripts/project_folders.py` |
| 17 | `plugins/higgsfield/skills/higgsfield-voice/verify_tts.py` |
| 14 | `plugins/watch/scripts/transcribe.py` |
| 13 | `plugins/kitchen/scripts/ledger.py` |
| 11 | `plugins/harness-check/tests/test_harness_check.py` |
| 11 | `plugins/chatgpt-image/scripts/generate_image.py` |
| 9 | `plugins/watch/scripts/whisper.py` |
| 9 | `plugins/chatgpt-image/scripts/list_chats_api.py` |
| 8 | `plugins/harness-check/scripts/harness_check.py` |
| 7 | `plugins/watch/scripts/download.py` |
| 5 | `plugins/higgsfield/skills/higgsfield-voice/_gen_model.py` |
| 5 | `plugins/excalidraw-diagram/references/live_preview.py` |
| 5 | `plugins/chatgpt-image/scripts/diag_chatgpt.py` |
| 4 | `plugins/watch/scripts/frames.py` |
| 4 | `plugins/excalidraw-diagram/references/render_excalidraw.py` |
| 3 | `plugins/higgsfield/skills/higgsfield-voice/_batch_generate.py` |
| 2 | `plugins/watch/scripts/setup.py` |
| 2 | `plugins/pr-review/tests/test_set_claude_token.py` |
| 2 | `plugins/headless-agent/scripts/headless_agent.py` |
| 2 | `plugins/chatgpt-image/scripts/probe_first_prompts.py` |
| 2 | `plugins/chatgpt-image/scripts/generate_asset.py` |
| 1 | `plugins/watch/scripts/watch.py` |
| 1 | `plugins/harness-check/hooks/scripts/on_edit.py` |

**What every script does stays exactly the same.** This order adds types and nothing else.

## The pieces

The chef may split them further.
- `chatgpt-image` in two or three tickets (its 13 files hold about half the errors).
- The tests (`file-placement`, `headless-agent`, `kitchen`, `harness-check`, `pr-review`) in one or two.
- The rest, grouped by plugin, in tickets of about five files each.

Tickets touch different files, so two cooks may work at once. A ticket whose PR comes after another ticket's merge
rebases on master and runs `--writebaseline` again before its PR. The baseline file is shared, and that is the only
expected conflict. A plugin touched by two tickets bumps its version in each, from whatever master has by then.

## Rules for this order

- **Types only:** annotations on parameters, returns and variables, type aliases, `TypedDict`s, and imports from
  `typing`.
  - Where a type alone can't clear an error, make the smallest code change that keeps the behaviour, and name it in
    the PR body with its line. For example, `sys.stdout.reconfigure`: the checker doesn't know it on `TextIO`.
- **Nothing that silences the checker:** no `# type: ignore`, no `# pyright: ignore`, and no config change.
  - `Any` and `cast` only where the value really has no known type at that point (parsed JSON, an untyped library).
    Name each one in the PR body.
- **A real bug the types reveal is not fixed.** It goes in the PR body and in the ledger's "Found along the way", for
  Mike.
- **The baselines only shrink.** Each ticket ends with `python -m basedpyright --writebaseline`, run only once the
  check is otherwise clean; its diff shows only removals.
  - `ruff.toml`, `pyrightconfig.json` and `.claude/code-limits.json` don't change.
  - If types push a file past its recorded size in `.claude/code-limits-baseline.json`, keep it within (shorter
    annotations, a type alias). Never raise it.
- **What may change:** only the `.py` files listed above, the type baseline, and each touched plugin's
  `.claude-plugin/plugin.json` version (`CLAUDE.md`: a script a hook runs, or a skill's or agent's file, bumps it).
- **The kitchen's scripts are an interface.** `ledger.py`'s paths, arguments and output stay exactly as they are
  (types only, as everywhere).
- **Nothing live:** no network, and no real run of any script except `python scripts/check.py` and the tests it
  runs. Never run `test_chat_lifecycle.py` or any `chatgpt-image` or `higgsfield` script: they drive Mike's live
  ChatGPT and Higgsfield accounts. Typing them is fine; running them is not.

## Done means

- `python scripts/check.py` passes, and `claude plugin validate plugins/<name>` passes for each touched plugin.
- `.claude/basedpyright-baseline.json` has no file left in it.
- **The behaviour is unchanged, shown by code.** For each changed file, the taster:
  1. parses the old and new versions with Python's `ast`;
  2. strips the types: argument and return annotations; `x: T = v` back to `x = v`; a bare `x: T` dropped;
     `cast(T, v)` back to `v`; imports used only for types; type aliases and `TypedDict` classes;
  3. compares the two.

  Every file comes out identical, or each difference is one the PR body names.
- The taster puts one wrong annotation into each ticket's files, shows the check go red, then restores it.
- **Scripts other repos run** (CLAUDE.md's table):
  - `check_file_placement.py`, `harness_check.py` and `ledger.py` also get one read-only run on a caller, before and
    after, with the same output and exit code. For example, file placement's full scan and harness-check on
    social-media, and `ledger.py show` on a kitchen's ledger.
  - `headless_agent.py` and the `chatgpt-image` scripts get no run, because any run of them is live. The `ast`
    comparison is their proof.

## Merge

On `claude[bot]`'s approval and the CI `check`, by this repo's kitchen file. After the order, the session updates the
touched plugins on this machine.

## Mike, 2026-12-14 night: about 500 this run

Fix about 500 of the 878 this run: tickets A, D, E, F and G (570 errors). B and C wait for a later order.
