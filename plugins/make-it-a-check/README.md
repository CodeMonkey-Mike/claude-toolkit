# make-it-a-check

_Mike's own, 2026-12-17 (roadmap K8, "Make it a check"; order T15)._

## What it does

When Mike corrects an agent, the correction should become a check (a type, a lint rule, a test, a check script or a
hook), so that no agent makes the same mistake again. Some mistakes can't be held by a check; those stay as prose. The
repo's **mistake log** records each one: what happened, the kind of fix, and the check's file, or why no check can hold
it.

`scripts/mistakes.py` keeps the log. It is the log's only writer, so the table's format never drifts. It has three
commands: `add` writes a row, `count` says how many checks the log has added, and `repeats` lists the mistakes that
came back while still only prose.

Agents in any repo run it, so its arguments and its output are an interface: they change only with Mike's OK.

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

## Tests

From the toolkit's root: `python -m pytest -q -p no:cacheprovider plugins/make-it-a-check/tests`. `test_mistakes.py`
runs `add`, `count` and `repeats` in the test's own process; `test_cli.py` runs `mistakes.py` as a real command: the
command line, the root it finds without `--root`, and UTF-8 output on a Windows console. Each works in pytest's temp
folder.
