# pr-review

_Mike's own, 2026-12-11: the shared parts of roadmap K22 ("Pull requests, with a second review by `claude[bot]`"),
built for the kitchen rollout (`workflow-enhancements/kitchen-rollout.md`, Phase 0)._

Every pull request in a repo that has it gets a second review by `claude[bot]`, after the session's own review.
The bot leaves at most five findings on their lines and ends with a verdict: approve, or request changes. This
plugin holds what each repo needs for that. **Nothing to switch on:** there is no skill, hook or agent, and the
plugin is never installed. Files are copied from here, and the scripts are run from here.

| File | What it does |
|---|---|
| `templates/claude-code-review.yml` | The review workflow. Copy it to `.github/workflows/` unchanged. It is the copy social-media and cryptorich-web run, with a header that doesn't name either repo |
| `scripts/set-claude-token.sh` | Saves a token as the repo secret `CLAUDE_CODE_OAUTH_TOKEN` in one or more repos. Nothing typed or pasted shows while it runs, and anything it didn't read is thrown away, so the shell can't run it afterwards. It joins a token the terminal wrapped. It saves nothing until every repo lets the account change its secrets and the token's start and length check out |
| `scripts/check-claude-token.sh` | Tests the secret in one or more repos. It pushes a throwaway branch whose workflow asks Claude for one word, and reports only the run of that commit. Then it deletes the branch and checks nothing is left. A run that was interrupted is cleared by the next one |

## Adding the bot to a repo

1. The Claude GitHub App is already installed on the whole GitHub account (seen 2026-12-10), so a new repo needs
   only steps 2 to 5.
2. Copy `templates/claude-code-review.yml` to the repo's `.github/workflows/`. If the repo has a file-placement
   rules file, allow `.github` in its root first.
3. Open a pull request with it. The review action skips a pull request that adds or changes its own workflow file,
   so this one merges on the session's review alone.
4. Save the token in the repo (next section). It is the same token as every other repo's.
5. Test it: `check-claude-token.sh <the repo's local folder>`. Look for `-> success` and the answer `OK`.

## The token: one for every repo

The secret is a token made by `claude setup-token`. It runs the reviews on Mike's Claude subscription, so no API
key is needed. It belongs to the Claude account, not to a repo, so **one token serves every repo** (Mike,
2026-12-11). Nobody can read a token back once it is saved: GitHub never shows a secret again, and the token is
typed into a hidden prompt. So adding a repo later means making a new token and saving it into every repo again.

To make and save one, in Mike's own Git Bash (never in a chat):

1. Run `claude setup-token`, sign in in the browser, and copy the token it prints. Selecting it with the mouse
   copies it.
2. Run `set-claude-token`. That is a small launcher in `~/bin`, outside every repo. It runs
   `set-claude-token.sh` with every repo that has the review. Without the launcher, run the script with the repos
   as arguments (`owner/repo`).
3. Paste with Shift+Insert and press Enter. Nothing shows while you paste. The script prints each repo it saved
   to.
4. A session runs `check-claude-token.sh` on every repo's local folder. It runs it in the background, because each
   repo takes a few minutes.
5. Revoke the old token at claude.ai/settings/claude-code, in the "Claude Code sign-ins" table. Every row there
   reads "Claude Code token", and "last used" says Unknown, so match the old token by its creation time against
   `gh secret list`. Deleting a GitHub secret does not revoke its token.

**A token lasts a year** (Anthropic's docs call it "a one-year OAuth token"). Renew it about a month before it
ends: make, save, test, then revoke the old one. An expired token stops every review, and with it every kitchen
merge. In a review's log it shows only as Claude stopping after 1 turn and 2 seconds. `check-claude-token.sh`
shows the real error.

## What went wrong the first time (2026-12-10)

The first secret, in cryptorich-web, took four tries. Each failure looked the same in the review log. Each one is
now a line in `set-claude-token.sh`:

- **Ctrl+V doesn't paste in Git Bash:** the secret was saved empty. Paste with Shift+Insert. The script refuses a
  token of the wrong length.
- **Copying the command replaced the token on the clipboard.** Now there is no command to copy: Mike types the
  launcher's name.
- **The token wraps at Git Bash's 80 columns.** A copy can keep the break, and a one-line prompt kept only the first
  79 characters. The script reads until it has the whole token, and joins the lines.
- **A long command pasted into the chat wrapped,** and the shell ran the token as a command. That printed it into
  the conversation, and it was revoked. The token never goes near a chat now: `claude setup-token` and the script
  both run in Mike's own terminal.

## What a fresh review found before the first use (2026-12-11)

A reviewer with none of the author's context read both scripts before they were merged. It found seven real
problems, now fixed and pinned by tests:

- **The token test could report an old result.** GitHub keeps the runs of earlier checks, and the lookup took the
  newest run on the branch. So a new token could "pass" on the last check's run without ever being tested. Now only
  the run of the commit just pushed counts.
- **A paste could outlive the script.** Text the script didn't read stayed in the terminal, and the shell ran it as
  a command after the script ended: the first setup's incident again. Examples: a selection that began on the line
  above the token, or ran past it, or a paste made before the prompt. Now everything left is thrown away on exit.
- **The token showed if pasted early.** Input was hidden only while a read was waiting. Now nothing shows from start
  to end. That needs a real terminal to test, so it is checked by hand.
- **The repo check proved read access, not the right to change secrets.** Now it asks whether the account is the
  repo's admin.
- **An interrupted test left a branch that blocked every later run.** Now the next run clears it, but only a branch
  whose last commit is the script's own, or that adds nothing to the default branch.
- **A failed cleanup still printed "deleted".** Now each step is checked, and anything left behind is named.
- **A short paste looked like a hang.** Now the script says how many characters came in.

The same reviewer then checked the fixes in a real terminal (the layer Git Bash's mintty uses) and found six more:

- **The last pasted line could still reach the shell.** A terminal holds a line back until Enter, where the clean-up
  couldn't see it. Mike's next Enter then handed it to Git Bash. Now, on a terminal, the clean-up reads raw input
  until nothing more comes.
- **The "Got 79 of 108" hint said to paste the rest,** during a normal wrapped paste whose rest was already there. It
  now says "Press Enter (don't paste again)".
- **The test script's clean-up could delete a `ci/token-check` that wasn't its own.** That could happen on a Ctrl+C
  in its first seconds, or after a rejected push. On GitHub it now deletes only the commit it pushed itself
  (`--force-with-lease`). A branch with nothing committed counts as its own only if its worktree is the script's
  `token-check` folder, holding nothing but the workflow file. Someone's unsaved work is never removed.
- **"Couldn't reach GitHub" counted as "branch gone".** Now it is reported as unknown, and the script fails.
- **A second Ctrl+C during the clean-up left typing invisible.** The clean-up now ignores it.
- **A paste in the first fraction of a second showed on screen,** before the script had started. Mike's `~/bin`
  launcher now hides input from its first moment, and the script turns echo back on at the end in every case.

## Where it runs

social-media (since 2026-12-10, PR #2) and cryptorich-web (PR #47). claude-toolkit and coin-research are next, in
the kitchen rollout.

## Tests

`python -m pytest -p no:cacheprovider plugins/pr-review/tests`: 35 tests, under 2 minutes. Both scripts run against a
fake `gh`, with gh pointed at an empty config and a host that doesn't exist, so a test can never reach GitHub.

- `set-claude-token.sh`:
  - the token reaches every repo exactly as pasted, even when wrapped;
  - nothing is saved when the token or a repo is wrong;
  - the token never appears in the output or in any command's arguments;
  - nothing is left for the shell;
  - in a real terminal (`tests/fixtures/ptydrive.pl`, skipped where Git Bash's terminal layer isn't there): nothing
    shows, nothing reaches the shell after a refusal or an early paste, and typing shows again after two Ctrl+C.
- `check-claude-token.sh` uses a local bare repo as its "GitHub":
  - only the pushed commit's run counts;
  - every path leaves no branch or worktree;
  - an interrupted run's leftovers are cleared;
  - someone else's branch, commit or unsaved worktree is never touched;
  - an unreachable GitHub is reported, never taken as "deleted".

Each of these was broken on purpose once, to see its test go red.
