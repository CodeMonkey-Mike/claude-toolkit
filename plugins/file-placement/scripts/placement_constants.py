"""The file-placement check's fixed names: the rules file's path, the rules and their modes, what git sets to point at
one repo, and the folders, file kinds and name patterns the rules know. Moved out of check_file_placement.py unchanged
(roadmap D3, order T16); that script's docstring says what each rule does."""

from __future__ import annotations

import re


RULES_FILE = ".claude/file-placement.json"

OLD_RULES = ("root", "moved-out", "path-bug", "skills")
NEW_RULES = ("area-top", "log-place", "temp-folder", "library", "orphan-script", "dead-pointer")
RULES = OLD_RULES + NEW_RULES
MODES = ("enforce", "report", "off")
# what git sets to point every git command at one repo (a commit hook sets the first and the third)
GIT_REPO_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
                "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_PREFIX")

PATH_BUG = re.compile(r"^Users.*AppData", re.I)
PRUNE = {".git", "node_modules", "__pycache__", "media", "out", "cache"}  # what the root / path-bug / skills walks skip
SKIP_DIRS = {".git", "node_modules", "__pycache__"}
BINARY_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".svgz", ".mp4", ".mov", ".webm", ".mkv",
              ".m4v", ".mp3", ".wav", ".flac", ".m4a", ".aac", ".aif", ".aiff", ".pdf", ".zip", ".gz", ".7z", ".rar",
              ".sqlite", ".db", ".ttf", ".otf", ".woff", ".woff2", ".psd", ".ai", ".aep", ".prproj", ".exe", ".dll",
              ".pyc", ".npy", ".pkl", ".parquet", ".bin", ".onnx", ".pt"}
TOKEN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]*")
URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://\S+")
WIN_ABS = re.compile(r"^[A-Za-z]:/")
CODE_EXT = {".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".html", ".htm", ".css", ".sh", ".ps1", ".bat", ".cmd"}

UNSTAGED = ("log-place", "temp-folder", "library")   # what git ignores, so no commit ever stages it
