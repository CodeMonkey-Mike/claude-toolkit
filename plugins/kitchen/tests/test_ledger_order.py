"""Tests for the order's own branch and pull request in the kitchen ledger (scripts/ledger.py, since 0.3.0)."""
import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

_spec = importlib.util.spec_from_file_location("ledger", Path(__file__).resolve().parent.parent / "scripts" / "ledger.py")
assert _spec is not None and _spec.loader is not None
ledger: Any = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ledger)


def run(*args: str | Path) -> int:
    return ledger.main([str(a) for a in args])


def states(d: Path) -> dict[str, str]:
    return {t["id"]: t["state"] for t in json.loads((d / "ledger.json").read_text(encoding="utf-8"))["tickets"]}


def page(d: Path) -> str:
    return (d / "ledger.md").read_text(encoding="utf-8")


@pytest.fixture
def d(tmp_path: Path) -> Path:
    """An order with three tickets: T1 on its branch, T2 still cooking, T3 blocked."""
    k = tmp_path / ".kitchen"
    assert run("init", k, "--order", "orders/s1.md", "--title", "S1") == 0
    for tid, state in (("T1", "joined"), ("T2", "cooking"), ("T3", "blocked")):
        assert run("add", k, tid, f"ticket {tid}") == 0
        assert run("set", k, tid, state) == 0
    return k


def test_the_page_shows_the_branch_then_the_pr_and_its_rounds(d: Path) -> None:
    assert "Branch:" not in page(d)
    assert run("order", d, "--branch", "feat/s1-voice") == 0
    assert "Branch: `feat/s1-voice` · pull request: not open yet" in page(d)
    assert run("order", d, "--pr", "#14") == 0
    assert run("order", d, "--review-round") == 0
    assert run("order", d, "--review-round") == 0
    assert "Branch: `feat/s1-voice` · pull request: #14, review rounds: 2" in page(d)


def test_the_count_tells_joined_from_merged(d: Path) -> None:
    assert "**0 of 3 merged**, 1 on the order's branch, 1 blocked" in page(d)


def test_merging_the_order_merges_what_is_on_its_branch_and_nothing_else(d: Path) -> None:
    run("order", d, "--pr", "14")
    assert run("set", d, "T2", "joined") == 0
    assert run("order", d, "--merged") == 0
    assert states(d) == {"T1": "merged", "T2": "merged", "T3": "blocked"}
    assert "**2 of 3 merged**, 1 blocked" in page(d)
    assert "the order: PR #14 merged, with T1, T2" in page(d)
    assert run("done", d, "--summary", "2 of 3 merged") == 0


def test_an_order_with_an_open_ticket_is_not_merged(d: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run("order", d, "--pr", "14")
    assert run("order", d, "--merged") == 1
    assert "not on the order's branch yet: T2" in capsys.readouterr().err
    assert states(d)["T1"] == "joined"


def test_an_order_without_a_pr_is_not_merged(d: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run("set", d, "T2", "dropped")
    assert run("order", d, "--merged") == 1
    assert "no pull request yet" in capsys.readouterr().err
    assert states(d)["T1"] == "joined"


def test_a_joined_ticket_keeps_the_order_open(d: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run("set", d, "T2", "dropped")
    assert run("done", d, "--summary", "x") == 1
    assert "still open: T1" in capsys.readouterr().err


def test_order_with_nothing_to_record_is_refused(d: Path, capsys: pytest.CaptureFixture[str]) -> None:
    before = (d / "ledger.json").read_text(encoding="utf-8")
    assert run("order", d) == 1
    assert "give --branch, --pr, --review-round or --merged" in capsys.readouterr().err
    assert (d / "ledger.json").read_text(encoding="utf-8") == before
