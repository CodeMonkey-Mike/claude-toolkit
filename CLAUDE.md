# MonkeyStack

## How to work

- **Name the rule.** When a rule in this file changes a decision, name the rule in your reply.
- **Find out first.** The ask is the slow path: when the answer can be observed (run the test, read the script), find
  out instead of asking. Ask only for design or preference calls, and for anything this file says needs Mike's OK.
- **Report what blocks you** instead of claiming success.
- **No tautological tests.** A test that can only pass, or that repeats the code's own expression, proves nothing.
- **Done:** `python scripts/check.py` passes and you show its output, plus the proof the table below asks for.

## Code design

Mike, 2026-12-20: new code follows four of the five "SOLID" rules, and a change to old code follows them in the part
it changes. The fifth, dependency inversion, is left out on purpose. Old code that breaks them is fixed as roadmap item D6.

1. **One job per function and module.** Reading files, calling an outside service and deciding what to do are
   separate functions. The code limits enforce part of this.
2. **Extend, don't edit.** A new case doesn't grow an `if/elif` on a kind string: use a table of handlers
   (`{"x": handle_x}`), or take a function as an argument.
3. **A wrapper keeps the promise.** A subclass method takes what its parent's takes and returns what it returns (the
   strict types check overrides). A wrapper function passes on the arguments it doesn't use (`**kwargs`).
4. **Only what it uses.** A function takes the values it needs (`order_path`), not a whole dict it reads one key from.

## Run, check, verify

`python scripts/check.py` runs every plugin's tests and the repo's checks, in parallel, in about three minutes. `--list`
shows what it runs, and `--only <text>` runs a few. First time on a machine:
`python -m pip install --user -r scripts/requirements-check.txt`.

- **Check before the PR.** The check command passes before a pull request opens. CI runs it on every pull request,
  and GitHub won't merge one that fails.
- **Baselines only shrink.** `.claude/basedpyright-baseline.json` and `.claude/code-limits-baseline.json` hold what
  failed when the checks started (2026-12-12). New code meets the checks in full. Never rewrite a baseline or raise a
  limit to pass; after a clean-up, shrink it (`code_limits.py --shrink`, `basedpyright --writebaseline`).
- **No `Any` in a script.** The types check refuses it (`reportExplicitAny`; orders T17 to T19 took out the old ones).
  Data from outside is `object` or a `TypedDict`, and the code looks before it uses it. Tests may use `Any`: a new
  plugin's tests folder needs its own entry in `pyrightconfig.json`, above the plugin's.
- **Fix what stop-check reports.** Before you may finish, its Stop hook runs the checks in `.claude/stop-check.json`
  (Ruff, types and code limits) on the Python files you edited.
- **Leave the live ChatGPT test alone.** Never run `plugins/chatgpt-image/scripts/test_chat_lifecycle.py` on your
  own: it drives Mike's live ChatGPT account.

| Change | What counts as proof |
|---|---|
| A new or changed test | It passes; the taster breaks the code it tests in its own worktree, sees it red, restores it |
| A change to a script | Its own test. Never a real run of anything on the kitchen file's blast-radius list |
| Agent, skill or hook, or a script a hook runs | **Bump the version**; `claude plugin validate plugins/<name>` passes |
| A script other repos run (below) | Also one read-only run on a caller, before and after: same output and exit code |
| The check command or CI | The PR's CI run passes; a new check is in `--list`, shown red once, then restored |
| A shrunk baseline | By `code_limits.py --shrink` or `basedpyright --writebaseline`; its diff only drops or lowers |
| A new plugin | `claude plugin validate .` passes (`README.md`, "Add a tool"), and `--list` shows its tests |
| Docs only | The check command passes on this machine (CI skips its dead-pointer rule); there is no test to show red |

## Pull requests

**Every change goes through a pull request:**
1. Work on a branch, and review the change yourself.
2. Open the PR.
3. `claude[bot]` reviews it.
4. The session fixes or answers each finding, then merges with
   `gh pr merge <n> --merge --author-email 8772268+CodeMonkey-Mike@users.noreply.github.com`.

**The no-reply address.** Commits use that same no-reply address, which this clone's git config sets.

## What the code doesn't tell you

- **Scripts other repos run.** Other repos run some of these scripts straight from this folder, so a merged change
  reaches them at once. Their paths, arguments and output are an interface: change them only with Mike's OK, and
  update every caller in the same change.
  - `file-placement` and `harness-check`: commit hooks in social-media and cryptorich-web;
  - `headless-agent`: social-media's pipelines and linkedin-automation;
  - `chatgpt-image`: social-media's pipelines;
  - `plugins/kitchen/scripts/ledger.py`: every kitchen;
  - `plugins/kitchen/scripts/run_order.py`: a session starting an order in any kitchen.
- **Bump the version.** Claude Code loads agents, skills and hooks from its plugin cache, which keeps one copy per
  version. So a change to any of them, or to a script a hook runs, bumps the version in the plugin's
  `.claude-plugin/plugin.json`. Otherwise `claude plugin update` keeps the old copy. After the merge, a session runs
  `claude plugin marketplace update monkeystack`, then `claude plugin update <name>@monkeystack`.
- **This repo is public.** No secrets, tokens, personal email or private data, in any file, commit or PR.

## Glossary: the one name to use

- **plugin**: one tool, a folder under `plugins/`, off by default; `README.md` lists each and where it is on.
- **`monkeystack`**: this repo, and the plugin marketplace it is (`.claude-plugin/marketplace.json`).
- **plugin cache**: Claude Code's copy of each installed plugin, one per version; agents, skills and hooks load from it.
- **main checkout**: this repo's clone that other repos run scripts from; the kitchen's worktrees sit inside it.
- **worktree**: a cook's or taster's own copy of the repo, under `.claude/worktrees/` (git-ignored).
- **default branch**: `master`, where every pull request merges.
- **check command**: `python scripts/check.py`: every plugin's tests and every repo-wide check.
- **CI**: the `check` job of `.github/workflows/check.yml`: the check command on Windows, on every pull request.
- **commit hook**: `.githooks/pre-commit`, file-placement on what is staged; on once per clone (`core.hooksPath`).
- **Stop hook**: a hook that runs as an agent ends its turn; here, stop-check's and file-placement's.
- **baseline**: what a check found when it started, recorded so it may only shrink: `.claude/*-baseline.json`.
- **code limits**: the code-limits plugin's check of file length, and of each function's length, complexity and nesting.
- **rules file**: file-placement's `.claude/file-placement.json`: where each file may live.
- **limits file**: harness-check's `.claude/harness-check.json`; this repo has none, so its defaults apply.
- **dead-pointer**: the file-placement rule that fails a file naming a script that doesn't exist.
- **orphan-script**: the file-placement rule that fails a script nothing imports, calls or names.
- **caller**: a repo or script that runs a script from this folder.
- **kitchen**: a repo's setup of the kitchen plugin: a chef, cooks and tasters working through one order.
- **kitchen file**: `.claude/kitchen.md`, this repo's rules for the kitchen.
- **order**: a job Mike writes down for the kitchen, in `.claude/kitchen/orders/` (tracked, so public).
- **ticket**: one piece of an order, one PR: Goal, Scope, Done means, Context, Branch.
- **chef**: the agent that splits an order into tickets, briefs cooks and tasters, and opens and merges the PRs.
- **cook**: the agent that builds one ticket in its own worktree and pushes the branch.
- **taster**: the agent that checks one branch with fresh eyes before its PR, and fixes nothing.
- **`claude[bot]`**: the PR reviewer (`.github/workflows/claude-code-review.yml`); the kitchen calls it the critic.
- **finding**: a problem a review or a check reports; on a PR, a comment from `claude[bot]`.
- **mistake log**: `.claude/agent-mistakes.md` (`.claude/make-it-a-check.json` names it): a row per mistake an agent was corrected on, with its check or why none can hold it; only make-it-a-check's `mistakes.py` writes it, as `/make-it-a-check` does.
- **ledger**: one order's state, `.claude/kitchen/ledger.*` (git-ignored), kept by `plugins/kitchen/scripts/ledger.py`.
- **Waiting on Mike**: the ledger's line for the one thing the kitchen needs from Mike.
- **blast radius**: how much damage an action does if the agent got it wrong; the kitchen file's blast-radius list names the steps nobody in the kitchen takes, and the blast-radius plugin enforces part of that list.
- **roadmap**: Mike's numbered plan (K1, K4, K12), kept outside this repo; docs and commits cite its items.
- **stand-in repo**: a throwaway git repo a test builds, so that no test touches a real one.
