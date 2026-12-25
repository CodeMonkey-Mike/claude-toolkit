#!/usr/bin/env python
"""away_check.py: check the repo's sign-ins when the person says they are leaving (2026-12-20).

    python away_check.py hook             UserPromptSubmit: runs the checks when the message says the person is leaving
    python away_check.py run [--repo DIR] the same checks by hand; exit 1 when one fails

Why: on 2026-12-19 a video run was left to work overnight and stopped at 01:02 because one Chrome profile was signed
out. The sign-out was already there at 21:07, while the person was still at the desk, and nothing told them.

**hook** reads Claude Code's JSON from stdin (`prompt`, `cwd`). When the prompt is short and says the person is
leaving ("going to bed", "stepping out", "be back in an hour"), it finds the repo's `.claude/away-check.json`, runs
every check and prints the result. Claude Code adds what a UserPromptSubmit hook prints to the context, so the agent
reads it before it answers and can name every FAIL and its fix while the person is still there. A repo with no rules
file prints nothing. Any other message costs one regular-expression match.

The rules file, `.claude/away-check.json`:

    {
      "checks": [
        {"name": "Higgsfield", "run": ["higgsfield", "account", "status"], "pass_if": "credits",
         "fix": "higgsfield auth login"},
        {"name": "Claude", "run": ["claude", "auth", "status"], "pass_if": "\"loggedIn\": true",
         "expires_field": "loginExpiresAt", "min_hours": 24, "fix": "claude auth login"},
        {"name": "ChatGPT", "cookie": {"chrome_profile": "chatgpt-profile", "host": "chatgpt.com",
         "name": "__Secure-next-auth.session-token", "min_hours": 12}, "fix": "python .../setup_chatgpt.py"}
      ],
      "phrases": ["\\bgoing for a run\\b"],
      "timeout": 60
    }

Two kinds of check:
- `run`: a command, as a list, run from the repo's root. PASS needs exit code 0, no match of `fail_if`, and a match of
  `pass_if` when one is given (both are regular expressions on the output). With `expires_field`, the output is JSON
  and that field is a time: the check fails when it is less than `min_hours` away (default 24). A command that can't
  start or runs past `timeout` seconds fails. `busy_if_chrome_profile` names a Chrome profile the command would
  open: when a Chrome is already running on it, the check is not run and is reported BUSY.
- `cookie`: looks in a Chrome profile's cookie file, without opening Chrome, for a cookie on `host` whose name
  starts with `name` and that is at least `min_hours` from expiring (default 12). It reads a copy of the file, so it
  works while a job is using the profile. A PASS means a sign-in cookie is saved and not expired; the site can still
  have ended the session on its side.

`fix` is the command or the step that signs back in; it is printed with a FAIL. `phrases` adds regular expressions
to the built-in list of ways to say "I am leaving".

Exit codes: hook always 0 (a broken hook never breaks a session: an error goes to stderr). run: 0 all pass, 1 a
check failed, 2 no rules file or a bad one.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Required, TypedDict, TypeGuard

CONFIG = ".claude/away-check.json"
DEFAULT_TIMEOUT_S = 60
DEFAULT_RUN_MIN_HOURS = 24.0
DEFAULT_COOKIE_MIN_HOURS = 12.0
MAX_PROMPT_CHARS = 1500  # a message that says "I'm leaving" is short; an agent's brief or a pasted document is not
OUTPUT_TAIL = 300  # characters of a failed command's output that are shown
CHROME_EPOCH_OFFSET_S = 11644473600  # Chrome counts microseconds from 1601-01-01

LEAVING = [
    r"\b(?:going|go|heading|headed|off|gone) to (?:bed|sleep)\b",
    r"\bgood ?night\b",
    r"\b(?:stepping|step|heading|head|going|go) out\b",
    r"\b(?:stepping|step|walking|walk) away\b",
    r"\bbe (?:right )?back\b",
    r"\b(?:brb|afk)\b",
    r"\b(?:i'?m|i am|i'll be|i will be) (?:away|out|off|leaving|gone)\b",
    r"\bcall(?:ing)? it a (?:night|day)\b",
    r"\bwhile i(?:'m| am) (?:asleep|sleeping|away|out|gone)\b",
    r"\bwhen i (?:wake up|get back|come back|am back|return)\b",
]


class Check(TypedDict, total=False):
    """An entry of `checks`, by the keys it may have. A value can be anything until the line that uses it looks."""
    name: object
    fix: object
    run: object
    pass_if: object
    fail_if: object
    expires_field: object
    min_hours: object
    timeout: object
    busy_if_chrome_profile: object
    cookie: object


class Rules(TypedDict, total=False):
    """The rules file as load_rules returns it: `checks` is there and is a list; nothing else has been looked at."""
    checks: Required[list[Mapping[str, object]]]  # as written: run_all drops an entry that isn't an object
    phrases: object
    timeout: object


@dataclass
class Result:
    name: str
    status: str  # PASS, FAIL or BUSY
    detail: str
    fix: str


# ---- a value of the rules file as the type its use needs. One of another type raises the TypeError that Python itself
# ---- raises for that use: run_check shows its words in the FAIL line

# what Python says of a value read by a key, where it isn't "'<type>' object is not subscriptable"
NO_KEYS: dict[type[object], str] = {list: "list indices must be integers or slices, not str",
                                    str: "string indices must be integers, not 'str'"}


def as_object(value: object) -> dict[str, object]:
    if isinstance(value, dict):
        return value
    raise TypeError(NO_KEYS.get(type(value), f"'{type(value).__name__}' object is not subscriptable"))


def as_number(value: object) -> float:
    if isinstance(value, (str, int, float)):
        return float(value)  # a number written as text counts
    raise TypeError(f"float() argument must be a string or a real number, not '{type(value).__name__}'")


def as_pattern(value: object) -> str:
    if isinstance(value, str):
        return value
    hash(value)  # raises for a list or an object, as re.search does: "unhashable type"
    raise TypeError("first argument must be string or compiled pattern")


def as_texts(value: object) -> list[str]:
    if isinstance(value, Iterable):
        return [str(item) for item in value]
    raise TypeError(f"'{type(value).__name__}' object is not iterable")


def is_leaving(prompt: str, extra: list[str]) -> bool:
    if not prompt.strip() or len(prompt) > MAX_PROMPT_CHARS:
        return False
    text = prompt.replace("\u2019", "'")
    return any(re.search(p, text, re.IGNORECASE) for p in LEAVING + extra)


def find_rules(start: Path) -> Path | None:
    """The nearest .claude/away-check.json at or above `start`, stopping at the top of the git repo."""
    here = start.resolve()
    for folder in [here, *here.parents]:
        rules = folder / CONFIG
        if rules.is_file():
            return rules
        if (folder / ".git").exists():
            return None
    return None


def chrome_root() -> Path:
    override = os.environ.get("AWAY_CHECK_CHROME_ROOT")
    if override:
        return Path(override)
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / "Google" / "Chrome"
    return Path.home() / ".config" / "google-chrome"


def chrome_command_lines() -> list[str]:
    """The command line of every running Chrome. Empty when they can't be listed."""
    if os.name == "nt":
        cmd = ["powershell", "-NoProfile", "-Command",
               "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | ForEach-Object { $_.CommandLine }"]
    else:
        cmd = ["ps", "-eo", "args"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [line for line in out.stdout.splitlines() if "chrome" in line.lower()]


def profile_in_use(profile: str) -> bool:
    needle = profile.lower()
    return any(needle in line.lower() for line in chrome_command_lines())


def hours_until(stamp: str) -> float | None:
    """Hours from now until an ISO time such as 2026-12-24T22:20:16.999Z. None when it can't be read."""
    try:
        when = dt.datetime.fromisoformat(stamp.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=dt.timezone.utc)
    return (when - dt.datetime.now(dt.timezone.utc)).total_seconds() / 3600


def expiry_problem(check: Check, output: str) -> str:
    """Empty when the output's `expires_field` is far enough away, or the check has none."""
    field = check.get("expires_field")
    if not field:
        return ""
    try:
        value: object = json.loads(output).get(field)
    except (ValueError, AttributeError):
        return f"the output is not JSON, so `{field}` can't be read"
    left = hours_until(str(value)) if value else None
    if left is None:
        return f"no readable `{field}` in the output"
    need = as_number(check.get("min_hours", DEFAULT_RUN_MIN_HOURS))
    if left < need:
        return f"ends in {left:.0f} hours ({value}); it must have {need:.0f} hours left"
    return ""


def judge_output(check: Check, done: subprocess.CompletedProcess[str], shown: str) -> str:
    """Why a finished command does not count as signed in. Empty when it does."""
    output = (done.stdout or "") + (done.stderr or "")
    tail = " ".join(output.split())[-OUTPUT_TAIL:]
    if done.returncode != 0:
        return f"`{shown}` exited {done.returncode}: {tail}"
    fail_if, pass_if = check.get("fail_if"), check.get("pass_if")
    if fail_if and re.search(as_pattern(fail_if), output, re.IGNORECASE):
        return f"the output matches `{fail_if}`: {tail}"
    if pass_if and not re.search(as_pattern(pass_if), output, re.IGNORECASE):
        return f"the output does not match `{pass_if}`: {tail}"
    return expiry_problem(check, done.stdout or "")


def run_command(cmd: list[str], check: Check, root: Path, timeout: float) -> tuple[bool, str]:
    """(passed, why not). The command runs from the repo's root; its first item is looked up on PATH."""
    exe = shutil.which(cmd[0]) or cmd[0]
    try:
        done = subprocess.run([exe, *cmd[1:]], cwd=root, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=as_number(check.get("timeout", timeout)),
                              stdin=subprocess.DEVNULL)
    except OSError as err:
        return False, f"`{cmd[0]}` could not start ({err.strerror or err})"
    except subprocess.TimeoutExpired:
        return False, f"`{' '.join(cmd)}` ran past its time limit"
    problem = judge_output(check, done, " ".join(cmd))
    return (not problem), problem


def cookie_file(profile: str) -> Path | None:
    base = chrome_root() / profile / "Default"
    for candidate in (base / "Network" / "Cookies", base / "Cookies"):
        if candidate.is_file():
            return candidate
    return None


def read_cookies(source: Path, host: str) -> list[tuple[str, int]]:
    """(name, expires_utc) of every cookie on `host` or a subdomain of it, read from a copy of the file."""
    fd, tmp = tempfile.mkstemp(prefix="away-check-", suffix=".db")
    os.close(fd)
    try:
        shutil.copyfile(source, tmp)
        con = sqlite3.connect(tmp)
        try:
            rows = con.execute("select host_key, name, expires_utc from cookies").fetchall()
        finally:
            con.close()
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    want = host.lower().lstrip(".")
    return [(str(name), int(expires or 0)) for key, name, expires in rows
            if str(key).lower().lstrip(".") == want or str(key).lower().endswith("." + want)]


def check_cookie(cookie: object) -> tuple[bool, str]:
    spec = as_object(cookie)
    profile, host, name = str(spec["chrome_profile"]), str(spec["host"]), str(spec["name"])
    source = cookie_file(profile)
    if source is None:
        return False, f"no cookie file for the Chrome profile `{profile}` under {chrome_root()}"
    try:
        cookies = [(n, e) for n, e in read_cookies(source, host) if n.startswith(name)]
    except (OSError, sqlite3.Error) as err:
        return False, f"the cookie file of `{profile}` could not be read ({err})"
    if not cookies:
        return False, f"no `{name}` cookie for {host} in `{profile}`: it is signed out"
    need = as_number(spec.get("min_hours", DEFAULT_COOKIE_MIN_HOURS))
    now = dt.datetime.now(dt.timezone.utc).timestamp()
    # expires_utc 0 is a session cookie: it has no end time, so it counts as live
    left = max((float("inf") if e == 0 else (e / 1e6 - CHROME_EPOCH_OFFSET_S - now) / 3600) for _, e in cookies)
    if left < need:
        return False, f"the `{name}` cookie for {host} in `{profile}` ends in {max(left, 0):.0f} hours"
    return True, ""


def run_check(check: Check, root: Path, timeout: float) -> Result:
    name, fix = str(check.get("name") or "unnamed"), str(check.get("fix") or "")
    try:
        if "cookie" in check:
            ok, why = check_cookie(check["cookie"])
        elif "run" in check:
            busy = check.get("busy_if_chrome_profile")
            if busy and profile_in_use(str(busy)):
                return Result(name, "BUSY", f"not checked: a Chrome is running on `{busy}`", fix)
            ok, why = run_command(as_texts(check["run"]), check, root, timeout)
        else:
            ok, why = False, "the check has neither `run` nor `cookie`"
    except (KeyError, TypeError, ValueError, re.error) as err:
        ok, why = False, f"the check is written wrong in {CONFIG} ({type(err).__name__}: {err})"
    return Result(name, "PASS" if ok else "FAIL", why, fix)


def is_rules(data: object) -> TypeGuard[Rules]:
    return isinstance(data, dict) and isinstance(data.get("checks"), list)


def is_check(entry: object) -> TypeGuard[Check]:
    return isinstance(entry, dict)


def load_rules(rules: Path) -> Rules:
    data: object = json.loads(rules.read_text(encoding="utf-8"))
    if not is_rules(data):
        raise ValueError("it needs a `checks` list")
    return data


def run_all(rules: Path) -> list[Result]:
    data = load_rules(rules)
    root = rules.parent.parent
    timeout = as_number(data.get("timeout", DEFAULT_TIMEOUT_S))
    checks = [c for c in data["checks"] if is_check(c)]
    if not checks:
        return []
    def one(check: Check) -> Result:
        return run_check(check, root, timeout)

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(checks))) as pool:
        return list(pool.map(one, checks))


def report(results: list[Result], rules: Path) -> str:
    fails = [r for r in results if r.status == "FAIL"]
    head = f"AWAY CHECK ({rules.parent.parent.name}, {CONFIG}): "
    if not results:
        return head + "the rules file lists no checks."
    if not fails and all(r.status == "PASS" for r in results):
        return head + f"all {len(results)} sign-ins pass ({', '.join(r.name for r in results)})."
    lines = [head + f"{len(fails)} of {len(results)} sign-ins FAIL."]
    for r in results:
        line = f"  {r.status}  {r.name}"
        if r.detail:
            line += f": {r.detail}"
        if r.status == "FAIL" and r.fix:
            line += f" | fix: {r.fix}"
        lines.append(line)
    return "\n".join(lines)


HOOK_NOTE = ("The person's message says they are leaving, so the away-check plugin checked this repo's sign-ins. "
             "Open your reply with every FAIL and its fix, while they are still here; a BUSY one was not checked. "
             "A cookie PASS means a sign-in cookie is saved and not expired, not that the site accepted it.")


def hook() -> int:
    data = json.loads(sys.stdin.read() or "{}")
    prompt = str(data.get("prompt") or "")
    if len(prompt) > MAX_PROMPT_CHARS:
        return 0
    rules = find_rules(Path(str(data.get("cwd") or os.getcwd())))
    if rules is None:
        return 0
    extra = as_texts(load_rules(rules).get("phrases") or [])
    if not is_leaving(prompt, extra):
        return 0
    print(report(run_all(rules), rules))
    print(HOOK_NOTE)
    return 0


def run(repo: str | None) -> int:
    rules = find_rules(Path(repo or os.getcwd()))
    if rules is None:
        print(f"no {CONFIG} at or above {Path(repo or os.getcwd()).resolve()}", file=sys.stderr)
        return 2
    try:
        results = run_all(rules)
    except (ValueError, OSError) as err:
        print(f"{rules}: {err}", file=sys.stderr)
        return 2
    print(report(results, rules))
    return 1 if any(r.status == "FAIL" for r in results) else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Check a repo's sign-ins before the person leaves.")
    parser.add_argument("mode", choices=["hook", "run"])
    parser.add_argument("--repo", help="run: a folder in the repo to check (default: the current folder)")
    args = parser.parse_args()
    # Claude Code sends and reads UTF-8; Windows would read and write a pipe as cp1252
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if args.mode == "run":
        return run(args.repo)
    try:
        return hook()
    except Exception as err:  # noqa: BLE001  a broken hook never breaks a session
        print(f"away-check: {type(err).__name__}: {err}", file=sys.stderr)
        return 0


if __name__ == "__main__":
    sys.exit(main())
