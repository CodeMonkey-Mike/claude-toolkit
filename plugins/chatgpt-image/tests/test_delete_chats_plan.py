"""Pins delete_chats.build_plan (roadmap D3, order T16, ticket T8b): the plan's three sources in their order (the
retired list, the healable gate-skipped entries, then the active chats a finished batch or a --retire retires), each
plan entry a copy with its "why", the active chats to retire as the registry's own dicts, the chats kept (by url), what
raises out of it, and every read it makes of the registry, the batch statuses and the purposes asked for, in order."""
from __future__ import annotations

from typing import Any

import pytest

import delete_chats

HEALABLE = "gate-skipped, healable (title drifted off the verified rename)"
ON_REQUEST = "retired on request (--retire)"


def chat(n: int, **more: object) -> dict[str, object]:
    return {"url": f"https://chatgpt.com/c/id-{n}", "purpose": f"p{n}", **more}


def plan(reg: object, statuses: object = None, retire: object = None) -> Any:
    found: Any = delete_chats.build_plan  # the tests hand it malformed values on purpose
    return found(reg, {} if statuses is None else statuses, set() if retire is None else retire)


class Logged(dict[str, object]):
    """A registry part that logs each key read, with get or [], as (its name, "get" or "[]", key)."""

    def __init__(self, log: list[tuple[object, ...]], name: str, **items: object) -> None:
        super().__init__(items)
        self.log, self.name = log, name

    def get(self, *args: Any) -> Any:
        self.log.append((self.name, "get", *args))
        return super().get(*args)

    def __getitem__(self, key: str) -> object:
        self.log.append((self.name, "[]", key))
        return super().__getitem__(key)


class Asked(set[str]):
    """The purposes asked for (--retire): logs each `in` as ("asked", what)."""

    def __init__(self, log: list[tuple[object, ...]], *purposes: str) -> None:
        super().__init__(purposes)
        self.log = log

    def __contains__(self, what: object) -> bool:
        self.log.append(("asked", what))
        return super().__contains__(what)


@pytest.mark.parametrize("reg", [{}, {"chats": [], "retired": []}, {"chats": None, "retired": None,
                                                                     "title_gate_skipped": None}])
def test_an_empty_registry_plans_nothing(reg: dict[str, object]) -> None:
    assert plan(reg) == ([], [], [])


def test_the_plan_in_order() -> None:
    retired = [chat(1, reason="rotated"), chat(2), chat(3, reason="")]
    skipped = [chat(4, title="b-roll: x"), chat(5, title="Mike's"), chat(6, title=None), chat(7, title=""),
               chat(8, title="SOCIAL: y"), chat(9)]
    chats = [chat(10, batch="B-1"), chat(11, batch="b-2"), chat(12, purpose="evergreen"), chat(13, batch="b-9"),
             chat(14, batch="b-3", purpose="evergreen"), chat(15, batch="", purpose="evergreen"), chat(16, batch=7),
             chat(17, batch="b-2", purpose="evergreen"), chat(18, batch="b-4")]
    statuses = {"b-1": "completed", "b-2": "active", "b-3": "archived", "7": "completed", "b-4": None}
    got = plan({"retired": retired, "title_gate_skipped": skipped, "chats": chats}, statuses, {"evergreen"})
    why = {10: "batch B-1 completed", 12: ON_REQUEST, 14: "batch b-3 archived", 15: ON_REQUEST,
           16: "batch 7 completed", 17: ON_REQUEST}
    retiring = [chats[n - 10] for n in why]
    assert got[0] == [{**retired[0], "why": "rotated"}, {**retired[1], "why": "previously retired"},
                      {**retired[2], "why": "previously retired"}, {**skipped[0], "why": HEALABLE},
                      {**skipped[4], "why": HEALABLE}, *[{**c, "why": why[n]} for n, c in zip(why, retiring)]]
    assert got[1] == list(zip(retiring, why.values()))
    assert all(a is b for (a, _), b in zip(got[1], retiring, strict=True))  # the registry's own dicts
    kept = [chats[1], chats[3], chats[8]]
    assert got[2] == kept and all(a is b for a, b in zip(got[2], kept, strict=True))
    assert not any(p is c for p in got[0] for c in [*retired, *skipped, *chats])  # the plan holds copies
    assert all("why" not in c for c in [*retired, *skipped, *chats])


def test_each_plan_entry_is_a_copy_and_why_takes_its_place() -> None:
    entry = {"url": "u", "why": "old", "reason": "r"}
    got = plan({"retired": [entry]})
    assert got[0] == [{"url": "u", "why": "r", "reason": "r"}] and list(got[0][0]) == ["url", "why", "reason"]
    assert got[0][0] is not entry and entry["why"] == "old"


@pytest.mark.parametrize(("chats", "retire", "retiring", "kept"), [
    ([chat(1, url="U", purpose="x"), chat(2, url="U"), chat(3, url=None), {"purpose": "y"}, chat(4)], {"x"}, [0],
     [2, 3, 4]),
    ([{"purpose": "x"}, chat(2, url=None), {"purpose": "y"}, chat(4)], {"x"}, [0], [3]),
    ([chat(1), chat(2), chat(3)], {"p1", "p3"}, [0, 2], [1]),
    ([chat(1), chat(1)], {"p1"}, [0, 1], []),
])
def test_the_chats_kept_go_by_url(chats: list[dict[str, object]], retire: set[str], retiring: list[int],
                                  kept: list[int]) -> None:
    """Two chats with one url, or with none, go together."""
    got = plan({"chats": chats}, retire=retire)
    assert [c for c, _ in got[1]] == [chats[i] for i in retiring]
    assert got[2] == [chats[i] for i in kept]


@pytest.mark.parametrize(("reg", "statuses", "error", "message"), [
    ({"title_gate_skipped": [chat(1, title=5)]}, {}, TypeError, "expected string or bytes-like object, got 'int'"),
    ({"retired": ["x"]}, {}, TypeError, "'str' object is not a mapping"),
    ({"retired": 5}, {}, TypeError, "'int' object is not iterable"),
    ({"chats": ["x"]}, {}, AttributeError, "'str' object has no attribute 'get'"),
    ({"chats": [chat(1, batch="b")]}, {"b": ["completed"]}, TypeError, "unhashable type: 'list'"),
    ({"chats": [chat(1, purpose=["x"])]}, {}, TypeError, "unhashable type: 'list'"),
    ({"chats": ["x"], "retired": ["y"]}, {}, TypeError, "'str' object is not a mapping"),
    ({"chats": ["x"], "title_gate_skipped": [{"title": 1}]}, {}, TypeError, "expected string or bytes-like"),
    ({"chats": [chat(1, batch="b")]}, [], AttributeError, "'list' object has no attribute 'get'"),
])
def test_what_raises_out_of_it(reg: dict[str, object], statuses: object, error: type[Exception],
                               message: str) -> None:
    with pytest.raises(error, match=message):
        plan(reg, statuses)


def test_every_read_in_order() -> None:
    log: list[tuple[object, ...]] = []
    entries = [Logged(log, "c1", url="u1"), Logged(log, "c2", url="u2", title="b-roll: x"),
               Logged(log, "c3", url="u3", batch="B-1"), Logged(log, "c4", url="u4", purpose="x"),
               Logged(log, "c5", url="u5", batch="b-2", purpose="p5")]
    reg = Logged(log, "reg", retired=entries[:1], title_gate_skipped=entries[1:2], chats=entries[2:])
    statuses = Logged(log, "statuses", **{"b-1": "completed", "b-2": "active"})
    got = plan(reg, statuses, Asked(log, "x"))
    assert [p["why"] for p in got[0]] == ["previously retired", HEALABLE, "batch B-1 completed", ON_REQUEST]
    assert log == [("reg", "get", "retired"), ("c1", "get", "reason"),
                   ("reg", "get", "title_gate_skipped"), ("c2", "get", "title"), ("c2", "[]", "title"),
                   ("reg", "get", "chats"),
                   ("c3", "get", "batch"), ("c3", "get", "batch"), ("statuses", "get", "b-1"), ("c3", "get", "batch"),
                   ("c3", "[]", "batch"),
                   ("c4", "get", "batch"), ("c4", "get", "batch"), ("c4", "get", "purpose"), ("asked", "x"),
                   ("c5", "get", "batch"), ("c5", "get", "batch"), ("statuses", "get", "b-2"), ("c5", "get", "batch"),
                   ("c5", "get", "purpose"), ("asked", "p5"),
                   ("c3", "get", "url"), ("c4", "get", "url"),
                   ("reg", "get", "chats"), ("c3", "get", "url"), ("c4", "get", "url"), ("c5", "get", "url")]


def test_terminal_is_read_when_it_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(delete_chats, "TERMINAL", {"paused"})
    got = plan({"chats": [chat(1, batch="a"), chat(2, batch="b")]}, {"a": "completed", "b": "paused"})
    assert got[1] == [(chat(2, batch="b"), "batch b paused")]
