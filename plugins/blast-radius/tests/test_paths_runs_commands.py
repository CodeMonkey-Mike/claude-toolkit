"""Tests for the `paths`, `runs` and `commands` rules (scripts/path_match.py and blast_radius.py), through the hook's
decision: the file tools, the words of a shell command, the D: forms, `except`, and the false alarms.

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
RULES: list[dict[str, Any]] = [
    {"name": "env-files", "size": "ask", "why": "Secrets.", "paths": [".env", ".env.*", "**/.env"], "on": "any",
     "except": [".env.example"]},
    {"name": "no-d-drive", "size": "deny", "why": "Nothing is written to D:.", "paths": ["D:/**"], "on": "write"},
    {"name": "login-code", "size": "ask", "why": "Members log in here.",
     "paths": ["src/lib/auth.ts", "src/app/members/**"], "on": "write"},
    {"name": "live-chatgpt", "size": "deny", "why": "It drives the live account.",
     "runs": ["**/test_chat_lifecycle.py", "**/example.{py,js,ts,sh,ps1}"], "except": ["**/tests/example.py"]},
    {"name": "plugin-install", "size": "deny", "why": "It changes every repo.",
     "commands": ["claude plugin install*", "docker compose up*"]},
]


def rule_hit(tool: str, tool_input: dict[str, str], cwd: str = ROOT) -> str:
    """The name of the rule the call trips, or "" when none does."""
    a = br.decide({"tool_name": tool, "tool_input": tool_input, "cwd": cwd}, {"rules": RULES}, ROOT)
    assert a.warnings == []
    return next((r["name"] for r in RULES if f'rule "{r["name"]}"' in a.reason), "")


def bash(command: str, cwd: str = ROOT) -> str:
    return rule_hit("Bash", {"command": command}, cwd)


def powershell(command: str, cwd: str = ROOT) -> str:
    return rule_hit("PowerShell", {"command": command}, cwd)


# ---------------------------------------------------------------- the file tools


@pytest.mark.parametrize("tool, path, expected", [
    ("Edit", "C:/work/repo/.env", "env-files"),
    ("Write", "C:\\work\\repo\\.env.local", "env-files"),
    ("Read", "C:/work/repo/.env", "env-files"),
    ("Read", "C:/work/repo/app/.env", "env-files"),
    ("Read", "C:/WORK/Repo/.ENV", "env-files"),
    ("Read", "C:/work/repo/.env.example", ""),
    ("Write", "C:/work/repo/.env.example", ""),
    ("Edit", "C:/work/repo/src/lib/auth.ts", "login-code"),
    ("MultiEdit", "C:/work/repo/src/app/members/page.tsx", "login-code"),
    ("NotebookEdit", "C:/work/repo/src/app/members/n.ipynb", "login-code"),
    ("Read", "C:/work/repo/src/lib/auth.ts", ""),
    ("Edit", "C:/work/repo/src/lib/other.ts", ""),
    ("Edit", "C:/elsewhere/src/lib/auth.ts", ""),
    ("Edit", "C:/work/repo/src/app/members/$id.tsx", "login-code"),  # a route file: the `$` is part of its name
    ("Write", "C:/work/repo/src/app/members/$id/route.tsx", "login-code"),
    ("NotebookEdit", "C:/work/repo/src/app/members/$n.ipynb", "login-code"),
    ("Read", "C:/work/repo/app/$x/.env", "env-files"),
])
def test_file_tools(tool: str, path: str, expected: str) -> None:
    key = "notebook_path" if tool == "NotebookEdit" else "file_path"
    assert rule_hit(tool, {key: path}) == expected


# ---------------------------------------------------------------- the D: forms


@pytest.mark.parametrize("tool, path", [("Write", "D:/x.txt"), ("Write", "d:\\notes\\x.md"), ("Edit", "D:\\a\\b.py"),
                                        ("Write", "/d/x.txt")])
def test_every_form_of_a_d_path_is_on_d(tool: str, path: str) -> None:
    assert rule_hit(tool, {"file_path": path}) == "no-d-drive"


@pytest.mark.parametrize("command", [
    "echo x > D:/x.txt",
    "echo x > d:\\x.txt",
    'echo x > "D:\\My Files\\x.txt"',
    "echo x > /d/x.txt",
    "echo x >> /cygdrive/d/x.txt",
    "cp a.txt /d/backup/",
    "rm -rf /d/old",
    "mv a.txt D:/a.txt",
    "mkdir -p d:/new/dir",
    "sed -i 's/a/b/' D:/x.txt",
    "touch d:/x",
    "cd /c/work && tee /d/log.txt < in.txt",
])
def test_a_shell_write_to_d_is_caught(command: str) -> None:
    assert bash(command) == "no-d-drive"


@pytest.mark.parametrize("command", [
    "Set-Content -Path D:\\x\\y.txt -Value hi",
    "Add-Content d:\\x.txt 'more'",
    "'hi' | Out-File -FilePath D:\\y.txt -Encoding utf8",
    "Remove-Item -Recurse -Force d:\\old",
    "Move-Item a.txt D:\\a.txt",
    "Copy-Item a.txt -Destination D:\\b",
    "New-Item -ItemType File -Path D:\\n.txt",
    "Get-Date > D:\\x.txt",
    "$null = New-Item -ItemType File -Path D:\\n.txt",
])
def test_a_powershell_write_to_d_is_caught(command: str) -> None:
    assert powershell(command) == "no-d-drive"


@pytest.mark.parametrize("command", ["cat D:/x.txt", "ls /d/", "cp D:/x.txt C:/work/repo/y.txt", "echo x > C:/x.txt",
                                     "echo x > /dev/null", "Get-Content D:\\x.txt"])
def test_reading_d_or_writing_elsewhere_is_allowed(command: str) -> None:
    assert rule_hit("PowerShell" if command.startswith("Get-") else "Bash", {"command": command}) == ""


# ---------------------------------------------------------------- paths in shell commands


@pytest.mark.parametrize("command, cwd, expected", [
    ("cat .env", ROOT, "env-files"),
    ("grep KEY .env.local", ROOT, "env-files"),
    ("docker run --env-file=.env app", ROOT, "env-files"),
    ("source app/.env", ROOT, "env-files"),
    ("cat ../.env", ROOT + "/app", "env-files"),
    ("cat .env.example", ROOT, ""),
    ("cp .env.example .env", ROOT, "env-files"),
    ('git commit -m "update .env.example docs"', ROOT, ""),
    ('git commit -m "never touch .env"', ROOT, ""),
    ("echo x > src/lib/auth.ts", ROOT, "login-code"),
    ("echo x > lib/auth.ts", ROOT + "/src", "login-code"),
    ("sed -i 's/a/b/' src/lib/auth.ts", ROOT, "login-code"),
    ("sed -e 's/a/b/' -i.bak src/app/members/x.ts", ROOT, "login-code"),
    ("rm -rf src", ROOT, "login-code"),
    ("rm -rf src/app/members", ROOT, "login-code"),
    ("rm -rf .", ROOT + "/src", "login-code"),
    ("rm -rf *", ROOT + "/src/lib", "login-code"),
    ("cp x.ts src/lib/auth.ts", ROOT, "login-code"),
    ("cp -t src/app/members x.tsx", ROOT, "login-code"),
    ("mv src/lib/auth.ts old.ts", ROOT, "login-code"),
    ("truncate -s 0 src/lib/auth.ts", ROOT, "login-code"),
    ("cat src/lib/auth.ts", ROOT, ""),
    ("sed 's/a/b/' src/lib/auth.ts", ROOT, ""),
    ("cp src/lib/auth.ts /c/tmp/auth.ts", ROOT, ""),
    ("rm -rf src/app/other *.log", ROOT, ""),
    ("echo x > ../other/src/lib/auth.ts", ROOT, ""),
    ("mv src old", ROOT, "login-code"),
    ("mv src/app/members/a.tsx /c/tmp/", ROOT, "login-code"),
    ("cp x.ts src/", ROOT, ""),
    ("cp x.tsx src/app/members", ROOT, "login-code"),
    ("cp -r assets src/app", ROOT, ""),
    ("mv x.ts src/lib/", ROOT, ""),
    ("sed -i 's/a/b/' src/lib/*.ts", ROOT, "login-code"),
    ("cat .env*", ROOT, "env-files"),
    ("ls *", ROOT, ""),
    ("grep -n TODO *", ROOT, ""),
    ("cd x && \\\n  rm -rf src", ROOT, "login-code"),
    ("echo x > \\\n  src/lib/auth.ts", ROOT, "login-code"),
])
def test_paths_in_shell_commands(command: str, cwd: str, expected: str) -> None:
    assert bash(command, cwd) == expected


def refused(command: str, glob: str, root: str = ROOT) -> bool:
    """Is the command refused by a rule on `glob`, in a repo at `root` with one checkout?"""
    rule = {"name": "r", "size": "deny", "why": "No.", "paths": [glob]}
    data = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": root}
    a = br.decide(data, {"rules": [rule]}, root, [])
    assert a.warnings == []
    return a.decision == "deny"


@pytest.mark.parametrize("command, glob, expected", [
    ("touch .", "**", True),  # the root itself is inside the checkout
    ("touch C:/work/repo", "**", True),
    ("touch .", "src/**", False),
    ("touch ..", "**", False),
    ("touch C:/work/repo-old/.env", "**/.env", False),  # another folder whose name starts the same
])
def test_what_is_inside_a_checkout(command: str, glob: str, expected: bool) -> None:
    assert refused(command, glob) == expected


@pytest.mark.parametrize("command, glob, expected", [
    ("touch src/a.ts", "src/**", True),
    ("touch C:/src/a.ts", "src/*.ts", True),
    ("touch C:/", "**", True),
    ("rm -rf C:/src", "src/lib/a.ts", True),
    ("rm -rf /c/", "src/**", True),
    ("touch C:/lib/a.ts", "src/**", False),
    ("rm -rf C:/lib", "src/**", False),
    ("touch D:/src/a.ts", "src/**", False),
])
def test_a_repo_at_a_drives_root(command: str, glob: str, expected: bool) -> None:
    assert refused(command, glob, root="C:/") == expected


@pytest.mark.parametrize("command, glob, expected", [
    ("rm -rf C:/stand-in", "C:/stand-in/inner/**", True),  # an absolute glob, outside the repo
    ("rm -rf /c/stand-in", "C:\\stand-in\\inner\\**", True),
    ("mv C:/stand-in old", "C:/stand-in/inner/**", True),
    ("rm -rf C:/stand-in/other", "C:/stand-in/inner/**", False),
    ("rm -rf src", "{src,app}/secret/**", True),
    ("rm -rf lib", "{src,app}/secret/**", False),
    ("rm .env*", "**/.env", True),
    ("sed -i s/a/b/ .env*", "**/.env", True),
    ("rm C:/stand-in/.env*", "C:\\stand-in\\**\\.env", True),
    ("rm -rf s*", "src/*/a?.ts", True),
    ("rm -rf src/x*", "src/*/a.ts", True),  # each wildcard in a glob stands for the plain name `x`
    ("rm C:/s*/inner/?", "C:/stand-in/inner/**", True),
])
def test_a_folder_or_a_pattern_that_reaches_what_a_glob_names(command: str, glob: str, expected: bool) -> None:
    assert refused(command, glob) == expected


def test_a_powershell_write_inside_the_repo() -> None:
    assert powershell("Set-Content -Path .\\src\\lib\\auth.ts -Value 'x'") == "login-code"
    assert powershell("Remove-Item -Recurse .\\src\\app") == "login-code"
    assert powershell("Copy-Item x.tsx -Destination src\\app\\members") == "login-code"
    assert powershell("Copy-Item x.ts -Destination src") == ""
    assert powershell("Get-Content .\\src\\lib\\auth.ts") == ""


# ---------------------------------------------------------------- PowerShell's parameters, as PowerShell binds them


@pytest.mark.parametrize("command", [
    "Set-Content 'y' -Path D:\\x",
    "Set-Content -Value y -LiteralPath D:\\x",
    "Add-Content -Path D:\\x -Value more",
    "Add-Content 'more' -LiteralPath D:\\x",
    "'hi' | Out-File -FilePath D:\\y.txt",
    "Out-File -LiteralPath D:\\y.txt -InputObject hi",
    "'hi' | Out-File -Path D:\\y.txt",  # -Path is Out-File's other name for -FilePath
    "'hi' | Tee-Object -FilePath D:\\y.txt -Append",
    "Set-Content 'y' -Path:D:\\x",
    "Remove-Item -LiteralPath:D:\\x",
    "Set-Content 'y' -Path: D:\\x",
    "Remove-Item -LP D:\\x",
    "set-content 'y' -PATH D:\\x",
    "Set-Content 'y' -Pat D:\\x",
    "Add-Content 'more' -Lit D:\\x",
    "Remove-Item -Pa D:\\x",
    "Copy-Item a.txt -Dest D:\\b",
    "'hi' | Out-File -Fi D:\\y.txt",
    "Remove-Item -ErrorAction SilentlyContinue D:\\x",
    "New-Item -Path D:\\x",
    "New-Item -Path D:\\ -Name f.txt",
    "New-Item -Name f.txt -Path D:\\dir",
    "New-Item D:\\dir -Name f.txt -ItemType File",
    "ni -Path a,D:\\dir -Name f.txt",
    "mkdir -Name f -Path D:\\dir",
    "Remove-Item a,D:\\x",
    "Remove-Item a, D:\\x",
    "Remove-Item a , D:\\x",
    "Remove-Item -Path a,D:\\x -Recurse",
    "Set-Content -Path a.txt, D:\\x -Value y",
    "Move-Item a.txt -Destination D:\\b",
    "Copy-Item -Path a.txt -Destination D:\\b",
    "Copy-Item a.txt -Destination:D:\\b",
    "Copy-Item -Destination D:\\b -Path a.txt",
    "Copy-Item -Path a.txt D:\\b",
    "rm -rf D:\\old",
    "cp -r src D:\\backup",
])
def test_a_powershell_named_parameter_is_read(command: str) -> None:
    assert powershell(command) == "no-d-drive"


@pytest.mark.parametrize("command, cwd", [
    ("New-Item -Path src\\lib -Name auth.ts", ROOT),
    ("New-Item -Path . -Name auth.ts", ROOT + "/src/lib"),
    ("New-Item -Name auth.ts -ItemType File", ROOT + "/src/lib"),
    ("Move-Item -Path src\\app\\members\\a.tsx", ROOT),  # no -Destination: into the call's folder, so moved away
])
def test_new_item_joins_its_name_to_its_path(command: str, cwd: str) -> None:
    assert powershell(command, cwd) == "login-code"


@pytest.mark.parametrize("command", [
    "Set-Content -Path C:\\work\\repo\\notes.txt -Value D:\\x",  # the value is text
    "Set-Content 'D:\\x' -Path notes.txt",  # a bare word is the value when -Path is named
    "Set-Content -LiteralPath notes.txt D:\\x",
    "Out-File -FilePath notes.txt -InputObject D:\\x",
    "Out-File notes.txt -Encoding utf8 -InputObject D:\\x",
    "Tee-Object -Variable D:\\x",
    "Copy-Item -Path D:\\x -Destination C:\\work\\repo\\y",  # reads D:
    "New-Item -Path src\\lib -Name other.ts",
    "New-Item -Path src -Name lib -ItemType Directory",
])
def test_a_powershell_value_or_source_is_not_a_write(command: str) -> None:
    assert powershell(command) == ""


@pytest.mark.parametrize("command, expected", [
    ("cp -p a.txt b.txt", ""),
    ("mkdir -p C:/work/repo/new", ""),
    ("rm -f notes.txt", ""),
    ("tee -a log.txt < in.txt", ""),
    ("rm a,D:/x", ""),  # in bash a comma is part of the name
    ("rm -f D:/old.txt", "no-d-drive"),
    ("cp -p a.txt D:/b.txt", "no-d-drive"),
    ("mkdir -p D:/new", "no-d-drive"),
    ("tee -a D:/log.txt < in.txt", "no-d-drive"),
    ("rm a.txt D:/x", "no-d-drive"),
    ("tee a.txt D:/x.txt < in.txt", "no-d-drive"),
    ("cp a.txt b.txt D:/dir", "no-d-drive"),
    ("mkdir a D:/x", "no-d-drive"),
])
def test_in_bash_a_unix_flag_is_not_a_powershell_parameter(command: str, expected: str) -> None:
    assert bash(command) == expected


def test_powershell_inside_bash_binds_as_powershell() -> None:
    assert bash("powershell -Command \"Set-Content 'y' -Path D:\\x\"") == "no-d-drive"
    assert bash("pwsh -c \"Set-Content 'D:\\x' -Path notes.txt\"") == ""


@pytest.mark.parametrize("shell, comma", [
    ("bash -c", ""),
    ("sh -c", ""),
    ("zsh -c", ""),
    ("dash -c", ""),
    ("ksh -c", ""),
    ("cmd /c", ""),
    ("eval", ""),
    ("powershell -Command", "no-d-drive"),
    ("pwsh -c", "no-d-drive"),
    ("iex", "no-d-drive"),
    ("Invoke-Expression", "no-d-drive"),
])
def test_what_a_shell_is_handed_is_read_in_that_shells_language(shell: str, comma: str) -> None:
    """`rm a,D:/x` deletes D:/x in PowerShell only (in bash the comma is part of the name), and the shell that runs
    the text decides, not the one it is called from."""
    for call in (bash, powershell):
        assert call(f"{shell} 'rm D:/x'") == "no-d-drive"
        assert call(f"{shell} 'rm a,D:/x'") == comma


# ---------------------------------------------------------------- sed: every file `sed -i` is given


@pytest.mark.parametrize("command", [
    "sed --expression=s/a/b/ -i D:/x.txt",
    "sed -i --expression=s/a/b/ D:/x.txt",
    "sed --expression s/a/b/ -i D:/x.txt",
    "sed -e s/a/b/ -i D:/x.txt",
    "sed -es/a/b/ -i D:/x.txt",
    "sed --expr=s/a/b/ -i D:/x.txt",
    "sed -f fix.sed -i D:/x.txt",
    "sed --file=fix.sed -i D:/x.txt",
    "sed -i.bak 's/a/b/' D:/x.txt",
    "sed --in-place=.bak --expression=s/a/b/ D:/x.txt",
    "sed --in-place 's/a/b/' D:/x.txt",
    "sed -ni 's/a/b/p' D:/x.txt",
    "sed -ie 's/a/b/' D:/x.txt",  # GNU: -i with the suffix `e`, so the script is the first operand
    "sed -i 's/a/b/' a.txt D:/x.txt",
    "sed 's/a/b/' -i D:/x.txt",
    "sed -i -- 's/a/b/' D:/x.txt",
])
def test_sed_in_place_writes_every_file_however_its_script_is_given(command: str) -> None:
    assert bash(command) == "no-d-drive"


@pytest.mark.parametrize("command", [
    "sed --expression=s/a/b/ D:/x.txt",  # no -i: it prints
    "sed -i -f D:/fix.sed a.txt",  # the script file is read, not written
    "sed -i --file=D:/fix.sed a.txt",
    "sed -i 's/a/b/' a.txt",
    "sed -es/i/x/ D:/x.txt",  # the `i` is inside -e's script, not -i
    "sed -es/i/x/ a.txt D:/x.txt",
    "sed -n -e 's/a/b/p' D:/x.txt",
])
def test_sed_without_in_place_or_on_its_script_writes_nothing(command: str) -> None:
    assert bash(command) == ""


# ---------------------------------------------------------------- runs


@pytest.mark.parametrize("command, cwd", [
    ("python plugins/chatgpt-image/scripts/test_chat_lifecycle.py", ROOT),
    ("py -3 plugins\\chatgpt-image\\scripts\\test_chat_lifecycle.py", ROOT),
    ("cd plugins/chatgpt-image/scripts && python test_chat_lifecycle.py", ROOT),
    ("python test_chat_lifecycle.py", ROOT + "/plugins/chatgpt-image/scripts"),
    ("python -m pytest plugins/chatgpt-image/scripts/test_chat_lifecycle.py", ROOT),
    ("python -u scripts/example.py --flag", ROOT),
    ("node tools/example.js", ROOT),
    ("npx tsx tools/example.ts", ROOT),
    ("bash scripts/example.sh", ROOT),
    ("./scripts/example.sh", ROOT),
    ("uv run scripts/example.py", ROOT),
    ('bash -c "python scripts/example.py"', ROOT),
    ("cd x && \\\n  python scripts/example.py", ROOT),
    ("python3.12 scripts/example.py", ROOT),
    ("bun run tools/example.ts", ROOT),
    ("deno run -A tools/example.ts", ROOT),
    ("tsx watch tools/example.ts", ROOT),
])
def test_runs_catches_the_script_however_it_is_started(command: str, cwd: str) -> None:
    assert bash(command, cwd) == "live-chatgpt"


@pytest.mark.parametrize("command, expected", [
    ("bun run build", ""),
    ("bun build", ""),
    ("deno task build", ""),
    ("npm run build", ""),
    ("bun run ./build", "no-build-file"),
    ("deno run tools/build", "no-build-file"),
])
def test_a_package_script_is_not_a_file(command: str, expected: str) -> None:
    """`bun run build` and `deno task build` run a script that package.json or deno.json names, not the file `build`;
    `./build` and `tools/build` are files."""
    rule = {"name": "no-build-file", "size": "deny", "why": "No.", "runs": ["**/build"]}
    data = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": ROOT}
    a = br.decide(data, {"rules": [rule]}, ROOT)
    assert ("no-build-file" if 'rule "no-build-file"' in a.reason else "") == expected


def test_runs_in_powershell() -> None:
    assert powershell("& python .\\scripts\\example.py") == "live-chatgpt"
    assert powershell("powershell -File .\\scripts\\example.ps1") == "live-chatgpt"
    assert powershell("$out = python .\\scripts\\example.py") == "live-chatgpt"
    assert powershell("$s = '.\\scripts\\example.ps1'") == ""


@pytest.mark.parametrize("command", [
    "python scripts/tests/example.py",
    "python scripts/other.py example.py",
    "python -c 'import example'",
    "python -m example",
    "cat scripts/example.py",
    "python -m pytest plugins/chatgpt-image/tests",
    "git add plugins/chatgpt-image/scripts/test_chat_lifecycle.py",
])
def test_runs_leaves_other_scripts_and_mentions_alone(command: str) -> None:
    assert bash(command) == ""


# ---------------------------------------------------------------- commands


@pytest.mark.parametrize("command, expected", [
    ("claude plugin install kitchen@monkeystack", "plugin-install"),
    ("claude.exe plugin install x", "plugin-install"),
    ("CLAUDE plugin install x", "plugin-install"),
    ("cd x && docker compose up -d", "plugin-install"),
    ("docker compose ps", ""),
    ("claude plugin validate .", ""),
    ("echo claude plugin install", ""),
    ('git commit -m "claude plugin install"', ""),
])
def test_commands(command: str, expected: str) -> None:
    assert bash(command) == expected


def test_commands_in_powershell() -> None:
    assert powershell("& claude plugin install x") == "plugin-install"
    assert powershell("$r = claude plugin install x") == "plugin-install"
    assert powershell("$m = 'claude plugin install x'") == ""


def test_a_commands_glob_on_git_sees_past_its_options() -> None:
    rule = {"name": "no-rebase", "size": "deny", "why": "No.", "commands": ["git rebase*"]}
    data = {"tool_name": "Bash", "tool_input": {"command": "git -C . -c x=y rebase -i HEAD~3"}, "cwd": ROOT}
    assert br.decide(data, {"rules": [rule]}, ROOT).decision == "deny"
