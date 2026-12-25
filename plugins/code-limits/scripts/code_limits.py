#!/usr/bin/env python
"""code_limits.py: no god files, no god functions (roadmap K4, 2026-12-12).

    python code_limits.py                 check every tracked file the rules cover; exit 1 if one is over a limit
    python code_limits.py a.py b/c.py     check only these files (paths from the repo root, or absolute)
    python code_limits.py --record        write the baseline: everything over a limit today, at today's size
    python code_limits.py --shrink        lower the baseline to today's sizes and drop what is now within the limits
    python code_limits.py --report        the 15 largest values of each measure, recorded or not
    --root <dir>                          the repo (default: the git repo of the current folder)

What it measures, in each file the rules cover:
- **file_lines:** lines in the file. Any language.
- For Python files, in each function and method (nested ones too, each on its own):
  - **function_lines:** from the `def` line to the function's last line.
  - **complexity:** 1, plus one for each `if`, `elif`, loop, `except`, conditional expression, extra `and`/`or`
    operand, comprehension `for` and `if`, and `match` case (McCabe's count). A nested function counts on its own.
  - **nesting:** the deepest stack of `if`/loop/`with`/`try`/`match` blocks. An `elif` is no deeper than its `if`.

The rules, `<repo>/.claude/code-limits.json`:

    {"files": ["**/*.py"], "exclude": ["vendor/**"],
     "limits": {"file_lines": 500, "function_lines": 80, "complexity": 12, "nesting": 4}}

The baseline, `<repo>/.claude/code-limits-baseline.json`, is written by this script, never by hand. It holds what was
already over a limit when the check started, at the size it had then. An item there may stay at that size or shrink,
never grow; anything new must meet the limits. Keys: `path` for a file, `path::Class.method` for a function (a
second function with the same name in the file gets `#2`).

So a renamed or moved function over a limit is new to the baseline and fails: bring it under the limit. The baseline
only shrinks: `--shrink` after a clean-up, and never `--record` again to make a check pass.

Exit codes: 0 within the limits, 1 something over them, 2 the rules or the baseline can't be used.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
import warnings
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict

RULES = ".claude/code-limits.json"
BASELINE = ".claude/code-limits-baseline.json"
MEASURES = ("file_lines", "function_lines", "complexity", "nesting")
UNITS = {"file_lines": "lines", "function_lines": "lines", "complexity": "branches", "nesting": "levels deep"}
DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)
BLOCKS_LOOP = (ast.For, ast.AsyncFor, ast.While)
BLOCKS_WITH = (ast.With, ast.AsyncWith)


class LimitsError(Exception):
    pass


@dataclass
class Rules:
    """The rules file, as far as load_rules has looked at it."""
    files: list[object]  # as written: `covered` looks at an entry when it holds a file against it
    exclude: object  # as written, and an empty list when left out: `covered` looks at it once a file matches `files`
    limits: dict[str, int]  # one for each measure


class BaselineFile(TypedDict):
    """The baseline as save_baseline writes it: a note, and for each measure the size of every item in it."""
    _about: str
    file_lines: dict[str, int]
    function_lines: dict[str, int]
    complexity: dict[str, int]
    nesting: dict[str, int]


# ---------------------------------------------------------------- globs and files


def glob_regex(glob: str) -> re.Pattern[str]:
    out: list[str] = []
    i = 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif glob.startswith("**", i):
            out.append(".*")
            i += 2
        elif glob[i] == "*":
            out.append("[^/]*")
            i += 1
        elif glob[i] == "?":
            out.append("[^/]")
            i += 1
        elif glob[i] == "{" and "}" in glob[i:]:
            end = glob.index("}", i)
            out.append("(?:" + "|".join(re.escape(p) for p in glob[i + 1:end].split(",")) + ")")
            i = end + 1
        else:
            out.append(re.escape(glob[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


# `files` and `exclude` as their use needs them. A value of another type raises the error that Python itself raises for
# that use, and only when a file gets as far as that value.


def as_glob(entry: object) -> str:
    if isinstance(entry, str):
        return entry
    if not isinstance(entry, (list, dict)):
        raise TypeError(f"object of type '{type(entry).__name__}' has no len()")
    if entry:
        raise AttributeError(f"'{type(entry).__name__}' object has no attribute 'startswith'")
    return ""  # an empty list or object matches no file, as an empty text does


def as_entries(value: object) -> Iterable[object]:
    """What a loop over the value gives: a text gives its letters, an object its keys."""
    if isinstance(value, Iterable):
        return value
    raise TypeError(f"'{type(value).__name__}' object is not iterable")


def covered(rel: str, rules: Rules) -> bool:
    return (any(glob_regex(as_glob(g)).match(rel) for g in rules.files)
            and not any(glob_regex(as_glob(g)).match(rel) for g in as_entries(rules.exclude)))


def git_root(start: Path) -> Path:
    p = subprocess.run(["git", "-C", str(start), "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                       encoding="utf-8")
    if p.returncode != 0:
        raise LimitsError(f"{start} is not inside a git repo; pass --root")
    return Path(p.stdout.strip()).resolve()


def tracked(root: Path) -> list[str]:
    p = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, text=True, encoding="utf-8",
                       check=True)
    return [f for f in p.stdout.split("\0") if f]


def relative(root: Path, raw: str) -> str | None:
    p = Path(raw)
    p = p if p.is_absolute() else root / p
    try:
        return p.resolve().relative_to(root).as_posix()
    except ValueError:
        return None  # outside the repo


def load_rules(root: Path) -> Rules:
    f = root / RULES
    if not f.is_file():
        raise LimitsError(f"no rules file at {RULES}")
    try:
        rules: object = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise LimitsError(f"{RULES} can't be read: {e}") from e
    if not isinstance(rules, dict) or not isinstance(files := rules.get("files"), list):
        raise LimitsError(f'{RULES} needs a "files" list')
    limits = rules.get("limits")
    if not isinstance(limits, dict) or any(not isinstance(limits.get(m), int) for m in MEASURES):
        raise LimitsError(f'{RULES} needs "limits" with a whole number for each of: {", ".join(MEASURES)}')
    return Rules(files, rules.get("exclude", []), {m: limits[m] for m in MEASURES})


def load_baseline(root: Path) -> dict[str, dict[str, int]]:
    f = root / BASELINE
    if not f.is_file():
        return {m: {} for m in MEASURES}
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise LimitsError(f"{BASELINE} can't be read: {e}") from e
    return {m: {str(k): int(v) for k, v in (data.get(m) or {}).items()} for m in MEASURES}


def save_baseline(root: Path, baseline: dict[str, dict[str, int]]) -> None:
    # The note names no script file: in another repo, the file-placement check would call the name a dead pointer.
    by_key = {m: dict(sorted(baseline[m].items())) for m in MEASURES}
    data: BaselineFile = {
        "_about": "Written by claude-toolkit's code-limits plugin, never by hand: what was over a limit when the check "
                  "started, at that size. It may only shrink.",
        "file_lines": by_key["file_lines"], "function_lines": by_key["function_lines"],
        "complexity": by_key["complexity"], "nesting": by_key["nesting"]}
    (root / BASELINE).write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")


# ---------------------------------------------------------------- measuring


def own_nodes(fn: ast.AST) -> Iterator[ast.AST]:
    """Every node inside the function except what belongs to a nested function or class."""
    stack = list(ast.iter_child_nodes(fn))
    while stack:
        node = stack.pop()
        if isinstance(node, (*DEFS, ast.ClassDef)):
            continue
        yield node
        stack.extend(ast.iter_child_nodes(node))


def complexity(fn: ast.AST) -> int:
    count = 1
    for node in own_nodes(fn):
        if isinstance(node, (ast.If, *BLOCKS_LOOP, ast.IfExp, ast.ExceptHandler, ast.match_case)):
            count += 1
        elif isinstance(node, ast.BoolOp):
            count += len(node.values) - 1
        elif isinstance(node, ast.comprehension):
            count += 1 + len(node.ifs)
    return count


def child_blocks(st: ast.stmt) -> list[list[ast.stmt]]:
    """The blocks one level deeper than this statement. An elif or a case is no deeper than its if or match."""
    if isinstance(st, ast.If):
        blocks = [st.body]
        orelse = st.orelse
        while len(orelse) == 1 and isinstance(orelse[0], ast.If):
            blocks.append(orelse[0].body)
            orelse = orelse[0].orelse
        return [*blocks, orelse]
    if isinstance(st, BLOCKS_LOOP):
        return [st.body, st.orelse]
    if isinstance(st, BLOCKS_WITH):
        return [st.body]
    if isinstance(st, (ast.Try, ast.TryStar)):
        return [st.body, *[h.body for h in st.handlers], st.orelse, st.finalbody]
    if isinstance(st, ast.Match):
        return [c.body for c in st.cases]
    return []


def nesting(body: list[ast.stmt], depth: int = 0) -> int:
    deepest = depth
    for st in body:
        for block in child_blocks(st):
            if block:
                deepest = max(deepest, nesting(block, depth + 1))
    return deepest


def functions(tree: ast.Module) -> list[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef]]:
    found: list[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef]] = []
    seen: dict[str, int] = {}

    def visit(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, DEFS):
                name = prefix + child.name
                seen[name] = seen.get(name, 0) + 1
                found.append((name if seen[name] == 1 else f"{name}#{seen[name]}", child))
                visit(child, name + ".")
            elif isinstance(child, ast.ClassDef):
                visit(child, prefix + child.name + ".")
            else:
                visit(child, prefix)

    visit(tree, "")
    return found


def measure(root: Path, rel: str) -> tuple[dict[str, dict[str, int]], str | None]:
    """{measure: {key: value}} for one file, and a warning if its Python couldn't be read."""
    text = (root / rel).read_text(encoding="utf-8", errors="replace")
    values: dict[str, dict[str, int]] = {m: {} for m in MEASURES}
    values["file_lines"][rel] = len(text.splitlines())
    if not rel.endswith(".py"):
        return values, None
    try:
        with warnings.catch_warnings():  # an odd escape in a string is the linter's business, not this check's
            warnings.simplefilter("ignore")
            tree = ast.parse(text, filename=rel)
    except (SyntaxError, ValueError) as e:
        return values, f"{rel}: its functions weren't measured, Python can't parse it ({e})"
    for name, fn in functions(tree):
        key = f"{rel}::{name}"
        values["function_lines"][key] = (fn.end_lineno or fn.lineno) - fn.lineno + 1
        values["complexity"][key] = complexity(fn)
        values["nesting"][key] = nesting(fn.body)
    return values, None


def measure_all(root: Path, rels: list[str]) -> tuple[dict[str, dict[str, int]], list[str]]:
    values: dict[str, dict[str, int]] = {m: {} for m in MEASURES}
    warnings: list[str] = []
    for rel in rels:
        if not (root / rel).is_file():
            continue
        one, warning = measure(root, rel)
        for m in MEASURES:
            values[m].update(one[m])
        if warning:
            warnings.append(warning)
    return values, warnings


# ---------------------------------------------------------------- the check


@dataclass
class Over:
    measure: str
    key: str
    value: int
    limit: int
    recorded: int | None

    def __str__(self) -> str:
        unit = UNITS[self.measure]
        what = "" if self.measure in ("file_lines", "function_lines") else f"{self.measure} "
        line = f"{self.key}: {what}{self.value} {unit} (limit {self.limit}"
        if self.recorded is not None:
            line += f"; recorded at {self.recorded}, and it may not grow"
        return line + ")"


def over_limits(values: dict[str, dict[str, int]], limits: dict[str, int],
                baseline: dict[str, dict[str, int]]) -> list[Over]:
    found: list[Over] = []
    for m in MEASURES:
        for key, value in sorted(values[m].items()):
            recorded = baseline[m].get(key)
            if value > limits[m] and (recorded is None or value > recorded):
                found.append(Over(m, key, value, limits[m], recorded))
    return found


def files_to_check(root: Path, rules: Rules, given: list[str]) -> list[str]:
    if not given:
        return [f for f in tracked(root) if covered(f, rules)]
    rels = [relative(root, g) for g in given]
    return [r for r in rels if r is not None and covered(r, rules)]


def check(root: Path, given: list[str]) -> int:
    rules = load_rules(root)
    baseline = load_baseline(root)
    values, warnings = measure_all(root, files_to_check(root, rules, given))
    for w in warnings:
        print(f"code limits: {w}", file=sys.stderr)
    found = over_limits(values, rules.limits, baseline)
    if not found:
        return 0
    print(f"CODE LIMITS: {len(found)} over the limits (rules: {RULES}):")
    for o in found:
        print(f"  - {o}")
    print("Split the function or the file so each part does one thing, and move shared pieces where they belong. "
          f"Never raise a limit or add to {BASELINE} to pass: the baseline only shrinks.")
    return 1


def record(root: Path, force: bool) -> int:
    rules = load_rules(root)
    if (root / BASELINE).is_file() and not force:
        raise LimitsError(f"{BASELINE} exists already. It only shrinks: use --shrink after a clean-up")
    values, warnings = measure_all(root, files_to_check(root, rules, []))
    for w in warnings:
        print(f"code limits: {w}", file=sys.stderr)
    empty: dict[str, dict[str, int]] = {m: {} for m in MEASURES}
    baseline = {m: {} for m in MEASURES}
    for o in over_limits(values, rules.limits, empty):
        baseline[o.measure][o.key] = o.value
    save_baseline(root, baseline)
    print(f"code limits: recorded {sum(len(v) for v in baseline.values())} item(s) over the limits in {BASELINE}: "
          + ", ".join(f"{len(baseline[m])} {m}" for m in MEASURES))
    return 0


def shrink(root: Path) -> int:
    rules = load_rules(root)
    baseline = load_baseline(root)
    values, _ = measure_all(root, files_to_check(root, rules, []))
    dropped = lowered = 0
    for m in MEASURES:
        for key, recorded in list(baseline[m].items()):
            now = values[m].get(key)
            if now is None or now <= rules.limits[m]:
                del baseline[m][key]
                dropped += 1
            elif now < recorded:
                baseline[m][key] = now
                lowered += 1
    save_baseline(root, baseline)
    print(f"code limits: {dropped} item(s) dropped (gone, or within the limits now), {lowered} lowered to today's size")
    return 0


def report(root: Path) -> int:
    rules = load_rules(root)
    baseline = load_baseline(root)
    values, _ = measure_all(root, files_to_check(root, rules, []))
    for m in MEASURES:
        print(f"{m} (limit {rules.limits[m]}, {len(baseline[m])} recorded):")
        for key, value in sorted(values[m].items(), key=lambda kv: -kv[1])[:15]:
            mark = " (recorded)" if key in baseline[m] else ""
            print(f"  {value:6}  {key}{mark}")
    return 0


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):  # a file name the console can't encode must not crash the check
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="No god files, no god functions: limits with a baseline that only "
                                 "shrinks.")
    ap.add_argument("files", nargs="*", help="check only these files")
    ap.add_argument("--root", help="the repo (default: the git repo of the current folder)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--record", action="store_true", help="write the baseline (once, when the check starts)")
    mode.add_argument("--shrink", action="store_true", help="lower the baseline to today's sizes")
    mode.add_argument("--report", action="store_true", help="the largest values of each measure")
    ap.add_argument("--force", action="store_true", help="with --record: replace an existing baseline")
    args = ap.parse_args(argv[1:])
    try:
        root = Path(args.root).resolve() if args.root else git_root(Path.cwd())
        if args.record:
            return record(root, args.force)
        if args.shrink:
            return shrink(root)
        if args.report:
            return report(root)
        return check(root, args.files)
    except LimitsError as e:
        print(f"CODE LIMITS: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
