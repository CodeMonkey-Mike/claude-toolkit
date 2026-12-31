# kitchen

_Mike's own, 2026-12-10 (roadmap K12, "Roles"). The design is in `workflow-enhancements/cryptorich-dev-environment.md`;
the first repo to run it is social-media._

## What it is

A small crew for one **order** (a job Mike writes down), so that several small pull requests get built and checked
in parallel, and reach the default branch as one, without Mike carrying screenshots or checking every step:

| Role | Agent | Does | Never does |
|---|---|---|---|
| Chef | `chef`, started as the session: `claude --agent chef` | Reads the order, makes the order's branch, splits the order into tickets, briefs a cook per ticket, sends each branch to a taster, opens a PR per ticket into the order's branch and one for the order into the default branch, waits for the reviews, merges, keeps the ledger | Edit code or docs (it has no Edit or Write tool) |
| Cook | `cook`, `isolation: worktree` | Builds one ticket in its own git worktree, test first, runs the checks, commits, reports back | Push, open or merge a PR, touch files outside the ticket, loosen a check |
| Taster | `taster`, `isolation: worktree`, no edit tools | Checks one branch with fresh eyes: scope, the Done check, proof that a new test can fail, a read of the diff; then the whole order once; PASS or FAIL with evidence | Fix anything |
| Critic | the repo's PR reviewer (`claude[bot]`) | Reviews every PR the chef opens | Grade its own work |

**Models and effort** (Mike, 2026-12-12, from 0.2.0):

| Role | Model | Effort | Why |
|---|---|---|---|
| Chef | Fable; Opus if Fable's weekly allowance runs out | high; max on Opus | It plans and judges, and carries the whole order |
| Cook | Opus | extra high | It builds; up from high |
| Taster | Opus | max | A taster that sees more catches more; up from Sonnet at extra high |

The chef's model and effort come from the command line (`run_order.py` sets them): an agent file's `effort:` doesn't
reach the session's main thread. Until 0.2.0 the chef's file said Opus at high, and it ran at medium (order C2's
transcript, 2026-12-12). The cooks' and tasters' files do set theirs.

Why these roles: the coordinator never cooks, so it keeps the whole job in view; the builder never grades, because a
builder's own verdict skews kind; one or two cooks, because every handoff loses context. The sources are in the
roadmap's K12 entry.

The roles are the same in every repo. What differs per repo, the **kitchen**, is one file in that repo,
`.claude/kitchen.md`: the check command, how a change is proved, the git and PR commands, the merge rule, the ledger
command and the blast-radius list. Every agent reads it before it starts. Template: `templates/kitchen.md`.

## One order, one merge into the default branch

Since 0.4.0 (Mike, 2026-12-28), an order works like a story on a team's board:

1. The order has a **feature branch**, `feat/<order>`, made from the default branch.
2. Each ticket has a **task branch**, `task/<order>-<ticket>`, made from the feature branch.
3. Each ticket has a **pull request whose base is the feature branch**. It is reviewed, and merges there.
4. When the order is ready, **one pull request** goes from the feature branch into the default branch.

- **The repo's checks run only on that last one.** On the others the cook and the taster ran them on this computer. Until
  2026-12-28 every ticket's PR started the paid checks, and again when it merged, and the month's free minutes ran out. A repo
  sets this up itself: "Switching it on", step 4.
- **Two kinds of tasting:** each ticket before its PR, and the whole order once before the last PR, because tickets that
  each pass can still break each other.
- **About ten tickets at most.** More goes into a second order.
- **An urgent fix** is a small order of its own.
- **0.3.0, for one day,** kept the tickets' branches on this computer, without PRs. Mike wants each ticket's own review.

## The ticket

The whole brief a cook gets (the chef's prompt has the exact format): **Goal** (what must be true afterwards),
**Scope** (edit only, do not touch, no new dependencies), **Done means** (a check that passes or fails),
**Context** (what the code can't tell the cook), **Branch**, **Base** (the order's branch), and what to stop and report instead of working around.

## The ledger

`scripts/ledger.py` keeps one order's state in the repo's ledger folder: `ledger.json`, and `ledger.md` for Mike.
`ledger.md` opens with **Waiting on Mike** (the one thing the kitchen needs from him), then "N of M merged", the order's
branch, PR and review rounds, one row per ticket (state, branch, PR, cook rounds, taster fails, review rounds), the decisions the chef made, and a
timeline. The chef has no Write tool; this script is how it writes. Usage: the script's docstring. Tests:
`tests/test_ledger.py`, `tests/test_ledger_order.py` and `tests/test_ledger_render.py`.

- **Found along the way:** problems a taster saw in code its ticket didn't touch. They never fail a ticket and never
  become tickets in the same order; Mike picks what becomes a later order.
- **A stopped order is picked up, not started over:** `init` refuses while this order's ledger is unfinished, and
  the chef carries on from the order's branch and each open ticket's branch instead. `init --fresh` starts it over.

## A memory limit for deliberate breaks

`scripts/capped.py <MB> <command>` runs a command that can't take more memory than that. A taster runs its breaks
through it (`agents/taster.md`, step 4). On 2026-12-25 a generated break in the toolkit's `path_match.py` made a loop
that never ended: one pytest process took 4.5 GB in half a minute, and Claude Code stopped both kitchens on the PC to
free memory. Tests: `tests/test_capped.py`.

## Switching it on in a repo

1. Install the plugin once per machine (it is off by default): `claude plugin install kitchen@monkeystack`.
2. In the repo: copy `templates/kitchen.md` to `.claude/kitchen.md` and fill it in, git-ignore the ledger folder,
   and switch the plugin on in `.claude/settings.json` (`"enabledPlugins": {"kitchen@monkeystack": true}`). The
   kitchen file's **Worktree setup** line says what a fresh worktree needs before the checks can run (installed
   packages, for a Node repo). Cooks and tasters work in copies inside the repo's folder (`.claude/worktrees/`),
   so git-ignore that folder too, and give a legacy ESLint config (`.eslintrc*`) `"root": true`. Otherwise a
   whole-folder scan like knip counts the copies' files, and lint in a copy also loads the main folder's config.
   If the repo runs file-placement, add `.claude/kitchen/orders/**` to its `history`: an order names files its
   tickets haven't made yet, which the dead-pointer rule would otherwise refuse.
3. On GitHub, switch on "Automatically delete head branches", so a merged order's branch goes away by itself:
   `gh api -X PATCH repos/<owner>/<repo> -F delete_branch_on_merge=true`.
4. Let the checks run only on pull requests into the default branch: in a GitHub workflow,
   `on: pull_request: branches: [<default branch>]`. In CircleCI, leave `task/*` branches out with a filter, and switch on
   "Only build pull requests", because each merged ticket is a push to the order's branch. The review workflow keeps running on
   every pull request.
   If the repo runs blast-radius with a `push-outside-kitchen-branches` rule, give it
   `"allow": ["feat/*", "fix/*", "task/*", "kitchen/*"]`, and add `"task/*"` to what `delete-remote-branch` allows.
5. Write an order (`templates/order.md`), start `claude --agent chef` in the repo, and give it the order's path.

Unattended (no one at the keyboard), run it from the repo's main checkout with the launcher:
`python <toolkit>/plugins/kitchen/scripts/run_order.py <order path>`, where `<toolkit>` is this repo's main
checkout.
- It starts the chef headless on Fable at high effort, and keeps each run's stream in the ledger folder
  (`ledger-runs/`).
- If Fable's allowance runs out before the ledger is finished, it resumes the same conversation once, on Opus at
  max effort. It sets `CLAUDE_CODE_NO_MODEL_FALLBACK=1`, because otherwise Claude Code would quietly carry on with
  another model at the chef's effort instead of stopping.
- A run that ends early for any other reason is reported with the command that picks it up (`--pick-up <session>`),
  not retried.
- It also sets `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`. The cooks and tasters run in the background, and the chef
  is told as each one finishes. Without that setting, a headless session stops any background agent still running
  10 minutes after the chef's last turn: a cook that starts a copy of the site and proves a change in it takes
  longer (2026-12-12, order W2's first run). With it, the session stays up until the chef is done. (The pilot set `CLAUDE_CODE_FORK_SUBAGENT=0` expecting foreground agents;
they ran in the background anyway, and that worked.)

### Watching an order that runs unattended

**Whoever starts `run_order.py` starts the watcher too, both in the background:**
`python <toolkit>/plugins/kitchen/scripts/watch_order.py <order path>`. A Claude session is woken when a background command ends,
and `run_order.py` ends only with the order. The watcher ends earlier: when the order is finished, when the chef needs Mike,
or when the ledger has had no new line for 60 minutes (`--quiet` changes that). It then says which tickets are open and what the crew
did last. Look at it. If the work is fine, start the watcher again. If it's a check without an end, stop the run, write the limit
into the order, and start the same command again: the order is picked up where it was. Tests: `tests/test_watch_order.py`.

On 2026-12-31 an order was ready for release at 9:34, with all 802 browser tests green. Its last ticket then steadied three tests that
failed now and then. Its Done check asked for about 720 repeats, and one more full test run was to follow. No rule had been broken: the
three-rounds rule counts failed rounds, and nothing had failed. The session that had started the order waited for its end and
noticed nothing for over an hour. Since 0.5.0:

- a check has an end: 10 repeats of a test in one setting, and 15 minutes (chef, cook and taster);
- a test that fails now and then through its own fault doesn't hold up an order that is done;
- the watcher reports an order without news. The chef can't: while a cook works, the chef sleeps.

## Track record

| Date | Repo | Order | Tickets | Merged | Taster fails | Review rounds | Wall clock |
|---|---|---|---|---|---|---|---|
| 2026-12-11 | social-media | S1: five graders, each seen failing once (PRs #15 to #19) | 5 | 5 | 0 | 0 (all approved on the first review) | 17 min |
| 2026-12-11 | monkeystack | T0: smoke test, the README names where the kitchen is on (PR #11) | 1 | 1 | 0 | 0 | 14 min |
| 2026-12-11 | coin-research | T0: smoke test, the README and CLAUDE.md agree that dashboards stay local (PR #3) | 1 | 1 | 0 | 0 | 4 min |
| 2026-12-11 | cryptorich-web | T0: smoke test, `FAQ.tsx`'s interfaces made file-local, three knip warnings gone (PR #51) | 1 | 1 | 0 | 0 | 18 min |
| 2026-12-12 | coin-research | C1: 31 tests for its token filter's offline helpers, and a check that every dossier cites evidence and a source (PRs #5, #6) | 2 | 2 | 0 | 0 | 13 min |
| 2026-12-12 | cryptorich-web | W1: 11 of knip's 13 unused exports deleted or un-exported, the two in login code left for Mike (PRs #54 to #57) | 4 | 4 | 0 | 0 | 30 min |
| 2026-12-12 | monkeystack | T1: harness-check reads plugin agents, and the toolkit checks its own (PRs #15, #16). The first run Mike watched live | 2 | 2 | 0 | 0 | 20 min |
| 2026-12-12 | cryptorich-web | W2: no page scrolls sideways at desktop widths (PR #60). The first ticket proved in running copies of the site, the cook's and the taster's own (roadmap K5 + K13) | 1 | 1 | 0 | 0 | 29 min |
| 2026-12-12 | coin-research | C2: its token filter's four biggest functions brought within the code limits and strict types, an end-to-end test first, and the filter's main file under 500 lines (PRs #10 to #13). The last order on the old models | 4 | 4 | 0 | 0 | 44 min |

What the first order taught (fixed in 0.1.1 and 0.1.2):

- `Agent(cook, taster)` matched no agent: a plugin's agents are `kitchen:cook` and `kitchen:taster`. Caught by a
  smoke test before the order.
- The chef has no Write tool, so a PR body goes in on stdin (`--body-file -`), never through a file.
- An agent's shell may lack `gh` on its PATH: a repo's kitchen file gives the full path.
- The chef caught a cook's report that didn't match its code, and noted two problems outside its tickets
  without fixing them; one was a real race in social-media's run queue (fixed in social-media PR #20).

What the toolkit's own smoke test taught (2026-12-11, fixed in 0.1.4):

- **The chef missed the bot's approval for six minutes.** gh now writes a hint to stderr ("use `gh event listen`
  instead of polling"). The chef read stderr with the answer, so its match on APPROVED never hit, and it merged only
  when its wait ran out. The chef now parses standard output only, and the kitchen files' review commands end in
  `2>/dev/null`.
- **The merged branch stayed on GitHub.** The toolkit's repo, unlike social-media's, didn't delete head branches.
  Switching it on is now a setup step, and the chef deletes a merged branch that is still there.
- **A bare `sleep` command may be refused,** while `sleep` inside a loop runs. The chef now waits with a loop.

What cryptorich-web's smoke test taught (2026-12-11, fixed in that repo, PR #52):

- **Cooks' copies sit inside the main folder** (`.claude/worktrees/`), and two tools saw both.
  - ESLint's legacy config search walks up through parent folders. So lint in a copy also loaded the main folder's
    `.eslintrc.json`, found `@next/next` twice, and failed. The cook stopped, as told, and the chef took the PR's
    CI check as the lint proof.
  - knip in the main folder counted the copy's files as unused (62 of them) and failed. A code commit there during
    a run would have been blocked.

  The fix was two lines in the repo, not the kitchen: `"root": true` in `.eslintrc.json`, and `.claude/worktrees/`
  in `.gitignore`. Setup step 2 now says so.

What the first real orders taught (2026-12-12, C1, W1 and T1; not fixed yet):

- **A check that only warns proves nothing.** cryptorich-web's knip lists unused exports as warnings and exits 0, so
  neither the check command nor the commit hook would catch a new one. Only the tasters, reading knip's list line
  by line, showed each ticket's names were gone.
- **A commit hook runs from the main folder.** Each repo sets `core.hooksPath` to the main checkout's `.githooks`,
  so every worktree runs main's copy. A ticket that changes the hook can be tried with a real commit only after it
  merges; before that, the taster runs the hook script directly. This also means a cook can't edit the hook that
  judges its own commit.
- **Git Bash's `sed -i` writes LF line endings.** In a repo whose files are CRLF on disk (`core.autocrlf true`), two
  cooks had to put CRLF back before committing.
- **Two tasters running at once overwrote each other's check log,** because both wrote to the same file name. A
  taster should keep its logs in its own worktree.

What the first visible change taught (2026-12-12, cryptorich-web's W2):

- **A headless run stops long background agents.** The first run's cook was stopped mid-proof, 10 minutes after the
  chef's last turn: `claude -p` waits that long for background agents, then stops them. The unattended command above
  now sets `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`, and the rerun went through in 29 minutes.
- **The chef measured before it planned.** It found the real cause the order had wrong (decorative lines drawn 800 px
  right of the page's centre, not the footer glow the order named), and steered the ticket to it.
- **The taster checked the design, not just the bug:** the home page's pixels, before and after, were the same apart
  from the scroll bar. The run also showed why the obvious variant, `overflow-x: hidden`, was wrong: `/members` would
  have scrolled inside the wrapper instead of the window.

Found while planning the next three repos (2026-12-11, fixed in 0.1.3):

- **The fast-forward after a merge moves whatever branch the main checkout is on.** Mike's cryptorich-web folder
  was on an old, merged branch, so the first merge there would have dragged that branch along to `main`. The chef
  now fast-forwards only while the main checkout is on the default branch, and records it otherwise.
- **A fresh worktree holds only what git tracks.** A new cryptorich-web worktree has no installed packages, and its
  commit hook then skipped knip and let the commit through. The kitchen file now has a **Worktree setup** line that
  every cook and taster runs first, and a check that skipped because something was missing counts as a failure,
  for the cook and the taster alike.

## Good to know (from the Claude Code docs, checked 2026-12-10)

- A plugin agent's prompt **replaces** Claude Code's default system prompt; CLAUDE.md still loads. So each prompt
  here says everything its role needs.
- Plugin agents can't carry `hooks`, `mcpServers` or `permissionMode` (Claude Code ignores those fields for plugins),
  so the rules live in the prompts and in each repo's own commit hooks and PR review.
- `isolation: worktree` starts each cook and taster from the remote default branch (not the local HEAD). A worktree
  with commits is kept until Claude Code's cleanup period ends (`cleanupPeriodDays`, 365 on Mike's machine), so the
  chef removes each one itself after the merge or the tasting.
- A plugin's agents are named with the plugin first: `kitchen:cook`, `kitchen:taster`. In the chef's `tools` line,
  `Agent(cook, taster)` matched nothing, and the chef could start no agent at all ("Available agents: none", seen
  2026-12-10). So the line is `Agent(kitchen:cook, kitchen:taster)`, and the chef starts them by those names. The
  limit applies only when the chef is the session's main thread (`--agent`).
