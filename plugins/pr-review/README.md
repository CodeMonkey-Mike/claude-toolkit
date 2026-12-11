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
| `scripts/set-claude-token.sh` | Saves a token as the repo secret `CLAUDE_CODE_OAUTH_TOKEN` in one or more repos. It asks for the token without showing it, joins a token the terminal wrapped, and saves nothing until the token's start and length check out |
| `scripts/check-claude-token.sh` | Tests the secret in one or more repos. It pushes a throwaway branch whose workflow asks Claude for one word, prints the answer, and deletes the branch |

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
4. A session runs `check-claude-token.sh` on every repo's local folder.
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

## Where it runs

social-media (since 2026-12-10, PR #2) and cryptorich-web (PR #47). claude-toolkit and coin-research are next, in
the kitchen rollout.

## Tests

`python -m pytest -p no:cacheprovider plugins/pr-review/tests`: `set-claude-token.sh` run against a fake `gh`. The
token reaches every repo exactly as pasted, even when wrapped. Nothing is saved when the token or a repo is wrong.
The token never appears in the output. Both scripts also go through `bash -n`. `check-claude-token.sh` talks to
GitHub, so it is tested by running it.
