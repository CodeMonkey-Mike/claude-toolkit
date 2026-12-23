"""The watch plugin's test fixtures: watch.main() run with every outside call stubbed and logged, so nothing is
downloaded, probed, extracted or sent to a transcription API (roadmap D3, order T16)."""
from __future__ import annotations

import io
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))  # watch.py imports its siblings by bare name; whisper must be the file beside it
import watch  # noqa: E402

Event = tuple[object, ...]
STUBBED = ("download", "get_metadata", "extract", "parse_vtt", "load_api_key", "transcribe_video")


class _LineLog(io.StringIO):
    """A stand-in stderr that also puts each finished line in the run's event log, as ("stderr", line)."""

    def __init__(self, events: list[Event]) -> None:
        super().__init__()
        self._events = events
        self._partial = ""

    def write(self, s: str, /) -> int:
        *done, self._partial = (self._partial + s).split("\n")
        self._events.extend(("stderr", line) for line in done)
        return super().write(s)


def _stub(name: str, answers: dict[str, Any], events: list[Event]) -> Callable[..., Any]:
    """A stand-in for one outside call: it logs (name, *args[, kwargs]) and returns its answer, or raises it."""

    def call(*args: object, **kwargs: object) -> Any:
        events.append((name, *args, kwargs) if kwargs else (name, *args))
        answer = answers[name]
        if isinstance(answer, BaseException):
            raise answer
        return answer

    return call


@pytest.fixture
def events() -> list[Event]:
    """What a run did, in order: each stderr line as ("stderr", line), each outside call as (name, *args[, kwargs])."""
    return []


@pytest.fixture
def work(tmp_path: Path) -> Path:
    """The working folder the tests pass as --out-dir, resolved as watch.py resolves it."""
    return (tmp_path / "w").resolve()


@pytest.fixture
def setup_py() -> Path:
    """The installer the Whisper hints name: setup.py beside watch.py."""
    return SCRIPTS / "setup.py"


@pytest.fixture
def answers(monkeypatch: pytest.MonkeyPatch, events: list[Event]) -> dict[str, Any]:
    """What each stubbed outside call returns, or raises when it is an exception; a test changes one before it runs.
    By default: a 90-second URL video with English captions, two frames, and a Groq key."""
    found: dict[str, Any] = {
        "download": {"video_path": "/v/video.mp4", "subtitle_path": "/v/video.en.vtt", "downloaded": True,
                     "info": {"title": "A talk", "uploader": "Some One", "url": "https://example.com/v"}},
        "get_metadata": {"duration_seconds": 90.0, "width": 1280, "height": 720, "codec": "h264",
                         "size_bytes": 1000, "has_audio": True},
        "extract": [{"index": 0, "timestamp_seconds": 0.0, "path": "/f/frame_0001.jpg"},
                    {"index": 1, "timestamp_seconds": 61.5, "path": "/f/frame_0002.jpg"}],
        "parse_vtt": [{"start": 1.0, "end": 4.0, "text": "Hello there"},
                      {"start": 65.0, "end": 70.0, "text": "Later on"}],
        "load_api_key": ("groq", "test-key"),
        "transcribe_video": ([{"start": 2.0, "end": 3.0, "text": "From audio"}], "groq"),
    }
    for name in STUBBED:
        monkeypatch.setattr(watch, name, _stub(name, found, events))
    return found


@pytest.fixture
def run_watch(monkeypatch: pytest.MonkeyPatch, answers: dict[str, Any],
              events: list[Event]) -> Callable[..., tuple[object, str]]:
    """Run watch.main() on these arguments, the outside calls stubbed (asking for `answers` puts the stubs in place):
    (the return code, or the code of the SystemExit it raised; its stdout). Its stderr goes, line by line, into
    `events`."""

    def run(*argv: str) -> tuple[object, str]:
        out = io.StringIO()
        monkeypatch.setattr(sys, "argv", ["watch.py", *argv])
        monkeypatch.setattr(sys, "stdout", out)
        monkeypatch.setattr(sys, "stderr", _LineLog(events))
        try:
            code: object = watch.main()
        except SystemExit as exc:
            code = exc.code
        return code, out.getvalue()

    return run


@pytest.fixture
def frames_md(work: Path) -> str:
    """The report's Frames section for the two stubbed frames, from the blank line before its heading."""
    return ("\n## Frames\n\n"
            f"Frames live at: `{work / 'frames'}`\n\n"
            "**Read each frame path below with the Read tool to view the image.** Frames are in chronological order; "
            "`t=MM:SS` is the absolute timestamp in the source video.\n\n"
            "- `/f/frame_0001.jpg` (t=00:00)\n"
            "- `/f/frame_0002.jpg` (t=01:02)\n")


@pytest.fixture
def footer_md(work: Path) -> str:
    """The report's last lines, from the blank line before its rule."""
    return f"\n---\n_Work dir: `{work}` — delete when done._\n"


@pytest.fixture
def no_transcript_md(setup_py: Path) -> str:
    """The Transcript section when neither captions nor Whisper gave one."""
    return ("\n## Transcript\n\n"
            "_No transcript available — proceed with frames only. Captions were missing and the Whisper fallback was "
            "unavailable (no API key set, or `--no-whisper` was used). "
            f"Run `python3 {setup_py}` to enable Whisper, then re-run._\n")
