# claude-toolkit

Mike's shared Claude Code tools: one plugin per tool under `plugins/`, each off by default. `README.md` lists them,
where each is on, and how to switch one on. This repo is public on GitHub.

## Check

`python scripts/check.py` runs every plugin's tests, the file-placement scan, Ruff, strict types (basedpyright) and the
code limits, in parallel, in about two minutes. It passes before a pull request opens, and CI runs it on every pull
request; GitHub won't merge one that fails. `--only <text>` runs a few, and `--list` shows what it runs. First time on
a machine: `python -m pip install --user -r scripts/requirements-check.txt`.

- **Baselines only shrink.** `.claude/basedpyright-baseline.json` and `.claude/code-limits-baseline.json` hold what
  failed when the checks started (2026-12-12). New code meets the checks in full. Never rewrite a baseline or raise a
  limit to pass; after a clean-up, shrink it (`code_limits.py --shrink`, `basedpyright --writebaseline`).
- **The Stop hook** (`stop-check`, `.claude/stop-check.json`) runs Ruff, types and code limits on the Python files you
  edited before you may finish. Fix what it reports.

Never run `plugins/chatgpt-image/scripts/test_chat_lifecycle.py` on your own: it drives Mike's live ChatGPT account.

## Pull requests

Every change goes through a pull request:
1. Work on a branch, and review the change yourself.
2. Open the PR.
3. `claude[bot]` reviews it.
4. The session fixes or answers each finding, then merges with
   `gh pr merge <n> --merge --author-email 8772268+CodeMonkey-Mike@users.noreply.github.com`.

Commits use that same no-reply address, which this clone's git config sets.

## What the code doesn't tell you

- **Other repos run some of these scripts straight from this folder,** so a merged change reaches them at once:
  - `file-placement` and `harness-check`: commit hooks in social-media and cryptorich-web;
  - `headless-agent`: social-media's pipelines and linkedin-automation;
  - `chatgpt-image`: social-media's pipelines;
  - `plugins/kitchen/scripts/ledger.py`: every kitchen;
  - `plugins/kitchen/scripts/run_order.py`: a session starting an order in any kitchen.

  Their paths, arguments and output are an interface. Change them only with Mike's OK, and update every caller in
  the same change.
- **Claude Code loads agents, skills and hooks from its plugin cache,** which keeps one copy per version. So a change
  to any of them, or to a script a hook runs, bumps the version in the plugin's `.claude-plugin/plugin.json`.
  Otherwise `claude plugin update` keeps the old copy. After the merge, a session runs
  `claude plugin marketplace update mike-tools`, then `claude plugin update <name>@mike-tools`.
- **This repo is public.** No secrets, tokens, personal email or private data, in any file, commit or PR.
- **Keep an agent's `description:` under 200 characters.** That is harness-check's limit, and
  `python scripts/check.py` checks it.
