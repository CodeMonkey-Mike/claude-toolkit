"""chatgpt-image's tests. They import the scripts by name, as the scripts' callers do, so the scripts folder goes
first on sys.path. Nothing here may reach the live ChatGPT account: Playwright is missing in every test (a fake page
is passed in instead), and the chat registry points into the test's own temp folder."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import chat_pool  # noqa: E402


@pytest.fixture(autouse=True)
def nothing_live(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setitem(sys.modules, "playwright", None)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", None)
    monkeypatch.setattr(chat_pool, "REG", tmp_path / "chatgpt-image-chats.json")
