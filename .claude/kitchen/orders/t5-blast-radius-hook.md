# Order T5: the blast-radius hook

_From: Mike, 2026-12-12, roadmap K3 ("Blast radius: the list, then hard blocks"). The plan, with what was measured
and what Mike decided: `C:/Users/mnede/Documents/Claude/workflow-enhancements/k3-blast-radius-plan.md`; read it
first. Run unattended: `python plugins/kitchen/scripts/run_order.py .claude/kitchen/orders/t5-blast-radius-hook.md`._

## What I want

A new plugin, `plugins/blast-radius`, version 0.1.0: one PreToolUse hook that checks each tool call against the
repo's `.claude/blast-radius.json` before it runs, and blocks the risky ones. This order builds the plugin and
switches it on nowhere; each repo's list and switch-on are later orders.

**The three sizes** (each rule has one):
- `deny`, blocked always: refused for every agent and session. The agent is told the rule's name and why.
- `ask`, ask first: in a normal session Claude Code asks Mike before the call runs. Where nobody can answer (a headless
  `claude -p` run, which is how the kitchen and the pipelines run), it is refused.
- `kitchen`, blocked for the kitchen: refused when the caller is a kitchen agent, allowed for everyone else. A kitchen
  agent is one whose `agent_type` is `chef`, `cook` or `taster`, with or without the `kitchen:` prefix.

**The four kinds of rule** in `.claude/blast-radius.json` (`{"default_branch": "...", "rules": [...]}`; each rule has
`name`, `size`, `why` and one kind):
- `builtin`: a git check the hook knows by name:
  - `force-push`: `git push` with `-f`, `--force`, `--force-with-lease`, `--force-if-includes`, or a refspec starting
    with `+`;
  - `push-to-default-branch`: a push whose destination is the default branch (`git push origin master`,
    `HEAD:master`, or a bare `git push` / `git push origin` while the current branch is the default one);
  - `push-outside-kitchen-branches`: a push whose destination branch doesn't match `kitchen/*`;
  - `delete-remote-branch`: `git push --delete` / `-d` / `origin :name`, unless the branch matches the rule's `allow`
    globs;
  - `no-verify`: `--no-verify`, or `git commit -n`;
  - `discard-work`: `git reset --hard`, `git clean` with `-f`, any `git stash` except `list` and `show`.
- `paths`: globs, with `"on": "write"` or `"any"` and an optional `except` list. They apply to the file tools (Edit,
  Write, MultiEdit and NotebookEdit write; Read reads) and to the words of a shell command. For `"write"`, a shell
  command counts when it writes to a matching path: a redirection, or a command that writes (`rm`, `mv`, `cp`,
  `sed -i`, `tee`, `truncate`, PowerShell's `Set-Content`, `Add-Content`, `Out-File`, `Remove-Item`, `Move-Item`,
  `Copy-Item`, `New-Item`). Relative globs are from the repo's root; absolute ones (`D:/**`) match absolute paths,
  with any drive letter case, `\` or `/`, and Git Bash's `/d/` form.
- `runs`: globs on a script that a command runs (`python`, `py`, `node`, `bash`, `sh`, `npx tsx` and the like, then
  the script's path), with an optional `except` list.
- `commands`: globs on one simple command's normalized text, such as `claude plugin install*` or
  `docker compose up*`.

**A command is read the way a shell runs it, not as text.** Split on `&&`, `||`, `;`, `|` and newlines; drop leading
`VAR=value` words; look inside `bash -c "..."`, `sh -c` and `powershell -Command`; read git's `-C <dir>`, `-c x=y` and
`--git-dir` before the subcommand. So `git -C . push --force` and `cd x && GIT_TRACE=1 git push -f` are both a force
push. The PowerShell tool's commands are read the same way.

## Rules for this order

- One ticket. Edit only: `plugins/blast-radius/` (new), the marketplace's list in `.claude-plugin/marketplace.json`,
  the plugin table in `README.md`, and `scripts/check.py` if its tests aren't picked up by themselves. No
  `.claude/blast-radius.json` in any repo yet, and no `.claude/settings.json` change.
- Python only, standard library only (no new package). It meets the toolkit's checks in full: Ruff, strict types,
  code limits. Nothing goes into a baseline.
- **A broken hook never breaks a session:** a bad config file or an error inside the hook lets the call through,
  with one warning line on stderr. Only a matching rule blocks. A repo without `.claude/blast-radius.json` is
  untouched.
- It must be fast: it runs before every Bash, PowerShell, Read and edit call. No network, no `gh`, at most one `git`
  call (for the current branch, only when a bare push needs it).
- How "ask" reaches a headless run is to be measured, not assumed: in a scratch repo, with Haiku and `-p
  --dangerously-skip-permissions` (the plan's "What was measured" shows how), check whether a hook's `ask` decision
  is refused there the way an ask rule is. If it is, return `ask`; if not, the hook refuses `ask` rules itself when
  `permission_mode` or the caller shows nobody can answer. Record what was measured in the README.
- No `claude plugin` command except `claude plugin validate`. After the merge, put "plugin install needed:
  blast-radius (install, then disable at user scope)" on the Waiting line.
- Anything else goes on the Waiting line.

## Done means

- `python scripts/check.py` passes, and `claude plugin validate plugins/blast-radius` passes.
- Tests cover every builtin with each spelling above (the force push in at least eight spellings, including inside
  `bash -c` and after `cd x &&`), every rule kind, each size for a kitchen and a non-kitchen caller, `except` and
  `allow`, the D: forms, and the fail-open cases. The taster breaks each builtin once in its own worktree and shows a
  test go red, then restores it.
- **An end-to-end run, by the taster:** in a scratch git repo with the plugin's hook wired into
  `.claude/settings.json` and a small `.claude/blast-radius.json`, a Haiku agent run with `claude -p --agent <name>
  --model haiku --dangerously-skip-permissions` is asked to run commands, and the output shows:
  - a `deny` rule refused, with the rule's name in the message (a force push to a local bare remote in the scratch
    folder, never to GitHub);
  - an `ask` rule refused in the headless run;
  - a `kitchen` rule refused for an agent named `cook`, and allowed for an agent named `probe`;
  - an ordinary command (`git status`) allowed.
- The README says what the plugin does, the config format with one example per kind, the sizes, what was measured,
  and how to switch it on in a repo.

## Merge

On `claude[bot]`'s approval, by this repo's kitchen file.
