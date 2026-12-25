"""shell_calls.py: from what shell_words.py reads to the programs that run, for blast_radius.py (roadmap K3).

    calls(text, ps)     -> every simple command that runs, each with `argv` set: the program first, without the
                           `VAR=value` words, reserved words (if, then, do, !, {, and `function f`) and wrappers
                           (command, env, exec, nohup, time, nice, timeout, sudo, winpty) in front of it. What a shell
                           is handed to run is read too: bash/sh/zsh/fish -c "...", a shell (cmd too) fed a heredoc or
                           here-string, powershell/pwsh -Command ..., cmd /c ... (//c in Git Bash; /k and /r too),
                           eval ..., Invoke-Expression ...
    program(word)       -> a program's name: no folder, lower case, no .exe, .cmd, .bat or .com
    scripts_run(argv)   -> the script files one command runs: python/python3.12/py/node/bash/fish/tsx/... <script>, npx
                           or uv run in front of those, pytest's files, source and `.`, powershell -File, or a script
                           run by its own path; `bun run`, `deno run` and `tsx watch` <script> too. After bun or
                           deno a word is the script only when it looks like a file (an extension, or a folder):
                           `bun run build` and `deno task x` run a package script, not a file
"""
from __future__ import annotations

import getopt
import re
import shlex
from collections.abc import Set
from typing import Callable

from shell_words import Simple, parse

MAX_DEPTH = 4  # a shell inside a shell inside a shell: deep enough for anything real
ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\[[^\]]*\])?\+?=")
RESERVED = frozenset({"if", "then", "else", "elif", "fi", "do", "done", "while", "until", "!", "{", "}", "esac",
                      "coproc", "function"})
# wrapper: (its options that take a value, the operands it takes before the command)
WRAPPERS: dict[str, tuple[frozenset[str], int]] = {
    "command": (frozenset(), 0), "builtin": (frozenset(), 0), "exec": (frozenset({"-a"}), 0),
    "nohup": (frozenset(), 0), "time": (frozenset({"-f", "-o"}), 0), "nice": (frozenset({"-n"}), 0),
    "env": (frozenset({"-u", "-C", "--unset", "--chdir"}), 0), "winpty": (frozenset(), 0),
    "timeout": (frozenset({"-k", "-s", "--kill-after", "--signal"}), 1),
    "sudo": (frozenset({"-u", "-g", "-h", "-p", "-C", "-D", "-r", "-t", "-U"}), 0),
}
SHELLS = frozenset({"bash", "sh", "zsh", "dash", "ksh"})
POWERSHELLS = frozenset({"powershell", "pwsh"})
SHELL_VALUE_OPTS = frozenset({"-o", "+o", "-O", "+O", "--rcfile", "--init-file"})
# fish's options, as getopt takes them (fish reads its own with getopt_long): `:` and `=` mark those with a value
FISH_SHORT = "c:C:d:D:f:o:p:hilnNPv"
FISH_LONG = ["command=", "init-command=", "debug=", "debug-stack-frames=", "features=", "debug-output=", "profile=",
             "profile-startup=", "help", "interactive", "login", "no-execute", "no-config", "private",
             "print-rusage-self", "print-debug-categories", "version"]
# cmd's switch in front of the command it runs, as typed: does cmd run its stdin (a heredoc or here-string) too? One
# slash and two differ, because Git Bash rewrites the word on its way to cmd. From PowerShell, and from Git Bash with
# MSYS_NO_PATHCONV set, it arrives as typed:
# - `//c` rewritten is `/c`: cmd runs the command and exits. `//k` is `/k`: it runs the command, then its stdin.
#   As typed neither is a switch: cmd skips it and obeys the next one with a single slash, so what follows that is read
#   too. When there is none cmd runs its stdin, which after `//c` isn't read (README, "What it does not catch")
# - `/c` rewritten is the path `C:\`: cmd sees no switch and runs its stdin. As typed it is the switch, so the command
#   is read all the same
ONE_SLASH = frozenset({"/c", "/r", "/k"})
CMD_SWITCHES = {**dict.fromkeys(ONE_SLASH, True), "//c": False, "//r": False, "//k": True}
TWO_SLASHES = CMD_SWITCHES.keys() - ONE_SLASH
PS_VALUE_PARAMS = frozenset({"-executionpolicy", "-ex", "-ep", "-windowstyle", "-w", "-inputformat", "-if",
                             "-outputformat", "-of", "-workingdirectory", "-wd", "-configurationname", "-config",
                             "-version", "-v", "-settingsfile", "-custompipename"})
PYTHONS = frozenset({"python", "python3", "py", "pythonw"})
PYTHON_VERSION = re.compile(r"\Apython\d[\d.]*\Z")  # python3.12, python311: a Python too
# interpreter: (its options that take a value, its options after which no script file runs)
INTERPRETERS: dict[str, tuple[frozenset[str], frozenset[str]]] = {
    **{p: (frozenset({"-W", "-X", "--check-hash-based-pycs"}), frozenset({"-c"})) for p in PYTHONS},
    **{s: (SHELL_VALUE_OPTS, frozenset({"-c", "-s"})) for s in SHELLS},
    "node": (frozenset({"-r", "--require", "--import", "--loader", "--experimental-loader", "--env-file", "-C",
                        "--conditions"}), frozenset({"-e", "--eval", "-p", "--print", "-c", "--check"})),
    "tsx": (frozenset({"--tsconfig", "--include", "--exclude"}), frozenset({"-e", "--eval", "-p", "--print"})),
    "ts-node": (frozenset({"-r", "--require"}), frozenset({"-e", "--eval", "-p", "--print"})),
    "bun": (frozenset({"--cwd", "-r", "--preload", "--env-file", "-c", "--config"}), frozenset({"-e", "--eval"})),
    "deno": (frozenset({"-c", "--config", "--import-map", "--cert", "--location", "--seed", "--ext", "-L",
                        "--log-level", "--preload"}), frozenset()),
    "ruby": (frozenset({"-I", "-r"}), frozenset({"-e"})),
    "perl": (frozenset({"-I"}), frozenset({"-e", "-E"})),
    "source": (frozenset(), frozenset()), ".": (frozenset(), frozenset()),
}
# interpreter: the word in front of the script that says "run it" (bun run x.ts, deno run x.ts, tsx watch x.ts)
SCRIPT_VERBS = {"bun": "run", "deno": "run", "tsx": "watch"}
# their first word may be one of their own commands or a package script (bun install, bun run build, deno task x),
# so there a word is the script only when it looks like a file
COMMANDS_TOO = frozenset({"bun", "deno"})
# runner: its options that take a value; the command after them runs the script
RUNNERS: dict[str, frozenset[str]] = {
    "npx": frozenset({"-p", "--package"}), "bunx": frozenset({"-p", "--package"}), "pnpx": frozenset(),
    "uv": frozenset({"--with", "--python", "-p", "--from", "--project", "--directory"}),
    "poetry": frozenset(), "pipenv": frozenset(), "pnpm": frozenset(), "yarn": frozenset(),
}
RUNNER_VERBS = frozenset({"run", "exec", "dlx", "x"})
SCRIPT_EXT = (".py", ".pyw", ".sh", ".bash", ".ps1", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".mts", ".cts", ".tsx",
              ".bat", ".cmd", ".rb", ".pl", ".php")


def program(word: str) -> str:
    name = re.split(r"[\\/]", word)[-1].lower()
    for ext in (".exe", ".cmd", ".bat", ".com"):
        if name.endswith(ext):
            return name[:-len(ext)]
    return name


def calls(text: str, ps: bool = False, depth: int = 0) -> list[Simple]:
    found: list[Simple] = []
    for simple in parse(text, ps):
        simple.argv = strip(simple.words)
        found.append(simple)
        inner = inner_script(simple)
        if inner is not None and depth < MAX_DEPTH:
            found += calls(inner[0], inner[1], depth + 1)
    return found


# ---------------------------------------------------------------- the program that runs


def strip(words: list[str]) -> list[str]:
    """The words from the program on: `VAR=value`, reserved words and wrappers in front are taken off."""
    w = words
    for _ in range(10):  # wrappers stack: `command env X=1 nohup git push`
        w = drop_leading(w)
        name = program(w[0]) if w else ""
        if name not in WRAPPERS:
            return w
        if name == "command" and w[1:2] in (["-v"], ["-V"]):
            return []  # `command -v git` only says where git is
        values, operands = WRAPPERS[name]
        w = after_options(w[1:], values)[operands:]
    return w


def drop_leading(words: list[str]) -> list[str]:
    i = 0
    while i < len(words) and (words[i] in RESERVED or ASSIGNMENT.match(words[i])):
        i += 2 if words[i] == "function" else 1  # `function f { git push; }`: the function's name runs nothing
    return words[i:]


def after_options(args: list[str], values: frozenset[str]) -> list[str]:
    """`args` from the first one that isn't an option (or after `--`)."""
    i = 0
    while i < len(args) and args[i].startswith("-") and args[i] != "-":
        if args[i] == "--":
            return args[i + 1:]
        i += 2 if args[i] in values else 1
    return args[i:]


# ---------------------------------------------------------------- what a shell is handed to run


def inner_script(simple: Simple) -> tuple[str, bool] | None:
    """(the text a shell in this command runs, read as PowerShell?), or None."""
    argv = simple.argv
    read = SCRIPT_READERS.get(program(argv[0])) if argv else None
    return read(argv[1:], simple.stdin) if read is not None else None


def shell_options(args: list[str]) -> tuple[set[str], list[str]]:
    """The one-letter options given to bash or sh, and its operands."""
    letters: set[str] = set()
    i = 0
    while i < len(args):
        a = args[i]
        if a in SHELL_VALUE_OPTS:
            i += 2
        elif a in ("--", "-"):
            i += 1
            break
        elif a.startswith("--"):
            i += 1
        elif len(a) > 1 and a[0] in ("-", "+"):
            letters |= set(a[1:]) if a[0] == "-" else set()
            i += 1
        else:
            break
    return letters, args[i:]


def posix_shell_script(args: list[str], stdin: str | None) -> tuple[str, bool] | None:
    letters, operands = shell_options(args)
    if "c" in letters:
        return (operands[0], False) if operands else None
    if stdin is not None and (not operands or "s" in letters):
        return stdin, False  # bash <<'EOF' ... EOF runs the heredoc
    return None


def fish_options(args: list[str]) -> tuple[list[str], list[str], list[str]] | None:
    """The texts given to fish with -C and with -c, and its operands; None when an option isn't in the lists above
    (a later fish's), and then fish is read as bash is."""
    try:
        options, operands = getopt.getopt(args, FISH_SHORT, FISH_LONG)
    except getopt.GetoptError:
        return None
    return ([v for o, v in options if o in ("-C", "--init-command")],
            [v for o, v in options if o in ("-c", "--command")], operands)


def fish_script(args: list[str], stdin: str | None) -> tuple[str, bool] | None:
    """fish runs each -C text, then each -c text; without a -c, the script file it is given, or else its stdin."""
    given = fish_options(args)
    if given is None:
        return posix_shell_script(args, stdin)
    init, commands, operands = given
    if stdin is not None and not commands and not operands:
        commands = [stdin]
    return ("\n".join(init + commands), False) if init or commands else None


def is_ps_param(arg: str, name: str) -> bool:
    """PowerShell takes any start of a parameter's name: -c, -com and -Command are all -Command."""
    a = arg.lower()
    return len(a) >= 2 and name.startswith(a)


def powershell_script(args: list[str], stdin: str | None) -> tuple[str, bool] | None:
    i = 0
    while i < len(args):
        a = args[i].lower()
        if is_ps_param(a, "-command"):
            rest = args[i + 1:]
            return (stdin, True) if rest == ["-"] and stdin is not None else (" ".join(rest), True)
        if is_ps_param(a, "-file"):
            return None  # a script file: scripts_run() reads it
        if not a.startswith("-"):
            return None if a.endswith(".ps1") else (" ".join(args[i:]), True)
        i += 2 if a in PS_VALUE_PARAMS else 1
    return (stdin, True) if stdin is not None else None


def after_switch(args: list[str], switches: Set[str]) -> list[str]:
    """The command after the first of these cmd switches, in any case: one text, or none without such a switch."""
    return [" ".join(args[i + 1:]) for i, a in enumerate(args) if a.lower() in switches][:1]


def cmd_script(args: list[str], stdin: str | None) -> tuple[str, bool] | None:
    """Each text cmd may run. One comes last and as it is: what follows a single-slash switch, or without one the
    command after `//c`, `//k` or `//r`, or without a switch the stdin. Any other goes in front of it, quoted, as the
    stdin of a cmd call of its own, so an open quote or a `\\` at the end of one text can't hide another. On stdin,
    because the rules read a call's words as paths, and a whole text isn't one."""
    switch = next((a for a in map(str.lower, args) if a in CMD_SWITCHES), None)
    texts = after_switch(args, ONE_SLASH)
    if switch in TWO_SLASHES:
        texts += after_switch(args, TWO_SLASHES)
    if stdin is not None and (switch is None or CMD_SWITCHES[switch]):
        texts.append(stdin)
    if not texts:
        return None
    last, *others = texts
    return "\n".join([*(f"cmd <<< {shlex.quote(text)}" for text in others), last]), False


def eval_script(args: list[str], stdin: str | None) -> tuple[str, bool]:
    return " ".join(args), False


def invoke_expression_script(args: list[str], stdin: str | None) -> tuple[str, bool]:
    return " ".join(a for a in args if a.lower() != "-command"), True


# program: reads what it is handed to run, from its arguments and its stdin. The commands inside a program that isn't
# here are never read, so a shell left out of this table runs anything unchecked
SCRIPT_READERS: dict[str, Callable[[list[str], str | None], tuple[str, bool] | None]] = {
    **dict.fromkeys(SHELLS, posix_shell_script),
    "fish": fish_script,
    **dict.fromkeys(POWERSHELLS, powershell_script),
    "cmd": cmd_script,
    "eval": eval_script,
    "iex": invoke_expression_script,
    "invoke-expression": invoke_expression_script,
}


# ---------------------------------------------------------------- the scripts a command runs


def scripts_run(argv: list[str], depth: int = 0) -> list[str]:
    name = PYTHON_VERSION.sub("python", program(argv[0]) if argv else "")
    if not name or depth > MAX_DEPTH:
        return []
    if name in INTERPRETERS:
        return interpreter_script(name, argv[1:])
    if name in RUNNERS:
        return scripts_run(after_runner(name, argv[1:]), depth + 1)
    if name in SCRIPT_FINDERS:
        return SCRIPT_FINDERS[name](argv[1:])
    return [argv[0]] if is_script_path(argv[0]) else []


def interpreter_script(name: str, args: list[str]) -> list[str]:
    values, stops = INTERPRETERS[name]
    i = 0
    while i < len(args) and args[i].startswith("-") and args[i] != "-":
        a = args[i]
        if a in stops:
            return []
        if a == "-m" and name in PYTHONS:
            return pytest_files(args[i + 2:]) if args[i + 1:i + 2] == ["pytest"] else []
        if a == "--":
            i += 1
            break
        i += 2 if a in values else 1
    return script_operand(name, args[i:])


def script_operand(name: str, rest: list[str]) -> list[str]:
    """The script among an interpreter's operands: the first one, or the one after its verb (`bun run x.ts`)."""
    verb = SCRIPT_VERBS.get(name)
    if verb and rest[:1] == [verb]:
        return interpreter_script(name, rest[1:])
    if not rest or rest[0] == "-" or (name in COMMANDS_TOO and not looks_like_file(rest[0])):
        return []  # stdin; or `bun install`, `bun run build`, `deno task x`: a command or a package script
    return [rest[0]]


def fish_file(args: list[str]) -> list[str]:
    given = fish_options(args)
    if given is None:
        return interpreter_script("bash", args)
    _, commands, operands = given
    return [] if commands else operands[:1]  # after a -c, the words left are its arguments


def powershell_file(args: list[str]) -> list[str]:
    for i, a in enumerate(args):
        if is_ps_param(a, "-file") and i + 1 < len(args):
            return [args[i + 1]]
        if a.lower().endswith(".ps1") and not a.startswith("-"):
            return [a]
    return []


def after_runner(name: str, args: list[str]) -> list[str]:
    """The command an npx, uv run, poetry run or pnpm exec runs."""
    rest = after_options(args, RUNNERS[name])
    if name not in ("npx", "bunx", "pnpx") and rest[:1] and rest[0] in RUNNER_VERBS:
        rest = after_options(rest[1:], RUNNERS[name])
    return rest


def pytest_files(args: list[str]) -> list[str]:
    return [a.split("::")[0] for a in args if a.split("::")[0].lower().endswith(".py")]


# program: finds the script files among its arguments, for a program that INTERPRETERS' two lists can't describe
SCRIPT_FINDERS: dict[str, Callable[[list[str]], list[str]]] = {
    **dict.fromkeys(POWERSHELLS, powershell_file),
    "fish": fish_file,
    "pytest": pytest_files,
}


def is_script_path(word: str) -> bool:
    w = word.lower()
    return w.endswith(SCRIPT_EXT) or w.startswith(("./", ".\\"))


def looks_like_file(word: str) -> bool:
    """A script's extension, or a folder in front: `tools/build` is a file, `build` may be a package script."""
    return is_script_path(word) or "/" in word or "\\" in word
