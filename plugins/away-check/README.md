# away-check

When you tell Claude you are leaving ("I'm going to bed", "stepping out", "be back in an hour"), this plugin checks
the repo's sign-ins before Claude answers. Claude then opens its reply with every sign-in that is out and the command
that fixes it, while you are still at the desk.

**Why it exists.** On 2026-12-19 a video run was left to work overnight. It stopped at 01:02 because one Chrome
profile was signed out of Envato. The sign-out was already there at 21:07, in an agent's log, and nothing said so.

It has one hook, one script and no skill, so it adds nothing to the context. A message that doesn't say you are
leaving costs one regular-expression match.

## How it works

1. A `UserPromptSubmit` hook runs `scripts/away_check.py hook` on every message you send.
2. The script looks at the message. If it is short (at most 1,500 characters) and matches one of the leaving
   phrases, it looks for `.claude/away-check.json` in the repo you are in. No file means no check.
3. It runs every check in the file, at the same time, and prints one line per sign-in: PASS, FAIL or BUSY.
4. Claude Code adds that to the context, with a note telling Claude to report every FAIL and its fix first.

## The rules file

Each repo lists its own sign-ins in `.claude/away-check.json`. Start from `templates/away-check.json`.

```json
{
  "checks": [
    {"name": "Higgsfield", "run": ["higgsfield", "account", "status"], "pass_if": "credits",
     "fix": "higgsfield auth login"},
    {"name": "Claude", "run": ["claude", "auth", "status"], "pass_if": "\"loggedIn\": true",
     "expires_field": "loginExpiresAt", "min_hours": 24, "fix": "claude auth login"},
    {"name": "ChatGPT", "cookie": {"chrome_profile": "chatgpt-profile", "host": "chatgpt.com",
     "name": "__Secure-next-auth.session-token", "min_hours": 12},
     "fix": "python <toolkit>/plugins/chatgpt-image/scripts/setup_chatgpt.py"}
  ],
  "phrases": ["\\bgoing for a run\\b"],
  "timeout": 60
}
```

There are two kinds of check.

| Kind | What it does | PASS needs |
|---|---|---|
| `run` | Runs a command from the repo's root | Exit code 0, no match of `fail_if`, a match of `pass_if` if given, and, with `expires_field`, that time at least `min_hours` away (default 24) |
| `cookie` | Reads a Chrome profile's cookie file without opening Chrome | A cookie on `host` (or a subdomain) whose name starts with `name`, at least `min_hours` from expiring (default 12) |

- `fix` is printed with a FAIL: the command or step that signs back in.
- `busy_if_chrome_profile` on a `run` check names a Chrome profile the command would open. When a Chrome is already
  running on it, the check is skipped and reported BUSY, so a check never collides with a job.
- `phrases` adds regular expressions to the built-in list of ways to say "I am leaving".
- `timeout` is in seconds, per check. A command that can't start or runs too long fails.

**What a cookie PASS proves.** A sign-in cookie is saved in the profile and has not expired. The site can still have
ended the session on its side, and a session can still expire after you leave. The cookie check reads a copy of the
file, so it works while a job is using the profile, and it never opens a window.

## Run it by hand

```
python plugins/away-check/scripts/away_check.py run --repo <a folder in the repo>
```

It prints the same lines and exits 1 when a sign-in fails, 2 when the repo has no rules file.

## Switch it on

It is meant to be on in every project, because a repo with no rules file is skipped:

1. `claude plugin install away-check@monkeystack` (once per machine). The install switches it on in the user settings,
   which is what this plugin wants.
2. Add `.claude/away-check.json` to each repo that has sign-ins.

The hook runs from the installed copy, so after the plugin changes: `claude plugin update away-check@monkeystack`.

## Tests

From the toolkit root: `python -m pytest -p no:cacheprovider plugins/away-check/tests` (43). They run the hook the
way Claude Code does, with JSON on stdin, in a stand-in repo, and build a stand-in Chrome cookie file for the cookie
checks. No test opens Chrome or touches a real profile.
