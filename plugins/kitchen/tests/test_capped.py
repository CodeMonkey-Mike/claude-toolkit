"""capped.py: a command under a memory limit ends red by itself; within the limit nothing changes for it."""
import subprocess
import sys
from pathlib import Path

import pytest

CAPPED = Path(__file__).resolve().parent.parent / "scripts" / "capped.py"
# A loop that never ends and grows, as the break of 2026-12-25 did. It stops by itself at about 2 GB, so that these tests
# can't fill the PC when the limit doesn't work.
GROWS = "kept = []\nwhile len(kept) < 200: kept.append(bytearray(10 * 2**20))\nprint('never stopped')"


def capped(*args: str) -> "subprocess.CompletedProcess[str]":
    return subprocess.run([sys.executable, str(CAPPED), *args], capture_output=True, text=True, timeout=60)


def test_a_loop_that_grows_ends_red_at_the_limit():
    done = capped("400", sys.executable, "-c", GROWS)
    assert done.returncode == 1
    assert "MemoryError" in done.stderr
    assert "never stopped" not in done.stdout


def test_the_limit_holds_for_what_the_command_starts_too():
    starts_another = f"import subprocess, sys; sys.exit(subprocess.run([sys.executable, '-c', {GROWS!r}]).returncode)"
    done = capped("400", sys.executable, "-c", starts_another)
    assert done.returncode == 1
    assert "MemoryError" in done.stderr
    assert "never stopped" not in done.stdout


@pytest.mark.parametrize("code", [0, 3])
def test_within_the_limit_the_output_and_exit_code_are_the_commands_own(code: int):
    done = capped("400", sys.executable, "-c", f"print('ran'); raise SystemExit({code})")
    assert (done.returncode, done.stdout.strip(), done.stderr) == (code, "ran", "")


@pytest.mark.parametrize("args", [
    [], ["400"], ["lots", sys.executable, "-c", "print('ran')"], ["0", sys.executable, "-c", "print('ran')"],
    ["-5", sys.executable, "-c", "print('ran')"],
])
def test_wrong_arguments_start_nothing(args: list[str]):
    done = capped(*args)
    assert (done.returncode, done.stdout) == (2, "")
    assert "usage:" in done.stderr


def test_a_command_that_isnt_there_is_said_plainly():
    done = capped("400", "no-such-command-here")
    assert done.returncode == 2
    assert "no-such-command-here couldn't be started" in done.stderr
