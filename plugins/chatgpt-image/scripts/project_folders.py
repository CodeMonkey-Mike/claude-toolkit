# project_folders.py — the CALLING project's folders, read from its .claude/chatgpt-image.json
# (2026-12-09, when these tools moved out of social-media into the claude-toolkit repo).
#
# The tools are shared, but a few things they do are about one project's folders: where post
# images go, which reference images must never come back as a render, where a batch's render
# assets go, which batches are finished, where a review list is written. A project names those
# folders in ONE small file, `.claude/chatgpt-image.json`. social-media's:
#
#   {
#     "images_base":         "schedule-tweets/images",
#     "reference_dirs":      ["schedule-tweets/images/reference"],
#     "batch_render_assets": "video-creation/shorts/{batch}/render-assets",
#     "shared_assets":       "video-creation/assets",
#     "batches_file":        "batches.json",
#     "review_dir":          "repurpose/output"
#   }
#
#   images_base          gen_images.py / generate_image.py save to <images_base>/<x|yt|ig>/
#   reference_dirs       every image under these folders (and their subfolders) is a reference;
#                        a capture byte-identical to one is rejected as a mis-capture
#   batch_render_assets  gen_batch.py --batch <id> saves there ({batch} = the id)
#   shared_assets        gen_batch.py: a relative `file` item resolves here, and b-roll is never
#                        written under it
#   batches_file         delete_chats.py deletes the chats of a batch that is completed/archived
#                        in it (a JSON list of {"batch", "status"}, or {"batches": [...]})
#   review_dir           reconcile_chats.py writes its list of unregistered chats there
#
# Every key is optional; keys that start with "_" are notes. A relative path is relative to the
# project root (the folder that holds `.claude/`). A project with no file still makes images: it
# passes --images-base, --outdir or --output.
#
# How the file is found: the CHATGPT_IMAGE_SETTINGS environment variable (the file's path), else
# the first `.claude/chatgpt-image.json` in the current folder or a folder above it.
#
# NOT here, on purpose: the chat registry and the Chrome profile. Every project drives the same
# ChatGPT account, so both are machine-wide (chat_pool.REG and chat_pool.PROFILE_DIR).

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import TYPE_CHECKING, overload

if TYPE_CHECKING:  # types only: nothing here runs
    # (project root, the settings file's parsed JSON, whatever it holds); (None, {}) when the project has no file.
    Loaded = tuple[Path | None, object]

ENV = "CHATGPT_IMAGE_SETTINGS"
FILE_NAME = "chatgpt-image.json"
_loaded: dict[Path | None, Loaded] = {}


def settings_file() -> Path | None:
    """The settings file in force, or None when the project has none."""
    env = os.environ.get(ENV)
    if env:
        p = Path(env).expanduser().resolve()
        if not p.is_file():
            raise SystemExit(f"{ENV} names {p}, which does not exist")
        return p
    here = Path.cwd().resolve()
    for d in (here, *here.parents):
        p = d / ".claude" / FILE_NAME
        if p.is_file():
            return p
    return None


def _settings() -> tuple[Path | None, Loaded]:
    f = settings_file()
    if f not in _loaded:
        if f is None:
            # Said once, so a run from outside the project is never silently weaker: no reference
            # folders are checked, relative items resolve from here, no shared-assets guard.
            print(f"  [chatgpt-image] no .claude/{FILE_NAME} found from {Path.cwd()} (and {ENV} is not "
                  "set): no project folders, so only the paths on the command line are used. Run from "
                  "inside the project to use its folders.")
            _loaded[f] = (None, {})
        else:
            data = json.loads(f.read_text(encoding="utf-8-sig"))
            root = f.parent.parent if f.parent.name == ".claude" else f.parent
            _loaded[f] = (root, data)
    return f, _loaded[f]


def _value_of(data: object, key: str) -> object:
    """The settings' value for `key`, or None. Settings that are no object: the error their .get would give."""
    if not isinstance(data, dict):
        raise AttributeError(f"{type(data).__name__!r} object has no attribute 'get'")
    return data.get(key)


def as_path(value: object) -> Path:
    """The path that a value of somebody's JSON file names. One that is not text: the error Path itself gives."""
    if not isinstance(value, (str, Path)):
        raise TypeError("argument should be a str or an os.PathLike object where __fspath__ returns a str, "
                        f"not {type(value).__name__!r}")
    return Path(value)


def _filled(value: object, fmt: dict[str, object]) -> str:
    """The value with its placeholders filled. One that is not text: the error its .format would give."""
    if not isinstance(value, str):
        raise AttributeError(f"{type(value).__name__!r} object has no attribute 'format'")
    return value.format(**fmt)


def _resolve(root: Path | None, value: object, fmt: dict[str, object] | None) -> Path:
    assert root is not None  # a value is only ever read from a settings file, so root is its project
    p = as_path(_filled(value, fmt) if fmt else value)
    return p if p.is_absolute() else root / p


@overload
def folder(key: str, flag: None = None, **fmt: object) -> Path | None: ...
@overload
def folder(key: str, flag: str, **fmt: object) -> Path: ...  # with a flag, a missing key stops the run
def folder(key: str, flag: str | None = None, **fmt: object) -> Path | None:
    """The project's folder for `key` (absolute), or None when the project names none.
    With `flag` (the command-line option that can stand in for it), a missing key stops the run
    with a message saying how to fix it. `fmt` fills placeholders such as {batch}."""
    f, (root, data) = _settings()
    value = _value_of(data, key)
    if not value:
        if flag:
            found = f"the settings file in force is {f}" if f else \
                f"no .claude/{FILE_NAME} was found from {Path.cwd()} (or set {ENV})"
            raise SystemExit(f"ERROR: no {key} folder: pass {flag}, or set \"{key}\" in the "
                             f"project's .claude/{FILE_NAME} ({found}).")
        return None
    return _resolve(root, value, fmt)


def folders(key: str) -> list[Path]:
    """A list setting (reference_dirs) as absolute paths; [] when the project names none."""
    _, (root, data) = _settings()
    value = _value_of(data, key) or []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, dict)):  # an object gives its keys
        raise TypeError(f"{type(value).__name__!r} object is not iterable")
    return [_resolve(root, v, None) for v in value]
