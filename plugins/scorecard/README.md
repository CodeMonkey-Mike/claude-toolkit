# scorecard

_Started 2026-12-28. Mike's own. Roadmap K16; plan in `workflow-enhancements/k16-scorecard-plan.md`._

## What it is for

Agents merge many pull requests a day. This says, from records, whether that work holds up, and whether it gets worse
when more tickets run at once.

| Number | Where it comes from |
|---|---|
| **Right the first time**: the kitchen's merged tickets that neither the taster nor the reviewer sent back | The kitchen's ledgers (`<repo>/.claude/kitchen/ledger*.json`) |
| **Caused a later fix**: merges that put in a bug a later pull request had to fix | git and GitHub find suspects; someone reads each one |
| Both, by **how many tickets were being cooked or tasted at once** in the repo | The times in the ledgers |
| **Dropped** tickets: given up, or moved, split or done by hand | The ledgers |
| **Checks added** | Each repo's mistake log (`make-it-a-check`) |
| Pull requests, and what the second reviewer caught | A script you name (`pr_stats`, below) |

**No skill, hook or command.** It only reads the repos: it never fetches, writes or switches a branch in them.

## Run it

```
python plugins/scorecard/scripts/scorecard.py collect <results folder>
python plugins/scorecard/scripts/scorecard.py unread <results folder>
python plugins/scorecard/scripts/scorecard.py label <results folder> <repo> <pr> <fixed_by> caused --reason "..."
python plugins/scorecard/scripts/scorecard.py report <results folder> --month 2026-12 --shipped "..."
```

`git fetch` in each repo first: `collect` says so when a merge isn't there yet. It needs `gh`, logged in.

## The results folder

Keep it out of a public repo when it names private ones. It holds:

- **`scorecard.json`**, written by hand. Paths are relative to the folder, or full:

  ```json
  {
    "since": "2026-12-01",
    "author": "someone",
    "pr_stats": "<a script that counts pull requests>",
    "repos": [
      {"name": "shop", "folder": "../../shop", "github": "someone/shop"},
      {"name": "api", "folder": "../../api", "github": "someone/api", "pr_stats": false}
    ]
  }
  ```

  - `author`, optional: whose pull requests count. Someone else's are read only for the fixes in them.
  - `pr_stats`, optional: a script that takes `--repo OWNER/NAME --json` and prints
    `{"months": {"2026-12": {"opened": 1, "merged": 1, "closed": 0, "reviewed": 1, "changes": 0, "fixed": 0}}}`. It counts
    everyone's, so say `"pr_stats": false` for a repo where other people do much of the work.
- **`verdicts.jsonl`**, the log. Only the script writes it, and only by adding lines.
- **`<month>.md`**, one page a month, rewritten by every `report`.

## Suspects, and why someone has to read them

A later pull request looks like a fix when its title or branch says so ("fix", "bug", "wrong", "no longer", ...), or the
first 500 characters of its text ("fixes", "fixed", "bug", "crash", ...), or its kitchen order ("bugs", "fixes"). Each
earlier pull request whose code lines it changed becomes a suspect. Tests and documents don't count. A line that was only
re-indented still belongs to whoever wrote it, and so does one that moved, when git sees the move (not a short line).

That is a question, not an answer. git names whoever last wrote the line, which is often a clean-up that carried an old
bug along. So a person or agent reads both changes and labels the pair:

- `caused`: the earlier one put the bug there. Only these count.
- `older`: the bug was there before it.
- `not-a-fix`: the later one fixed no bug in those lines.

The script misses a fix that only adds lines, and one that doesn't call itself a fix. When you come across one, `label`
takes that pair too, so read the month's titles once. A bug nobody has fixed yet isn't counted at all: the page keeps merges younger than 14 days apart for that
reason.

## Tests

`python -m pytest -p no:cacheprovider plugins/scorecard/tests`. They build a small git repo with real merges in pytest's
temp folder; GitHub is a stand-in.
