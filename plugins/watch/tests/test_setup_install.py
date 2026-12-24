"""Pins setup.py's cmd_install: what it does on each system when binaries are missing, and what follows when they are
there (roadmap D6, order T17).

Nothing live: every step that runs brew or writes under the home folder is stubbed on the loaded module, and the stub
of subprocess.run fails the test, so a changed cmd_install can't reach the real one.
"""
from __future__ import annotations

import importlib.util
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

_spec = importlib.util.spec_from_file_location("watch_setup", Path(__file__).resolve().parents[1] / "scripts" / "setup.py")
assert _spec is not None and _spec.loader is not None
watch_setup: Any = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(watch_setup)

Install = Callable[[], tuple[int, str, str]]
ALL = ["ffmpeg", "ffprobe", "yt-dlp"]
READY = "[setup] created config: {config}\n[setup] ready. whisper backend: groq\n"
INSTALLED = "[setup] installed dependencies; /watch is fully set up.\n"
NO_KEY = """[setup] created config: {config}

[setup] one step left: add a Whisper API key.

  Edit {config} and set either:
    GROQ_API_KEY=...    (preferred — cheaper, faster; get one at console.groq.com/keys)
    OPENAI_API_KEY=...  (fallback; get one at platform.openai.com/api-keys)

  Without a key, /watch still works but videos without captions come back frames-only.
"""


class Machine:
    """The stand-in computer: what each stubbed step answers, and `steps`, what cmd_install did, in order."""

    def __init__(self) -> None:
        self.system = "Darwin"
        self.missing = [ALL, []]  # what each look for the binaries finds missing
        self.install: tuple[bool, str] = (True, "installed via brew: ffmpeg, yt-dlp")
        self.key: tuple[bool, str | None] = (True, "groq")
        self.steps: list[object] = []

    def check_binaries(self) -> list[str]:
        self.steps.append("look")
        return self.missing.pop(0)

    def name_system(self) -> str:
        self.steps.append("system")
        return self.system

    def install_macos(self, missing: list[str]) -> tuple[bool, str]:
        self.steps.append(("brew", missing))
        return self.install

    def scaffold_env(self) -> bool:
        self.steps.append("scaffold")
        return True

    def have_api_key(self) -> tuple[bool, str | None]:
        self.steps.append("key")
        return self.key

    def write_setup_complete(self) -> None:
        self.steps.append("complete")


def _no_command(*args: object, **_: object) -> None:
    pytest.fail(f"cmd_install ran a real command: {args}")


@pytest.fixture
def config(tmp_path: Path) -> Path:
    """The config file cmd_install names. Nothing writes it."""
    return tmp_path / "watch" / ".env"


@pytest.fixture
def machine(monkeypatch: pytest.MonkeyPatch, config: Path) -> Machine:
    """By default: a Mac with all three binaries missing, where brew installs them, and a Groq key."""
    fake = Machine()
    monkeypatch.setattr(watch_setup.platform, "system", fake.name_system)
    monkeypatch.setattr(watch_setup.subprocess, "run", _no_command)
    monkeypatch.setattr(watch_setup, "CONFIG_DIR", config.parent)
    monkeypatch.setattr(watch_setup, "CONFIG_FILE", config)
    for name in ("check_binaries", "install_macos", "scaffold_env", "have_api_key", "write_setup_complete"):
        monkeypatch.setattr(watch_setup, f"_{name}", getattr(fake, name))
    return fake


@pytest.fixture
def install(machine: Machine, capsys: pytest.CaptureFixture[str]) -> Install:
    """Run cmd_install on the stand-in computer: (its return code, its stdout, its stderr)."""

    def run() -> tuple[int, str, str]:
        code = watch_setup.cmd_install()
        out, err = capsys.readouterr()
        return code, out, err

    return run


def test_macos_installs_and_goes_on(install: Install, machine: Machine, config: Path) -> None:
    assert install() == (0, READY.format(config=config) + INSTALLED, "[setup] installed via brew: ffmpeg, yt-dlp\n")
    assert machine.steps == ["look", "system", ("brew", ALL), "look", "scaffold", "key", "complete"]


def test_macos_installs_but_has_no_key(install: Install, machine: Machine, config: Path) -> None:
    machine.key = (False, None)
    assert install() == (3, NO_KEY.format(config=config), "[setup] installed via brew: ffmpeg, yt-dlp\n")
    assert machine.steps == ["look", "system", ("brew", ALL), "look", "scaffold", "key"]


def test_macos_stops_when_the_install_fails(install: Install, machine: Machine) -> None:
    machine.install = (False, "brew install failed with exit code 1")
    assert install() == (2, "", "[setup] brew install failed with exit code 1\n")
    assert machine.steps == ["look", "system", ("brew", ALL)]


def test_macos_stops_when_something_is_still_missing(install: Install, machine: Machine) -> None:
    machine.missing = [ALL, ["ffprobe", "yt-dlp"]]
    assert install() == (2, "", "[setup] installed via brew: ffmpeg, yt-dlp\n"
                                "[setup] still missing after install: ffprobe, yt-dlp\n")
    assert machine.steps == ["look", "system", ("brew", ALL), "look"]


@pytest.mark.parametrize(("system", "missing", "stderr"), [
    ("Linux", ALL,
     "[setup] dependencies missing on Linux — please install:\n"
     "  apt: `sudo apt install ffmpeg` or dnf: `sudo dnf install ffmpeg`\n"
     "  `pipx install yt-dlp` (recommended) or `pip install --user yt-dlp`\n"),
    ("Linux", ["yt-dlp"],
     "[setup] dependencies missing on Linux — please install:\n"
     "  `pipx install yt-dlp` (recommended) or `pip install --user yt-dlp`\n"),
    ("Windows", ALL,
     "[setup] dependencies missing on Windows — please install:\n"
     "  winget: `winget install Gyan.FFmpeg`\n"
     "  winget: `winget install yt-dlp.yt-dlp` or pip: `pip install --user yt-dlp`\n"),
    ("Windows", ["ffprobe"],
     "[setup] dependencies missing on Windows — please install:\n"
     "  winget: `winget install Gyan.FFmpeg`\n"),
    ("FreeBSD", ALL,
     "[setup] unsupported platform (FreeBSD) for auto-install. Install manually:\n"
     "  missing: ffmpeg, ffprobe, yt-dlp\n"),
    ("", ["yt-dlp"],  # platform.system() gives "" when it can't tell
     "[setup] unsupported platform () for auto-install. Install manually:\n"
     "  missing: yt-dlp\n"),
])
def test_other_systems_say_what_to_install_and_stop(install: Install, machine: Machine, system: str,
                                                    missing: list[str], stderr: str) -> None:
    machine.system = system
    machine.missing = [missing]
    assert install() == (2, "", stderr)
    assert machine.steps == ["look", "system"]


@pytest.mark.parametrize("system", ["Darwin", "Linux", "Windows", "FreeBSD"])
def test_with_nothing_missing_the_system_does_not_matter(install: Install, machine: Machine, config: Path,
                                                         system: str) -> None:
    machine.system = system
    machine.missing = [[]]
    assert install() == (0, READY.format(config=config), "")
    assert machine.steps == ["look", "scaffold", "key", "complete"]
