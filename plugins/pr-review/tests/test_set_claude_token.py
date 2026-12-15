"""Tests for scripts/set-claude-token.sh, run against a fake `gh` that records what it was given.

The script handles a real secret, so the tests check what matters most:
- the token reaches every repo exactly as pasted, even when the terminal wrapped it onto two lines;
- nothing is saved when the token looks wrong, or a repo is missing or not the account's to change;
- the token never appears in the output, nor in any command's arguments;
- nothing the script didn't read is left for the shell to run afterwards.

Pipes can't show two things a real terminal does: echo, and a last pasted line held back until Enter. The tests at
the end drive the script through a real terminal (fixtures/ptydrive.pl, on Git Bash's terminal layer) for those, and
are skipped where that layer isn't there.

The environment points gh at an empty config and a host that doesn't exist, so a test can never reach GitHub even if
the fake `gh` were missed. Run: python -m pytest -p no:cacheprovider plugins/pr-review/tests
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SET_TOKEN = HERE.parent / "scripts" / "set-claude-token.sh"

# A made-up token of the real shape: the prefix, then 95 more characters, 108 in all.
TOKEN = "sk-ant-oat01-" + "Ab3_-" * 19
assert len(TOKEN) == 108
SECRET_PART = TOKEN[13:]

FAKE_GH = r"""#!/usr/bin/env bash
# A stand-in for gh. It records every call's arguments. "repo view" fails for a repo named *missing* and says the
# account can't administer one named *readonly*; "secret set" records the repo and stdin; "secret list" prints one
# line like the real one.
printf '%s\n' "$*" >> "$FAKE_GH_ARGS"
case "$1 $2" in
  "repo view")
    [ -n "${FAKE_GH_STARTED:-}" ] && : > "$FAKE_GH_STARTED"  # tells a terminal test the script is running
    [ -n "${FAKE_GH_SLOW:-}" ] && sleep "$FAKE_GH_SLOW"     # a slow network: time to paste before the prompt
    case "$3" in *missing*) exit 1 ;; *readonly*) echo false; exit 0 ;; esac
    echo true
    exit 0 ;;
  "secret set")
    repo=""
    while [ $# -gt 0 ]; do [ "$1" = "--repo" ] && repo=$2; shift; done
    body=$(cat)
    printf '%s\t%s\n' "$repo" "$body" >> "$FAKE_GH_LOG"
    exit 0 ;;
  "secret list")
    printf 'CLAUDE_CODE_OAUTH_TOKEN\t2026-12-11T00:00:00Z\n'
    exit 0 ;;
esac
exit 3
"""


def bash() -> str:
    found = shutil.which("bash")
    if found is None:
        pytest.skip("bash is not installed")
    return found


def safe_env(tmp_path: Path, bin_dir: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")
    empty = tmp_path / "gh-config"
    empty.mkdir(exist_ok=True)
    env["GH_CONFIG_DIR"] = str(empty)      # no login: a real gh would fail, never reach an account
    env["GH_HOST"] = "gh-test.invalid"
    env.pop("GH_TOKEN", None)
    env.pop("GITHUB_TOKEN", None)
    return env


class Fake:
    def __init__(self, tmp_path: Path) -> None:
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        self.bin_dir = bin_dir
        gh = bin_dir / "gh"
        gh.write_text(FAKE_GH, encoding="utf-8", newline="\n")
        gh.chmod(0o755)
        self.log = tmp_path / "gh-secrets.log"
        self.args = tmp_path / "gh-args.log"
        self.env = safe_env(tmp_path, bin_dir)
        self.env["FAKE_GH_LOG"] = str(self.log)
        self.env["FAKE_GH_ARGS"] = str(self.args)

    def run(self, stdin: str, *repos: str, then_cat: bool = False) -> subprocess.CompletedProcess[str]:
        # then_cat: run `cat` after the script on the same input, the way the shell reads what a script left unread.
        cmd = [bash(), "-c", 'bash "$0" "$@"; echo "--- left unread:"; cat', str(SET_TOKEN), *repos] if then_cat \
            else [bash(), str(SET_TOKEN), *repos]
        return subprocess.run(cmd, input=stdin, env=self.env, capture_output=True, text=True, encoding="utf-8",
                              timeout=60)

    def saved(self) -> list[tuple[str, ...]]:
        if not self.log.exists():
            return []
        return [tuple(line.split("\t", 1)) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def all_args(self) -> str:
        return self.args.read_text(encoding="utf-8") if self.args.exists() else ""


@pytest.fixture()
def fake(tmp_path: Path) -> Fake:
    return Fake(tmp_path)


def assert_never_shown(fake: Fake, result: subprocess.CompletedProcess[str]) -> None:
    shown = result.stdout + result.stderr
    # The prefix is printed on purpose ("starting with sk-ant-oat01-"); the secret part never is.
    assert SECRET_PART[:20] not in shown
    assert SECRET_PART[-20:] not in shown
    assert SECRET_PART[:20] not in fake.all_args(), "the token was passed as a command argument"


def test_saves_the_token_to_every_repo(fake: Fake) -> None:
    result = fake.run(TOKEN + "\n", "me/one", "me/two")
    assert result.returncode == 0, result.stderr
    assert fake.saved() == [("me/one", TOKEN), ("me/two", TOKEN)]
    assert "saved in me/one" in result.stdout and "saved in me/two" in result.stdout
    assert_never_shown(fake, result)


def test_joins_a_token_the_terminal_wrapped(fake: Fake) -> None:
    wrapped = TOKEN[:79] + "\r\n  " + TOKEN[79:] + "\n"  # Git Bash wraps at 80 columns; a copy can keep the break
    result = fake.run(wrapped, "me/one")
    assert result.returncode == 0, result.stderr
    assert fake.saved() == [("me/one", TOKEN)]
    assert_never_shown(fake, result)


def test_a_short_line_says_how_much_came_in(fake: Fake) -> None:
    result = fake.run(TOKEN[:79] + "\n" + TOKEN[79:] + "\n", "me/one")
    assert result.returncode == 0, result.stderr
    assert "Got 79 of 108 characters so far. Press Enter (don't paste again)." in result.stderr
    assert_never_shown(fake, result)


def test_a_stray_enter_before_the_paste_is_ignored(fake: Fake) -> None:
    result = fake.run("\n" + TOKEN + "\n", "me/one")
    assert result.returncode == 0, result.stderr
    assert fake.saved() == [("me/one", TOKEN)]


def test_the_last_piece_counts_without_a_final_newline(fake: Fake) -> None:
    result = fake.run(TOKEN, "me/one")
    assert result.returncode == 0, result.stderr
    assert fake.saved() == [("me/one", TOKEN)]


@pytest.mark.parametrize("pasted", [
    "sk-ant-api03-" + TOKEN[13:],      # an API key, not an OAuth token
    TOKEN[:-1],                         # one character short: part of the copy was lost
    TOKEN + "x",                        # one too many: the copy took in more than the token
    TOKEN[:79] + "\n",                  # only the first line of a wrapped token, then Enter
], ids=["api-key", "short", "long", "first-line-only"])
def test_saves_nothing_when_the_token_looks_wrong(fake: Fake, pasted: str) -> None:
    result = fake.run(pasted + "\n", "me/one")
    assert result.returncode == 1
    assert fake.saved() == []
    assert "Nothing was saved" in result.stderr
    assert_never_shown(fake, result)


@pytest.mark.parametrize("bad_repo", ["me/missing", "me/readonly"])
def test_checks_every_repo_before_asking_for_the_token(fake: Fake, bad_repo: str) -> None:
    result = fake.run(TOKEN + "\n", "me/one", bad_repo)
    assert result.returncode == 1
    assert fake.saved() == []
    assert bad_repo in result.stderr
    assert "Paste the token" not in result.stdout


@pytest.mark.parametrize("pasted", [
    "Your OAuth token (valid for 1 year):\n" + TOKEN[:79] + "\n" + TOKEN[79:] + "\n",   # selection began a line early
    TOKEN + "\nStore this token securely.\nrm -rf something\n",                         # selection ran past it
], ids=["label-line-first", "ran-past-the-token"])
def test_nothing_is_left_for_the_shell(fake: Fake, pasted: str) -> None:
    result = fake.run(pasted, "me/one", then_cat=True)
    left = result.stdout.split("--- left unread:", 1)[1]
    assert left.strip() == "", f"left for the shell: {left!r}"
    assert_never_shown(fake, result)


def test_input_is_thrown_away_when_a_repo_check_fails(fake: Fake) -> None:
    # The token pasted early, before the prompt, while the repos were being checked.
    result = fake.run(TOKEN + "\n", "me/missing", then_cat=True)
    assert result.stdout.split("--- left unread:", 1)[1].strip() == ""
    assert fake.saved() == []
    assert_never_shown(fake, result)


def test_needs_at_least_one_repo(fake: Fake) -> None:
    result = fake.run(TOKEN + "\n")
    assert result.returncode == 2
    assert fake.saved() == []


def test_script_parses() -> None:
    result = subprocess.run([bash(), "-n", str(SET_TOKEN)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


# ---- In a real terminal ------------------------------------------------------------------------------------------

DRIVER = HERE / "fixtures" / "ptydrive.pl"


def real_terminal() -> bool:
    found = shutil.which("bash")
    if found is None:
        return False
    probe = subprocess.run([found, "-c", "uname -o; test -e /dev/ptmx && command -v perl"],
                           capture_output=True, text=True, timeout=30)
    return probe.returncode == 0 and ("Msys" in probe.stdout or "Cygwin" in probe.stdout)


def drive(fake: Fake, tmp_path: Path, scenario: str, slow: str = "") -> tuple[str, str]:
    env = dict(fake.env, FAKE_GH_SLOW=slow)
    cmd = [bash(), "-c", 'perl "$(cygpath -u "$0")" "$1" "$(cygpath -u "$2")" "$(cygpath -u "$3")" "$(cygpath -u "$4")"',
           str(DRIVER), scenario, str(SET_TOKEN), str(fake.bin_dir), str(tmp_path)]
    done = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf-8", timeout=90)
    assert "=== saved" in done.stdout, done.stdout + done.stderr
    terminal, saved = done.stdout.split("=== saved", 1)
    return terminal, saved.strip()


needs_terminal = pytest.mark.skipif(not real_terminal(), reason="needs Git Bash's terminal layer (/dev/ptmx) and perl")


@needs_terminal
def test_terminal_a_wrapped_paste_is_saved_and_never_shown(fake: Fake, tmp_path: Path) -> None:
    terminal, saved = drive(fake, tmp_path, "normal")
    assert "<SECRET" not in terminal, terminal
    assert saved == "me/one\t" + TOKEN
    assert "[script exit 0]" in terminal
    assert "[NEXT READER GOT: ]" in terminal, terminal       # the Enter after the end reached the shell empty


@needs_terminal
@pytest.mark.parametrize("scenario", ["label_first", "label_noenter", "repaste"])
def test_terminal_nothing_reaches_the_shell_after_a_refusal(fake: Fake, tmp_path: Path, scenario: str) -> None:
    terminal, saved = drive(fake, tmp_path, scenario)
    assert saved == ""
    assert "[script exit 1]" in terminal, terminal
    assert "<SECRET" not in terminal, terminal               # readline would show a leftover on its edit line
    assert not re.search(r"NEXT READER GOT: [^\]]", terminal), terminal   # nothing reached the shell


@needs_terminal
def test_terminal_a_paste_before_the_prompt_is_hidden_and_thrown_away(fake: Fake, tmp_path: Path) -> None:
    # The repo checks take 2 s each; the token is pasted during the first, without Enter, and the second repo fails.
    terminal, saved = drive(fake, tmp_path, "early_fail", slow="2")
    assert saved == ""
    assert "me/missing" in terminal
    assert "<SECRET" not in terminal, terminal
    assert "[NEXT READER GOT: ]" in terminal, terminal


@needs_terminal
def test_terminal_echo_comes_back_after_two_ctrl_c(fake: Fake, tmp_path: Path) -> None:
    terminal, _ = drive(fake, tmp_path, "ctrlc_twice")
    # Typed after the script: shown once by the terminal's echo, once by the reader's printf.
    assert terminal.count("typed-after") >= 2, terminal
