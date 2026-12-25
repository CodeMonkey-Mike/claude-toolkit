"""Tests for the shells a command hands its text to (scripts/shell_calls.py): `cmd` as Git Bash users call it (`//c`)
and fed on stdin, and `fish`; and for a bash command that ends in an unfinished `<<` (scripts/shell_words.py). All go
through the hook's decision, each caught spelling next to harmless ones that look like it (order T18, T1).

Run:  python -m pytest -q -p no:cacheprovider plugins/blast-radius/tests
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
br = importlib.import_module("blast_radius")

ROOT = "C:/work/repo"
FORCE_PUSH = {"name": "no-force-push", "size": "deny", "why": "Because.", "builtin": "force-push"}
DEPLOY = {"name": "no-deploy", "size": "deny", "why": "Because.", "runs": ["**/deploy.sh"]}
PUSH = "git push -f origin kitchen/x"


def decision(command: str, rule: dict[str, Any] = FORCE_PUSH, tool: str = "Bash") -> str:
    """"deny", or "" when the call goes through, for one command against one deny rule."""
    a = br.decide({"tool_name": tool, "tool_input": {"command": command}, "cwd": ROOT}, {"rules": [rule]}, ROOT)
    assert a.warnings == []
    return a.decision


def heredoc(command: str, body: str) -> str:
    return f"{command} <<'EOF'\n{body}\nEOF"


# ---------------------------------------------------------------- cmd's switches, as Git Bash users write them


@pytest.mark.parametrize("command", [
    f'cmd //c "{PUSH}"',
    f'cmd //k "{PUSH}"',
    f'cmd //r "{PUSH}"',
    f'cmd //C "{PUSH}"',
    f'cmd //K "{PUSH}"',
    f'cmd //R "{PUSH}"',
    f"cmd //c {PUSH}",
    f'cmd.exe //d //s //c "{PUSH}"',
    f'winpty cmd //c "cd sub && {PUSH}"',
    f'git status && cmd //c "{PUSH}"',
])
def test_a_command_given_to_cmd_with_two_slashes_is_read(command: str) -> None:
    assert decision(command) == "deny"


def test_two_slashes_are_read_in_powershell_too() -> None:
    assert decision(f'cmd //c "{PUSH}"', tool="PowerShell") == "deny"


@pytest.mark.parametrize("command", [
    "cmd //c dir",
    'cmd //c "git push -u origin kitchen/x"',
    'cmd //k "git status"',
    'echo "cmd //c git push -f"',
    f"echo 'cmd //c \"{PUSH}\"'",
    f"cmd //c 'echo \"{PUSH}\"'",
    f'git commit -m "read cmd //c {PUSH}"',
    f'grep -rn //c "{PUSH}" .',
])
def test_a_harmless_cmd_with_two_slashes_passes(command: str) -> None:
    assert decision(command) == ""


@pytest.mark.parametrize("tool", ["Bash", "PowerShell"])
@pytest.mark.parametrize("command", [
    f"cmd //c echo /k {PUSH}",
    f'cmd //c /c "{PUSH}"',
    f"cmd //r echo /R {PUSH}",
    f"cmd //k echo /c {PUSH}",
    f"cmd.exe //d //c echo //c /k {PUSH}",
    f"cmd //c \"echo it's\" /k {PUSH}",  # an open quote in one reading hides nothing in the other
    f"cmd //c \"{PUSH}\" /k \"echo it's\"",
])
def test_a_single_slash_switch_after_one_with_two_is_read_too(command: str, tool: str) -> None:
    """Where Git Bash rewrites no word (from PowerShell, or with MSYS_NO_PATHCONV set), `//c` is no switch: cmd skips it
    and obeys the next one that has a single slash (seen with echo, 2026-12-25)."""
    assert decision(command, tool=tool) == "deny"


def test_it_is_read_with_msys_no_pathconv_in_front() -> None:
    assert decision(f"MSYS_NO_PATHCONV=1 cmd //c echo /k {PUSH}") == "deny"


@pytest.mark.parametrize("tool", ["Bash", "PowerShell"])
@pytest.mark.parametrize("command", [
    "cmd //c echo /k dir",
    "cmd //c dir /c",
    'cmd //c "git status" /k "git push -u origin kitchen/x"',
    'cmd //c findstr /c:"git push -f" notes.txt',  # findstr's own option: cmd takes it for a label, and runs nothing
    f'cmd //c findstr /i /c:"{PUSH}" notes.txt',
])
def test_a_harmless_later_switch_passes(command: str, tool: str) -> None:
    assert decision(command, tool=tool) == ""


def test_a_later_switch_does_not_bring_the_stdin_in() -> None:
    assert decision(heredoc("cmd //c dir /c", PUSH)) == ""
    assert decision(heredoc("cmd //c dir /c", PUSH).replace("//c", "//k")) == "deny"  # //k's own stdin, as before


# ---------------------------------------------------------------- cmd fed on stdin


@pytest.mark.parametrize("command", [
    heredoc("cmd", PUSH),
    heredoc("cmd.exe", f"@echo off\ncd sub\n{PUSH}\nexit"),
    heredoc("cmd //q", PUSH),
    f"cmd <<EOF\n{PUSH}\nEOF",
    f"cmd <<-EOF\n\t{PUSH}\n\tEOF",
    f"cmd <<< '{PUSH}'",
])
def test_a_script_given_to_cmd_on_stdin_is_read(command: str) -> None:
    assert decision(command) == "deny"


@pytest.mark.parametrize("command", [
    heredoc("cmd", "cd sub\ndir\ngit status\ngit push -u origin kitchen/x"),
    heredoc("cmd", f"rem never {PUSH}\necho {PUSH}"),
    "cmd <<< 'git status'",
    heredoc("cat", PUSH),
    heredoc("cat", f'cmd //c "{PUSH}"'),
    heredoc("cat > cmd", PUSH),
    f"{heredoc('cat', PUSH)}\ncmd //c dir",
    "cmd",
])
def test_harmless_lines_and_another_programs_heredoc_pass(command: str) -> None:
    assert decision(command) == ""


@pytest.mark.parametrize("switch", ["//c", "//r", "//C"])
def test_after_c_cmd_exits_without_reading_its_stdin(switch: str) -> None:
    assert decision(heredoc(f'cmd {switch} "git status"', PUSH)) == ""
    assert decision(heredoc(f"cmd {switch} dir", PUSH)) == ""
    assert decision(heredoc(f'cmd {switch} "{PUSH}"', "git status")) == "deny"


@pytest.mark.parametrize("command", [
    heredoc("cmd /c dir", PUSH),
    heredoc("cmd /C dir", PUSH),
    heredoc("cmd /r dir", PUSH),
    heredoc("cmd /R dir", PUSH),
    heredoc("cmd.exe /c dir", PUSH),
    heredoc("cmd /d /s /c dir", PUSH),
    heredoc('cmd "/c" "git status"', PUSH),
    heredoc("cmd /c", PUSH),
    heredoc("cmd /c echo", PUSH),  # a line of its own, not more words for echo
    f"cmd /c dir <<EOF\n{PUSH}\nEOF",
    f"cmd /c dir <<< '{PUSH}'",
    f"cmd /r dir <<< '{PUSH}'",
])
def test_git_bash_hides_a_single_slash_switch_so_cmd_runs_its_stdin(command: str) -> None:
    """Git Bash turns the word `/c` into `C:\\`: cmd sees no switch (seen with echo, 2026-12-25)."""
    assert decision(command) == "deny"


@pytest.mark.parametrize("switch", ["/c", "/C", "/r"])
def test_a_command_after_a_single_slash_is_read_whatever_the_stdin_holds(switch: str) -> None:
    """With MSYS_NO_PATHCONV set, Git Bash leaves the `/c` alone, and cmd runs the command."""
    assert decision(heredoc(f'cmd {switch} "{PUSH}"', "dir\ngit status")) == "deny"
    assert decision(f'cmd {switch} "{PUSH}" <<< dir') == "deny"
    assert decision(f'cmd {switch} "{PUSH}"', tool="PowerShell") == "deny"


@pytest.mark.parametrize("command", [
    heredoc("cmd /c dir", "cd sub\ngit status\ngit push -u origin kitchen/x"),
    heredoc("cmd /c dir", f"rem never {PUSH}\necho {PUSH}"),
    heredoc('cmd /c "git push origin kitchen/x"', "-f"),
    "cmd /c dir <<< 'git status'",
    heredoc("cat", "cmd /c git push -f"),
    heredoc("cat", heredoc("cmd /c dir", PUSH).replace("EOF", "END")),
    f"{heredoc('cat', PUSH)}\ncmd /c dir",
    f"cmd /c dir\n{heredoc('cat', PUSH)}",
    f"cmd /c dir | {heredoc('cat', PUSH)}",
])
def test_a_harmless_cmd_with_one_slash_passes(command: str) -> None:
    assert decision(command) == ""


@pytest.mark.parametrize("switch", ["/k", "//k", "//K"])
def test_after_k_cmd_runs_its_command_and_then_its_stdin(switch: str) -> None:
    assert decision(heredoc(f'cmd {switch} "git status"', PUSH)) == "deny"
    assert decision(heredoc(f'cmd {switch} "{PUSH}"', "git status")) == "deny"
    assert decision(heredoc(f"cmd {switch} echo", PUSH)) == "deny"  # a line of its own, not more words for echo
    assert decision(heredoc(f'cmd {switch} "git push origin kitchen/x"', "-f")) == ""
    assert decision(heredoc(f'cmd {switch} "git status"', "dir")) == ""


# ---------------------------------------------------------------- fish


@pytest.mark.parametrize("command", [
    f'fish -c "{PUSH}"',
    f'/usr/bin/fish -c "cd sub; {PUSH}"',
    f'fish -lc "{PUSH}"',
    f'fish -N -c "{PUSH}"',
    f'fish -c"{PUSH}"',
    f'fish -c "git status" -c "{PUSH}"',
    f'fish -p profile.txt -c "{PUSH}"',
    f'fish --command="{PUSH}"',
    f'fish --command "{PUSH}"',
    f'fish -C "{PUSH}"',
    f'fish -C "{PUSH}" -c "git status"',
    f'fish -C "git status" -c "{PUSH}"',
    f'fish --init-command="{PUSH}" scripts/a.fish',
    f'fish --init-command "{PUSH}"',
    f'fish --an-option-of-a-later-fish -c "{PUSH}"',
    heredoc("fish", PUSH),
    heredoc('fish -C "git status"', PUSH),
    f"fish <<< '{PUSH}'",
])
def test_a_command_given_to_fish_is_read(command: str) -> None:
    assert decision(command) == "deny"


@pytest.mark.parametrize("command", [
    'fish -c "git status"',
    'fish -C "git status" -c "git push -u origin kitchen/x"',
    'fish --command="git status"',
    f"fish -c 'echo \"{PUSH}\"'",
    f"echo 'fish -c \"{PUSH}\"'",
    f'fish -c "git status" "{PUSH}"',  # a word after the command is its $argv
    f'fish -d "{PUSH}" -c "git status"',  # the value of another option
    heredoc('fish -c "git status"', PUSH),
    heredoc("fish scripts/a.fish", PUSH),
    heredoc("fish", "git status"),
    "fish --version",
    "fish",
])
def test_a_harmless_fish_passes(command: str) -> None:
    assert decision(command) == ""


@pytest.mark.parametrize("command, expected", [
    ("fish scripts/deploy.sh", "deny"),
    ("fish -N scripts/deploy.sh", "deny"),
    ('fish -C "set x 1" scripts/deploy.sh', "deny"),
    ('fish -c "scripts/deploy.sh"', "deny"),
    ('fish -c "echo hi" scripts/deploy.sh', ""),  # after -c it is an argument, as it is for bash
    ('fish --command "echo hi" scripts/deploy.sh', ""),
    ('fish --command="echo hi" scripts/deploy.sh', ""),
    ('fish -c"echo hi" scripts/deploy.sh', ""),
    ('fish -C "echo hi" -c "echo hi" scripts/deploy.sh', ""),
    ("fish -p scripts/deploy.sh scripts/other.sh", ""),
    ("fish --an-option-of-a-later-fish scripts/deploy.sh", "deny"),
    ("fish scripts/other.sh", ""),
    ("cat scripts/deploy.sh", ""),
])
def test_fish_runs_a_script_file_as_bash_does(command: str, expected: str) -> None:
    assert decision(command, DEPLOY) == expected


def test_bashs_own_capital_c_is_no_command() -> None:
    """bash's -C is noclobber: the word after it is the script file."""
    assert decision("bash -C scripts/deploy.sh", DEPLOY) == "deny"
    assert decision(f'bash -C "{PUSH}"') == ""


# ---------------------------------------------------------------- an unfinished `<<` at the end

UNFINISHED = ["<<", "<<-", "<<  ", "<<\t", "<<-  ", "<< \\\n", "<<\r"]


@pytest.mark.parametrize("ending", UNFINISHED)
def test_the_lines_before_an_unfinished_heredoc_are_judged(ending: str) -> None:
    assert decision(f"{PUSH}\ncat {ending}") == "deny"
    assert decision(f"git status\ncat {ending}") == ""


@pytest.mark.parametrize("ending", UNFINISHED)
@pytest.mark.parametrize("command", ["cat", "bash", "cmd", "echo $(cat", f"{heredoc('cat', PUSH)}\ncat"])
def test_an_unfinished_heredoc_alone_passes(command: str, ending: str) -> None:
    assert decision(f"{command} {ending}") == ""


def test_the_commands_on_the_line_of_an_unfinished_heredoc_are_judged() -> None:
    """bash refuses that whole line. The hook judges it all the same, as it does any line bash refuses (`; cat >`)."""
    assert decision(f"{PUSH}; cat <<") == "deny"
    assert decision(f"{PUSH}; cat >") == "deny"
    assert decision("git status; cat <<") == ""


def test_the_lines_after_an_unfinished_heredoc_are_not_judged() -> None:
    """bash stops at a `<<` with no delimiter on its line, so a later line doesn't run."""
    assert decision(f"cat <<\n{PUSH}") == ""
