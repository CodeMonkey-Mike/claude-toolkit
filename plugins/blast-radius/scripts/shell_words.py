"""shell_words.py: reads a shell command the way the shell runs it, for blast_radius.py (roadmap K3, 2026-12-12).

    parse(text, ps) -> every simple command in the text, each a Simple: its words with the quotes taken off, the
                       files its redirections write and read, the text a heredoc or here-string gives it on stdin,
                       and whether it was read as PowerShell

`ps` picks PowerShell's rules (the PowerShell tool), else bash's (the Bash tool, Git Bash on Windows):
- **bash:** `'...'`, `"..."`, `$'...'`; `\\` escapes the next character, except before a letter, digit, `.` or `_`,
  where it stays, so an unquoted Windows path such as `d:\\x` keeps its backslash. Split on `&&`, `||`, `;`, `|`, `&`,
  `(`, `)` and newlines. `#` at the start of a word begins a comment. A heredoc's body is the stdin of the command
  that owns it: data, unless that command is a shell (shell_calls.py looks inside those).
- **PowerShell:** `'...'` (`''` is a quote), `"..."` (`""` is a quote), here-strings `@'...'@` and `@"..."@`; the
  backtick escapes and `\\` is a plain path separator. `{`, `}` split too, so a script block's commands are read.
  A block comment, `<# ... #>`, is skipped like a `#` comment, and the command after it on the line is read.
  An assignment in front of a command is dropped (`$r = git push -f` runs `git push -f`; `[string]$r =`,
  `$env:X +=`, `$a.b =`, `$a[0] =` and `$a, $b =` too), unless the value is quoted: `$m = 'git push -f'` is text.
- **Both:** a line continuation (bash's `\\`, PowerShell's backtick, then a newline or `\\r\\n`) is blank space, so
  `cd x && \\` on one line and `git push -f` on the next is one command after another, and `git \\` then `push -f`
  is one command.

Commands inside `$(...)` and backticks (and inside an unquoted heredoc's body, where bash runs them too) are read as
commands of their own; the word that holds one keeps its text, `$(...)` and all. Variables are never expanded.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable


@dataclass
class Simple:
    """One simple command, as the shell runs it. `argv` is filled in by shell_calls.py."""
    words: list[str] = field(default_factory=lambda: [])
    writes: list[str] = field(default_factory=lambda: [])  # files a redirection writes: > >> &> >|
    reads: list[str] = field(default_factory=lambda: [])  # files a redirection reads: <
    stdin: str | None = None  # the body of a heredoc or here-string
    argv: list[str] = field(default_factory=lambda: [])
    ps: bool = False  # read by PowerShell's rules


BASH_BREAK = frozenset(" \t\r\n;&|<>()")
PS_BREAK = frozenset(" \t\r\n;&|<>(){}")
BASH_KEEP_BACKSLASH = re.compile(r"[A-Za-z0-9._]")  # `\` before these stays: an unquoted Windows path
BASH_REDIRECT = re.compile(r"\d*(?:<<<|<<-|<<|<>|<&|>>|>&|>\||&>>|&>|<|>)")
PS_REDIRECT = re.compile(r"[\d*]?(?:>>|>)(?:&\d)?")
BASH_SEPARATOR = re.compile(r"&&|\|\||;;|\|&|[;|&()\n]")
PS_SEPARATOR = re.compile(r"&&|\|\||[;|&(){}<\n]")
WRITE_OPS = frozenset({">", ">>", ">|", "&>", "&>>", ">&", "<>"})
READ_OPS = frozenset({"<", "<&", "<>"})
HERESTRING_START = re.compile(r"@(['\"])[ \t]*\r?\n")
# blank space between words: spaces, tabs, a `\r`, and line continuations (`\` or, in PowerShell, a backtick, then a
# newline, `\r\n` too)
BASH_BLANKS = re.compile(r"(?:[ \t\r]|\\\r?\n)*")
PS_BLANKS = re.compile(r"(?:[ \t\r]|`\r?\n)*")
# what a PowerShell assignment assigns to: `$r`, `[string]$r`, `$env:X`, `${a b}`, `$a.b`, `$a[0]`, `$h['k'].v`
PS_TARGET = r"(?:\[[^=$]*?\])*\$(?:\{[^}]*\}|[\w:]+)(?:\.\w+|\[[^\]=]*\])*"
# the start of a PowerShell assignment, its words joined: `$r=`, `$env:X+=`, `$a.b=`, `$a[0]=`, `$a,$b=`
PS_ASSIGNMENT = re.compile(rf"{PS_TARGET}(?:,{PS_TARGET})*(?:[-+*/%]|\?\?)?=")
Handler = Callable[[list[str]], None]


def parse(text: str, ps: bool = False) -> list[Simple]:
    """Every simple command in `text`, those inside `$(...)`, backticks and unquoted heredocs included."""
    reader = Reader(text, ps)
    reader.run()
    return reader.found


class Reader:
    def __init__(self, text: str, ps: bool) -> None:
        self.s = text
        self.i = 0
        self.ps = ps
        self.found: list[Simple] = []
        self.pending: list[tuple[Simple, str, bool, bool]] = []  # heredocs waiting for the next newline
        self.quoted = False  # the last word had a quote or an escape in it (a heredoc's delimiter)
        self.handlers: dict[str, Handler]  # what a character starts, outside quotes and inside "..."
        self.dq_handlers: dict[str, Handler]
        if ps:
            self.handlers = {"`": self.ps_escape, "'": self.ps_squote, '"': self.dquote_word, "$": self.dollar,
                             "@": self.herestring}
            self.dq_handlers = {"`": self.ps_escape, "$": self.dollar}
        else:
            self.handlers = {"\\": self.escape, "'": self.squote, '"': self.dquote_word, "$": self.dollar,
                             "`": self.backtick}
            self.dq_handlers = {"`": self.backtick, "$": self.dollar}

    # ---------------------------------------------------------------- commands

    def run(self, stop: str = "") -> None:
        """Reads simple commands to the end of the text, or past an unmatched `stop` (the `)` of a `$(`)."""
        cmd = Simple()
        depth = 0
        while self.i < len(self.s):
            c = self.s[self.i]
            if stop and c == stop and depth == 0:
                self.i += 1
                break
            if self.skip_blanks() or self.skip_comment():
                pass
            elif self.redirect(cmd):
                pass
            elif op := self.separator():
                depth = max(0, depth + (op == "(") - (op == ")"))
                cmd = self.finish(cmd)
                if op == "\n":
                    self.read_heredocs()
            else:
                self.add_word(cmd)
        self.finish(cmd)

    def add_word(self, cmd: Simple) -> None:
        """Reads the next word into `cmd`. In PowerShell, `$r = git push` runs `git push`: the `$r =` in front is
        dropped when the word after it isn't quoted. A quoted one (`$m = 'git push'`) is a value, not a command."""
        word = self.word()
        if self.ps and not self.quoted:
            before = "".join(cmd.words)
            m = PS_ASSIGNMENT.match(before + word)
            cut = m.end() - len(before) if m else -1  # where in this word the assignment ends
            if 0 <= cut < len(word):
                cmd.words = []
                word = word[cut:]
        cmd.words.append(word)

    def finish(self, cmd: Simple) -> Simple:
        if cmd.words or cmd.writes or cmd.reads:
            cmd.ps = self.ps
            self.found.append(cmd)
        return Simple()

    def skip_comment(self) -> bool:
        """Steps over a comment where a word would start: `#` to the end of the line, or PowerShell's block comment
        `<# ... #>`, which may end on the same line; True when there was one."""
        if self.ps and self.s.startswith("<#", self.i):
            end = self.s.find("#>", self.i + 2)
            self.i = len(self.s) if end < 0 else end + 2
            return True
        if self.s[self.i] != "#":
            return False
        end = self.s.find("\n", self.i)
        self.i = len(self.s) if end < 0 else end
        return True

    def separator(self) -> str:
        m = (PS_SEPARATOR if self.ps else BASH_SEPARATOR).match(self.s, self.i)
        if not m:
            return ""
        self.i = m.end()
        return m.group()

    def skip_blanks(self) -> bool:
        """Steps over spaces, tabs, a `\\r` and line continuations, which are all blank space between words; True when
        there were any."""
        m = (PS_BLANKS if self.ps else BASH_BLANKS).match(self.s, self.i)
        if not m or m.end() == self.i:
            return False
        self.i = m.end()
        return True

    # ---------------------------------------------------------------- redirections and heredocs

    def redirect(self, cmd: Simple) -> bool:
        if not self.ps and self.s.startswith(("<(", ">("), self.i):
            return False  # a process substitution: a word
        m = (PS_REDIRECT if self.ps else BASH_REDIRECT).match(self.s, self.i)
        if not m:
            return False
        self.i = m.end()
        op = m.group().lstrip("0123456789*")
        if op in ("<<", "<<-"):
            self.heredoc(cmd, strip_tabs=op == "<<-")
        elif "&" not in op[1:] or not self.ps:
            self.redirect_target(cmd, op)
        return True

    def redirect_target(self, cmd: Simple, op: str) -> None:
        self.skip_blanks()
        if self.i >= len(self.s) or self.s[self.i] in "\r\n":
            return
        target = self.word()
        if op == "<<<":
            cmd.stdin = target
            return
        if op.endswith("&") and (target.isdigit() or target == "-"):
            return  # 2>&1: a copy of a stream, not a file
        if op in WRITE_OPS:
            cmd.writes.append(target)
        if op in READ_OPS:
            cmd.reads.append(target)

    def heredoc(self, cmd: Simple, strip_tabs: bool) -> None:
        self.skip_blanks()
        if self.i >= len(self.s):
            return  # an unfinished `<<` ends the text: bash has run the lines before it
        delim = self.word()
        self.pending.append((cmd, delim, strip_tabs, self.quoted))

    def read_heredocs(self) -> None:
        for cmd, delim, strip_tabs, quoted in self.pending:
            lines: list[str] = []
            while self.i < len(self.s):
                end = self.s.find("\n", self.i)
                end = len(self.s) if end < 0 else end
                line = self.s[self.i:end].rstrip("\r")
                self.i = end + 1
                if (line.lstrip("\t") if strip_tabs else line) == delim:
                    break
                lines.append(line)
            cmd.stdin = "\n".join(lines)
            if not quoted:
                self.expand(cmd.stdin)  # bash runs $(...) and backticks in an unquoted heredoc
        self.pending = []

    def expand(self, text: str) -> None:
        """Reads `text` as the inside of a double-quoted string, for the commands in its substitutions."""
        sub = Reader(text, self.ps)
        sub.dquote([], term="")
        self.found += sub.found

    # ---------------------------------------------------------------- words

    def word(self) -> str:
        out: list[str] = []
        self.quoted = False
        start = self.i
        if not self.ps and self.s.startswith(("<(", ">("), self.i):
            self.i += 2
            self.substitution(out, start)
        breaks = PS_BREAK if self.ps else BASH_BREAK
        while self.i < len(self.s) and self.s[self.i] not in breaks:
            self.part(out)
        if self.i == start:  # never stall on a character nothing else takes
            out.append(self.s[self.i])
            self.i += 1
        return "".join(out)

    def part(self, out: list[str]) -> None:
        c = self.s[self.i]
        handler = self.handlers.get(c)
        if handler is None:
            out.append(c)
            self.i += 1
        else:
            handler(out)

    def escape(self, out: list[str]) -> None:
        nxt = self.s[self.i + 1:self.i + 2]
        self.quoted = True
        if self.s.startswith(("\\\n", "\\\r\n"), self.i):
            self.i += 2 + (nxt == "\r")  # a line continuation
        elif nxt and not BASH_KEEP_BACKSLASH.match(nxt):
            out.append(nxt)
            self.i += 2
        else:
            out.append("\\")
            self.i += 1

    def ps_escape(self, out: list[str]) -> None:
        nxt = self.s[self.i + 1:self.i + 2]
        self.quoted = True
        if self.s.startswith("`\r\n", self.i):
            self.i += 3  # a line continuation
            return
        out.append({"n": "\n", "t": "\t", "\n": ""}.get(nxt, nxt))
        self.i += 2

    def squote(self, out: list[str]) -> None:
        end = self.s.find("'", self.i + 1)
        end = len(self.s) if end < 0 else end
        out.append(self.s[self.i + 1:end])
        self.i = end + 1
        self.quoted = True

    def ps_squote(self, out: list[str]) -> None:
        self.i += 1
        self.quoted = True
        while self.i < len(self.s):
            if self.s[self.i] != "'":
                out.append(self.s[self.i])
                self.i += 1
            elif self.s.startswith("''", self.i):
                out.append("'")
                self.i += 2
            else:
                self.i += 1
                return

    def ansi_quote(self, out: list[str]) -> None:
        """bash's $'...': a backslash escapes, the rest is literal."""
        self.i += 2
        while self.i < len(self.s) and self.s[self.i] != "'":
            if self.s[self.i] == "\\" and self.i + 1 < len(self.s):
                out.append({"n": "\n", "t": "\t"}.get(self.s[self.i + 1], self.s[self.i + 1]))
                self.i += 2
            else:
                out.append(self.s[self.i])
                self.i += 1
        self.i += 1

    def dquote_word(self, out: list[str]) -> None:
        self.quoted = True
        self.i += 1
        self.dquote(out, term='"')

    def dquote(self, out: list[str], term: str) -> None:
        """The inside of a double-quoted string, up to `term` (or the end, when `term` is empty)."""
        while self.i < len(self.s):
            c = self.s[self.i]
            if self.ps and self.s.startswith('""', self.i):
                out.append('"')  # PowerShell's "" inside "...": one quote
                self.i += 2
            elif term and c == term:
                self.i += 1
                return
            elif c == "\\" and not self.ps and self.s[self.i + 1:self.i + 2] in ("$", "`", '"', "\\", "\n"):
                out.append(self.s[self.i + 1].strip("\n"))
                self.i += 2
            elif c in self.dq_handlers:
                self.dq_handlers[c](out)
            else:
                out.append(c)
                self.i += 1

    def dollar(self, out: list[str]) -> None:
        start = self.i
        if self.s.startswith("$((", self.i) and not self.ps:
            self.i = self.closing(self.i + 1, "(", ")")  # arithmetic: no commands in it
            out.append(self.s[start:self.i])
        elif self.s.startswith("$(", self.i):
            self.i += 2
            self.substitution(out, start)
        elif self.s.startswith("${", self.i):
            self.i = self.closing(self.i + 1, "{", "}")
            out.append(self.s[start:self.i])
        elif self.s.startswith("$'", self.i) and not self.ps:
            self.ansi_quote(out)
        else:
            out.append("$")
            self.i += 1

    def substitution(self, out: list[str], start: int) -> None:
        """`self.i` is just past the `(` of a `$(`, `<(` or `>(`: reads the commands inside, up to its `)`."""
        self.run(stop=")")
        out.append(self.s[start:self.i])

    def closing(self, i: int, open_: str, close: str) -> int:
        """The index just past the `close` that matches the `open_` at `i`."""
        depth = 0
        while i < len(self.s):
            depth += (self.s[i] == open_) - (self.s[i] == close)
            i += 1
            if depth == 0:
                break
        return i

    def backtick(self, out: list[str]) -> None:
        start = self.i
        self.i += 1
        inner: list[str] = []
        while self.i < len(self.s) and self.s[self.i] != "`":
            if self.s[self.i] == "\\" and self.s[self.i + 1:self.i + 2] in ("`", "\\", "$"):
                self.i += 1
            inner.append(self.s[self.i:self.i + 1])
            self.i += 1
        self.i += 1
        self.found += parse("".join(inner), ps=False)
        out.append(self.s[start:self.i])

    def herestring(self, out: list[str]) -> None:
        """PowerShell's @'...'@ and @"..."@: from the line after the opening to a line that starts with the close."""
        m = HERESTRING_START.match(self.s, self.i)
        if out or not m:
            out.append("@")
            self.i += 1
            return
        quote = m.group(1)
        close = self.s.find("\n" + quote + "@", m.end() - 1)
        end = len(self.s) if close < 0 else close
        body = self.s[m.end():end].rstrip("\r")
        self.i = end + 3 if close >= 0 else end
        self.quoted = True
        out.append(body)
        if quote == '"':
            self.expand(body)
