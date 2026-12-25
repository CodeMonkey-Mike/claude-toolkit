# Order T18: the small bugs the cooks found, and the last coding standards

_From: Mike, 2026-12-24, 10:02 PM: "open up 4 kitchens for the toolkit repo, so we can give the toolkit repo highest
priority". Start it with `python
C:/Users/mnede/Documents/Claude/claude-toolkit/plugins/kitchen/scripts/run_order.py
.claude/kitchen/orders/t18-found-bugs.md`._

**Four cooks at once, and up to two tasters.** This overrides the kitchen file's 2. Four cooks may run only on four
different plugins or, inside blast-radius and chatgpt-image, on tickets that share no script (the table says which).

**Memory:** a heavy run is `python scripts/check.py`, a pytest run over more than one file, or an install. At most two
at once in this order, each started only with more than 5.5 GB free:
`powershell -NoProfile -Command "'{0:N1}' -f ((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB)"`.
If it stays under that for 15 minutes, say so in the ledger and keep waiting. Every agent stops what it started before
it reports.

**Three tests go by the clock:** the `test_terminal_...` tests of `pr-review` drive a real terminal, and two of them
failed on 2026-12-24 only because the PC was busy. When nothing but these is red, run `python scripts/check.py --only
pr-review` once more, alone. Green then counts as green, and the ledger says so.

## What I want

While orders T16 and T17 ran, the cooks and tasters wrote down about 20 bugs they were not allowed to fix. This order
fixes them, and closes the last places that break `CLAUDE.md`'s "Code design" or a size limit.

Each line below was read in the code or shown in memory by a chef, but check it on `origin/master` before you fix it.
One that turns out to be no bug is reported, not "fixed". Line numbers are from master at 6de5cff.

## The pieces

| Ticket | Scripts | After | Merge gate |
|---|---|---|---|
| T1 | `blast-radius`: `shell_calls.py`, `shell_words.py` | | none |
| T2 | `blast-radius`: `git_checks.py` | | none |
| T3 | `blast-radius`: `path_match.py` | | none |
| T4 | `higgsfield` | | none |
| T5 | `ontology` | | none |
| T6 | `watch`, `harness-check` | | yes |
| T7 | `chatgpt-image`: the 9 scripts with `splitlines()[0]` | | yes |
| T8 | `chatgpt-image`: `test_chat_lifecycle.py` | T7 | yes |

Start with T1, T2, T4 and T5, then T3, T6, T7. A gated ticket never holds another one up, except T8.

### T1: commands the guard doesn't read (it lets them through)

- `shell_calls.py`, `cmd_script` knows `/c`, `/k` and `/r` only. Git Bash users often write `cmd //c "..."`: read
  `//c`, `//k` and `//r` the same way.
- A script given to `cmd` as a heredoc isn't read, while one given to `bash` is. Read it.
- `fish` is in no table of shells. `fish -c "..."` is read like `bash -c "..."`.
- `shell_words.py:232`: a bash command that ends in an unfinished `<<` crashes the hook (IndexError), and the whole
  command is let through with one warning. Git Bash does run the lines before it, so they must be judged as usual.

### T2: a push from a second repo, and rule 4

- `git_checks.py:92`: the hook reads the current branch once per call, so only the first repo's branch is known. From
  a kitchen worktree, `git push && git -C ../../.. push` isn't refused, though the second push alone is. Each repo gets
  its own branch, read once per repo.
- Rule 4: `add_refspec` and `destinations` read only `git.where`: they take that value.

### T3: deletes the guard doesn't see, and rule 4

- `path_match.py:176`: a delete of `/` or `/*` meets no rule, while a delete of `/c` or `/d` does.
- `path_match.py:146`, `samples`, stands for a glob with one path only. With `{src,app}/secret/**` a delete of `src` is
  refused and one of `app` is let through; with `**/keys/*.pem` a delete of `keys` is refused and one of `deep/keys` is
  let through. A `**/` rule can't list every folder that might hold the file. Fix the `{a,b}` case. For `**/`, look at
  the folder that is being deleted when it exists on disk, bounded (never a whole drive, never slower than 0.2 s), and
  let README.md's "What it does not catch" name what is left.
- Rule 4: `names` and `reaches` read only `place.roots`: they take that value.

**T1 to T3 change the hook that guards every repo.** For every ticket:
- before and after, the same answers for every sample call in its tests, except the ones the ticket fixes;
- the taster tries at least 30 more calls of its own on both versions, side by side, among them 10 harmless ones that
  look like the fixed ones. A harmless command that is refused is a fail, just as much as a harmful one let through;
- README.md's "What it does not catch" is right after it.

### T4: credits spent for nothing

- `_batch_generate.py:130` and `_gen_model.py:142`: a chunk whose "file" or "text" is there but null, empty or not a
  text still gets past the gate, and fails with a TypeError after the credits are spent. Refuse it before GENERATE, as
  a missing one is since T17.
- `_gen_model.py:133`: when the CLI listing before GENERATE fails, `list_tts() or []` leaves "before" empty. The first
  poll then takes an old finished take for the new one, saves it under this chunk's name and records it as ok. When
  the listing fails, try it once more, and if it fails again, stop before GENERATE with a clear line.

### T5: rule 4, and two small ones

- Rule 4: `onto_mcp.py` `not_one` and `term_reply`, and `onto_glossary.py` `glossary_problems`, take the whole ontology
  and read only its terms: they take the terms. T17's order asked for the ontology in `term_reply`; that was wrong.
- `onto_mcp.py:185`: when two ids differ only in letter case, a near miss suggests only the later one. Suggest both.
- `onto_mcp.py:201`: no test holds the source line of a suggested id that has capitals. Add it.

### T6: three small ones

- `watch/scripts/frames.py:272`: its own command line doesn't cap `--fps` at `MAX_FPS`, as `watch.py:119` does. Cap it.
- `watch/tests/test_frames_command_line.py`: add the two rows that T17's T1 taster wrote out (`--max-frames` with
  `--start`, and `--fps 0`). They are in this repo's ledger, 2026-12-24 22:07:02Z.
- `harness-check/scripts/harness_check.py:90`: a limits file that isn't valid UTF-8 ends in a traceback and exit 1.
  Every other bad limits file ends in "bad limits file" and exit 2. So does this one.

### T7: an error without a message

- `str(e).splitlines()[0]` stands on 28 lines in 9 scripts of `chatgpt-image/scripts`. An exception with no message
  gives an empty list there, so the `except` itself raises an IndexError, also where a comment promises "never raises".
  One small helper gives an error's first line, and the exception's class name when there is none. Every place uses it,
  and keeps its own cut (`[:80]` and the like) and wording.
- `tests/test_gen_one_send.py:115`: its error has 100 letters before the second line, so the cut at 80 hides that line
  and the test can't fail. Give it a short first line.

### T8: the last function over a size limit

`test_chat_lifecycle.py`'s `main` has 141 lines and complexity 44. It is a test that a person runs against Mike's live
ChatGPT account, and an early version once deleted seven real chats. **It is never run in this order, by anyone.**

- First pin it with stand-ins for `chat_pool`, `chat_delete`, `reconcile_chats` and the browser: the same calls, in the
  same order, with the same arguments, and the same printed lines and exit code, for a run where everything passes and
  for each step that can fail. Green on the old code, committed first.
- Then one function for each of its parts [A] to [F], within the size limits.
- **One test of its own:** every `run_reconcile(fix=True)` gets `fix_ids` with only the test's own chats, and nothing
  outside them is ever handed to a delete. The taster shows it red by dropping one `fix_ids`.
- If the stand-ins can't show the same calls for every part, stop and set the ticket `blocked`.

## Rules for this order

- **Test first.** Each bug gets a test that is red on the old code. The PR names it.
- **Nothing beyond the tickets.** Anything else goes in the ledger's Found list, unfixed.
- **Nothing live:** no network, no browser, no `claude` call, no Higgsfield, no ChatGPT, and no real run of a script on
  the blast-radius list.
- **Paths and command lines stay the same,** and so does the output, except where a ticket says so. Other repos run
  these scripts by path.
- **The type baseline stays empty and the size baseline only shrinks.** No new `type: ignore`, `noqa` or exception.
- **Not touched:** `ruff.toml`, `pyrightconfig.json`, `.claude/code-limits.json`, `scripts/check.py`, or any other
  blast-radius file. If a guarded edit is refused, set the ticket `blocked` and go on.
- **Plugin versions:** follow `CLAUDE.md`'s table; `claude plugin validate plugins/<name>` passes. T1, T2 and T3 share a
  plugin, and so do T7 and T8: each takes the next free version when it is at the pass, after it has taken in master.
  The session updates the installed copies after the order, never the kitchen.

## Done means

- `python scripts/check.py` passes, the full run, before each PR.
- **The taster shows each test can fail:** it breaks one line of each changed function in its own worktree, sees the
  test go red, and restores it.
- Each PR says "Roadmap D6" and names what it fixes.

## Merge

On `claude[bot]`'s approval and a passing CI `check`. T6, T7 and T8 also wait for the kitchen file's gate. While it is
closed, cook and taste them, open the PR and get the review. When only gates are left, record that with `decision` and
end the run: the session merges them.
