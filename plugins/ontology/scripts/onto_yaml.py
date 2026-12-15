"""onto_yaml.py: read ontology.yaml with a strict YAML loader, for the ontology plugin (roadmap K23).

PyYAML follows YAML 1.1, which turns plain words into other things: the key `on` (in `certified: {on: ...}`) and the
names yes, No, on, off become booleans, and 12:30 becomes the number 750. It also keeps the last of two duplicate keys
without a word. StrictLoader reads only these plain values as something other than text:

- true / True / TRUE and false / False / FALSE: booleans (YAML 1.2's set);
- empty, ~ and null / Null / NULL: nothing;
- 2026-12-15 (and a full timestamp): a date. One that doesn't exist (2026-02-29, 2026-13-01, an hour 25) stays text,
  as does `!!timestamp soon`, so the file's checks call it not a date and name its term.

Everything else is text, numbers too: no field of ontology.yaml is a number. A key given twice in one mapping is
reported with its line numbers instead of being dropped. A merge key (`<<`) is plain text here, so the file's checks
call it an unknown field.

Whatever the file holds, reading it ends in data or in OntologyError, never a traceback. Each of these is one plain
sentence: a character YAML doesn't allow (a control character, even in a comment); an explicit !!int, !!float or !!bool
whose text isn't one; a \\u escape that is half of a UTF-16 pair; lists or mappings nested hundreds deep; and a mapping
or list that holds itself through an alias.
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml
from yaml.constructor import ConstructorError
from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode
from yaml.reader import ReaderError

SURROGATE = re.compile(r"[\ud800-\udfff]")


class OntologyError(Exception):
    """The file can't be used: each item of `problems` is one plain sentence."""

    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


class StrictLoader(yaml.SafeLoader):
    """SafeLoader with YAML 1.2's booleans and no numbers (the resolvers below)."""

    yaml_implicit_resolvers: dict[str | None, list[tuple[str, re.Pattern[str]]]] = {}


def line_of(node: Node) -> int:
    mark = node.start_mark
    return int(mark.line) + 1 if mark is not None else 0


def duplicate_keys(root: Node) -> list[str]:
    """Each key given twice in one mapping, anywhere in the document, with its lines."""
    found: list[tuple[int, str]] = []
    todo, seen = [root], set[int]()
    while todo:
        node = todo.pop()
        if id(node) in seen or isinstance(node, ScalarNode):
            continue
        seen.add(id(node))
        pairs: list[tuple[Node, Node]] = list(node.value) if isinstance(node, MappingNode) else []
        items: list[Node] = list(node.value) if isinstance(node, SequenceNode) else []
        first: dict[str, int] = {}
        for key, value in pairs:
            todo += [key, value]
            if isinstance(key, ScalarNode):
                name = str(key.value)
                if name in first:
                    found.append((line_of(key), f"line {line_of(key)}: the key '{name}' is given twice in one mapping "
                                                f"(first on line {first[name]}); YAML would keep only the last"))
                first.setdefault(name, line_of(key))
        todo += items
    return [text for _line, text in sorted(found)]


def children(node: Node) -> list[Node]:
    """A mapping's keys and values, a list's items; a scalar has none."""
    if isinstance(node, MappingNode):
        pairs: list[tuple[Node, Node]] = list(node.value)
        return [part for pair in pairs for part in pair]
    items: list[Node] = list(node.value) if isinstance(node, SequenceNode) else []
    return items


def holds_itself(root: Node) -> list[str]:
    """Each mapping or list that holds itself through an alias (`&a [*a]`): its content would never end. A walk with
    its own stack, so a deep file can't overflow Python's."""
    lines: set[int] = set()
    inside, done = set[int](), set[int]()
    todo: list[tuple[Node, bool]] = [(root, False)]
    while todo:
        node, leaving = todo.pop()
        if leaving:
            inside.discard(id(node))
            done.add(id(node))
        elif id(node) in inside:
            lines.add(line_of(node))
        elif id(node) not in done:
            inside.add(id(node))
            todo += [(node, True)] + [(child, False) for child in children(node)]
    return [f"line {line}: this mapping or list holds itself through an alias, so it would never end"
            for line in sorted(lines)]


def construct_date(loader: StrictLoader, node: ScalarNode) -> object:
    """A date (or a datetime), or its text when it is none: 2026-02-29, 2026-13-01, `!!timestamp soon`."""
    text = loader.construct_scalar(node)
    if loader.timestamp_regexp.match(text) is None:
        return text
    try:
        return loader.construct_yaml_timestamp(node)
    except ValueError:   # a month, day, hour or offset out of range
        return text


def construct_checked(loader: StrictLoader, node: ScalarNode) -> object:
    """An explicit !!int, !!float or !!bool (and true/false): its value, or a YAML error on its line when the text
    isn't one."""
    kind = node.tag.rsplit(":", 1)[-1]
    construct = {"int": loader.construct_yaml_int, "float": loader.construct_yaml_float,
                 "bool": loader.construct_yaml_bool}[kind]
    try:
        return construct(node)
    except (ValueError, IndexError, KeyError):   # PyYAML's own, on int("abc"), ""[0] and an unknown boolean word
        raise ConstructorError(None, None, f"'{loader.construct_scalar(node)}' can't be read as !!{kind}",
                               node.start_mark) from None


def construct_text(loader: StrictLoader, node: ScalarNode) -> str:
    """Text, with no lone half of a UTF-16 pair ("\\ud83d"): it can't be written as UTF-8, nor be part of an IRI."""
    text = loader.construct_scalar(node)
    half = SURROGATE.search(text)
    if half is not None:
        raise ConstructorError(None, None, f"U+{ord(half.group()):04X} is half of a UTF-16 pair, not a character: "
                                           "write the character itself", node.start_mark)
    return text


StrictLoader.add_constructor("tag:yaml.org,2002:timestamp", construct_date)
StrictLoader.add_constructor("tag:yaml.org,2002:str", construct_text)
StrictLoader.add_constructor("tag:yaml.org,2002:int", construct_checked)
StrictLoader.add_constructor("tag:yaml.org,2002:float", construct_checked)
StrictLoader.add_constructor("tag:yaml.org,2002:bool", construct_checked)
StrictLoader.add_implicit_resolver("tag:yaml.org,2002:bool", re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"),
                                   list("tTfF"))
StrictLoader.add_implicit_resolver("tag:yaml.org,2002:null", re.compile(r"^(?:~|null|Null|NULL|)$"),
                                   ["~", "n", "N", ""])
StrictLoader.add_implicit_resolver(
    "tag:yaml.org,2002:timestamp",
    re.compile(r"""^(?:[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]
                   |[0-9][0-9][0-9][0-9]-[0-9][0-9]?-[0-9][0-9]?
                    (?:[Tt]|[ \t]+)[0-9][0-9]?:[0-9][0-9]:[0-9][0-9](?:\.[0-9]*)?
                    (?:[ \t]*(?:Z|[-+][0-9][0-9]?(?::[0-9][0-9])?))?)$""", re.X),
    list("0123456789"))


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as e:
        raise OntologyError([f"not UTF-8 text (byte {e.start})"]) from None
    except OSError as e:
        raise OntologyError([f"can't be read: {e.strerror or e}"]) from None


def yaml_problem(e: yaml.YAMLError) -> str:
    """PyYAML's error as one sentence, with the line it found it on."""
    if isinstance(e, yaml.MarkedYAMLError):
        where = f"line {e.problem_mark.line + 1}: " if e.problem_mark is not None else ""
        what = " ".join(part for part in (e.context, e.problem) if part)
        return f"not valid YAML: {where}{what}"
    return f"not valid YAML: {e}"


def unprintable(text: str, e: ReaderError) -> str:
    """PyYAML refuses a control character anywhere in the file, a comment too: which one, and on which line."""
    at: object = e.position   # for a text stream, the character's index in it
    if isinstance(at, int) and 0 <= at < len(text):
        line = text.count("\n", 0, at) + 1
        return f"not valid YAML: line {line}: the character U+{ord(text[at]):04X} is not allowed in YAML; delete it"
    return "not valid YAML: it holds a character YAML doesn't allow"


def read_yaml(path: Path) -> object:
    """The file's content, or OntologyError with plain sentences: not UTF-8, not YAML, a key given twice, a mapping or
    list that holds itself."""
    text = read_text(path)
    try:
        loader = StrictLoader(text)
    except ReaderError as e:   # PyYAML checks every character as it starts, before any parsing
        raise OntologyError([unprintable(text, e)]) from None
    try:
        node = loader.get_single_node()
        problems = duplicate_keys(node) + holds_itself(node) if node is not None else []
        data: object = loader.construct_document(node) if node is not None and not problems else None
    except yaml.YAMLError as e:
        raise OntologyError([yaml_problem(e)]) from None
    except RecursionError:   # PyYAML composes nested lists and mappings by recursion
        raise OntologyError(["not valid YAML: nested too deeply to read"]) from None
    finally:
        loader.dispose()
    if problems:
        raise OntologyError(problems)
    return data
