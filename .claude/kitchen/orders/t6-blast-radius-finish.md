# Order T6: finish the blast-radius hook

_From: Mike, 2026-12-12. Order T5 (`.claude/kitchen/orders/t5-blast-radius-hook.md`, untracked in the main checkout;
its brief is copied below where it matters) built `plugins/blast-radius` 0.1.0 and was blocked after three failed
tastings, with no PR. Mike chose: one more cook fixes the two common misreads left, the rare ones are listed as
holes, then the PR opens. T5's ledger was moved aside to `.claude/kitchen/ledger-<start time>.{json,md}`; read its
timeline for the three tastings. Run unattended:
`python plugins/kitchen/scripts/run_order.py .claude/kitchen/orders/t6-blast-radius-finish.md`._

## What I want

One ticket. **Continue on `kitchen/t5-a-blast-radius-hook`** (on GitHub at dc05a51: 15 commits, 453 tests, check 13
of 13). Don't start a new branch, and don't rewrite what's there.

1. **Fix: PowerShell writers with named parameters.** Under a `"on": "write"` paths rule, these must count as writes
   to the path, the same as the positional form already does:
   - `Set-Content 'y' -Path D:\x`, `Add-Content -Path ...`, `Out-File -FilePath ...`, `-LiteralPath ...`;
   - the `-Path:value` spelling;
   - `New-Item -Path . -Name f` (the path written is the two joined) and `New-Item -Path D:\x`;
   - comma lists, such as `Remove-Item a,D:\x`;
   - `Move-Item` / `Copy-Item` `-Destination ...`.
   Parameter names are matched case-blind, as PowerShell does, and a unique prefix (`-Pa`, `-Dest`) is fine to leave
   out if the README says so.
2. **Fix: `sed --expression=... -i`.** `sed` with `-i` / `--in-place` (also `-i.bak`, `--in-place=.bak`) writes every
   file it's given, whether the script is the first word, `-e X`, `--expression=X`, `--expression X` or `-f file`.
3. **List as holes, don't fix**, in the README's "What it does not catch", in plain words with one example each:
   - `env -S '...'` (the `-S` string isn't split);
   - an arithmetic `<<` inside `(( ))` read as a heredoc, which hides the next line;
   - `git --config-env=core.hooksPath=...` (only `-c core.hooksPath=` is read as skipping hooks);
   - PowerShell dot-sourcing (`. git push -f ...`).
4. **The PR opens** when the taster passes, by this repo's kitchen file, with a body that says what the plugin does,
   T5's three tastings in a line each, and the holes list.

Write a failing test first for each spelling in 1 and 2.

## Rules for this order

- Edit only `plugins/blast-radius/`. No `.claude/blast-radius.json` in any repo, no `.claude/settings.json` change,
  no `pyrightconfig.json` change.
- Python, standard library only. The toolkit's checks in full; nothing goes into a baseline, no limit raised.
- Everything T5 asked still holds: a broken hook never breaks a session (fail open with one stderr line), no network,
  no `gh`, at most one `git` call, `ask` measured as refused headless (already in the README).
- No `claude plugin` command except `claude plugin validate`. After the merge, put "plugin install needed:
  blast-radius (install, then disable at user scope)" on the Waiting line.
- Anything else goes on the Waiting line.

## The taster's bar

A hand-written reader can't read every spelling, and the README says so. **FAIL** only for:
- a form this order or T5 names that is misread (T5 named: the force push in eight spellings including `bash -c` and
  after `cd x &&`, every builtin's spellings, `VAR=value` words, `bash -c` / `sh -c` / `powershell -Command`, git's
  `-C` / `-c` / `--git-dir`, the writing commands and PowerShell writers, the D: forms);
- a false alarm on ordinary work;
- a claim in the README that isn't true;
- a hole the cook knew and left out of the README.

A new unread spelling outside those forms is **not** a FAIL: it goes on the taster's "Outside the ticket" line and
into Found along the way.

## Done means

- `python scripts/check.py` passes, and `claude plugin validate plugins/blast-radius` passes.
- The new tests for 1 and 2 pass; the taster breaks each of the two fixes once in its own worktree, shows a test go
  red, then restores it.
- The end-to-end run from T5, by the taster: in a scratch git repo with the plugin's hook wired into
  `.claude/settings.json` and a small `.claude/blast-radius.json`, a Haiku agent run with `claude -p --agent <name>
  --model haiku --dangerously-skip-permissions` shows a `deny` rule refused with its name (a force push to a local
  bare remote, never GitHub), an `ask` rule refused, a `kitchen` rule refused for `cook` and allowed for `probe`, and
  `git status` allowed. Add one `deny` write rule on a scratch folder and show `Set-Content -Path <that folder>\x`
  refused through the PowerShell tool.
- The README's holes list has the four items in 3.

## Merge

On `claude[bot]`'s approval, by this repo's kitchen file.
