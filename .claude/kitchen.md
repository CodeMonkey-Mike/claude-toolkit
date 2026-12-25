# claude-toolkit kitchen

_This repo's rules for the kitchen plugin's chef, cook and taster (its own `plugins/kitchen`, roadmap K12; switched on
here 2026-12-11, kitchen rollout Phase 1). Each agent reads this file before it starts._

## The repo

- **Default branch:** master
- **Main checkout:** `C:\Users\mnede\Documents\Claude\claude-toolkit`.
  - Other repos run scripts straight from this folder (`CLAUDE.md` lists them), so what its master holds is live for
    them.
  - The chef never edits, commits, stashes or switches branches in it. It only fetches and fast-forwards after a
    merge (see Merge).
- **Read first:** `CLAUDE.md` (the rules the code doesn't tell you) and `README.md` (what each plugin is).
- **Worktree setup:** none. The checks need only Python with pytest, and Git Bash's `bash`.

## The ledger

- **Folder:** `.claude/kitchen` in the main checkout.
  - The ledger files are git-ignored.
  - The orders in `.claude/kitchen/orders/` are tracked. This repo is public, so an order is public too.
- **Command** (the chef's `LEDGER`): `python C:/Users/mnede/Documents/Claude/claude-toolkit/plugins/kitchen/scripts/ledger.py`
  with the folder `.claude/kitchen`, run from the main checkout.

## The crew

- **Cooks at once:** 2

## Proof

- **Check command:** `python scripts/check.py` runs every plugin's tests and the repo-wide checks; `--list` shows
  exactly which. It runs them in parallel, in about three minutes, and `--only <text>` runs a few (`--only kitchen`).
- **Commit hook:** `.githooks/pre-commit` runs the file-placement check on what is staged. It is on in every worktree
  of this clone (`core.hooksPath` is set once per clone).
- **How a change here is proved:**
  - **A new or changed test:** it passes, and the taster shows it red once by breaking the code it tests in its own
    worktree, then restoring it.
  - **A change to a script:** its own test. Never a real run of anything on the blast-radius list.
  - **A change to an agent, skill or hook that Claude Code loads:**
    - the plugin's version goes up in its `.claude-plugin/plugin.json` (`CLAUDE.md` says why);
    - `claude plugin validate plugins/<name>` passes.

## Git and pull requests

- **Push:** `git -c http.version=HTTP/1.1 push -u origin <branch>`.
- **Commit trailer:** `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`
- **gh:** `"C:\Program Files\GitHub CLI\gh.exe"`. An agent's shell often has no `gh` on its PATH.
- **Open a PR:** `gh pr create --repo CodeMonkey-Mike/claude-toolkit --base master --title "..." --body-file -`.
  - The body goes on stdin (a heredoc), so no file is written: the chef has no Write tool.
  - The body's last line is `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
- **Reviews:** `claude[bot]` reviews every PR by itself, in about 3 to 10 minutes. Read the verdict with
  `gh pr view <n> --repo CodeMonkey-Mike/claude-toolkit --json reviews --jq '.reviews[-1] | "\(.state) \(.body)"' 2>/dev/null`
  (gh writes hints to stderr; keep them out of the answer).
  Its last review is APPROVED or CHANGES_REQUESTED.
- **Findings:** `gh api repos/CodeMonkey-Mike/claude-toolkit/pulls/<n>/comments`
- **Reply in a thread:** `gh api repos/CodeMonkey-Mike/claude-toolkit/pulls/<n>/comments/<id>/replies -f body="..."`
- **Start a review again** after a round of replies only: `gh run rerun <run id>` (`gh pr checks <n>` shows the run).

## Merge

- **Who decides:** `claude[bot]`'s approval is enough (Mike, 2026-12-11, for all three new kitchens).
- **Before merging a PR that touches a script other repos run from this folder:** that means anything under
  `plugins/file-placement/scripts/`, `plugins/harness-check/scripts/`, `plugins/headless-agent/scripts/` or
  `plugins/chatgpt-image/scripts/`, or `plugins/kitchen/scripts/ledger.py`. Wait until all three hold:
  - social-media's run queue is empty:
    `python C:/Users/mnede/Documents/Claude/social-media/video-creation/skills/run-queue/run_queue.py status`.
  - No posting, pipeline or image script is running. In PowerShell this prints 0:
    `(Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'post_|reply|run\.py|chatgpt|image' }).Count`
  - No other repo's kitchen is in the middle of an order. This prints 0:
    `python -c "import json,pathlib; print(sum(1 for p in pathlib.Path('C:/Users/mnede/Documents/Claude').glob('*/.claude/kitchen/ledger.json') if 'claude-toolkit' not in p.parts and not json.loads(p.read_text(encoding='utf-8')).get('finished')))"`

  If any of them doesn't hold, wait and check again. Any other PR merges on the approval alone.
- **Merge:** `gh pr merge <n> --repo CodeMonkey-Mike/claude-toolkit --merge --author-email 8772268+CodeMonkey-Mike@users.noreply.github.com`.
  Always that address. If GitHub refuses it, stop and put it on the Waiting line.
- **After merging:**
  1. `git -C C:/Users/mnede/Documents/Claude/claude-toolkit branch --show-current` must print `master`. If it prints
     anything else, someone is working on that branch, and a fast-forward would drag their branch along. Don't
     fast-forward: record it with `decision` and skip steps 2 to 4.
  2. `git -C C:/Users/mnede/Documents/Claude/claude-toolkit fetch origin`.
  3. Check that no file the PR touched has local changes there: `git -C <main> status --short -- <files>` prints
     nothing.
  4. `git -C C:/Users/mnede/Documents/Claude/claude-toolkit merge --ff-only origin/master`.

  If step 3 finds local changes, or the fast-forward is refused, leave the main checkout alone and record it with
  `decision`.
- **A merged change to an agent, skill or hook** reaches Claude Code only after `claude plugin update`. That command
  is on the blast-radius list, so the kitchen never runs it. Put "plugin update needed: <name>" on the Waiting line; a session
  runs it after reading the diff.

## Blast radius: nobody in the kitchen does these

- **Git:** push to master, force-push, `--no-verify`, `git stash`, `git reset --hard`, `git clean`, or delete a branch
  that isn't the kitchen's own.
- **What other repos run:** rename or move a script another repo runs from this folder (the list is in `CLAUDE.md`),
  or change its arguments or its output. Set the ticket `blocked` and put it on the Waiting line.
- **This machine's Claude Code:** `claude plugin install`, `update` or `uninstall`, any `claude plugin marketplace`
  command, or any file under `~/.claude`. They change every repo at once.
- **Accounts and credits:**
  - running `plugins/chatgpt-image/scripts/test_chat_lifecycle.py`, or any chatgpt-image tool for real: they drive
    Mike's live ChatGPT account;
  - a Higgsfield generation, or the `watch` plugin's download or transcription;
  - anything that spends credits or posts.
- **The bot's token:** running `plugins/pr-review/scripts/set-claude-token.sh` or `check-claude-token.sh`. One saves
  a real token, and the other pushes a branch to every repo it is given. Their tests are fine: they use a fake `gh`.
- **This repo is public:** no secret, token, personal data, or email address other than the no-reply one, in any
  file, commit, order or PR.
- **Checks:** editing a test, a check or `.claude/file-placement.json` to make something pass, unless the ticket's
  Scope names it.
- **D:** writing anything to it (Mike, 2026-11-08).
- **Enforced:** the blast-radius plugin refuses part of this list, from `.claude/blast-radius.json`. A refusal is never
  worked around: set the ticket `blocked`.
- **`ask`:** Mike agreed that the files that define the checks, the blast-radius rules and `.claude/settings.json`
  (order T8), and `.env` files, are `ask`. In the kitchen nobody can answer: with permission prompts off, as the
  kitchen runs, the hook itself answers `ask` with a refusal (blast-radius 0.1.1, order T9). So a ticket whose Scope
  edits one of those files can't run in the kitchen. Build a stand-in repo by full path, not `cd` and a short path:
  the hook reads a short path from the call's own folder.
