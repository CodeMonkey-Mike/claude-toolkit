# file-placement

_Mike's own. Built in social-media from 2026-11-09 (`scripts/check-file-placement.py`, ten rules by 2026-12-10); a
toolkit plugin since 2026-12-10, so every repo runs the same check._

## What it is for

Files left where they don't belong pile up quietly: a scratch script at the top of a folder, logs and debug folders
everywhere, scripts nothing uses any more, docs that name a script that moved. Agents make all of them, one session at
a time. This plugin checks every file against **one rules file per repo**, `.claude/file-placement.json`, so nothing
depends on an agent reading prose.

| When | What runs | What happens |
|---|---|---|
| The end of every Claude turn | The plugin's Stop hook (`hooks/hooks.json`) | What the enforced rules find in files changed in the last 24 h is reported to the session (exit 2), once per turn |
| At commit | The repo's commit hook runs `scripts/check_file_placement.py --staged` | The commit is blocked; logs and temp folders git ignores get a warning that never blocks |
| By hand | `python <toolkit>/plugins/file-placement/scripts/check_file_placement.py` | The enforced rules (exit 1 if anything is out of place), then the report-only rules, listed |

The plugin has **no skill and no command**: switching it on adds nothing to a session's context. The hook prints
nothing unless something is out of place.

## The rules

| Rule | What it checks |
|---|---|
| `root` | The repo root holds only what `root_allowed` lists |
| `moved-out` | A folder that moved to its own repo doesn't come back |
| `path-bug` | No `Users...AppData...` folder: a Windows path whose backslashes a shell swallowed |
| `skills` | A `skills/` folder holds code and docs only: no media, logs or working folders |
| `area-top` | The top of each area (a top-level folder the rules file lists) holds docs and its listed config only |
| `log-place` | A log lives with the run it describes, and git never tracks one |
| `temp-folder` | Throwaway output goes in the one temp folder git ignores |
| `library` | A shared library folder holds library content only, no working folders |
| `orphan-script` | Every script is imported, called, or named by a doc, agent or config, or listed as an entry point |
| `dead-pointer` | No doc, agent, config or script names a script file that doesn't exist |

The check's docstring says what each rule means and its limits; each finding prints the fix it asks for.

## The rules file

`<repo>/.claude/file-placement.json`. Start from `templates/file-placement.json`.

- **Each rule has a mode:** `enforce` (blocks a commit, and the end-of-turn hook reports it; `dead-pointer` and
  `orphan-script` are judged at commit only, because they read every file), `report` (listed by the full check,
  never blocks) or `off` (never runs).
- **Settings:** each rule's settings sit in a section of the file. A rule that is on needs the ones it can't work
  without, and a typo there stops the check with an error (exit 2) instead of passing. Every other setting may be
  left out and gets its default.
- **The repo's own wording:** `fix` replaces a rule's fix message (`{"area-top": "Code goes in src/."}`), and
  `fix_footer` the note under the first four rules' findings. social-media keeps its own this way.
- **Notes:** keys that end in `about` are notes for the next reader; the check ignores them.

## Switch it on in a repo

1. Copy `templates/file-placement.json` to `<repo>/.claude/file-placement.json` and edit it for the repo: its
   top-level entries, its temp folder, the scripts it runs from outside.
2. Run the full check from the repo and work down the list, fixing files or setting a rule to `report` or `off`:
   `python <toolkit>/plugins/file-placement/scripts/check_file_placement.py`
3. The end-of-turn hook: in `<repo>/.claude/settings.json`,

   ```json
   { "enabledPlugins": { "file-placement@mike-tools": true } }
   ```

   Installed once per machine: `claude plugin install file-placement@mike-tools`. It is off everywhere else
   (`defaultEnabled: false`). The hook runs from the installed copy, so after the plugin changes:
   `claude plugin update file-placement@mike-tools`.
4. The commit hook, `<repo>/.githooks/pre-commit` (then `git config core.hooksPath .githooks` once per clone):

   ```sh
   python "${CLAUDE_TOOLKIT_DIR:-../claude-toolkit}/plugins/file-placement/scripts/check_file_placement.py" --staged || exit 1
   ```

   It runs from the repo root, so `../claude-toolkit` is the toolkit beside the repo. social-media calls it through
   `scripts/check-file-placement.py`, which finds the toolkit the same way its other tools do.

## Tests

From the toolkit root: `python -m pytest -p no:cacheprovider plugins/file-placement/tests` (55). Each test builds a
small stand-in repo in a temporary folder, plants a file that breaks a rule, and the check must catch it. The stand-in
is shaped like social-media, with a frozen copy of its rules (`tests/fixtures/rules-social-media.json`); a repo's own
rules file is tested in that repo.
