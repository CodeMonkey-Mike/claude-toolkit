# gen_fake.py — fake mode (SANDBOX ONLY — the graph passes it under --test-sandbox): gen_images'
# Generator.run with no browser, each item a placeholder render. Moved out of Generator.run
# (roadmap D3, order T16); the placeholder itself is still Generator.gen_one_fake.

from __future__ import annotations
from typing import TYPE_CHECKING
if TYPE_CHECKING:  # types only: nothing here runs
    from collections.abc import Callable
    from gen_images import GenResult, GenSummary, Item


def run_fake(items: list[Item], purpose: str, make: Callable[[Item], GenResult],
             emit: Callable[[Item, GenResult], None]) -> GenSummary:
    """Each item through `make` (the Generator's gen_one_fake), its machine line (`emit`) and a PROGRESS
    line; then GEN DONE and the tally. Only "ok" and "skip" are counted here: "fail" stays 0."""
    ok = skip = fail = 0
    print(f"gen_images: {len(items)} images | purpose=\"{purpose}\" | "
          "** FAKE SANDBOX MODE — no browser, placeholder renders **")
    for i, item in enumerate(items):
        r = make(item)
        ok, skip = ok + (r is True), skip + (r == "skip")
        emit(item, r)
        print(f"PROGRESS {int((i + 1) * 100 / len(items))}%")
    print(f"GEN DONE ok={ok} skip={skip} fail={fail}")
    return {"ok": ok, "skip": skip, "fail": fail}
