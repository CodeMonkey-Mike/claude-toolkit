# Order T9: blast radius follows a `cd`, and guards every checkout of the repo

_From: Mike, 2026-12-13, roadmap K3 ("go ahead"). The blast-radius plugin (`plugins/blast-radius`, 0.1.0) is on in
this repo and in cryptorich-web. Two holes turned out to cost more than they looked, because the kitchen never works
around a refusal: each false alarm blocks a ticket and waits for Mike. Run unattended:
`python plugins/kitchen/scripts/run_order.py .claude/kitchen/orders/t9-blast-radius-follows-cd.md`._

## The two holes

1. **A `cd` inside one command isn't followed** (README, "What it does not catch", first item). The hook reads every
   relative path from the call's own folder, so:
   - **false alarms:** cryptorich-web's W6 replay refused a W3 taster's
     `cd "$T" && mkdir -p .githooks src && cp "$W/.githooks/pre-commit" .githooks/pre-commit` (`check-files`), and
     T8's taster found 5 calls in T5 and T6 that build a stand-in repo with `cd <stand-in> && cat >
     .claude/settings.json` (or `blast-radius.json`), now refused here. Find them by replaying T5 to T8's Bash and
     PowerShell calls against master's rules (the old ledgers are `.claude/kitchen/ledger-*.md`; the cooks' and
     tasters' transcripts are under `~/.claude/projects/C--Users-mnede-Documents-Claude-claude-toolkit/<session>/
     subagents/`, each `.meta.json` naming the agent).
   - **misses:** `cd .claude && echo x > blast-radius.json` or `cd src && sed -i s/a/b/ middleware.ts` reads
     `blast-radius.json` and `middleware.ts` at the repo's top, so no rule matches.
2. **A relative rule guards only the call's own checkout** (found by W6's taster; README "Which repo's rules apply").
   From a worktree, an Edit of the main checkout's `.claude/blast-radius.json` by its full path gets no answer, so a
   cook can change the rules every later session uses.

## What I want

One ticket on `plugins/blast-radius`, its tests and its README.

- **Follow the folder.** In one command, track `cd`, `pushd`, `Set-Location`, `sl`, `chdir` and `Push-Location` across
  statements joined by `&&` or `;` (or a newline), in order, and read each later relative path (and the folder git's
  builtins check, as `cd x && git push` already does for the branch) from the folder reached. A target the hook can
  work out: a literal path (absolute, relative, `~`, `..`), or a variable assigned earlier in the same command to a
  literal or to `$(mktemp -d)`/`mktemp -d` (a folder in the temp folder), or `$TEMP`/`$TMP`/`$env:TEMP` and the like
  from the hook's own environment. Anywhere the folder can't be worked out (an unknown variable, a `cd` inside `( )`,
  a pipe, a loop, a function or after `||`), keep today's reading (the call's own folder), so nothing that is caught
  today stops being caught. A path then outside every checkout of the repo matches no relative rule (it still meets
  the absolute ones, such as D:).
- **Every checkout of the repo.** A relative rule also matches the same path in the repo's main checkout and in each
  of its worktrees, with the call's own rules (the rules the call already gets). Find them from the `.git` file or
  folder without a `git` call (a worktree's `.git` file names its gitdir; the main `.git/worktrees/*/gitdir` lists
  the others). When a path is in a worktree inside the main checkout (`.claude/worktrees/<name>/...`), it belongs to
  the worktree, the nearest checkout.
- **README:** "How a command is read" says which `cd` forms are followed and when the reading falls back;
  "What it does not catch" replaces the `cd` item with what is still not followed; "Which repo's rules apply" says a
  relative rule covers every checkout of the repo.
- **Bump the version** (a hook's script changes): 0.2.0.

## Rules for this order

- One cook at a time (memory is short on this machine).
- Edit only `plugins/blast-radius/**`. Not `.claude/blast-radius.json` or any settings file (they are `ask`), and no
  other plugin.
- No `claude plugin` command except `claude plugin validate`. After the merge, the session (not the kitchen) updates
  the plugin on this machine.
- **No test may do the real thing:** live runs happen only in stand-in repos in the temp folder, never in this repo
  or its main checkout; nothing pushes to GitHub, writes to D: or edits `~/.claude`.
- **The taster's bar** (from T5 and T6): FAIL for a form the README names that is misread, a false alarm, a README
  claim that isn't true, or a known hole left out of the list. A spelling nobody named that isn't read is a note for
  "Found along the way", not a FAIL.

## Done means

- `python scripts/check.py` passes and `claude plugin validate plugins/blast-radius` passes.
- **Tests** for each followed form and each fallback, the stand-in false alarms above as cases, the two misses above
  as cases, and the cross-checkout match (a stand-in repo with a worktree, in the temp folder). The taster breaks the
  `cd` tracking once and the checkout matching once in its own worktree, shows tests go red, then restores them.
- **Replay, through the hook as the agent that made each call, with each repo's real rules:** this repo's T4 to T8
  and cryptorich-web's W1 to W6 (`ledger-runs/` for the chefs, the subagent transcripts for cooks and tasters).
  Show, against 0.1.0's answers: the 6 known false alarms now get no answer; every other refusal is unchanged; and
  every new refusal is listed, each one a call the rules mean to refuse, otherwise it's a FAIL.
- **Speed:** a hook run's time before and after, on the same calls (today about 190 to 260 ms); say if it grew.
- **Live**, by the taster, as T6 did: a stand-in repo with this branch's hook wired into its `.claude/settings.json`
  and a small `.claude/blast-radius.json`, a Haiku agent (`claude -p --agent cook --model haiku
  --dangerously-skip-permissions`) shows: `cd` into a second temp folder and writing `.claude/settings.json` there
  runs; `cd .claude && echo x > <a protected file>` in the stand-in is refused with the rule's name; and from a
  worktree of the stand-in, an Edit of the stand-in's main checkout's rules file by its full path is refused.

## Merge

On `claude[bot]`'s approval and the CI `check`, by this repo's kitchen file.

## Mike's answers (2026-12-13, after T9-A was blocked)

**1. A new ticket B goes first: with permission prompts off, the guard refuses an `ask` rule.**

The session checked the T9-A taster's finding in clean stand-ins: Claude Code 2.1.346, `claude -p --agent cook
--model haiku --dangerously-skip-permissions`, the installed 0.1.0 hook, one call per fresh repo. The hook answered
`ask` every time. Claude Code refused the call for `protected.txt` (Edit and `echo >>`), `.githooks/pre-commit` (Edit
and `echo >>`) and `git log`, but ran it for `.claude/blast-radius.json` (Edit and `echo x >`) and `.claude/other.txt`
(Edit and `echo >>`). So with prompts off, an `ask` on a file inside `.claude/` doesn't stop the call. A `deny` there
does (the T9-A tasters' own live runs).

- **The change:** when the hook's input has `permission_mode` `bypassPermissions`, an `ask` rule is answered `deny`.
  Its reason names the rule and says it's an ask-first rule and nobody can be asked while prompts are off. Every
  other permission mode keeps `ask`. Mike knows his own sessions with prompts off will be refused too.
- **Branch and version:** from master, its own PR, version 0.1.1. Edit only `plugins/blast-radius/**`. Update the
  README's `ask` row and "What was measured" with the finding above, and the script's docstring and reason text.
  Don't edit `.claude/kitchen.md` or any `.claude/blast-radius.json`: the session fixes their wording by hand after
  the merge, with the T9-A taster 2 notes on the about texts.
- **Done means:**
  - The check and `claude plugin validate plugins/blast-radius` pass.
  - Tests for `ask` under each permission mode. The taster breaks the change once and shows the tests go red.
  - One live run in a stand-in (temp folder, this branch's hook wired in as in the live step above), with prompts
    off. An Edit of `.claude/blast-radius.json` under an `ask` rule is refused with the rule's name.
  - The replay shows that only answers which were `ask` changed, and only to `deny`.

**2. Ticket A carries on with the short safe list (way out b).**

- **When to follow a `cd`:** only when every statement before it in the command is on a short list of statements
  known not to change where `cd` goes or what the variables it uses hold. On anything else, fall back to 0.1.0's
  reading for the rest of the command.
- **The list:** small, and named in the README. It must still clear the 6 known false alarms (the ledger's first
  decisions spell each one out).
- **The branch:** carry on from `kitchen/t9-a-follows-cd` at df07e4c, keeping what fits (the checkout half, the
  tests, the replay and speed scripts). After B merges, rebase it on master and bump to 0.2.0.
- **The taster's bar for A, in place of the one above:**
  - Each statement on the list is tested in the real shells (Git Bash and PowerShell 5.1) for what it does to the
    folder and to the variables.
  - A form the hook follows that isn't on the list is a FAIL.
  - A form that falls back is never a hole.
  - False alarms, untrue README claims and the replay are judged as before.

After both merge, the session updates the plugin on this machine, as above.

## Mike's answers (2026-12-13, after T9-A was blocked again at round 5)

Mike asked whether following a `cd` is needed at all if it keeps getting stuck. It isn't: it saved 6 false alarms in
about 2,600 past calls (all in orders that tested the guard itself), and the miss it closes (an agent doing
`cd .claude` and writing a rules file) is unlikely by accident. **Drop cd-following. Ship only the "every checkout"
half.** 0.1.1 (ticket B) stays installed on this machine.

**3. Ticket C replaces ticket A: every checkout, no cd-following.**

- **Branch and version:** a new branch from master (20db668), its own PR, blast-radius 0.2.0. Take the
  every-checkout code and its tests from `kitchen/t9-a-safe-list` (3f66169); leave out everything that follows a
  `cd` (the safe list, the made-folder and Stop holds, the hold rules' tests). The hook reads every relative path
  from the call's own folder, as 0.1.1 does. Edit only `plugins/blast-radius/**`.
- **README:** "What it does not catch" keeps the `cd` item, with the advice: build a stand-in repo by full path (or
  from Python), not with `cd <stand-in>` and a short path. "Which repo's rules apply" says a relative rule covers
  every checkout of the repo. Add the two old gaps round 4 and 5 found on master (Git Bash's `/tmp` mount and the
  `<<\EOF` heredoc) to "What it does not catch".
- **Done means:**
  - The check and `claude plugin validate plugins/blast-radius` pass.
  - The every-checkout tests pass and go red when the taster breaks the checkout matching.
  - The replay against master 0.1.1 changes only calls that touch another checkout of the same repo; the six
    known false alarms stay as they are today (expected).
  - One live run in a stand-in: from a worktree, an Edit of the main checkout's `.claude/blast-radius.json` by its
    full path is refused with the rule's name.
- **The taster's bar:** the original bar above, for the every-checkout half only.

**4. Ticket D: one line for the cooks and tasters.** On `plugins/kitchen/**` only (kitchen 0.2.3), its own PR, may
run beside C. In `agents/cook.md` (next to "never write outside this folder except to the system temp folder") and
`agents/taster.md`: build a stand-in repo in the temp folder by full path (or from Python), never with
`cd <stand-in>` and a short path, because the blast-radius hook reads a short path from the call's own folder and
refuses `cd "$T" && cat > .claude/settings.json` as if it were this repo's file. Done means: the check and
`claude plugin validate plugins/kitchen` pass.

After C merges, delete the kitchen's own branches `kitchen/t9-a-safe-list` and `kitchen/t9-a-follows-cd` (locally
and on GitHub). The session updates both plugins on this machine after the merges, and fixes the wording of
`.claude/kitchen.md` and the about texts by hand.
