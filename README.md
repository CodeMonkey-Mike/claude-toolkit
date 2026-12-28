# MonkeyStack

_Started 2026-12-09. Named `claude-toolkit`, with a marketplace named `mike-tools`, until 2026-12-28._

## What this is

Mike's shared Claude Code tools: the skills that more than one project under `C:\Users\mnede\Documents\Claude\`
uses. Each tool is its own small **plugin**. Every plugin is **off by default**, and a project switches on only the
ones it uses. That is the rule from `workflow-enhancements/trim-the-harness.md`: nothing loads in a session unless
the project asked for it.

The folder is a local plugin **marketplace** named `monkeystack`. Installing a plugin copies it into Claude Code's
plugin cache (`~/.claude/plugins/cache/monkeystack/<name>/<version>/`), so an edit here reaches Claude after
`claude plugin marketplace update monkeystack` and `claude plugin update <name>@monkeystack`. A pipeline that runs a
script from this folder runs the file here, the current one.

## What is in it

| Plugin | What it does | Came from | On in |
|---|---|---|---|
| `watch` | `/watch <url or file>`: downloads a video, pulls frames and a transcript, answers questions about it | [bradautomates/claude-video](https://github.com/bradautomates/claude-video) v0.1.3 (MIT) | every project (user settings) |
| `excalidraw-diagram` | Draws Excalidraw diagrams, with a live preview server and a render check | [coleam00/excalidraw-diagram-skill](https://github.com/coleam00/excalidraw-diagram-skill) | `system-design`, `social-media` |
| `chatgpt-image` | Makes images with ChatGPT in the logged-in `chatgpt-profile` Chrome, through a chat pool that registers, reuses and deletes every chat | `social-media/repurpose/` (Mike's own, moved 2026-12-09) | `social-media` |
| `harness-check` | Keeps what a project loads into every session small: each agent's description at most 200 characters, a size limit on every `CLAUDE.md`, a warning when the memory index grows. A hook checks the file the moment a session writes it; the same script runs at commit. **No skill**, so it adds nothing to the context | Mike's own (2026-12-09), from `workflow-enhancements/trim-the-harness.md` | `social-media`, `linkedin-automation` |
| `file-placement` | Keeps every file where the repo's rules say it belongs: one rules file per repo (`.claude/file-placement.json`), ten rules from stray files in the root to orphan scripts and docs naming a script that doesn't exist, checked at the end of every turn and at commit. **No skill**, so it adds nothing to the context | Mike's own: social-media's `scripts/check-file-placement.py` (2026-11-09 to 2026-12-10), moved here 2026-12-10 | `monkeystack` (its own rules), `social-media`, `cryptorich-web`, `coin-research` |
| `higgsfield` | Three skills for Higgsfield: `higgsfield-generate` (images and videos through the `higgsfield` CLI), `higgsfield-soul-id` (a face model for identity-faithful generations) and `higgsfield-voice` (voice tracks from the Audio page, driven in a logged-in Chrome because it has no API) | Higgsfield's own skills for its CLI (version 0.3.0) and Mike's voice skill, all moved from `social-media/video-creation/skills/` on 2026-12-09 | `social-media` |
| `headless-agent` | Python code that starts a Claude Code agent headless (`claude -p --agent`): the real `claude.exe`, a clean environment, one retry when the API is overloaded, one rerun on Opus when the Fable allowance is out. **No skill, hook or command**: pipelines import it | Mike's own: the three copies in social-media's two graphs and linkedin-automation's `find_jobs.py`, made one on 2026-12-09 | nothing to switch on: social-media and linkedin-automation import it |
| `kitchen` | A small crew for one order: a `chef` that plans tickets and never edits code, `cook`s that each build one ticket in their own git worktree, and a `taster` that checks every ticket before its PR into the order's branch, which then goes into the default branch as one PR; the repo's PR reviewer is the critic. Each repo supplies its rules in `.claude/kitchen.md`; the chef's ledger is `plugins/kitchen/scripts/ledger.py`. Start it with `claude --agent chef`, or unattended with `plugins/kitchen/scripts/run_order.py` | Mike's own (2026-12-10), roadmap K12; design in `workflow-enhancements/cryptorich-dev-environment.md` | `social-media` (the pilot), since 2026-12-11 `monkeystack`, `coin-research` and `cryptorich-web`, and since 2026-12-23 `mikeneder-be` (it merges nothing there: Lee reviews) |
| `pr-review` | The `claude[bot]` second review on pull requests: the workflow template, `set-claude-token.sh` (saves the bot's token to one or more repos without ever showing it) and `check-claude-token.sh` (tests it). **No skill, hook or agent** | Mike's own (2026-12-11), roadmap K22; the workflow is social-media's | nothing to switch on: repos copy the workflow, and the scripts run from here |
| `stop-check` | Before an agent may finish its turn, runs the repo's fast checks (listed in `.claude/stop-check.json`) on the files that agent edited, and hands any failure back to it to fix. Each agent, kitchen cooks included, is checked on its own edits only; after 3 blocks in a row it may stop and the person gets a notice. **No skill**, so it adds nothing to the context | Mike's own (2026-12-12), roadmap K1; plan in `workflow-enhancements/k1-k4-checks-plan.md` | not on yet |
| `code-limits` | No god files, no god functions: a limit on each file's length and on each Python function's length, branches (complexity) and nesting. What is over a limit when a repo starts is recorded at that size and may only shrink; anything new must meet the limits. **No skill, hook or command**: a repo's check and its stop-check rules run `scripts/code_limits.py` | Mike's own (2026-12-12), roadmap K4; plan in `workflow-enhancements/k1-k4-checks-plan.md` | not on yet |
| `blast-radius` | The wall behind every "never do this" list: before each Bash, PowerShell, Read or edit call, a hook checks it against the repo's `.claude/blast-radius.json` and refuses it (`deny`; `kitchen`, for the kitchen's agents only) or asks a person first (`ask`; with permission prompts off, as in the kitchen, the hook refuses it instead). Rules are six git checks by name (force push, push to the default branch, delete a remote branch, `--no-verify`, ...), paths, scripts run, and commands, and a command is read the way a shell runs it. **No skill**, so it adds nothing to the context | Mike's own (2026-12-12), roadmap K3; plan in `workflow-enhancements/k3-blast-radius-plan.md` | `monkeystack`, `cryptorich-web` (each its own rules) |
| `ontology` | What a repo's words mean, as a standard graph: `scripts/ontology.py` reads the repo's `ontology.yaml`, builds RDF (with RDFS, OWL and PROV), checks it with SHACL shapes, reasons over it with OWL-RL, answers SPARQL and impact questions, and writes a glossary of the certified terms into a `.md` file (the check fails when it goes stale). An MCP server (`scripts/onto_mcp.py`) gives agents three read-only tools on the same file: `ontology_term`, `ontology_impact` and `ontology_sparql`; the kitchen's cook and taster may use them. **No skill, hook or agent**: a repo's check runs the script, and the MCP server's three tools are all it adds to a session | Mike's own (2026-12-15), roadmap K23 and K24; details in `plugins/ontology/README.md` | not on yet: a repo's check runs its script from this folder without it (none does yet); the MCP server needs it on |
| `make-it-a-check` | `/make-it-a-check <the correction>`: when Mike corrects an agent ("don't do X", "always Y"), a fresh `check-maker` agent turns the correction into the cheapest check that fails (a type, a lint rule in the repo's linter config, a test, a rule in the repo's check script, or a blast-radius rule), plants the mistake once to show it red, then green, removes the prose rule it replaces, and logs the mistake in the repo's **mistake log** with `plugins/make-it-a-check/scripts/mistakes.py`. A judgment no check can hold (tone, taste) is logged as prose, and a mistake that comes back shows up in the log's `repeats`. The skill's and the agent's one-line descriptions are all it adds to a session | Mike's own (2026-12-17), roadmap K8; details in `plugins/make-it-a-check/README.md` | not on yet: a session switches it on here; this repo's log is `.claude/agent-mistakes.md` |
| `away-check` | When Mike says he is leaving ("going to bed", "stepping out"), checks the repo's sign-ins before the agent answers and has it name every one that is out, with the fix. Each repo lists its sign-ins in `.claude/away-check.json`: a command to run, or a cookie to look for in a Chrome profile (no window opens). **No skill**, so it adds nothing to the context | Mike's own (2026-12-20), after a video run stopped overnight on a signed-out Envato profile | every project (user settings); rules files in `social-media` and `cryptorich-web` |
| `scorecard` | Does the agents' work hold up? `scripts/scorecard.py` reads several repos' kitchen ledgers, git history and pull requests, and writes a page a month: how much was right the first time, how much later needed a fix, and both by how many tickets ran at once. It finds the suspects; a person or agent reads each one. **No skill, hook or agent** | Mike's own (2026-12-28), roadmap K16; details in `plugins/scorecard/README.md` | nothing to switch on: it runs from here, and the results live outside this repo |

What we changed in each, compared with the original:

- **`watch`**
  - Uses a local `whisper` program first and only asks for an API key when there is none (`SKILL.md`).
  - The startup hook prints nothing unless `ffmpeg` or `yt-dlp` is missing. The original printed a status line into
    every session, and on Windows a file-permission warning that could never be cleared.
  - `commands/watch.md` is removed. It only called the skill, and it made `watch` show up twice.
- **`excalidraw-diagram`**
  - Live mode: `references/live_preview.py` is a two-way preview server (one port, every diagram), and `SKILL.md`
    has the "Mike's setup: LIVE mode" section.
  - Renders with the system Python, and the template pins Excalidraw 0.18.0.
- **`chatgpt-image`** (moved from social-media, not cloned)
  - The tools read the calling project's folders from its `.claude/chatgpt-image.json` (`scripts/project_folders.py`)
    instead of social-media's paths written into them.
  - The chat registry and the Chrome profile are machine-wide, under `%LOCALAPPDATA%\Google\Chrome\` (the registry
    was a file in the social-media repo).
  - The lint scans the folder it is given (`--root`).

- **`harness-check`** (written here, not cloned)
  - The agent-description check began as social-media's `check-agent-descriptions` script and moved here the
    same day, so every project runs the same one. Each project's limits are in its `.claude/harness-check.json`.
  - Details, the limits file and how to wire a commit hook: `plugins/harness-check/README.md`.

- **`file-placement`** (moved from social-media, not cloned)
  - The check reads only the repo's rules file. A rule a repo doesn't use is `off`, and the settings only it reads
    may be left out; the fix messages are generic, and a repo replaces them with its own (`fix`, `fix_footer`).
  - Proved the same before and after: on a stand-in repo with a file breaking every rule, the old and the new
    check print the same thing and exit the same way in all four modes (full check, commit, paths, end of turn).
  - This repo runs it on itself: `.claude/file-placement.json` and `.githooks/pre-commit`.
  - Details, the rules file and how to switch it on in a repo: `plugins/file-placement/README.md`.

- **`kitchen`** (written here, not cloned)
  - Three agents (`chef`, `cook`, `taster`), the ledger script and two templates; no skill, hook or command.
  - Details, the ticket and ledger formats, and how to switch it on in a repo: `plugins/kitchen/README.md`.

- **`higgsfield`** (moved from social-media, not cloned)
  - The voice scripts save their screenshots in the temp folder and run from any folder (in social-media they used
    its `video-creation/cache/`).
  - Shorter descriptions for the three skills, and Mike's Seedance 480p rule at the top of `higgsfield-generate`.
  - Details: `plugins/higgsfield/README.md`.

- **`headless-agent`** (made here from three copies)
  - The three copies were the same code. The retry rules became one function, `run_with_fallbacks()`, which each
    pipeline calls with its own way of running the agent once (its log, its heartbeat, where a long prompt goes).
  - Details and the reason for each rule: `plugins/headless-agent/README.md`.

- **`pr-review`** (written here; the workflow is social-media's)
  - The token scripts turn the first setup's four failed tries into checks. The token is read hidden and joined
    when the terminal wrapped it. Its start and length are checked before anything is saved. It is never printed.
  - Details, adding the bot to a repo, and renewing the token: `plugins/pr-review/README.md`.

The first commits of this repo hold each original unchanged, so `git log -- plugins/<name>` shows every change of ours.

## Switch a plugin on in a project

In that project's `.claude/settings.json`:

```json
{
  "enabledPlugins": {
    "excalidraw-diagram@monkeystack": true
  }
}
```

It takes effect in the next session started in that project. To switch one on everywhere, put the same line in
`~/.claude/settings.json`. `claude plugin list` shows what is on where you are.

## Set it up on a new machine

1. Clone this repo next to the other projects, as `C:\Users\mnede\Documents\Claude\monkeystack`.
2. `claude plugin marketplace add "C:\Users\mnede\Documents\Claude\monkeystack"`
3. `claude plugin install <name>@monkeystack` for each plugin (`watch`, `excalidraw-diagram`, `chatgpt-image`,
   `harness-check`, `file-placement`, `higgsfield`, `kitchen`, `away-check`)
4. Set which ones are on (see above).
5. `watch` needs `ffmpeg`, `yt-dlp` and, for videos without captions, a `whisper` program.
   `excalidraw-diagram` needs Python with `playwright` and its Chromium. `chatgpt-image` needs Python with
   `playwright`, Chrome, and one login: `python plugins/chatgpt-image/scripts/setup_chatgpt.py`. `harness-check`
   needs only Python, as `python` on the PATH. `higgsfield` needs the `higgsfield` CLI and its login, and for the
   voice skill Python with `playwright` and the logged-in `hfbot-profile` Chrome (`plugins/higgsfield/README.md`).
   `headless-agent` is never installed or switched on: code imports it from this folder. Nor is `pr-review`: repos
   copy its workflow, and its scripts run from this folder. Nor is `scorecard`: its script runs from this folder. Nor is `ontology` for its check: a repo's check runs its
   script, which needs Python with PyYAML, rdflib, pySHACL and owlrl at the versions in
   `scripts/requirements-check.txt`. Its MCP server needs it installed and on, and Python with `mcp` too.

## Add a tool

1. `plugins/<name>/.claude-plugin/plugin.json` with `"defaultEnabled": false`.
2. The skill as `plugins/<name>/SKILL.md` (one skill) or `plugins/<name>/skills/<skill>/SKILL.md` (several). Scripts go
   beside it. A tool never assumes one project's folders: it takes its output folder as an input. A plugin does
   not need a skill: `harness-check` is a hook (`hooks/hooks.json`) and a script, and costs no context.
3. One more entry in `.claude-plugin/marketplace.json`.
4. `claude plugin validate .` and then `claude plugin install <name>@monkeystack`.
5. State that must outlive a session (logins, registries) lives outside this repo.

## Not here, on purpose

- **Remotion** is a project the pipelines run, not something Claude loads. It has its own repo beside this one since
  2026-12-09: `C:/Users/mnede/Documents/Claude/remotion`.
- **Anything only one project uses** stays in that project's `.claude/` folder.

The plan this repo came from: `social-media/video-creation/todo/SHARED-TOOLKIT.md`.
