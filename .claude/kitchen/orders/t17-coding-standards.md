# Order T17: old code follows the coding standards (roadmap D6)

_From: Mike, 2026-12-24: "After CryptoRich is done, you can do it alongside the social media kitchens", then "just one
kitchen each". Start it with `python
C:/Users/mnede/Documents/Claude/claude-toolkit/plugins/kitchen/scripts/run_order.py
.claude/kitchen/orders/t17-coding-standards.md`._

**One cook at a time, and one taster at a time.** This overrides the kitchen file's 2. Social-media runs one kitchen
beside this one, and Mike is using the PC.

**Memory:** the CryptoRich kitchens ran this PC out of memory twice on 2026-12-24, and every kitchen stopped.
- `python scripts/check.py`, any pytest run over more than one file, and any install are heavy runs: one at a time in
  this order, and only with more than 5.5 GB free (corrected the same day: the session's 9 GB came from CryptoRich's
  Node runs; the full check here and social-media's quick check, both at once, took 1.6 GB with Mike's browser open):
  `powershell -NoProfile -Command "'{0:N1}' -f ((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB)"`.
- If memory stays under that for 15 minutes, say so in the ledger and keep waiting.
- Every agent stops what it started before it reports.

## What I want

`CLAUDE.md`'s "Code design" has four rules for functions and modules. New code follows them since 2026-12-20, and
order T16 did rule 1 for the old code. This order does the rest. On 2026-12-24 the session scanned all 89 scripts, read each candidate, and
found 22 places and one hidden type error. **What the code does stays the same**, except as T2 says.

- **Rule 2 (extend, don't edit):** a chain of ifs on a name becomes a table of handlers: 4 places.
- **Rule 3 (a wrapper keeps the promise):** no place breaks it. Nothing to do.
- **Rule 4 (only what it uses):** a function that reads one key or field takes that value instead: 18 places.
- **The hidden type error:** one `type: ignore`, fixed for real (Mike, 2026-12-18: errors are fixed, never declared
  away).

## The pieces

Line numbers are from master at c9cd8ca.

| Ticket | Plugin | Places | Merge gate |
|---|---|---|---|
| T1 | `watch`, `away-check` | rule 2: `watch/scripts/frames.py:228` (the command line's options) and `watch/scripts/setup.py:288` (what to do on each system); the type error: `away-check/scripts/away_check.py:272` | none |
| T2 | `higgsfield` | rule 4: `skills/higgsfield-voice/_batch_generate.py:102` `fill_prompt` and `:116` `generate_chunk`; `_gen_model.py:90` `type_prompt` and `:131` `generate_chunk` | none |
| T3 | `ontology` | rule 4: `scripts/onto_check.py:119` `place_findings`; `onto_glossary.py:69` `glossary_lines`; `onto_mcp.py:166` `matches`, `:172` `chosen`, `:183` `unknown` (each takes the terms) and `:228` `term_reply` (takes the ontology) | none |
| T4 | `blast-radius` | rule 2: `scripts/git_checks.py:283` `discard_work` and `shell_calls.py:129` `inner_script`; rule 4: `blast_radius.py:241` `kitchen_caller`, `git_checks.py:201` `branch_of`, `path_match.py:128` `inside` and `:146` `samples` | none |
| T5 | `harness-check`, `chatgpt-image` | rule 4: `harness-check/scripts/harness_check.py:157` `check_agent`; `chatgpt-image/scripts/delete_chats.py:130` `print_last_reconcile`, `gen_images.py:223` `_diag_shot`, `reconcile_chats.py:153` `review_reason` | yes |

In that order, each from `origin/master` after the one before it merged. A gated ticket is the last one, so nothing
waits for it.

**T1, `frames.py`:** the options, their defaults and what an unknown option does (it is skipped) stay as they are.
`argparse` refuses unknown options, so it isn't the answer unless a test shows the same behaviour.

**T2 changes one thing on purpose:** today a chunk without a "file" fails only after GENERATE was clicked, so the
credits are spent, and one without a "text" fails after the prompt field was cleared. When the caller passes the
value, both fail before that step. T16's tests pin today's order (`tests/test_batch_generate.py`, "a chunk with no
"file" or no "text"", and the same in `tests/test_gen_model.py`): they change first and are shown red on the old code.

**T4 is the hook that guards every repo.** Before and after, the same answers for every sample call in its tests, and
the taster tries at least 30 more calls of its own on both versions, side by side.

**Looked at and left as they are:** the functions that share one signature because a table or a library calls them (the
file-placement rules, the `cmd_` functions, event handlers), the ones that read or fill their own object (`ledger.py`'s
`ticket` and `event`, `add_word`, `_push_retired`), and `_download_answer`, `_rename_back` and `_report_healed`, which
need the record inside their `try` or read it twice.

## Rules for this order

- **Test first.** Where a place has no test, one pins what it does today, green on the old code, committed with the
  change. Where a test exists, the PR names it.
- **Nothing beyond the 23 places.** Anything else goes in the ledger's Found list, unfixed.
- **Nothing live:** no network, no browser, no `claude` call, no Higgsfield, no ChatGPT, and no real run of a script on
  the blast-radius list. Never run `test_chat_lifecycle.py` or a chatgpt-image delete or reconcile script.
- **Paths, command lines and output stay the same.** Other repos run these scripts by path.
- **The type baseline stays empty and the size baseline only shrinks.** No new `type: ignore`, `noqa` or exception.
- **Not touched:** `ruff.toml`, `pyrightconfig.json`, `.claude/code-limits.json`, `scripts/check.py`, or any other
  blast-radius file. If a guarded edit is refused, set the ticket `blocked` and go on.
- **Plugin versions:** follow `CLAUDE.md`'s table; `claude plugin validate plugins/<name>` passes. The session updates
  the installed copies after the order, never the kitchen.

## Done means

- `python scripts/check.py` passes, the full run, before each PR.
- **The taster shows each test can fail:** it breaks one line of each changed function in its own worktree, sees the
  test go red, and restores it.
- Each PR says "Roadmap D6" and names its places.

## Merge

On `claude[bot]`'s approval and a passing CI `check`. T5 also waits for the kitchen file's gate, which stays closed as long
as social-media's order runs: cook it, taste it, open its PR and get the review, then record with `decision` that only the
gate is left, and end the run. The session merges it when the gate opens.
