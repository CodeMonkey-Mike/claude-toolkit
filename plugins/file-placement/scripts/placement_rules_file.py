"""The file-placement rules file, read and checked, one step a function: read it (a missing file, then an unreadable or
non-JSON one, each with its message), check its modes, work out the settings the rules that are on need, fill in each
left-out setting while checking every setting's type (one pass in SHAPE's order, so the first wrong one is the one
named), and check its fix messages. check_file_placement.py's load_rules runs them in that order, then sets the fix
messages and the footer. Split out of load_rules (roadmap D3, order T16, 2026-12-21)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from placement_constants import MODES, RULES
from placement_shape import NEEDS, SHAPE, RulesError


def read_rules(path: Path) -> Any:
    """The rules file's JSON, whatever it holds."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RulesError(f"the rules file is missing: {path}") from None
    except (OSError, ValueError) as e:
        raise RulesError(f"the rules file can't be read: {path}: {e}") from None


def checked_modes(cfg: Any, path: Path) -> dict[str, str]:
    """The file's modes: every rule, each exactly one of enforce / report / off."""
    modes = cfg.get("modes") if isinstance(cfg, dict) else None
    if not isinstance(modes, dict) or set(modes) != set(RULES) or any(m not in MODES for m in modes.values()):
        raise RulesError(f"the rules file {path}: 'modes' must give each of {', '.join(RULES)} "
                         f"exactly one of {' / '.join(MODES)}")
    return modes


def needed_settings(modes: dict[str, str]) -> set[tuple[str, ...]]:
    """The settings the file must give: the modes, and what each rule that is on can't work without."""
    return {k for r in RULES if modes[r] != "off" for k in NEEDS[r]} | {("modes",)}


def setting_at(cfg: dict[str, Any], keys: tuple[str, ...]) -> tuple[Any, Any]:
    """The setting at these keys, and the section that holds it (None for a section that is missing or isn't one)."""
    node, parent = cfg, None
    for k in keys:
        parent, node = node, (node.get(k) if isinstance(node, dict) else None)
    return node, parent


def put_setting(cfg: dict[str, Any], keys: tuple[str, ...], value: object) -> None:
    """Write a setting into cfg, and its section first if the file has none."""
    holder = cfg
    for k in keys[:-1]:
        holder = holder.setdefault(k, {})
    holder[keys[-1]] = value


def fill_and_check_settings(cfg: dict[str, Any], needed: set[tuple[str, ...]], defaults: Mapping[Any, object],
                            path: Path) -> None:
    """One pass over SHAPE, in its order: a setting left out (or null) that isn't needed gets its default in cfg (from
    defaults, else an empty one of its type), and the first setting of the wrong type raises."""
    for keys, kind in SHAPE.items():
        node, parent = setting_at(cfg, keys)
        if node is None and keys not in needed and isinstance(parent, dict | None):
            node = defaults.get(keys, kind())
            put_setting(cfg, keys, node)
        if not isinstance(node, kind) or (kind is int and isinstance(node, bool)):
            raise RulesError(f"the rules file {path} needs '{'.'.join(keys)}' ({kind.__name__})")


def check_fix(fix: dict[str, Any], path: Path) -> None:
    """Each entry of the file's fix section names a rule and gives its message."""
    bad = [r for r, msg in fix.items() if r not in RULES or not isinstance(msg, str)]
    if bad:
        raise RulesError(f"the rules file {path}: 'fix' takes a rule name and a message; not {', '.join(map(str, bad))}")
