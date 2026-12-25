# Order T19: the last loose types, and two files at the limit (roadmap D6)

_From: Mike, 2026-12-25, about the list of what is left in this repo: "make sure you work on all of the toolkit items that
you before told me about". Orders T17 and T18 do the rest of that list. Start this one when T18 has ended:
`python plugins/kitchen/scripts/run_order.py .claude/kitchen/orders/t19-loose-types.md`._

**Four cooks at once.** At most two full `scripts/check.py` runs side by side on the whole PC, each started only with more
than 5.5 GB free.

## What I want

- **No `Any` in the scripts.** `Any` switches the type check off for everything that value touches. On 2026-12-25
  basedpyright counted 74 in the plugins' scripts (tests left out), nearly all on data read from a JSON file or a hook's input.
  Each gets its real type. **What the scripts do stays the same.**
- **Room in two files.** `chatgpt-image/scripts/gen_images.py` has 499 lines and `chat_pool.py` 498, and the limit is 500. The
  next fix there would go over it.

The count, for the chef and each taster (it changes no file; run it from your own worktree's root):

    python -c "import json,subprocess,pathlib as P; c=json.load(open('pyrightconfig.json')); c['reportExplicitAny']='error'; c.pop('baselineFile'); t=P.Path('any-count.tmp.json'); t.write_text(json.dumps(c)); r=json.loads(subprocess.run(['basedpyright','-p',str(t),'--outputjson'],capture_output=True,text=True,encoding='utf-8').stdout); t.unlink(); x=[g for g in r['generalDiagnostics'] if g.get('rule')=='reportExplicitAny' and 'tests' not in P.Path(g['file']).parts and not P.Path(g['file']).name.startswith('test_')]; print(len(x)); [print(g['file'],g['range']['start']['line']+1) for g in x]"

## The pieces

| Ticket | Plugin | `Any` | Merge gate |
|---|---|---|---|
| T1 | `blast-radius` (9), `code-limits` (4) | 13 | none |
| T2 | `away-check` (8), `stop-check` (7) | 15 | none |
| T3 | `excalidraw-diagram` (5), `higgsfield` (4), `watch` (4) | 13 | none |
| T4 | `kitchen` (16) | 16 | yes: `ledger.py` |
| T5 | `file-placement` (9) | 9 | yes |
| T6 | `chatgpt-image` (8) | 8 | yes |
| T7 | `chatgpt-image`: `gen_images.py` and `chat_pool.py` under 450 lines each | | yes, after T6 |

Start with T1 to T4, then T5 and T6. A gated ticket never holds another one up, except T7.

## How a loose type is fixed

1. **Data from outside** (a hook's input, a settings or limits file, a web answer) can be anything. It is `object` until the
   code has looked: `isinstance`, a small function that returns the typed value or says what is wrong, or a `TypeGuard`. The
   checks the script has today stay, with the same messages and exit codes. No new refusal.
2. **Data the script writes itself** (the kitchen's ledger, the chat registry) gets a `TypedDict` or a dataclass with its
   real fields. Old files that lack a field still load.
3. **A type is never declared away** (Mike, 2026-12-18): no `cast`, no `type: ignore`, no wider `dict[str, object]` that every
   reader has to guess at again, when the fields are known.
4. **A hook stays fast and never crashes.** `blast-radius`, `stop-check`, `away-check` and `code-limits` run on every tool call or
   every stop: no new import that costs time, and an input with a missing or wrong field acts as it does today.
5. **The scripts stay stand-alone.** Other repos run them by path with plain Python 3.12: nothing from outside the standard
   library that isn't there today, and what is only a type stays under `TYPE_CHECKING` where the file does that already.
6. One that can't be done honestly (a library that gives `Any` itself) stays, with its reason in the ledger, not in a comment.

## T7: two files under 450 lines

- One part with a job of its own moves out of each file, into a module beside it. Good ones to look at: in `chat_pool.py` the
  retired chats (`retire` to `requeue_gate_skipped`) or the browser part (`launch_profile`, `probe_session`); in `gen_images.py`
  the end-of-run report and the lines that `_emit` prints. The chef picks.
- Every name another script, another repo or a test uses is still there under its old module. Look in this repo and, reading only,
  in `C:/Users/mnede/Documents/Claude/social-media`.
- The new module is no bag of leftovers: its first line says what its one job is.

## Rules for this order

- **Same behaviour, shown.** For each changed function: the same answers before and after on real sample input and on broken input
  (missing field, wrong type, empty file, not JSON). Where no test holds that, the test comes first, green on the old code.
- **Nothing beyond the tickets.** Anything else goes in the ledger's Found list, unfixed. The tests' own `Any` stays.
- **Nothing live:** no network, no browser, no `claude` call, no Higgsfield, no ChatGPT, and no real run of a script on the
  blast-radius list.
- **The type baseline stays empty and the size baseline only shrinks.** No new `noqa` or exception.
- **Not touched:** `ruff.toml`, `pyrightconfig.json`, `.claude/code-limits.json`, `scripts/check.py`, or any other blast-radius file.
  If a guarded edit is refused, set the ticket `blocked` and go on. After the order the session makes the type check refuse
  a new `Any`, so that they don't come back.
- **Plugin versions:** follow `CLAUDE.md`'s table; `claude plugin validate plugins/<name>` passes. The session updates the installed
  copies after the order, never the kitchen.

## Done means

- `python scripts/check.py` passes, the full run, before each PR, and the count above is 0 for the ticket's plugins.
- **The taster shows each new test can fail:** it breaks one line of each changed function in its own worktree, sees the test go
  red, and restores it.
- For T1 and T2 the taster also runs the old and the new hook side by side on at least 30 inputs of its own, ten of them broken.
- Each PR says "Roadmap D6" and gives the count before and after.

## Merge

On `claude[bot]`'s approval and a passing CI `check`. T4 to T7 also wait for the kitchen file's gate. While it is closed, cook and
taste them, open the PR and get the review. When only gates are left, record that with `decision` and end the run: the session
merges them.
