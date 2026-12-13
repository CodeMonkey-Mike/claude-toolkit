"""ps_binding.py: the paths a PowerShell file cmdlet is given, bound as PowerShell binds them, for path_match.py
(roadmap K3, 2026-12-12).

    bind(name, args) -> (how, paths, destination) for path_match.split_operands(), or None when `name` is none of
                        Set-Content, Add-Content, Out-File, Tee-Object, Remove-Item, Move-Item, Copy-Item, New-Item
                        and their aliases (sc, ac, tee, rm, del, mv, cp, ni, mkdir, md ...). Only for a command read
                        as PowerShell: in bash `rm`, `cp`, `mkdir` and `tee` are Unix programs, and their flags are
                        flags (`cp -p`, `mkdir -p`, `tee -a`)

How PowerShell binds:
- Named parameters first, in any case: `-Path x`, `-Path:x`, `-Path: x`, and a start of the name that fits only one
  kind of parameter (`-Lit`, `-Dest`; `-Pa` is -Path for Remove-Item, but for Set-Content it also fits -PassThru, and
  PowerShell refuses it). A parameter the cmdlet doesn't have, or a start that fits two kinds, takes no value.
- The words left fill the positional parameters in order: -Path, then -Value (Set-Content, Add-Content), -Encoding
  (Out-File) or -Destination (Move-Item, Copy-Item). One already named is skipped, so with -Path or -LiteralPath
  named, `Set-Content 'y' -Path D:\\x` gives `y` to -Value. A word left over (PowerShell refuses the call) is dropped.
- A path parameter takes a comma list (`a,b`, `a, b`, `a , b`): each path in it counts. The quotes are gone by then,
  so a quoted name with a comma in it (`'a,b.txt'`) is read as a list too.
- New-Item (mkdir and md wrap it) writes each -Path joined with -Name; -Name alone is in the call's folder. Move-Item
  and Copy-Item with no -Destination move or copy into the call's folder.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

PARAM = re.compile(r"-[A-Za-z_]")  # a parameter's name; `-5` and `-` are values


def params(**roles: str) -> dict[str, str]:
    """{each parameter's name or alias: its role}, PowerShell's common parameters included. A role is "path" (a path
    the cmdlet writes, removes, or moves or copies from), "dest" (where it moves or copies to), "name" (New-Item's
    -Name), "value" (any other value) or "switch" (no value)."""
    table = dict(COMMON)
    for role, names in roles.items():
        table.update(dict.fromkeys(names.split(), role))
    return table


COMMON: dict[str, str] = {
    **dict.fromkeys("verbose vb debug db whatif wi confirm cf".split(), "switch"),
    **dict.fromkeys(("erroraction ea warningaction wa informationaction infa errorvariable ev warningvariable wv "
                     "informationvariable iv outvariable ov outbuffer ob pipelinevariable pv progressaction "
                     "proga").split(), "value"),
}
LITERAL = "literalpath pspath lp"  # -LiteralPath and its aliases
CONTENT = params(path=f"path {LITERAL}", value="value filter include exclude credential encoding stream",
                 switch="passthru force nonewline asbytestream")
FILE_OUT = params(path=f"filepath path {LITERAL}", value="encoding width inputobject",  # Out-File: -Path is -FilePath
                  switch="append force noclobber nooverwrite nonewline")
TEE = params(path=f"filepath path {LITERAL}", value="inputobject variable encoding", switch="append")
REMOVE = params(path=f"path {LITERAL}", value="filter include exclude credential stream", switch="recurse force")
MOVE = params(path=f"path {LITERAL}", dest="destination", value="filter include exclude credential",
              switch="force passthru")
COPY = params(path=f"path {LITERAL}", dest="destination",
              value="filter include exclude credential fromsession tosession",
              switch="container force recurse passthru")
NEW = params(path="path", name="name", value="itemtype type value target credential", switch="force")


@dataclass(frozen=True)
class Cmdlet:
    how: str  # what it does to its paths, as path_match.py says it: "all", "remove", "move", "last"; "new"
    positions: tuple[str, ...]  # the roles its bare words fill, in order
    params: dict[str, str]


CMDLETS: dict[str, Cmdlet] = {
    "set-content": Cmdlet("all", ("path", "value"), CONTENT),
    "add-content": Cmdlet("all", ("path", "value"), CONTENT),
    "out-file": Cmdlet("all", ("path", "value"), FILE_OUT),
    "tee-object": Cmdlet("all", ("path",), TEE),
    "remove-item": Cmdlet("remove", ("path",), REMOVE),
    "move-item": Cmdlet("move", ("path", "dest"), MOVE),
    "copy-item": Cmdlet("last", ("path", "dest"), COPY),
    "new-item": Cmdlet("new", ("path",), NEW),
}
ALIASES: dict[str, str] = {
    "sc": "set-content", "ac": "add-content", "tee": "tee-object", "ri": "remove-item", "rm": "remove-item",
    "rmdir": "remove-item", "rd": "remove-item", "del": "remove-item", "erase": "remove-item", "mi": "move-item",
    "mv": "move-item", "move": "move-item", "cpi": "copy-item", "cp": "copy-item", "copy": "copy-item",
    "ni": "new-item", "mkdir": "new-item", "md": "new-item",
}


def bind(name: str, args: list[str]) -> tuple[str, list[str], str | None] | None:
    cmdlet = CMDLETS.get(ALIASES.get(name, name))
    if cmdlet is None:
        return None
    given = read_args(cmdlet, join_lists(args))
    paths = [p for v in given.get("path", []) for p in v.split(",") if p]
    if cmdlet.how == "new":
        names = given.get("name", [])
        if names:  # -Name alone: in the call's folder
            paths = [p.rstrip("/\\") + "/" + names[0] for p in paths] or names[:1]
        return "all", paths, None
    if cmdlet.how in ("move", "last"):
        return cmdlet.how, paths, given.get("dest", ["."])[0]  # no -Destination: into the call's folder
    return cmdlet.how, paths, None


def join_lists(args: list[str]) -> list[str]:
    """A comma list as one word: `a,` `b`, `a` `,b` and `a` `,` `b` are all `a,b`."""
    out: list[str] = []
    for a in args:
        if out and (out[-1].endswith(",") or a.startswith(",")):
            out[-1] += a
        else:
            out.append(a)
    return out


def read_args(cmdlet: Cmdlet, words: list[str]) -> dict[str, list[str]]:
    """{role: the values given to it}: the named parameters, then the bare words in the positions left."""
    given: dict[str, list[str]] = {}
    bare: list[str] = []
    i = 0
    while i < len(words):
        w = words[i]
        if w == "--":  # the rest are bare words, even one that starts with `-`
            bare += words[i + 1:]
            break
        if not PARAM.match(w):
            bare.append(w)
            i += 1
            continue
        param, colon, value = w[1:].partition(":")
        role = role_of(param.lower(), cmdlet.params)
        takes_next = not value if colon else role != "switch"  # `-Path: x` takes the next word too
        if takes_next and i + 1 < len(words):
            value = words[i + 1]
        given.setdefault(role, []).append(value)
        i += 2 if takes_next else 1
    free = [r for r in cmdlet.positions if r not in given]
    for role, word in zip(free, bare):
        given[role] = [word]
    return given


def role_of(param: str, table: dict[str, str]) -> str:
    """The role of a parameter named in full, or by a start that fits one role only; else "switch"."""
    if param in table:
        return table[param]
    roles = {role for name, role in table.items() if name.startswith(param)}
    return roles.pop() if len(roles) == 1 else "switch"
