# gen_types.py — the types of an image run: the item gen_images' Generator makes an image of, and what a try and a run
# give back. Types only: the scripts import it under TYPE_CHECKING, most of them through gen_images (`gen_images.Item`),
# so it is never loaded when they run.

from __future__ import annotations

from pathlib import Path
from typing import Literal, NotRequired, TypedDict


class Item(TypedDict):
    """One image to make. An item of a --list file is somebody else's JSON: each value is an object until the code that
    needs more has looked, and an item without a field that every image needs is a KeyError where it is read. That the
    list is a list, of objects, is not checked either: what isn't one raises where it is gone through."""
    image_id: object
    slug: object
    prompt: object
    ref: NotRequired[str | list[str] | None]  # not looked at: gen_page.upload_ref takes it as it is and says what fails
    file: NotRequired[object]  # gen_batch's other kind of item: where the image goes, instead of an id and a slug
    _out: NotRequired[Path]  # where the image goes, put there by gen_batch and its callers


GenResult = bool | Literal["skip", "limited"]  # what gen_one returns ("limited" = ChatGPT's image cap)


class GenSummary(TypedDict):
    """What run() returns: how many items ended each way."""
    ok: int
    skip: int
    fail: int
