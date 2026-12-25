"""The file-placement rules file, read and checked, one step a function: read it (a missing file, then an unreadable or
non-JSON one, each with its message), check its modes, work out the settings the rules that are on need, fill in each
left-out setting while checking every setting's type (one pass in SHAPE's order, so the first wrong one is the one
named), and check its fix messages. check_file_placement.py's load_rules runs them in that order, then sets the fix
messages and the footer. Split out of load_rules (roadmap D3, order T16, 2026-12-21)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping, TypeGuard, TypeVar

from placement_constants import MODES, RULES
from placement_shape import NEEDS, SHAPE, RulesError

Kind = TypeVar("Kind")


def is_object(value: object) -> TypeGuard[dict[str, object]]:
    """A JSON object: its keys are always text, its values can be anything."""
    return isinstance(value, dict)


def read_rules(path: Path) -> object:
    """The rules file's JSON, whatever it holds."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RulesError(f"the rules file is missing: {path}") from None
    except (OSError, ValueError) as e:
        raise RulesError(f"the rules file can't be read: {path}: {e}") from None


def is_modes(modes: object) -> TypeGuard[dict[str, str]]:
    """Every rule and no other, each with a known mode."""
    return is_object(modes) and set(modes) == set(RULES) and all(m in MODES for m in modes.values())


def checked_modes(modes: object, path: Path) -> dict[str, str]:
    """The file's modes: every rule, each exactly one of enforce / report / off."""
    if not is_modes(modes):
        raise RulesError(f"the rules file {path}: 'modes' must give each of {', '.join(RULES)} "
                         f"exactly one of {' / '.join(MODES)}")
    return modes


def needed_settings(modes: dict[str, str]) -> set[tuple[str, ...]]:
    """The settings the file must give: the modes, and what each rule that is on can't work without."""
    return {k for r in RULES if modes[r] != "off" for k in NEEDS[r]} | {("modes",)}


def setting_at(cfg: dict[str, object], keys: tuple[str, ...]) -> tuple[object, object]:
    """The setting at these keys, and what the file has in its section's place (None for a missing or null section)."""
    node: object = cfg
    parent: object = None
    for k in keys:
        parent, node = node, (node.get(k) if is_object(node) else None)
    return node, parent


def put_setting(cfg: dict[str, object], keys: tuple[str, ...], value: object) -> None:
    """Write a setting into cfg, and its section first if the file has none. A section the file gives as null can't take
    one: a TypeError, not a RulesError."""
    holder = cfg
    for k in keys[:-1]:
        section = holder.setdefault(k, {})
        if not is_object(section):
            raise TypeError(f"'{type(section).__name__}' object does not support item assignment")
        holder = section
    holder[keys[-1]] = value


def checked_setting(value: object, keys: tuple[str, ...], kind: type[Kind], path: Path) -> Kind:
    """The setting's value, if it is of its type (true and false are no int); if not, the error that names it."""
    if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
        raise RulesError(f"the rules file {path} needs '{'.'.join(keys)}' ({kind.__name__})")
    return value


def fill_and_check_settings(cfg: dict[str, object], needed: set[tuple[str, ...]],
                            defaults: Mapping[tuple[str, ...], str | int], path: Path) -> None:
    """One pass over SHAPE, in its order: a setting left out (or null) that isn't needed gets its default in cfg (from
    defaults, else an empty one of its type), and the first setting of the wrong type raises."""
    for keys, kind in SHAPE.items():
        node, parent = setting_at(cfg, keys)
        if node is None and keys not in needed and isinstance(parent, dict | None):
            node = defaults.get(keys, kind())
            put_setting(cfg, keys, node)
        checked_setting(node, keys, kind, path)


def checked_fix(fix: dict[str, object], path: Path) -> dict[str, str]:
    """The file's fix section: each entry names a rule and gives its message."""
    messages = {r: msg for r, msg in fix.items() if r in RULES and isinstance(msg, str)}
    bad = [r for r in fix if r not in messages]
    if bad:
        raise RulesError(f"the rules file {path}: 'fix' takes a rule name and a message; not {', '.join(bad)}")
    return messages
