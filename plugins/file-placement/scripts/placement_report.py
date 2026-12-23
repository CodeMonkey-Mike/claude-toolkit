"""What a full scan lists for the rules in report mode: each one's findings, under its fix message. They never change
the exit code. Moved out of check_file_placement.py unchanged (roadmap D3, order T16); the enforced rules' report
stays there, beside load_rules, which replaces its footer."""

from __future__ import annotations

from placement_constants import RULES, RULES_FILE
from placement_findings import FIX, Finding


def report_only(found: list[Finding]) -> str:
    lines = ["", f"Not enforced yet: {len(found)} item(s), listed only; they never change the exit code "
                 f"(each rule's mode is in {RULES_FILE})."]
    for rule in RULES:
        items = [f for f in found if f.rule == rule]
        if items:
            lines += ["", f"[{rule}] {len(items)}. {FIX[rule]}"]
            lines += [f"  - {f.path}  ({f.why})" for f in items]
    return "\n".join(lines)
