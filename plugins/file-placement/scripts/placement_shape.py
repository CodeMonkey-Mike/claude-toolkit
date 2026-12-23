"""The file-placement rules file's shape: every key the check reads and its type (SHAPE), the dict the loader returns
(Rules), the settings each rule can't work without (NEEDS), and the error a missing or broken file raises
(RulesError). Moved out of check_file_placement.py unchanged (roadmap D3, order T16); load_rules there reads it."""

from __future__ import annotations

from typing import TypedDict


class RulesError(Exception):
    """The rules file is missing or broken: the check can't run, and says so instead of passing."""


SHAPE = {  # every key the check reads, checked on load: a typo fails here, loudly, not halfway through a scan
    ("modes",): dict, ("root_allowed",): list, ("moved_out",): dict, ("prune_paths",): list, ("fix",): dict,
    ("fix_footer",): str,
    ("skills", "allow"): list, ("skills", "artifact_ext"): list, ("skills", "work_dirs"): list,
    ("areas", "docs_and_config"): list, ("areas", "list"): dict,
    ("video_folders", "globs"): list, ("logs", "allowed"): list,
    ("temp", "folder"): str, ("temp", "per_area"): dict, ("temp", "names"): list, ("temp", "also_allowed"): list,
    ("library", "folders"): list, ("library", "own_folders"): list,
    ("scripts", "ext"): list, ("scripts", "not_orphans"): list, ("scripts", "entry_points"): list,
    ("scripts", "history"): list, ("scripts", "no_pointer_check"): list, ("scripts", "pointer_ignore"): list,
    ("scripts", "max_text_bytes"): int, ("scripts", "sibling_repos"): list,
}

# the rules file as load_rules returns it, SHAPE checked (functional TypedDicts: a key of areas is named "list")
Skills = TypedDict("Skills", {"allow": list[str], "artifact_ext": list[str], "work_dirs": list[str]})
Areas = TypedDict("Areas", {"docs_and_config": list[str], "list": dict[str, list[str]]})
Globs = TypedDict("Globs", {"globs": list[str]})
Logs = TypedDict("Logs", {"allowed": list[str]})
Temp = TypedDict("Temp", {"folder": str, "per_area": dict[str, str], "names": list[str], "also_allowed": list[str]})
Library = TypedDict("Library", {"folders": list[str], "own_folders": list[str]})
Scripts = TypedDict("Scripts", {"ext": list[str], "not_orphans": list[str], "entry_points": list[str],
                                "history": list[str], "no_pointer_check": list[str], "pointer_ignore": list[str],
                                "max_text_bytes": int, "sibling_repos": list[str]})
Rules = TypedDict("Rules", {"modes": dict[str, str], "root_allowed": list[str], "moved_out": dict[str, str],
                            "prune_paths": list[str], "fix": dict[str, str], "fix_footer": str, "skills": Skills,
                            "areas": Areas, "video_folders": Globs, "logs": Logs, "temp": Temp, "library": Library,
                            "scripts": Scripts})

NEEDS = {  # the settings a rule can't work without: the file must give them while the rule is on (a typo fails
    # loudly). Every other setting may be left out and gets its default: an empty list or dict, or DEFAULTS.
    "root": [("root_allowed",)],
    "moved-out": [("moved_out",)],
    "path-bug": [],
    "skills": [("skills", "artifact_ext"), ("skills", "work_dirs")],
    "area-top": [("areas", "docs_and_config"), ("areas", "list"), ("scripts", "ext")],
    "log-place": [("logs", "allowed")],
    "temp-folder": [("temp", "names")],
    "library": [("library", "folders"), ("library", "own_folders")],
    "orphan-script": [("scripts", "ext")],
    "dead-pointer": [("scripts", "ext")],
}
