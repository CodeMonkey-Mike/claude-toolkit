# registry_types.py — the types of the chat registry's records: what chat_pool writes into chatgpt-image-chats.json and
# reads back. Types only: the scripts import it under TYPE_CHECKING, most of them through chat_pool (`pool.Chat`), so
# it is never loaded when they run. Only these scripts write the file, so what chat_pool.load returns is not checked. A
# file from before a field existed lacks it: that is why the scripts read most fields with .get.

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, NotRequired, TypedDict

RegPath = str | Path | None  # a registry file (gen_batch passes --registry as a str); None = chat_pool.REG


class Chat(TypedDict):
    """One chat, on the active, the retired or the gate-skipped list."""
    purpose: str
    url: str
    count: int  # the images it holds
    created_at: str
    batch: NotRequired[str]
    title: NotRequired[str]  # the gated title it was given
    title_unverified: NotRequired[bool]  # set, with the title last read, when the rename could not be read back
    title_last_read: NotRequired[str | None]
    adopted: NotRequired[bool]  # an orphan, queued for deletion
    retired_at: NotRequired[str]  # these two once it is retired
    reason: NotRequired[str]
    gate_skipped_at: NotRequired[str]  # these two once the title gate refused to delete it
    gate_note: NotRequired[str | None]


class Summary(TypedDict):
    """What reconcile_chats.run_reconcile returns and records; review_file and fixed only when it wrote them."""
    live: int
    dead: int
    drifted: int
    orphans: int
    review: int
    queued: int
    review_list: list[dict[str, str]]
    orphan_list: list[dict[str, str]]
    review_file: NotRequired[str]
    fixed: NotRequired[dict[str, int]]


class LastReconcile(Summary):
    """The newest summary, with the time it was recorded."""
    at: str


class ManualDelete(TypedDict):
    """A chat deleted because Mike approved it."""
    url: str
    title: str
    at: str


class Registered(TypedDict):
    """What chat_pool.confirm_and_register returns."""
    url: str
    title: str
    unverified: NotRequired[bool]


if TYPE_CHECKING:  # Python 3.12's own TypedDict does not know extra_items (PEP 728); the type checker does
    class Run(TypedDict, extra_items=object):
        """One run of the journal: these fields, and whatever journal_end was given (gen_images: ok, fail, born)."""
        id: str
        purpose: str
        batch: str | None
        started: str
        ended: str | None  # None while it runs, and for good when it was killed


Entry = Chat | LastReconcile  # one record that is no run, as delete_chats.print_last_reconcile takes it


class Registry(TypedDict):
    """The file."""
    cap: NotRequired[int]
    chats: list[Chat]
    retired: list[Chat]
    title_gate_skipped: NotRequired[list[Chat]]
    runs: NotRequired[list[Run]]
    last_reconcile: NotRequired[LastReconcile]
    manual_deletes: NotRequired[list[ManualDelete]]
