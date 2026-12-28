# <repo> kitchen

_The repo's rules for the kitchen plugin's chef, cook and taster (monkeystack `plugins/kitchen`). Copy this
template to `.claude/kitchen.md` and fill in every line. Each agent reads this file before it starts._

## The repo

- **Default branch:** <main or master>
- **Main checkout:** <absolute path>. Other sessions work here. The chef never edits, commits, stashes or switches
  branches in it; it only fetches and fast-forwards after a merge (see Merge).
- **Read first:** <the repo's PR playbook, if any, and anything else every agent needs>
- **Worktree setup:** `<the command a fresh worktree needs before the checks can run, e.g. installing packages>`, or
  "none". A worktree holds only what git tracks: installed packages, `.env` files and anything else git-ignored are
  missing. Every cook and taster runs this first. Nobody copies `.env` files or secrets into a worktree.

## The ledger

- **Folder:** `<.kitchen>` in the main checkout, git-ignored.
- **Command** (the chef's `LEDGER`): `python <absolute path to monkeystack>/plugins/kitchen/scripts/ledger.py`

## The crew

- **Cooks at once:** 2

## Proof

- **Check command:** `<the repo's one check command>`. Cooks and tasters run it.
- **Commit hook:** <what the repo's pre-commit hook checks, and how it is switched on>
- **How a change here is proved:** <for code with tests: the new test passes and the taster shows it red once; for
  UI: the verify tool's before-and-after; and so on>

## Git and pull requests

- **Push:** `git push -u origin <branch>`. Only the chef pushes.
- **Commit trailer:** `Co-Authored-By: <the model's line>`
- **gh:** `gh`, or its full path if an agent's shell may not have it on the PATH
- **Open a PR:** `gh pr create --repo <owner/repo> --base <base> --title "..." --body-file -`, the body
  on stdin (the chef writes no files). The body ends with `<the footer line>`. `<base>` is the order's
  branch for a ticket, and the default branch for the order.
- **Reviews:** `gh pr view <n> --repo <owner/repo> --json reviews,reviewDecision 2>/dev/null`. The reviewer is
  <who>. (gh writes hints to stderr; keep them out of the answer.)
- **Findings:** `gh api repos/<owner/repo>/pulls/<n>/comments`
- **Reply in a thread:** `gh api repos/<owner/repo>/pulls/<n>/comments/<id>/replies -f body="..."`
- **Start a review again** after a round of replies only: <the command>

## Merge

- **Who decides:** <the merge rule, e.g. the reviewer's approval is enough>
- **Before merging:** <checks: nothing running that loads the code, and so on>
- **Merge:** `<the merge command>`
- **After merging:**
  1. `git -C <main checkout> branch --show-current` must print `<default branch>`. If it prints anything else,
     someone is working on that branch: don't fast-forward (it would drag their branch along). Record it with
     `decision` and skip steps 2 to 4.
  2. `git -C <main checkout> fetch origin`.
  3. Check that no file the PR touched has local changes there: `git -C <main checkout> status --short -- <files>`
     prints nothing.
  4. `git -C <main checkout> merge --ff-only origin/<default branch>`.

  If step 3 finds local changes, or the fast-forward is refused, leave the main checkout alone and record it with
  `decision`.

## Blast radius: nobody in the kitchen does these

- <e.g. push to the default branch, force-push, `--no-verify`, `git stash`>
- <the repo's own: deploys, posting, deleting data, spending credits, editing checks to make them pass>
