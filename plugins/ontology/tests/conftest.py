"""The ontology plugin's shared pytest fixture: a fresh copy of the made-up site for each test."""
from __future__ import annotations

from pathlib import Path

import pytest

from ontology_testkit import copy_site


@pytest.fixture
def site(tmp_path: Path) -> Path:
    """fixtures/site copied to pytest's temp folder: change it there, never in place."""
    return copy_site(tmp_path)
