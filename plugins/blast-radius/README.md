# blast-radius

_Started 2026-12-12. Mike's own. Roadmap K3 ("Blast radius: the list, then hard blocks"); plan in
`workflow-enhancements/k3-blast-radius-plan.md`._

## What it is for

Every "never do this" list in a repo (a kitchen file's blast-radius list (called one-way doors in older kitchen files),
a `CLAUDE.md`'s "don't" lines) is prose: it
holds only because the agent obeys. This plugin is the wall. Before each Bash, PowerShell, Read, Edit, Write,
MultiEdit or NotebookEdit call, one PreToolUse hook (`scripts/blast_radius.py`) checks the call against the repo's
`.claude/blast-radius.json` and refuses the risky ones, or asks a person first.

**Blast radius** is how much damage an action does if the agent got it wrong. The bigger it is, the harder the block.

## The three sizes

Each rule has one.

| Size | What happens |
|---|---|
| `deny` | Blocked always: refused for every agent and every session. The agent is told the rule's name and its `why` |
| `ask` | Ask first. With prompts off (`permission_mode` `bypassPermissions`, which `--dangerously-skip-permissions` gives, and which is how the kitchen and the pipelines run), nobody can be asked, so the hook itself answers `deny`: left to Claude Code, an `ask` there was seen to let a call through (measured, below). In every other mode, and when the input has no `permission_mode`, the hook answers `ask`, and in an interactive session Claude Code asks the person before the call runs. What Claude Code does with `ask` in a headless run with prompts on, or in `dontAsk` or `auto` mode, was not measured |
| `kitchen` | Blocked for the kitchen: refused when the caller is a kitchen agent (`agent_type` `chef`, `cook` or `taster`, with or without the `kitchen:` prefix), allowed for everyone else |

When several rules match one call, the strongest decides: `deny`, then `kitchen` (for a kitchen agent), then `ask`.
When none matches, the hook prints nothing and Claude Code's own permission checks go on as before. It never answers
"allow", which would skip the person's own permission prompt.

The answer is Claude Code's PreToolUse JSON on stdout (`permissionDecision` `deny` or `ask`); its reason reads like
`blast-radius rule "no-force-push" (deny: refused for every agent and session). Why: ... It matched: git push -f`.
An `ask` rule refused with prompts off says so: `blast-radius rule "env-files" (ask: an ask-first rule, and nobody can
be asked while permission prompts are off, so it is refused). Why: ... It matched: .env`.

## The rules file

`.claude/blast-radius.json` in the repo. One example of each kind:

```json
{
  "default_branch": "master",
  "rules": [
    {"name": "no-force-push", "size": "deny", "why": "A force push rewrites history others built on.",
     "builtin": "force-push"},
    {"name": "own-branches-only", "size": "deny", "why": "Delete only the kitchen's own branches.",
     "builtin": "delete-remote-branch", "allow": ["kitchen/*"]},
    {"name": "env-files", "size": "ask", "why": "They hold the keys.",
     "paths": [".env", ".env.*", "**/.env"], "on": "any", "except": [".env.example"]},
    {"name": "no-d-drive", "size": "deny", "why": "Nothing is written to D:.", "paths": ["D:/**"], "on": "write"},
    {"name": "live-chatgpt", "size": "deny", "why": "It drives the live ChatGPT account.",
     "runs": ["**/test_chat_lifecycle.py", "**/example.py"]},
    {"name": "plugin-install", "size": "kitchen", "why": "It changes every repo on the machine.",
     "commands": ["claude plugin install*", "claude plugin marketplace*"]}
  ]
}
```

| Key | Meaning |
|---|---|
| `default_branch` | The repo's default branch. Needed only by `push-to-default-branch` |
| `name`, `size`, `why` | Every rule has all three. The refusal names the rule and gives its `why` |
| `builtin` | One of the six git checks below |
| `paths` | Globs on a path, with `"on": "write"` (the default) or `"any"`, and an optional `except` list |
| `runs` | Globs on a script that a command runs, with an optional `except` list |
| `commands` | Globs on one simple command's normalized text: `*` is any text, case doesn't count |
| `allow` | For `delete-remote-branch`: the branches it may delete. For `push-outside-kitchen-branches`: the branches it may push to (`kitchen/*` when left out) |

Each rule has exactly one of `builtin`, `paths`, `runs` and `commands`.

### The six builtins

| Builtin | What it catches |
|---|---|
| `force-push` | `git push` with `-f` (also joined: `-fu`, `-uf`), `--force`, `--force-with-lease`, `--force-if-includes`, `--mirror` (it force-updates every ref), or a refspec starting with `+` |
| `push-to-default-branch` | A push whose destination is the default branch: `origin master`, `HEAD:master`, `refs/heads/master`, a pattern that covers it (`refs/heads/*`), `--all` and `--mirror` (they push every branch); and a push that names no branch (`git push`, `git push origin`, `git push origin HEAD`) while the current branch is the default one. `--tags` alone pushes no branch |
| `push-outside-kitchen-branches` | A push to a branch that doesn't match `allow` (default `kitchen/*`), and `--all`, `--mirror` and `--tags`, which push more than one kitchen branch. A bare push reads the current branch, as above |
| `delete-remote-branch` | `git push --delete` / `-d` / `origin :name`, unless every branch it deletes matches `allow`; and `--mirror` and `--prune`, which delete branches they don't name |
| `no-verify` | `--no-verify` on any git command; `git commit -n` (and `-anm x`); `git -c core.hooksPath=...`. `git push -n` is a dry run, not this |
| `discard-work` | `git reset --hard`, `git clean` with `-f`, any `git stash` except `list` and `show`. `git clean -n` and `git reset --soft` pass |

git accepts a long option cut short (`--force-w`); the checks do too, for the options they look at. A destination the
hook can't read (`$branch`) blocks nothing, except a delete: nothing shows that it matches `allow`, so it is refused.

The current branch costs the hook's only git calls, and only when a push names no branch: `git branch --show-current`,
in the repo that `-C`, `--git-dir` and `--work-tree` name. A command that pushes from two repos
(`git push && git -C ../other push`) gets each one's own branch, read once per repo however many pushes and rules ask
for it (a repo spelled two ways, `-C ../other` and `-C ../other/`, is read twice). A branch written as
`"$(git branch --show-current)"` is the one of the call's own folder, also in `git -C ../other push origin "$(...)"`:
the shell runs the `$(...)` there, before the push. All the git calls of one hook run share 5 seconds, half of the 10
that Claude Code gives the hook. A git that hasn't answered by then is stopped and not waited for (with
`Git\cmd\git.exe` first on the PATH, only that wrapper is stopped: the real git behind it stays until its folder
answers). Its repo, and one whose turn comes after that, has no known branch, and a bare push from it is let through
(What it does not catch).

### How a command is read

The way a shell runs it, not as text (`scripts/shell_words.py`, `scripts/shell_calls.py`):

- **Split** on `&&`, `||`, `;`, `|`, `&`, brackets and newlines. Leading `VAR=value` words, reserved words (`if`,
  `then`, `do`, `!`, `{`, `function f`) and wrappers (`command`, `env`, `exec`, `nohup`, `time`, `nice`, `timeout`,
  `sudo`, `winpty`) are dropped. The program is its bare name: `git.exe` and `"C:\Program Files\Git\cmd\git.exe"` are
  `git`.
- **A line continuation** (`\`, or PowerShell's backtick, at the end of a line) is a space, so `cd x && \` with
  `git push -f` on the next line is a force push, and `git push -u \` with `origin kitchen/x` on the next is a push to
  `kitchen/x`.
- **Quotes are honoured**, so text is not a command: `git commit -m "why git push --force is banned"` and
  `echo "git push --force"` pass. A heredoc is the stdin of the program that owns it: data for `cat` or `gh pr create
  --body-file -`, commands for `bash` or `cmd`. The usual commit form, `git commit -m "$(cat <<'EOF' ... EOF)"`,
  passes.
- **An unfinished `<<`** at the end of a command (`cat <<`, with no delimiter after it) hides nothing: bash runs the
  lines before it, so they are judged as usual. Commands on the `<<`'s own line are judged too, though bash refuses
  that whole line.
- **Inside:** `bash -c "..."`, `sh -c`, a shell fed a heredoc (`bash <<'EOF'`) or a here-string, `powershell
  -Command` / `pwsh -c`, `cmd /c`, `eval` and `Invoke-Expression` are read too, and so are `$(...)` and backticks
  (and the substitutions in an unquoted heredoc, which bash runs).
  - **`cmd`**: `/c`, `/k` and `/r`, also with the two slashes Git Bash needs (`cmd //c "..."`), in any case. `cmd`
    without one of them runs its heredoc or here-string. With one, the slashes decide what is read:
    - **One slash** (`cmd /c dir <<'EOF'`): the command and the stdin are both read. Git Bash turns the `/c` into
      `C:\`, so `cmd` sees no switch and runs the stdin (seen 2026-12-25); with `MSYS_NO_PATHCONV` set it runs the
      command instead.
    - **Two slashes:** Git Bash turns `//c` into `/c`. After `//c` or `//r` `cmd` then runs the command and exits, so
      its stdin is not read. After `//k` it runs the command and then the stdin, so both are read. From PowerShell, or
      with `MSYS_NO_PATHCONV` set, the `//c` stays as typed and is no switch: `cmd` skips it and obeys the next one with
      a single slash (seen 2026-12-25). So what follows that is read too, and `cmd //c echo /k git push -f` is a force
      push.
    - **Each text on its own:** an open quote in the command, or a `\` at its end, hides nothing in the stdin
      (`cmd /c dir 'C:\' <<'EOF'`), nor the other way round.
  - **`fish`**: `-c` and `--command`, `-C` and `--init-command` (joined and repeated ones too), and a heredoc or
    here-string when it is given no `-c` and no script file.
- **git's own options** before the subcommand are read: `-C <dir>`, `-c x=y`, `--git-dir`, `--work-tree`,
  `--no-pager`. So `git -C . push --force` and `cd x && GIT_TRACE=1 git push -f` are both a force push.
- **bash and PowerShell differ.** In bash `\` escapes, except before a letter, digit, `.` or `_`, where it stays, so an
  unquoted `d:\x` keeps its backslash. The PowerShell tool's commands use `\` as a plain separator, the backtick as the
  escape, `''` and `""` inside quotes, and here-strings (`@'...'@`). A block comment, `<# ... #>`, is skipped, so
  `<# note #> git push -f` is a force push. In PowerShell an assignment in front of a command is dropped, as
  `VAR=value` is in bash: `$r = git push -f` is a force push, and so are `[string]$r =`, `$env:X +=`, `$a.b =`,
  `$a[0] =` and `$a, $b =` in front of it, while a quoted value, `$m = 'git push -f'`, is text.
- **Paths.** A path in a command is from the call's folder, even after a `cd` in the same command (What it does not
  catch). A relative glob is from the root of the checkout that holds the path (Which repo's rules apply, below), and
  a path outside every checkout of the repo matches only an absolute glob (`D:/**`). `D:/x`, `d:\x` and Git Bash's
  `/d/x` are one path; Git Bash's `/tmp/x` is read as written (below). Paths compare without case, as Windows does. A
  file tool's path is read as it is, so a route file such as
  `app/routes/$id.tsx` matches `app/routes/**`; in a shell command, a word with `$` or a backtick may be a variable,
  and is skipped, quoted or not: in `echo x > 'app/routes/$id.tsx'` the `$` is plain text to bash, but the hook
  doesn't keep which quotes a word had, so that write is not seen (below).
  - `"on": "write"`: the Edit, Write, MultiEdit and NotebookEdit tools; a redirection (`>`, `>>`, `&>`); and what
    `rm`, `mv`, `cp` (its destination), `sed -i`, `tee`, `truncate`, `touch`, `mkdir` and PowerShell's
    `Set-Content`, `Add-Content`, `Out-File`, `Tee-Object`, `Remove-Item`, `Move-Item`, `Copy-Item`, `New-Item` (and
    their aliases) write. Deleting or moving away a folder that holds a matching path counts (`rm -rf src`,
    `mv src old`), and so does a shell pattern that reaches one (`rm -rf *`). A copy or move into a folder counts
    where each file lands: `cp x.tsx src/app/members` writes `src/app/members/x.tsx`, and `cp x.ts src/` touches
    nothing else in `src`.
  - **What a deleted or moved folder holds** is told from the names in the glob first, on disk or not: with
    `{src,app}/secret/**`, both `rm -rf src` and `rm -rf app` count. `/` and `/*` count for every `paths` rule: Git
    Bash's `/` is above every drive (PowerShell's `/` and `\` are only the current drive's root, but are read the same).
    A glob with `**/` can't name the folders it reaches, so when the names don't tell, the hook looks through the
    deleted folder on disk: with `**/.env`, `rm -rf app` counts when there is an `app/config/.env`. A path that an
    `except` glob names doesn't count. The hook looks for 0.2 seconds at most in one call, for all its rules and paths
    together, the nearest folders first. It never looks through a drive's root, and it doesn't follow a link or
    junction. So deleting a `node_modules` that holds some package's own `.env` meets the `**/.env` rule too.
  - For `"on": "write"`, **PowerShell's parameters** are bound as PowerShell binds them (`scripts/ps_binding.py`),
    in a command the PowerShell tool runs or one inside `powershell -Command`:
    - **By name first.** The paths are `-Path`, `-LiteralPath` (and its aliases `-PSPath`, `-LP`), Out-File's and
      Tee-Object's `-FilePath` (and its alias `-Path`), and Move-Item's and Copy-Item's `-Destination`. In any case;
      as `-Path x`, `-Path:x` or `-Path: x`; and cut short (`-Lit`, `-Dest`), unless the start fits parameters that
      are read differently: for Set-Content, `-Pa` fits `-Path` and the switch `-PassThru`, so PowerShell refuses
      the call, and the hook reads `-Pa` as a switch.
    - **Then by position.** The words left fill the positions in order: the path, then `-Value` (Set-Content,
      Add-Content), `-Encoding` (Out-File) or `-Destination`. So `Set-Content 'y' -Path D:\x` writes `D:\x`, and
      `Set-Content 'D:\x' -Path notes.txt` writes only `notes.txt`: there `D:\x` is the text. A parameter that holds
      no path (`-Value`, `-InputObject`, Tee-Object's `-Variable`) is never read as one. A word left over once the
      positions are filled is dropped: PowerShell refuses that call (`rm a.txt b.txt` is Remove-Item with one path
      too many).
    - **Comma lists.** A path parameter takes a list (`a,D:\x`, `a, D:\x`), and each path in it counts. The hook
      doesn't keep which quotes a word had, so a quoted name with a comma in it, `'a,b.txt'`, is read as two paths,
      `a` and `b.txt`.
    - **New-Item**, and `mkdir` and `md`, which wrap it, write each `-Path` joined to `-Name`
      (`New-Item -Path src\lib -Name auth.ts` writes `src\lib\auth.ts`), and `-Name` alone in the call's folder.
      Move-Item and Copy-Item with no `-Destination` go into the call's folder.
    - **In bash**, `rm`, `cp`, `mv`, `mkdir` and `tee` are the Unix programs: their flags stay flags (`cp -p`,
      `mkdir -p`, `tee -a`), and a comma is part of a name.
  - **`sed -i`** (`-i.bak`, `--in-place`, `--in-place=.bak`, or joined, `-ni`) writes every file it is given,
    however its script is given: `-e s/a/b/`, `-es/a/b/`, `--expression=s/a/b/`, `--expression s/a/b/`,
    `-f fix.sed`, `--file=fix.sed`, a long option cut short as sed takes it (`--expr=`), or as the first word that
    isn't an option. An option after the files counts too (`sed 's/a/b/' -i x.txt`), as GNU sed reads it. The file
    `-f` names is read, not written, and an `i` inside a joined script (`-es/i/x/`) is not `-i`.
  - `"on": "any"`: also the Read tool, and every word of a command, each read as a path (`cat .env`, `cat .env*`,
    `--env-file=.env`). A commit message is a word too: `git commit -m "update app/.env"` asks, because `**/.env`
    names that message read as a path (a folder `update app`, then `.env`).
  - A shell pattern follows bash: its `*` and `?` don't match a name that starts with `.`, so `ls *` and
    `grep -n TODO *` don't reach `.env`.
- **Runs.** The script after `python` (`python3.12` too), `py`, `node`, `bash`, `sh`, `fish`, `tsx`, `ts-node`,
  `bun`, `deno`, `ruby`, `perl`, `source` or `.`, and after `bun run`, `deno run` and `tsx watch`; after `npx`,
  `uv run`, `poetry run` and the like in front of those; `pytest`'s files (`python -m pytest` too); `powershell -File`;
  or a script run by its own path (`./scripts/example.sh`). `python -c` and `python -m <module>` run no file. After
  `bun` or `deno` a word is the script only when it looks like a file (a script's extension, or a folder in it): `bun
  run build`, `bun install` and `deno task x` run a package script or a command of their own, not a file, and so does
  `npm run build`. Write `**/name.py`, so a `cd` into its folder first still matches.
- **Commands.** The normalized text: the bare program name, then its words. For git, the options before the
  subcommand are dropped, so `git rebase*` catches `git -C . rebase -i`. For any other program they stay (below).

### A broken hook never breaks a session

- A repo without `.claude/blast-radius.json` is never touched.
- A rules file that isn't JSON, or isn't an object with a `rules` list: the call goes through, with one warning line
  on stderr. A single rule of the wrong shape (an unknown size or builtin, no kind, two kinds) is skipped, with the
  warning, and the others still apply.
- An error inside the hook: the call goes through, with one warning line. Input that isn't a tool call passes.
- It is fast: no network, no `gh`, and no `git` call unless a push names no branch; then one for each repo, 5 seconds
  for all of them together. Looking through the folders that a command deletes takes 0.2 seconds at most.

## Which repo's rules apply

The nearest folder at or above the call's `cwd` (from the hook's input) that holds a `.git` entry, a file or a
folder, found by walking up with no git call. A worktree is a repo of its own, so a cook's calls get the rules in its
worktree (as `stop-check` does it, `plugins/stop-check/scripts/stop_check.py`). When `cwd` is in no repo, the rules
of `CLAUDE_PROJECT_DIR`.

**A relative rule covers every checkout of the repo** (since 0.2.0, `scripts/checkouts.py`): the call's own, the
repo's main checkout and each of its worktrees. The rules stay the call's own (the file above); what grows is where a
relative glob reaches. The checkouts are found on disk from the `.git` file or folder, with no git call: a worktree's
`.git` is a file, `gitdir: <main>/.git/worktrees/<name>`, and each `<main>/.git/worktrees/<name>/gitdir` names a
worktree's `.git`. Only a gitdir under a folder named `worktrees` counts, so a submodule's `.git` file leads nowhere;
a bare repo's worktrees count. A path belongs to the nearest checkout that holds it (the longest root), and the glob
is matched from that checkout's root. So:

- from a worktree, an Edit of the main checkout's `.claude/blast-radius.json` by its full path meets the rule on
  `.claude/blast-radius.json`, and so does a shell write to it by its full path;
- from the main checkout, a write to `.claude/worktrees/x/.claude/blast-radius.json` does too: that path belongs to
  the worktree `x`, so it is matched from `x`'s root, and a glob on the main checkout's own `.claude/worktrees/*/...`
  doesn't reach into `x`;
- deleting a folder counts in every checkout: `rm -rf .claude/worktrees/x` deletes `x`'s protected paths;
- a path outside every checkout meets only the absolute rules (`D:/**`).

A relative path in a command is still read from the call's own folder (no `cd` is followed: What it does not catch),
so another checkout is reached by its full path. Anything that can't be read (`gitdir: elsewhere`, a missing folder,
an entry whose worktree is gone) is skipped in silence, and a root that isn't on disk has only itself.

The holes this leaves: a session whose shell has `cd`'d into another repo gets that repo's rules, or none when it has
no rules file. The relative rules don't cover another clone of the repo (not a worktree: a repo of its own), nor a
checkout the others don't find (`--separate-git-dir`, below).

## What was measured

Claude Code 2.1.346 (`claude --version`), 2026-12-12, in a scratch git repo in the temp folder, with Haiku:
`claude -p --model haiku --dangerously-skip-permissions`, as the kitchen runs its agents.

- **How `ask` reaches a run with prompts off.** A throwaway PreToolUse hook answered `permissionDecision: "ask"` for
  `git branch`, a call outside `.claude/`. The command did not run, and the agent was shown the hook's reason as the
  error. From that one call, 0.1.0 took it that Claude Code itself refuses `ask` where nobody can answer, and answered
  `ask` for an `ask` rule always. That holds for some calls, not all (the next point). In a normal session `ask` shows
  the person Claude Code's permission prompt, with the reason (Claude Code's documented behaviour; the plan saw the
  same for an `ask` permission rule).
- **Not for a file inside `.claude/`** (Mike's finding, 2026-12-13). The T9-A taster found it, and Mike's session
  confirmed it in clean stand-ins: Claude Code 2.1.346, `claude -p --agent cook --model haiku
  --dangerously-skip-permissions`, the installed 0.1.0 hook, one call per fresh repo. The hook answered `ask` every
  time. Claude Code refused the call for `protected.txt` (Edit and `echo >>`), `.githooks/pre-commit` (Edit and
  `echo >>`) and `git log`, but ran it for `.claude/blast-radius.json` (Edit and `echo x >`) and `.claude/other.txt`
  (Edit and `echo >>`). A `deny` there does stop the call (the T9-A tasters' own live runs). So since 0.1.1 the hook
  reads `permission_mode`, and with prompts off (`bypassPermissions`) it answers an `ask` rule with `deny` itself.
- **What the hook is given.** `session_id`, `transcript_path`, `cwd`, `permission_mode` (`bypassPermissions` under
  `--dangerously-skip-permissions`), `hook_event_name`, `tool_name`, `tool_input`, `tool_use_id`, the model and the
  effort. A run without `--agent` has no `agent_type`; the plan saw `agent_type` set to the agent's name with
  `--agent`, and the run below confirms it. Among the `CLAUDE*` environment variables: `CLAUDE_PROJECT_DIR`,
  `CLAUDECODE`, `CLAUDE_CODE_ENTRYPOINT`, `CLAUDE_CODE_SESSION_ATTENDED`.
- **End to end** (this plugin's hook wired into the scratch repo's `.claude/settings.json`, a `deny` force-push rule,
  an `ask` rule on `git log*`, a `kitchen` rule on `discard-work`, and two agents in `.claude/agents/`):
  - as `--agent cook`: `git status` ran; `git push --force origin main` to the scratch folder's own bare remote was
    refused, naming `no-force-push` (the remote's `main` did not move); `git log` was refused (the hook answered `ask`
    then, and Claude Code refused it);
    `git stash` was refused, naming the kitchen rule and `cook`;
  - as `--agent probe`: the same `git stash` ran ("No local changes to save"), and so did `git status`.

## Switch it on in a repo

1. Write `<repo>/.claude/blast-radius.json`.
2. In `<repo>/.claude/settings.json`:

   ```json
   { "enabledPlugins": { "blast-radius@monkeystack": true } }
   ```

   Installed once per machine: `claude plugin install blast-radius@monkeystack`, then at once
   `claude plugin disable blast-radius@monkeystack --scope user`, because the install switches a plugin on for every
   project whatever `defaultEnabled: false` says (seen with `stop-check`, 2026-12-12). The hook runs from the
   installed copy, so after the plugin changes: `claude plugin update blast-radius@monkeystack`.

The hook needs `python` on the PATH. Claude Code's own deny rules (`permissions.deny` in the settings) can stay as a
cheap first layer for the plain spellings; the hook is the wall behind them.

## What it does not catch

**The hook reads a list of known forms; it is not a shell.** A form that "How a command is read" doesn't name is not
read, and no list of holes can be complete: the ones below are examples of that, not all of it. It is a wall against
mistakes, not against an agent set on getting around it.

- **`cd` inside a command.** `cd sub && git push` reads the current branch, and `cd sub && rm x` reads the path, from
  the call's own folder. (The Bash tool's folder does follow a `cd` between calls: the hook is given it.) So `-C ..`
  after a `cd sub` is the parent of the call's own folder, and `cd sub && git -C .. push` may be refused for another
  repo's branch. Each repo's branch is also read before the command runs, so a switch inside it isn't seen:
  `git push && git -C inner switch -c kitchen/q && git -C inner push -u origin HEAD` with `inner` on master is refused,
  as that last push alone is, and `git switch master && git push` from a kitchen branch passes. And a short path after
  a `cd` into a stand-in repo is read in the call's own checkout: `cd "$S" && cat > .claude/settings.json` is answered
  as a write to the repo's own `.claude/settings.json`. Build a stand-in repo by full path (`cat >
  "$S/.claude/settings.json"`) or from Python, not with `cd <stand-in>` and a short path.
- **Bare pushes from many repos.** The hook gives git 5 seconds in all to name the current branches of the repos that
  one command pushes from. When that runs out (a folder on a network drive that doesn't answer, or very many repos
  in one command: one read took about 0.05 s on Mike's PC), the branches still unread stay unknown, and a bare push
  from those repos is let through.
- **Git Bash's `/tmp`.** Git Bash maps `/tmp` to the Windows temp folder, and the hook reads a `/tmp/...` path as
  written, so a repo under the temp folder isn't matched by its `/tmp` spelling: `rm -rf /tmp/<repo>/.claude` isn't
  read as that repo's `.claude`.
- **A `<<\EOF` heredoc.** The reader keeps the backslash in the delimiter, so the heredoc never ends and the rest of
  the command is read as its body: a later command isn't seen. With `cat <<\EOF`, a line, `EOF`, and then
  `git push -f` on the next line, the push isn't read (`<<'EOF'` and `<<"EOF"` are read).
- **A heredoc after `cmd //c` or `cmd //r`**, by choice: in plain Git Bash `cmd` exits without reading it, so a
  `git push -f` in there isn't refused. It does run with `MSYS_NO_PATHCONV` set, where `cmd` sees no switch
  (`MSYS_NO_PATHCONV=1 cmd //c dir <<'EOF'`), and when the command is itself a shell that reads it:
  `cmd //c cmd <<'EOF'`, and `bash -c bash <<'EOF'` likewise.
- **A switch that `cmd` finds and the hook doesn't.** With its command in one word, `cmd //cgit push -f` runs the push
  and isn't seen. Nor is the one after a later `//k` or `//c` when the first switch has one slash
  (`cmd /c echo //k git push -f`): plain Git Bash hides the `/c`, so `cmd` obeys the `//k`.
- **What `cmd` and `fish` write their own way.** Their text is read by bash's rules. So `@git push -f` and a line after
  `echo it's` (to bash, an open quote) in a heredoc for `cmd` aren't seen, nor is the push in
  `fish -c "git status; and git push -f"` (`or` and `not` too). A heredoc line for `cmd` that ends in `\`
  (`cd C:\work\`) hides the next line. It also refuses too much: `cmd` only prints `echo see (git push -f)`, but bash's
  rules read a command in those brackets.
- **Shells nested too deep.** Four shells inside one another are read, a fifth isn't. Two kinds of text count as two
  shells each: the stdin of a `cmd` that has a switch, and the command after `//c`, `//k` or `//r` when a `/c`, `/k`
  or `/r` follows in it. So `cmd //k dir <<< 'cmd //c cmd //c cmd //c git push -f'` isn't seen.
- **A main checkout made with `git init --separate-git-dir`** and its worktrees don't find each other: its `.git` is
  a file that names no `worktrees` folder, and its git folder isn't named `.git`. So the main checkout's relative
  rules don't reach its worktrees, nor theirs the main checkout (the worktrees still find one another).
- **Links and short names.** A path through a symlink or a junction, or spelled with an 8.3 short name
  (`C:/PROGRA~1`), is read as written, not where it leads: a junction to the main checkout's `.claude` folder
  doesn't reach its rules file.
- **What the hook can't read:** variables and substitutions used as a path or a branch (`rm "$f"`,
  `git push origin "$b"`), and any shell word with a `$` or a backtick in it, even a single-quoted one where bash
  reads it as plain text (`'app/routes/$id.tsx'`); `eval` or `Invoke-Expression` of a variable;
  `powershell -EncodedCommand`; text piped into a shell (`echo "git push -f" | bash`).
- **What another program is handed:** a path through a pipe (`Get-ChildItem D:\x | Remove-Item -Recurse`: the path
  is `Get-ChildItem`'s word, and `Remove-Item` names none), and the commands that `xargs`, `find -exec` and
  `Start-Process` run.
- **What a program does by itself:** a script, a Makefile or an npm script that pushes or writes; `python -c` that
  writes a file; `curl -o`, `dd of=`, `perl -pi`, PowerShell's `Clear-Content` and `[IO.File]::WriteAllText()`, and
  other writers not in the list above.
- **`env -S`.** Its string isn't split into words, so `env -S 'git push -f origin kitchen/x'` isn't read as a push:
  the whole string is taken as one program's name.
- **An arithmetic `<<`.** Inside `(( ))` it is read as the start of a heredoc, which hides the lines after it: with
  `(( x = 1 << 2 ))` on one line and `git push -f origin kitchen/x` on the next, the push isn't read.
- **`git --config-env`.** Only `-c core.hooksPath=...` is read as pointing the hooks elsewhere, so
  `git --config-env=core.hooksPath=HP commit -m x`, which does the same from a variable, isn't `no-verify`.
- **PowerShell's dot-sourcing.** The command after a `.` isn't read: `. git push -f origin kitchen/x` runs the push
  and isn't seen as one (`& git push -f` is read).
- **PowerShell's splatting and expressions.** A path given in a hashtable (`Remove-Item @p`) or made by an
  expression (`Set-Content -Path (Join-Path D:\ x) -Value y`) isn't read.
- **pwsh on Linux or macOS** runs the Unix programs for `rm`, `cp`, `mv`, `mkdir` and `tee`, but the PowerShell
  tool's commands are still read with PowerShell's aliases for them: there `rm a.txt /data/x` removes both, and the
  hook reads only `a.txt`.
- **git's own settings:** aliases (`git pf`), `remote.<name>.push` refspecs, and `push.default` other than pushing a
  branch to its own name. `git clean` without `-f` where `clean.requireForce` is off.
- **Outside the order's lists:** `git checkout -- <file>`, `git restore` and `git branch -D` are not `discard-work`;
  a dry run (`git push -n -f`) is still a force push; `git clean -f -n` counts as `-f`.
- **Options before another program's subcommand.** Only git's are read, so a `commands` glob such as
  `claude plugin install*` misses `claude --verbose plugin install x`: that program's options would need a list of
  which take a value. List the spellings you need as globs of their own.
- **What a deleted folder holds, when the glob's names don't tell.** These deletes go through:
  - a folder too big to look through in the 0.2 seconds, when what the glob names turns up later (a busy PC gets
    through some thousands of files and folders). The call's rules and paths share that time, so in
    `rm -rf node_modules app` the first folder can use up the time for the second;
  - a folder that isn't on disk when the hook runs (the same command makes it), or that can't be read. The hook looks
    for the path in lower case, so on a disk that tells capitals apart it may not find the folder;
  - a shell pattern: only a folder given by name is looked through. With `**/keys/*.pem`, `rm -rf deep` is refused and
    `rm -rf deep/*` isn't;
  - a glob without `**/` whose folder is a wildcard, `*/keys/*.pem` or `src/**.pem`: only `**/` makes the hook look.
- **Shell patterns** are compared with plain names, not with what is on disk: each wildcard in a glob stands for the
  name `x`, and `**/` for no folder. `rm .e*` reaches `.env`, but a pattern that only matches an unusual name may slip.
  They follow bash, so PowerShell's `Remove-Item *`, whose `*` does match `.env`, isn't seen to reach it.
- **`{a,b}` in a glob.** A delete is compared with the first 256 ways to fill in the glob's groups. A shell pattern
  that writes or reads, and deletes nothing, is compared with the first one only: with `{src,app}/secret/x`,
  `sed -i s/a/b/ a*/secret/x` isn't seen to write `app/secret/x`.
- **Other paths from the root.** In PowerShell `\work` is a folder on the current drive, but it is read as Git Bash's
  `/work`, so `Remove-Item \work` isn't seen to delete `C:/work`. Of the patterns in `/`, only `/*` is read as every
  drive (not `/*/*`).
- **Other tools:** Glob, Grep, WebFetch and the rest are not in the hook's matcher.
- **The person's own `!` commands** run without the agent's tools, so the hook never sees them (not checked here).

## Tests

From the toolkit root: `python -m pytest -q -p no:cacheprovider plugins/blast-radius/tests`. The many spellings run in
the same process through the hook's decision; the sizes, the answer's shape, which repo's rules apply, the checkouts
a relative rule covers, and every way it fails open run the hook as Claude Code does, with JSON on stdin. A bare push
reads its branch from a stand-in git repo in pytest's temp folder, and the checkouts are a stand-in repo there with
real `git worktree add` worktrees. No test starts `claude` or touches the network.

| File | What it tests |
|---|---|
| `tests/test_shell_reading.py` | Splitting, quotes, comments, heredocs, substitutions, the shells inside a command, and the script a command runs |
| `tests/test_more_shells.py` | `cmd` with two slashes and fed on stdin, `fish`, and an unfinished `<<`, each beside harmless ones that look like it; on generated `cmd` calls, that no command is lost that was found before `//c` and the stdin were read |
| `tests/test_git_builtins.py` | The six builtins: every spelling the order lists, and the false alarms it lists |
| `tests/test_push_from_two_repos.py` | One command that pushes from more than one repo: each repo's own branch, the call's own for a `$(git branch --show-current)` (in a push that stands alone too), the harmless look-alikes, one git call per repo, none for a push that names its branch, the 5 seconds they share, and a git whose child keeps the pipe open |
| `tests/test_paths_runs_commands.py` | `paths` (the file tools, shell writes, the D: forms, PowerShell's parameters, `sed -i`, `except`), `runs` and `commands` |
| `tests/test_deletes_reach.py` | What a delete reaches: `/` and `/*`, every alternative of a `{a,b}` glob, what a folder holds on disk for a `**/` glob, the bound on that look (a stand-in clock, counted reads, no drive's root, no link), and the harmless twins of each |
| `tests/test_checkouts.py` | Every checkout of the repo: finding them from any of them with no git call (relative gitdirs, a bare repo, what can't be read, a stale entry, a root not on disk), a relative rule across them from a worktree and from the main checkout (with prompts off too), the nearest checkout, deleting a folder, a path outside all of them |
| `tests/test_hook.py` | The three sizes for a kitchen caller and anyone else, in each permission mode (an `ask` rule refused with prompts off), which repo's rules apply, and failing open |
| `tests/test_wrong_shapes.py` | What the hook answers to a call or a rules file of the wrong shape: each field missing or of the wrong type, not JSON, bytes that aren't UTF-8 |
