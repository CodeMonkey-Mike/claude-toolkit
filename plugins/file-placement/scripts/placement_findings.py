"""What a file-placement rule finds (Finding), and what to do about it (FIX: each rule's fix message). When
check_file_placement.py loads the rules file, its "fix" section replaces messages in FIX in place, so every module
that imports FIX prints the repo's own wording. Moved out of that script unchanged (roadmap D3, order T16)."""

from __future__ import annotations

from typing import NamedTuple


FIX = {  # what to do about each rule's findings: every message names the fix. A repo replaces any of them with its
    # rules file's "fix" section (social-media keeps its own wording there).
    "root": "Only what root_allowed lists sits in the repo root: move it into the folder it belongs to.",
    "moved-out": "Move it to the repo the folder moved to, and fix the script or doc that wrote it here.",
    "path-bug": "A Windows path that lost its backslashes: fix the command that made it (quote the path), then "
                "delete the copy.",
    "skills": "A skills/ folder holds code and docs only: move it into the folder of the work it belongs to, or into "
              "the area's temp folder if it's throwaway.",
    "area-top": "The top of an area holds docs (*.md) and the config files its entry in .claude/file-placement.json "
                "lists. Code goes in the area's scripts/ folder (or the folder it belongs to); a one-off for one "
                "project goes in that project's folder, or is deleted.",
    "log-place": "A log goes with the run it describes: its project's folder, a folder logs.allowed lists, or the "
                 "area's temp folder (git ignores it). An old log nobody needs is deleted. A log git tracks: "
                 "git rm --cached <path>.",
    "temp-folder": "Throwaway output goes in the area's one temp folder (temp.folder, or temp.per_area for that area, "
                   "in .claude/file-placement.json), which git ignores. A temp file that lives only while one command "
                   "runs may use the system's temp folder.",
    "library": "The shared library holds library content only. Working output (QA images, tests, A/B checks, "
               "rejects) goes in the project's own folder and is deleted when the work is done. A folder that IS a "
               "kind of library content: list it under library.own_folders in .claude/file-placement.json.",
    "orphan-script": "No import, call, doc, agent or config names it. Delete it (git history keeps it). If it is a "
                     "tool still in use, name it in the doc of the step it belongs to; if it is run from outside this "
                     "repo, list it under scripts.entry_points in .claude/file-placement.json.",
    "dead-pointer": "Fix the path to where the script is now, or remove the line if the script is gone on purpose.",
}


class Finding(NamedTuple):
    path: str
    why: str
    mtime: float
    rule: str
