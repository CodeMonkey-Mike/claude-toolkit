"""Tests for the shell reading (scripts/shell_words.py and scripts/shell_calls.py): a command is read the way a shell
runs it, not as text.

Run:  python -m pytest -q -p no:cacheprovider plugins/blast-radius/tests
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
shell = importlib.import_module("shell_calls")


def argvs(text: str, ps: bool = False) -> list[list[str]]:
    """The programs that run, each as its argv, in the order the reader finds them."""
    return [s.argv for s in shell.calls(text, ps) if s.argv]


# ---------------------------------------------------------------- splitting, prefixes and quotes


@pytest.mark.parametrize("text, expected", [
    ("cd x && GIT_TRACE=1 git push -f", [["cd", "x"], ["git", "push", "-f"]]),
    ("a; b || c | d & e\nf", [["a"], ["b"], ["c"], ["d"], ["e"], ["f"]]),
    ("if true; then git status; fi", [["true"], ["git", "status"]]),
    ("(cd x && make)", [["cd", "x"], ["make"]]),
    ("{ git status; }", [["git", "status"]]),
    ("command git push", [["git", "push"]]),
    ("env -u X A=1 B=2 nohup git push", [["git", "push"]]),
    ("timeout 10 git push", [["git", "push"]]),
    ("winpty git push", [["git", "push"]]),
    ("command -v git", []),
    ("git status # git push -f", [["git", "status"]]),
    ("function f { git push -f; }; f", [["git", "push", "-f"], ["f"]]),
    ("function f() { git push -f; }", [["git", "push", "-f"]]),
])
def test_commands_are_split_and_prefixes_dropped(text: str, expected: list[list[str]]) -> None:
    assert argvs(text) == expected


@pytest.mark.parametrize("text, expected", [
    ('git commit -m "a b" \'c d\'', ["git", "commit", "-m", "a b", "c d"]),
    ('echo "say \\"hi\\"" a\\ b', ["echo", 'say "hi"', "a b"]),
    ("echo d:\\x\\y C:\\Users\\a", ["echo", "d:\\x\\y", "C:\\Users\\a"]),  # an unquoted Windows path keeps its \
    ("echo $'it\\'s'", ["echo", "it's"]),
    ("git push 'origin' \"kitchen/x\"", ["git", "push", "origin", "kitchen/x"]),
])
def test_bash_quotes_are_taken_off(text: str, expected: list[str]) -> None:
    assert argvs(text) == [expected]


@pytest.mark.parametrize("text, expected", [
    ("Remove-Item C:\\x\\y -Recurse", ["Remove-Item", "C:\\x\\y", "-Recurse"]),
    ("Write-Output 'it''s' \"say \"\"hi\"\"\"", ["Write-Output", "it's", 'say "hi"']),
    ("Write-Output `\"x`\"", ["Write-Output", '"x"']),
    ('& "C:\\Program Files\\Git\\cmd\\git.exe" status', ["C:\\Program Files\\Git\\cmd\\git.exe", "status"]),
])
def test_powershell_quotes_are_taken_off(text: str, expected: list[str]) -> None:
    assert argvs(text, ps=True) == [expected]


@pytest.mark.parametrize("text, ps, expected", [
    ("cd x && \\\n  git push -f", False, [["cd", "x"], ["git", "push", "-f"]]),
    ("git \\\n  push -f", False, [["git", "push", "-f"]]),
    ("git push -u \\\n  origin kitchen/x-y", False, [["git", "push", "-u", "origin", "kitchen/x-y"]]),
    ("git push -u \\\r\n  origin kitchen/x-y", False, [["git", "push", "-u", "origin", "kitchen/x-y"]]),
    ("git push -u\\\r\n  origin kitchen/x-y", False, [["git", "push", "-u", "origin", "kitchen/x-y"]]),
    ("Set-Location x; `\n  git push -f", True, [["Set-Location", "x"], ["git", "push", "-f"]]),
    ("git push -u `\r\n  origin kitchen/x", True, [["git", "push", "-u", "origin", "kitchen/x"]]),
    ("git push -u`\r\n  origin kitchen/x", True, [["git", "push", "-u", "origin", "kitchen/x"]]),
])
def test_a_line_continuation_is_blank_space(text: str, ps: bool, expected: list[list[str]]) -> None:
    assert argvs(text, ps) == expected


def test_a_redirection_target_after_a_line_continuation_is_read() -> None:
    [s] = shell.calls("echo x > \\\n  out.txt")
    assert s.argv == ["echo", "x"] and s.writes == ["out.txt"]


@pytest.mark.parametrize("text, expected", [
    ("$r = git push -f origin kitchen/x", [["git", "push", "-f", "origin", "kitchen/x"]]),
    ("$out = git push --force 2>&1; $out", [["git", "push", "--force"], ["$out"]]),
    ("[string]$r = git push -f", [["git", "push", "-f"]]),
    ("[string] $r = git push -f", [["git", "push", "-f"]]),
    ("$r=git push -f", [["git", "push", "-f"]]),
    ("$r =git push -f", [["git", "push", "-f"]]),
    ("$script:n += git rev-list --count HEAD", [["git", "rev-list", "--count", "HEAD"]]),
    ("$a.b = git push -f", [["git", "push", "-f"]]),
    ("$a.b.c=git push -f", [["git", "push", "-f"]]),
    ("$a[0] = git push -f", [["git", "push", "-f"]]),
    ("$h['k'].v = git push -f", [["git", "push", "-f"]]),
    ("$a, $b = git push -f", [["git", "push", "-f"]]),
    ("$a,$b = git push -f", [["git", "push", "-f"]]),
    ("[int]$a, $b.c = git push -f", [["git", "push", "-f"]]),
])
def test_a_powershell_assignment_runs_the_command_after_it(text: str, expected: list[list[str]]) -> None:
    assert argvs(text, ps=True) == expected


@pytest.mark.parametrize("text, expected", [
    ("$m = 'git push -f'", [["$m", "=", "git push -f"]]),
    ('$s = "scripts/a.py"', [["$s", "=", "scripts/a.py"]]),
    ("$r='git push -f'", [["$r=git push -f"]]),
    ("$a.b = 'git push -f'", [["$a.b", "=", "git push -f"]]),
    ("$a, $b = 'git push -f', 'x'", [["$a,", "$b", "=", "git push -f,", "x"]]),
    ("Write-Output $a.b = git push -f", [["Write-Output", "$a.b", "=", "git", "push", "-f"]]),
])
def test_a_quoted_value_in_a_powershell_assignment_is_not_a_command(text: str, expected: list[list[str]]) -> None:
    assert argvs(text, ps=True) == expected


@pytest.mark.parametrize("text, expected", [
    ("<# note #> git push -f", [["git", "push", "-f"]]),
    ("git <# why #> push -f", [["git", "push", "-f"]]),
    ("<# a note\nover two lines #>\ngit push -f", [["git", "push", "-f"]]),
    ("git status # git push -f", [["git", "status"]]),
    ("Write-Output '<# x #>' # git push -f", [["Write-Output", "<# x #>"]]),
])
def test_powershell_comments_are_skipped(text: str, expected: list[list[str]]) -> None:
    assert argvs(text, ps=True) == expected


def test_in_bash_a_dollar_word_is_the_program_not_an_assignment() -> None:
    assert argvs("$r = git push -f") == [["$r", "=", "git", "push", "-f"]]


def test_powershell_script_blocks_are_read() -> None:
    assert argvs("if ($ok) { git push } else { Write-Output no }", ps=True) == [
        ["$ok"], ["git", "push"], ["Write-Output", "no"]]


def test_powershell_here_string_is_one_word_even_with_quotes_inside() -> None:
    text = "git commit -m @'\nit's done\ngit push -f\n'@\nGet-Date"
    assert argvs(text, ps=True) == [["git", "commit", "-m", "it's done\ngit push -f"], ["Get-Date"]]


# ---------------------------------------------------------------- heredocs and substitutions


def test_a_heredoc_for_a_program_that_is_not_a_shell_is_data() -> None:
    text = "gh pr create --body-file - <<'EOF'\ngit push -f\n`git stash`\n$(git reset --hard)\nEOF\ngit status"
    assert argvs(text) == [["gh", "pr", "create", "--body-file", "-"], ["git", "status"]]


def test_the_usual_commit_message_heredoc_is_data_even_with_a_bracket_in_it() -> None:
    text = "git commit -m \"$(cat <<'EOF'\nFix (the reader\nnever git reset --hard\nEOF\n)\" && git push"
    found = argvs(text)
    assert ["git", "push"] in found
    assert not any(a[:2] == ["git", "reset"] for a in found)
    assert found[0] == ["cat"]


def test_an_unquoted_heredoc_runs_its_substitutions() -> None:
    assert ["git", "push", "-f"] in argvs("cat <<EOF\nsee $(git push -f) here\nEOF")
    assert ["git", "stash"] in argvs("cat <<EOF\nsee `git stash` here\nEOF")


def test_a_heredoc_with_tabs_stripped_ends_at_its_indented_delimiter() -> None:
    assert argvs("cat <<-EOF\n\tdata\n\tEOF\ngit status") == [["cat"], ["git", "status"]]


@pytest.mark.parametrize("text", ["echo $(git push -f)", "echo `git push -f`", 'echo "$(git push -f)"',
                                  "diff <(git push -f) x", "echo $(echo $(git push -f))"])
def test_substitutions_are_read_as_commands(text: str) -> None:
    assert ["git", "push", "-f"] in argvs(text)


def test_a_word_keeps_the_text_of_its_substitution() -> None:
    assert argvs('git push origin "$(git branch --show-current)"')[-1] == [
        "git", "push", "origin", "$(git branch --show-current)"]


def test_arithmetic_and_variables_are_not_commands() -> None:
    assert argvs("echo $((1 + 2)) ${HOME} $USER") == [["echo", "$((1 + 2))", "${HOME}", "$USER"]]


def test_redirections_are_not_words() -> None:
    [s] = [s for s in shell.calls("echo x > out.txt 2>&1 >> log.md < in.txt &> all.txt")]
    assert s.argv == ["echo", "x"]
    assert s.writes == ["out.txt", "log.md", "all.txt"]
    assert s.reads == ["in.txt"]


def test_powershell_redirections() -> None:
    [s] = shell.calls("Get-Date > D:\\x.txt 2>&1", True)
    assert s.argv == ["Get-Date"] and s.writes == ["D:\\x.txt"]


# ---------------------------------------------------------------- what a shell is handed to run


@pytest.mark.parametrize("text, ps", [
    ('bash -c "git push -f"', False),
    ("bash -lc 'cd x && git push -f'", False),
    ("sh -e -c 'git push -f'", False),
    ("/usr/bin/bash --login -c 'git push -f'", False),
    ("bash <<'EOF'\ngit push -f\nEOF", False),
    ("bash -s <<< 'git push -f'", False),
    ('powershell -NoProfile -Command "git push -f"', False),
    ("pwsh -c 'git push -f'", False),
    ("powershell.exe -ExecutionPolicy Bypass -Command \"& { git push -f }\"", False),
    ('cmd /c "git push -f"', False),
    ("eval 'git push -f'", False),
    ("Invoke-Expression 'git push -f'", True),
    ("bash -c 'bash -c \"git push -f\"'", False),
    ("zsh -c 'git push -f'", False),
    ("dash -c 'git push -f'", False),
    ("ksh -c 'git push -f'", False),
    ("powershell -Command - <<'EOF'\ngit push -f\nEOF", False),
    ("pwsh <<'EOF'\ngit push -f\nEOF", False),
    ("cmd /k git push -f", False),
    ('cmd.exe /d /R "git push -f"', False),
    ("eval git push -f", False),
    ("iex 'git push -f'", True),
    ("Invoke-Expression -Command 'git push -f'", True),
    ("iex 'git push' -COMMAND '-f'", True),  # every -Command word is taken out, not only a first one
])
def test_a_shell_inside_a_command_is_read(text: str, ps: bool) -> None:
    assert ["git", "push", "-f"] in argvs(text, ps)


def test_a_script_given_to_a_shell_is_not_read_as_a_command() -> None:
    assert argvs("bash scripts/x.sh <<'EOF'\ngit push -f\nEOF") == [["bash", "scripts/x.sh"]]


# ---------------------------------------------------------------- the scripts a command runs


@pytest.mark.parametrize("text, ps, script", [
    ("python scripts/a.py --flag", False, "scripts/a.py"),
    ("py -3 -u scripts\\a.py", False, "scripts\\a.py"),
    ("python -W ignore scripts/a.py", False, "scripts/a.py"),
    ("node --require x scripts/a.js", False, "scripts/a.js"),
    ("npx -y tsx scripts/a.ts", False, "scripts/a.ts"),
    ("uv run scripts/a.py", False, "scripts/a.py"),
    ("poetry run python scripts/a.py", False, "scripts/a.py"),
    ("bash scripts/a.sh", False, "scripts/a.sh"),
    ("source scripts/a.sh", False, "scripts/a.sh"),
    (". scripts/a.sh", False, "scripts/a.sh"),
    ("./scripts/a.sh", False, "./scripts/a.sh"),
    ("python -m pytest scripts/a.py::test_x", False, "scripts/a.py"),
    ("python3.12 scripts/a.py", False, "scripts/a.py"),
    ("python3.12 -m pytest scripts/a.py", False, "scripts/a.py"),
    ("pytest -q scripts/a.py", False, "scripts/a.py"),
    ("powershell -File scripts\\a.ps1", False, "scripts\\a.ps1"),
    ("& python .\\scripts\\a.py", True, ".\\scripts\\a.py"),
    (". .\\scripts\\a.ps1", True, ".\\scripts\\a.ps1"),
    ("bun tools/a.ts", False, "tools/a.ts"),
    ("bun a.tsx", False, "a.tsx"),
    ("bun run tools/a.ts", False, "tools/a.ts"),
    ("bun --watch run tools/a.ts", False, "tools/a.ts"),
    ("bun run --hot ./a.tsx", False, "./a.tsx"),
    ("deno run -A tools/a.ts", False, "tools/a.ts"),
    ("deno run --allow-net=example.com --config deno.json tools/a.ts", False, "tools/a.ts"),
    ("deno tools/a.ts", False, "tools/a.ts"),
    ("tsx watch tools/a.ts", False, "tools/a.ts"),
    ("npx tsx watch --clear-screen=false tools/a.ts", False, "tools/a.ts"),
])
def test_the_script_a_command_runs_is_found(text: str, ps: bool, script: str) -> None:
    assert script in [x for s in shell.calls(text, ps) for x in shell.scripts_run(s.argv)]


@pytest.mark.parametrize("text", ["python -c 'import a'", "python3.12 -c 'import a'", "python -m a", "node -e 'a()'",
                                  "cat scripts/a.py",
                                  "python - <<'EOF'\nprint(1)\nEOF", "bash -c 'echo hi'",
                                  "bun run build", "bun install", "bun build ./a.ts", "deno task dev",
                                  "deno eval 'a()'", "npm run build", "pnpm run build", "tsx watch"])
def test_no_script_file_runs(text: str) -> None:
    assert [x for s in shell.calls(text) for x in shell.scripts_run(s.argv)] == []
