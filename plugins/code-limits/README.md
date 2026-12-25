# code-limits

_Started 2026-12-12. Mike's own. Roadmap K4 ("no god files", "no god functions"); plan in
`workflow-enhancements/k1-k4-checks-plan.md`._

## What it is for

Agents keep adding to the function they are already in. A file or a function grows one feature at a time until it
does five things and nobody can change one of them safely. This check puts a limit on size and shape, and starts from
today's code: what is already over a limit is recorded at its size and may not grow, and anything new must meet the
limits.

| Measure | What it counts | Where |
|---|---|---|
| `file_lines` | Lines in the file | Any file the rules cover |
| `function_lines` | From the `def` line to the function's last line | Each Python function and method |
| `complexity` | 1, plus one for each `if`, `elif`, loop, `except`, conditional expression, extra `and`/`or` operand, comprehension `for` and `if`, and `match` case (McCabe's count). A nested function counts on its own | Each Python function and method |
| `nesting` | The deepest stack of `if`/loop/`with`/`try`/`match` blocks. An `elif` or a `case` is no deeper than its `if` or `match` | Each Python function and method |

**No skill, hook or command.** It is one script, `scripts/code_limits.py`, that a repo's `check` runs (all its files)
and its `.claude/stop-check.json` runs (the files an agent just edited). TypeScript functions are measured by ESLint
instead (`max-lines-per-function`, `complexity`, `max-depth`).

## The rules and the baseline

`<repo>/.claude/code-limits.json`, written by hand:

```json
{
  "files": ["**/*.py"],
  "exclude": ["vendor/**"],
  "limits": {"file_lines": 500, "function_lines": 80, "complexity": 12, "nesting": 4}
}
```

`files` and `exclude` are globs on the path from the repo root (`*` stays in one folder, `**/` is any number of
folders, `{a,b}` is either). Only files git tracks are checked, unless files are named on the command line.

`<repo>/.claude/code-limits-baseline.json`, written only by the script:
- `--record`, once, when the check starts in a repo: everything over a limit today, at today's size. It refuses to
  replace a baseline that exists.
- `--shrink`, after a clean-up: lowers each item to its size now, and drops what is gone or within the limits. It
  never raises a value or adds an item.

Keys are `path` for a file and `path::Class.method` for a function (a second function with the same name in a file
is `#2`). So a function over a limit that is renamed or moved is new, and must come under the limit.

A pull request that adds to the baseline or raises a limit is a reviewer's finding, unless Mike agreed to it.

## Run it

```
python <toolkit>/plugins/code-limits/scripts/code_limits.py              # every tracked file the rules cover
python <toolkit>/plugins/code-limits/scripts/code_limits.py a.py b.py    # only these
python <toolkit>/plugins/code-limits/scripts/code_limits.py --report     # the 15 largest of each measure
```

It works on the git repo of the current folder, or `--root <dir>`. Exit 0 within the limits, 1 something over them
(each item is listed with its size and its limit), 2 the rules or the baseline can't be used.

## Tests

From the toolkit root: `python -m pytest -p no:cacheprovider plugins/code-limits/tests`. Each measure is seen to fail
once in a stand-in repo, and the baseline is seen to let today's code pass, to stop a recorded item growing, to refuse
a second `--record`, and to shrink without adding. For a rules file or a baseline that can't be read, or that has the
wrong shape, the exit code and the message are checked.

Measured on 2026-12-12 with the limits above (over a limit, before any baseline):

| Repo | Files | Functions | Over: file length, function length, complexity, nesting | Worst complexity |
|---|---|---|---|---|
| claude-toolkit | 53 | 521 | 3, 6, 38, 7 | 58 |
| coin-research | 32 | 281 | 2, 17, 78, 7 | 107 |
| social-media | 463 | 2,986 | 33, 112, 374, 36 | 211 |
