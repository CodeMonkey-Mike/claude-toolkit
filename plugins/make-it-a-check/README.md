# make-it-a-check

_Mike's own, 2026-12-17 (roadmap K8, "Make it a check"; order T15)._

## What it does

When Mike corrects an agent, the correction should become a check (a type, a lint rule, a test, a check script or a
hook), so that no agent makes the same mistake again. Some mistakes can't be held by a check; those stay as prose. The
repo's **mistake log** records each one: what happened, the kind of fix, and the check's file, or why no check can hold
it.

`/make-it-a-check <the correction>` does that: it turns the correction into the cheapest check that fails on the
mistake, proves the check can fail, removes the prose rule it replaces, and logs the mistake.

`scripts/mistakes.py` keeps the log. It is the log's only writer, so the table's format never drifts. It has three
commands: `add` writes a row, `count` says how many checks the log has added, and `repeats` lists the mistakes that
came back while still only prose.

Agents in any repo run it, so its arguments and its output are an interface: they change only with Mike's OK.

## The command

`/make-it-a-check <the correction, in Mike's words>`, as in `/make-it-a-check "don't use print in lib/, use the logger"`.

- **The skill** (`SKILL.md`) does none of the work. It hands the correction, as given, to the plugin's agent
  `check-maker` (`agents/check-maker.md`), a fresh subagent, so that the session's own context doesn't anchor the
  choice. The brief holds the correction, the repo and the full path of `mistakes.py`. The skill relays the agent's
  report word for word.
- **The agent** works in the repo it is run in. It reads the repo's rules and finds where the mistake happens: the
  files, the prose rule that says it now, the past example if the correction names one. Then it picks the cheapest hard
  form that fits, in this order, and says why the cheaper ones don't:
  1. a type, in the type checker the repo already runs (logged as kind `type`);
  2. a lint rule, in the repo's existing linter config (`lint`);
  3. a test, next to the code (`test`);
  4. a rule in the repo's check script (`check`);
  5. a rule in `.claude/blast-radius.json`, for an action rather than code (`hook`).

  It never adds a tool or a dependency: if only a new one would do, it stops and says so.
- **Red, then green.** It writes the check, plants the mistake once and shows the check fail, then takes the plant out
  and shows it pass.
- **The prose goes.** It deletes the rule the check replaces (in a CLAUDE.md, the kitchen file or a skill), or shortens
  it to a pointer to the check.
- **A judgment** no check can hold (tone, taste) gets no check, and nothing that only looks like one. It is logged as
  `prose`, with the reason; the agent may add one line to CLAUDE.md if none says it yet.
- **Repeats.** Before it logs, the agent reads the log for an earlier row of the same mistake and links the two with
  `--same-as` (the script never matches text). After logging it runs `repeats`, so a mistake that came back while still
  only prose shows up in its report.
- **The repo's way.** It changes code the way the repo's CLAUDE.md says (a branch, a worktree, a pull request), and
  where that says nothing, on a new branch. The check, the prose change and the log row go in one commit on that
  branch. It never commits on, pushes to or merges into the default branch. It stops and reports, never works around,
  when the check's file is protected: a blast-radius refusal, or a repo rule that needs the person's OK.
- **The report**: the correction, the check and why the cheaper forms don't fit, red then green, the prose removed, the
  log row, what `repeats` printed, and the branch.

## Switch it on

The plugin is off by default. In a project's `.claude/settings.json` (the toolkit's README.md, "Switch a plugin on in
a project"):

```json
{ "enabledPlugins": { "make-it-a-check@mike-tools": true } }
```

It is installed once per machine with `claude plugin install make-it-a-check@mike-tools`. That changes every repo on
the machine, so a session runs it, never the kitchen.

It is not on in claude-toolkit yet: this repo's `.claude/settings.json` is a file the blast-radius hook asks about, so
a session adds the line after the merge. This repo's log is `.claude/agent-mistakes.md`, named in
`.claude/make-it-a-check.json`; the first `add` creates it.

## The log

One Markdown file per repo. By default it is `docs/agent-mistakes.md` under the repo's root. A repo can name another
path in `.claude/make-it-a-check.json`:

```json
{"log": "notes/agent-mistakes.md"}
```

The path is taken from the repo's root. A config that isn't JSON, a `"log"` that isn't text, and a path that is
absolute or leaves the root (`..`) are refused: one line on stderr, exit 2, nothing written. A config with no `"log"`
uses the default. `add` creates the log's missing folders.

**The repo's root** is `--root <folder>` if given (before or after the command), else git's top level of the current
folder, else the current folder.

`add` creates the file with a title, one line about it, and the table's header. A log after three `add`s:

```
# Agent mistakes

One row per mistake an agent was corrected on, with the check that now catches it, or for `prose` why no check can. The make-it-a-check plugin writes the rows: add one with its `add` command, never by hand.

| # | Date | What happened | Fix | Check, or why no check | Same as |
| --- | --- | --- | --- | --- | --- |
| 1 | 2026-12-10 | Wrote 'utilize' in a README | prose | word choice: no rule tells it from a fair use | |
| 2 | 2026-12-12 | Pushed straight to master | hook | .githooks/pre-push | |
| 3 | 2026-12-15 | Wrote 'utilize' again, in a commit message | prose | word choice, as row 1 | 1 |
```

The columns, in this order:

| Column | What it holds |
|---|---|
| `#` | The row's number: 1, 2, 3, ... This is what `--same-as` takes |
| Date | The day, as YYYY-MM-DD |
| What happened | The mistake, in one line |
| Fix | The kind of fix: `type`, `lint`, `test`, `check`, `hook` or `prose` |
| Check, or why no check | The check's file; for a `prose` row, the reason no check can hold the mistake |
| Same as | The number of an earlier row of the same mistake, or empty |

## The commands

Below, `mistakes.py` is short for `python <toolkit>/plugins/make-it-a-check/scripts/mistakes.py`, where `<toolkit>` is
this repo's folder. The outputs are real: each ran on the log above.

Exit codes: 0 done, 2 bad input or a file it can't use: nothing is written, and stderr says why (one line starting
`mistakes:`, or argparse's usage and error for a command line it can't parse).

### add

```
mistakes.py add --what "..." --kind <kind> [--check <path>] [--reason "..."] [--same-as <row>] [--date YYYY-MM-DD]
```

Appends one row and prints it, with its number, so the caller can quote it:

```
$ mistakes.py add --what "Wrote 'utilize' again, in a commit message" --kind prose --reason "word choice, as row 1" --same-as 1 --date 2026-12-15
| 3 | 2026-12-15 | Wrote 'utilize' again, in a commit message | prose | word choice, as row 1 | 1 |
```

- `--kind prose` needs `--reason`, and takes no `--check`. The other kinds may name their check's file with `--check`,
  and take no `--reason`.
- `--same-as` must name a row that is in the log: otherwise it stops, and the file is unchanged.
  ```
  $ mistakes.py add --what "Left a print() in a hook" --kind lint --check ruff.toml --same-as 9
  mistakes: --same-as 9: docs/agent-mistakes.md has no row 9
  ```
- `--date` defaults to today.
- In `--what`, `--reason` and `--check`, a `|` is written as `\|` and every line break becomes a space, so a row stays
  one line of the table.

### count

The number of rows whose kind isn't `prose`: how many checks the log has added. A bare integer, and nothing else on
stdout. With no log yet, 0.

```
$ mistakes.py count
1
```

### repeats

The mistakes logged twice or more whose rows are all `prose`: one line each, with the row numbers and the first row's
"What happened". Exit 0 either way.

```
$ mistakes.py repeats
rows 1, 3: Wrote 'utilize' in a README
```

With none: `no repeats: no mistake logged twice or more is still only prose`.

Rows are the same mistake only through `--same-as`, never because their text matches. Chains join: if row 3 is the
same as row 1, and row 5 the same as row 3, rows 1, 3 and 5 are one mistake. Once one row of a mistake is a check, it
is no longer a repeat.

## What isn't obvious

- **An existing log is never rewritten.** `add` puts the new row under the table's last row and leaves every other
  byte as it was: a title or notes of the repo's own, text after the table, and `\r\n` line ends (the new row takes
  the file's own). A last line with no line end gets one first, so the new row starts on its own line. A new file is
  UTF-8 with `\n` line ends.
- **A file that holds no mistake table is refused, never overwritten.** The table is the first line with the header's
  six cells (spaces around them don't matter) and a `---` line under it. A file without one may be someone else's, so
  every command stops with exit 2. An empty file counts as no log yet.
- **A table edited by hand into something the script can't trust is refused, never guessed around.** The table runs
  from its header to its first blank line, as Markdown reads it, so every line in between must be a mistake row: it
  starts with `|`, has six cells, a row number no other row has, a kind that is one of the six, and a "Same as" that
  is empty or names an earlier row of the table. A line that breaks any of these stops every command with exit 2, and
  one `mistakes:` line on stderr names the line to fix by hand; the file is left as it is. Text of the repo's own
  under the table needs a blank line before it.
- **Two branches that each `add` a row, merged with both rows kept, give two rows one number.** The log rides on each
  branch, so this happens. Every command then stops and names both lines. Fix it by hand: give the later row the next
  free number, and fix any "Same as" that pointed at it.
- **The log names no script.** Its intro line says which plugin writes it, not a script's file name: a repo whose
  file-placement check has the dead-pointer rule on would fail on a name it doesn't have.
- **`--plugin-dir` alone doesn't load it.** With `"defaultEnabled": false`, Claude Code 2.1.352 skips a plugin given
  with `--plugin-dir` unless it is switched on: a headless test adds
  `--settings '{"enabledPlugins": {"make-it-a-check@inline": true}}'` (seen 2026-12-17).
- **The command's full name is `/make-it-a-check:make-it-a-check`**, and the agent's is
  `make-it-a-check:check-maker`. The short `/make-it-a-check` reaches the skill too, headless included.

## Tests

From the toolkit's root: `python -m pytest -q -p no:cacheprovider plugins/make-it-a-check/tests`. `test_mistakes.py`
runs `add`, `count` and `repeats` in the test's own process; `test_cli.py` runs `mistakes.py` as a real command: the
command line, the root it finds without `--root`, and UTF-8 output on a Windows console. Each works in pytest's temp
folder.

Proved in real headless runs on 2026-12-17 (`claude -p --plugin-dir`, switched on with `--settings`, Sonnet; a
stand-in repo whose check is Ruff, whose CLAUDE.md said "Never use print() in lib/; use the logger", and whose top-level
script prints). Each run made exactly one `check-maker` call, worked on a new branch and left master alone:
- `/make-it-a-check "don't use print in lib/, use the logger"` added Ruff's T201 to the stand-in's Ruff config with a
  `"!lib/**"` per-file ignore, so the top-level script's print still passed. It showed Ruff fail on a planted print in
  `lib/` and pass once it was gone, shortened the CLAUDE.md line to a pointer to the rule, and logged row 1 as `lint`.
  After a fast-forward merge, a planted print in `lib/` failed Ruff again, and `count` printed 1. (The first try
  relayed a summary that dropped the log row; the skill now copies the agent's report as it is.)
- `/make-it-a-check "write commit messages in a friendlier tone"` added no check: row 2 is `prose`, with the reason
  (tone is taste), and one line went into CLAUDE.md. Only the log and CLAUDE.md changed.
- `/make-it-a-check "again: commit messages should sound friendlier"` logged row 3 as `prose`, same as row 2, and
  changed nothing but the log. `repeats` printed `rows 2, 3: ...`, and `count` still printed 1.
