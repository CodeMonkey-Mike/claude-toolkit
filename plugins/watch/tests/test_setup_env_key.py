"""Pins setup.py's _read_env_key: an environment variable first, then the first matching line of the config file
(roadmap D3, order T16). Every test uses a config file under tmp_path and a made-up name: never the real
~/.config/watch/.env, which may hold real API keys."""
from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import pytest

_spec = importlib.util.spec_from_file_location("watch_setup", Path(__file__).resolve().parents[1] / "scripts" / "setup.py")
assert _spec is not None and _spec.loader is not None
watch_setup: Any = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(watch_setup)

NAME = "WATCH_TEST_KEY"
Log = list[tuple[str, Path]]


class _LoggedPath(Path):
    """The stand-in config path: each read_text goes in the test's log, so a test sees what came before it."""

    log: Log

    def read_text(self, encoding: str | None = None, errors: str | None = None) -> str:
        self.log.append(("read", self))
        return super().read_text(encoding, errors)


@pytest.fixture
def log() -> Log:
    """What _read_env_key did to the config file, in order: ("check", path) for the permission check, ("read", path)."""
    return []


@pytest.fixture(autouse=True)
def config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, log: Log) -> Path:
    """The config file, under tmp_path and not written yet; no environment variable of the name. The permission check
    is stubbed: it warns by file mode, which differs by platform."""
    path = _LoggedPath(tmp_path / ".env")
    path.log = log
    monkeypatch.setattr(watch_setup, "CONFIG_FILE", path)
    def check(checked: Path) -> None:
        log.append(("check", checked))

    monkeypatch.setattr(watch_setup, "_check_file_permissions", check)
    monkeypatch.delenv(NAME, raising=False)
    return path


def read(config: Path, text: str) -> str | None:
    config.write_text(text, encoding="utf-8")
    return watch_setup._read_env_key(NAME)


def test_an_env_var_wins_and_is_stripped(config: Path, monkeypatch: pytest.MonkeyPatch, log: Log) -> None:
    monkeypatch.setenv(NAME, "  from-env  ")
    assert read(config, f"{NAME}=from-file\n") == "from-env"
    assert log == []


def test_a_blank_env_var_falls_through_to_the_file(config: Path, monkeypatch: pytest.MonkeyPatch, log: Log) -> None:
    monkeypatch.setenv(NAME, "   ")
    assert read(config, f"{NAME}=from-file\n") == "from-file"
    assert log == [("check", config), ("read", config)]


def test_no_file_gives_none_and_no_check(log: Log) -> None:
    assert watch_setup._read_env_key(NAME) is None
    assert log == []


def test_the_permission_check_comes_once_before_the_read(config: Path, log: Log) -> None:
    assert read(config, f"{NAME}=v\n") == "v"
    assert log == [("check", config), ("read", config)]
    assert log[0][1] is config


def test_comment_blank_and_no_equals_lines_are_skipped(config: Path) -> None:
    text = f"# {NAME}=commented\n#{NAME}=also\n\n   \n{NAME}\n  {NAME}=real\n"
    assert read(config, text) == "real"


def test_another_key_is_skipped(config: Path) -> None:
    text = f"OTHER=1\n{NAME}_LONGER=2\nX{NAME}=3\n  {NAME} =  spaced value  \n"
    assert read(config, text) == "spaced value"


@pytest.mark.parametrize(("text", "expected"), [
    (f"{NAME}=first\n{NAME}=second\n", "first"),
    (f"{NAME}=\n{NAME}=second\n", None),
    (f"{NAME}=a=b\n", "a=b"),
])
def test_the_first_match_wins(config: Path, text: str, expected: str | None) -> None:
    assert read(config, text) == expected


@pytest.mark.parametrize(("raw", "expected"), [
    ('"double"', "double"),
    ("'single'", "single"),
    ('  " spaced "  ', " spaced "),
    ("\"mixed'", "\"mixed'"),
    ('"a', '"a'),
    ('in"side"', 'in"side"'),
    ('"', '"'),
    ('""', None),
    ("''", None),
])
def test_a_matching_pair_of_quotes_is_stripped(config: Path, raw: str, expected: str | None) -> None:
    assert read(config, f"{NAME}={raw}\n") == expected


@pytest.mark.parametrize("text", [f"{NAME}=\n", f"{NAME}=   \n", f"{NAME}\t=\t\n"])
def test_an_empty_value_gives_none(config: Path, text: str) -> None:
    assert read(config, text) is None


def test_the_file_is_read_as_utf8(config: Path) -> None:
    assert read(config, f"{NAME}=clé—✓\n") == "clé—✓"


def test_an_oserror_while_reading_gives_none(config: Path, log: Log) -> None:
    config.mkdir()  # it exists, and reading a folder as text raises an OSError on every platform
    assert watch_setup._read_env_key(NAME) is None
    assert log == [("check", config), ("read", config)]


class _LinesLost:
    """A file text whose lines can't be had: splitting it raises an OSError."""

    def splitlines(self) -> list[str]:
        raise OSError("the lines went missing")


def test_an_oserror_while_parsing_gives_none(config: Path, monkeypatch: pytest.MonkeyPatch, log: Log) -> None:
    """The try holds the parse as well as the read. No real text raises an OSError as it is parsed: this stand-in for
    the text read_text gives back is what pins the try's scope."""
    config.write_text(f"{NAME}=v\n", encoding="utf-8")

    def read_text(*_: object, **__: object) -> object:
        log.append(("read", config))
        return _LinesLost()

    monkeypatch.setattr(config, "read_text", read_text)
    assert watch_setup._read_env_key(NAME) is None
    assert log == [("check", config), ("read", config)]
