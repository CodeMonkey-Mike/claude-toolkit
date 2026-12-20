"""Pins how watch.py's main gets the transcript: captions first, then Whisper, and what it prints when neither gives
one (roadmap D3, order T16). Nothing live: conftest.py stubs every outside call, the transcription API's included."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import watch  # conftest.py puts the scripts folder on sys.path

Run = Callable[..., tuple[object, str]]
Events = list[tuple[object, ...]]
URL = "https://example.com/v"
FULL: dict[str, object] = {"fps": 60 / 90, "resolution": 512, "max_frames": 80, "start_seconds": None, "end_seconds": None}
FULL_FRAMES = "- **Frames:** 2 @ 0.667 fps, full mode (budget 60, max 80)\n- **Frame size:** 512px wide\n"
NONE_AVAILABLE = "- **Transcript:** none available\n"


def header(focus_range: str = "") -> str:
    """The report's first lines for the default stubbed video, with a Focus range line when one is given."""
    focus = f"- **Focus range:** {focus_range}\n" if focus_range else ""
    return ("\n# watch: video report\n\n"
            "- **Source:** https://example.com/v\n"
            "- **Title:** A talk\n"
            "- **Uploader:** Some One\n"
            "- **Duration:** 01:30 (90.0s)\n"
            + focus
            + "- **Resolution:** 1280x720 (h264)\n")


def start_events(work: Path, extracting: str = "~60 frames at 0.667 fps over full 90.0s",
                 extract_kwargs: dict[str, object] | None = None) -> Events:
    """The events every run below begins with, through the stubbed extract (the full video by default)."""
    return [
        ("stderr", f"[watch] working dir: {work}"),
        ("stderr", "[watch] downloading via yt-dlp…"),
        ("download", URL, work / "download"),
        ("get_metadata", "/v/video.mp4"),
        ("stderr", f"[watch] extracting {extracting}…"),
        ("extract", "/v/video.mp4", work / "frames", extract_kwargs or FULL),
    ]


def test_captions_that_fail_to_parse_fall_to_whisper(run_watch: Run, answers: dict[str, Any], events: Events,
                                                     work: Path, frames_md: str, footer_md: str) -> None:
    answers["parse_vtt"] = ValueError("bad cue on line 3")
    code, out = run_watch(URL, "--out-dir", str(work))
    assert code == 0
    assert events == [
        *start_events(work),
        ("parse_vtt", "/v/video.en.vtt"),
        ("stderr", "[watch] subtitle parse failed: bad cue on line 3"),
        ("load_api_key", None),
        ("transcribe_video", "/v/video.mp4", work / "audio.mp3", {"backend": "groq", "api_key": "test-key"}),
    ]
    assert out == (
        header() + FULL_FRAMES + "- **Transcript:** 1 segments (via whisper (groq))\n"
        + frames_md
        + "\n## Transcript\n\n_Source: whisper (groq)._\n\n```\n[00:02] From audio\n```\n"
        + footer_md
    )


def test_whisper_on_a_focused_range_with_no_captions(run_watch: Run, answers: dict[str, Any], events: Events,
                                                     work: Path, frames_md: str, footer_md: str) -> None:
    """--whisper openai asks for that key only; the source names the backend Whisper says it used."""
    answers["download"]["subtitle_path"] = None
    answers["load_api_key"] = ("openai", "other-key")
    answers["transcribe_video"] = ([{"start": 2.0, "end": 3.0, "text": "Before"},
                                    {"start": 65.0, "end": 66.0, "text": "In range"}], "openai")
    code, out = run_watch(URL, "--start", "60", "--end", "80", "--whisper", "openai", "--out-dir", str(work))
    assert code == 0
    assert events == [
        *start_events(work, "~40 frames at 2.000 fps over 01:00-01:20 (20.0s)",
                      {**FULL, "fps": 2.0, "start_seconds": 60.0, "end_seconds": 80.0}),
        ("load_api_key", "openai"),
        ("transcribe_video", "/v/video.mp4", work / "audio.mp3", {"backend": "openai", "api_key": "other-key"}),
    ]
    assert out == (
        header("01:00 → 01:20 (20.0s)")
        + "- **Frames:** 2 @ 2.000 fps, focused mode (budget 40, max 80)\n- **Frame size:** 512px wide\n"
        + "- **Transcript:** 1 segments in range (via whisper (openai))\n"
        + frames_md
        + "\n## Transcript\n\n_Source: whisper (openai). Filtered to 01:00 → 01:20:_\n\n```\n[01:05] In range\n```\n"
        + footer_md
    )


def test_whisper_failing_leaves_no_transcript(run_watch: Run, answers: dict[str, Any], events: Events, work: Path,
                                              frames_md: str, footer_md: str, no_transcript_md: str) -> None:
    answers["download"]["subtitle_path"] = None
    answers["transcribe_video"] = SystemExit("Whisper returned no transcript segments")
    code, out = run_watch(URL, "--out-dir", str(work))
    assert code == 0
    assert events == [
        *start_events(work),
        ("load_api_key", None),
        ("transcribe_video", "/v/video.mp4", work / "audio.mp3", {"backend": "groq", "api_key": "test-key"}),
        ("stderr", "[watch] whisper fallback failed: Whisper returned no transcript segments"),
    ]
    assert out == header() + FULL_FRAMES + NONE_AVAILABLE + frames_md + no_transcript_md + footer_md


@pytest.mark.parametrize(("flags", "asked", "hint"), [
    ((), None, "no subtitles and no Whisper API key found"),
    (("--whisper", "groq"), "groq", "--whisper groq was set but the matching API key is missing"),
])
def test_no_key_gives_a_hint_naming_setup_py(run_watch: Run, answers: dict[str, Any], events: Events, work: Path,
                                             setup_py: Path, frames_md: str, footer_md: str, no_transcript_md: str,
                                             flags: tuple[str, ...], asked: str | None, hint: str) -> None:
    answers["download"]["subtitle_path"] = None
    answers["load_api_key"] = (None, None)
    code, out = run_watch(URL, *flags, "--out-dir", str(work))
    assert code == 0
    assert events == [
        *start_events(work),
        ("load_api_key", asked),
        ("stderr", f"[watch] {hint} — run `python3 {setup_py}` to enable the Whisper fallback"),
    ]
    assert out == header() + FULL_FRAMES + NONE_AVAILABLE + frames_md + no_transcript_md + footer_md


def test_no_whisper_never_asks_for_a_key(run_watch: Run, answers: dict[str, Any], events: Events, work: Path,
                                         frames_md: str, footer_md: str, no_transcript_md: str) -> None:
    answers["download"]["subtitle_path"] = None
    code, out = run_watch(URL, "--no-whisper", "--out-dir", str(work))
    assert code == 0
    assert events == start_events(work)
    assert out == header() + FULL_FRAMES + NONE_AVAILABLE + frames_md + no_transcript_md + footer_md


NOTHING_IN_RANGE_EXTRACT: dict[str, object] = {**FULL, "fps": 2.0, "start_seconds": 10.0, "end_seconds": 20.0}
NOTHING_IN_RANGE = ("- **Frames:** 2 @ 2.000 fps, focused mode (budget 20, max 80)\n- **Frame size:** 512px wide\n"
                    + NONE_AVAILABLE)
NO_LINE_FELL_INSIDE = "\n## Transcript\n\n_No transcript lines fell inside 00:10 → 00:20._\n"


def test_captions_with_no_line_in_the_range(run_watch: Run, events: Events, work: Path, frames_md: str,
                                            footer_md: str) -> None:
    """Captions with nothing in 00:10-00:20 give no transcript, and the report says so for the range."""
    code, out = run_watch(URL, "--start", "10", "--end", "20", "--no-whisper", "--out-dir", str(work))
    assert code == 0
    assert events == [
        *start_events(work, "~20 frames at 2.000 fps over 00:10-00:20 (10.0s)", NOTHING_IN_RANGE_EXTRACT),
        ("parse_vtt", "/v/video.en.vtt"),
    ]
    assert out == header("00:10 → 00:20 (10.0s)") + NOTHING_IN_RANGE + frames_md + NO_LINE_FELL_INSIDE + footer_md


def test_a_focused_range_with_no_captions_has_no_transcript(run_watch: Run, answers: dict[str, Any], events: Events,
                                                           work: Path, frames_md: str, footer_md: str,
                                                           no_transcript_md: str) -> None:
    """With no captions at all, a focused run says no transcript is available, not that no line fell inside."""
    answers["download"]["subtitle_path"] = None
    code, out = run_watch(URL, "--start", "10", "--end", "20", "--no-whisper", "--out-dir", str(work))
    assert code == 0
    assert events == start_events(work, "~20 frames at 2.000 fps over 00:10-00:20 (10.0s)", NOTHING_IN_RANGE_EXTRACT)
    assert out == header("00:10 → 00:20 (10.0s)") + NOTHING_IN_RANGE + frames_md + no_transcript_md + footer_md


def test_captions_with_no_line_in_the_range_try_whisper(run_watch: Run, answers: dict[str, Any], events: Events,
                                                        work: Path, setup_py: Path, frames_md: str,
                                                        footer_md: str) -> None:
    """Without --no-whisper, Whisper is tried; with no key the hint says there are no subtitles, though there are."""
    answers["load_api_key"] = (None, None)
    code, out = run_watch(URL, "--start", "10", "--end", "20", "--out-dir", str(work))
    assert code == 0
    assert events == [
        *start_events(work, "~20 frames at 2.000 fps over 00:10-00:20 (10.0s)", NOTHING_IN_RANGE_EXTRACT),
        ("parse_vtt", "/v/video.en.vtt"),
        ("load_api_key", None),
        ("stderr", f"[watch] no subtitles and no Whisper API key found — run `python3 {setup_py}` to enable the "
                   "Whisper fallback"),
    ]
    assert out == header("00:10 → 00:20 (10.0s)") + NOTHING_IN_RANGE + frames_md + NO_LINE_FELL_INSIDE + footer_md


def fail_first_call(monkeypatch: pytest.MonkeyPatch, events: Events, name: str, error: BaseException) -> None:
    """Make watch's own `name` (filter_range or format_transcript, which conftest.py leaves real) log each call as
    (name, *args) and raise `error` the first time; later calls go to the real function."""
    real: Callable[..., object] = getattr(watch, name)
    calls: list[tuple[object, ...]] = []

    def flaky(*args: object) -> object:
        events.append((name, *args))
        calls.append(args)
        if len(calls) == 1:
            raise error
        return real(*args)

    monkeypatch.setattr(watch, name, flaky)


def whisper_calls(work: Path) -> Events:
    """The two Whisper calls with the default Groq key, the audio file in this run's working folder."""
    return [("load_api_key", None),
            ("transcribe_video", "/v/video.mp4", work / "audio.mp3", {"backend": "groq", "api_key": "test-key"})]


def test_captions_whose_text_fails_keep_their_segments(run_watch: Run, answers: dict[str, Any], events: Events,
                                                       work: Path, monkeypatch: pytest.MonkeyPatch, frames_md: str,
                                                       footer_md: str, no_transcript_md: str) -> None:
    """The one try holds the parse, the range and the text: when only the text fails, the parsed segments stay, so
    Whisper is not tried, and the report counts segments it has no text for."""
    fail_first_call(monkeypatch, events, "format_transcript", ValueError("bad cue text"))
    code, out = run_watch(URL, "--out-dir", str(work))
    assert code == 0
    assert events == [
        *start_events(work),
        ("parse_vtt", "/v/video.en.vtt"),
        ("format_transcript", answers["parse_vtt"]),
        ("stderr", "[watch] subtitle parse failed: bad cue text"),
    ]
    assert out == (header() + FULL_FRAMES + "- **Transcript:** 2 segments (via captions)\n"
                   + frames_md + no_transcript_md + footer_md)


def test_whisper_text_failing_keeps_whisper_segments(run_watch: Run, answers: dict[str, Any], events: Events,
                                                     work: Path, monkeypatch: pytest.MonkeyPatch, frames_md: str,
                                                     footer_md: str, no_transcript_md: str) -> None:
    """The Whisper try holds the text too: a SystemExit from it is a failed fallback and the run goes on, with
    Whisper's segments kept and no text, so the report counts them as via captions."""
    answers["download"]["subtitle_path"] = None
    fail_first_call(monkeypatch, events, "format_transcript", SystemExit("cannot format"))
    code, out = run_watch(URL, "--out-dir", str(work))
    assert code == 0
    assert events == [
        *start_events(work),
        *whisper_calls(work),
        ("format_transcript", answers["transcribe_video"][0]),
        ("stderr", "[watch] whisper fallback failed: cannot format"),
    ]
    assert out == (header() + FULL_FRAMES + "- **Transcript:** 1 segments (via captions)\n"
                   + frames_md + no_transcript_md + footer_md)


def test_whisper_range_failing_is_a_failed_fallback(run_watch: Run, answers: dict[str, Any], events: Events,
                                                    work: Path, monkeypatch: pytest.MonkeyPatch, frames_md: str,
                                                    footer_md: str, no_transcript_md: str) -> None:
    """The Whisper try holds the range too: a SystemExit from it is a failed fallback, and no transcript is left."""
    answers["download"]["subtitle_path"] = None
    fail_first_call(monkeypatch, events, "filter_range", SystemExit("cannot filter"))
    code, out = run_watch(URL, "--start", "10", "--end", "20", "--out-dir", str(work))
    assert code == 0
    assert events == [
        *start_events(work, "~20 frames at 2.000 fps over 00:10-00:20 (10.0s)", NOTHING_IN_RANGE_EXTRACT),
        *whisper_calls(work),
        ("filter_range", answers["transcribe_video"][0], 10.0, 20.0),
        ("stderr", "[watch] whisper fallback failed: cannot filter"),
    ]
    assert out == header("00:10 → 00:20 (10.0s)") + NOTHING_IN_RANGE + frames_md + no_transcript_md + footer_md


def test_captions_whose_range_fails_fall_to_whisper(run_watch: Run, answers: dict[str, Any], events: Events,
                                                    work: Path, monkeypatch: pytest.MonkeyPatch, frames_md: str,
                                                    footer_md: str) -> None:
    """The captions' try holds the range too: when it fails, no caption segment is kept, so Whisper is tried."""
    answers["transcribe_video"] = ([{"start": 12.0, "end": 13.0, "text": "In range"}], "groq")
    fail_first_call(monkeypatch, events, "filter_range", ValueError("bad range"))
    code, out = run_watch(URL, "--start", "10", "--end", "20", "--out-dir", str(work))
    assert code == 0
    assert events == [
        *start_events(work, "~20 frames at 2.000 fps over 00:10-00:20 (10.0s)", NOTHING_IN_RANGE_EXTRACT),
        ("parse_vtt", "/v/video.en.vtt"),
        ("filter_range", answers["parse_vtt"], 10.0, 20.0),
        ("stderr", "[watch] subtitle parse failed: bad range"),
        *whisper_calls(work),
        ("filter_range", answers["transcribe_video"][0], 10.0, 20.0),
    ]
    assert out == (
        header("00:10 → 00:20 (10.0s)")
        + "- **Frames:** 2 @ 2.000 fps, focused mode (budget 20, max 80)\n- **Frame size:** 512px wide\n"
        + "- **Transcript:** 1 segments in range (via whisper (groq))\n"
        + frames_md
        + "\n## Transcript\n\n_Source: whisper (groq). Filtered to 00:10 → 00:20:_\n\n```\n[00:12] In range\n```\n"
        + footer_md
    )


def answer_in_turn(monkeypatch: pytest.MonkeyPatch, events: Events, name: str, outcomes: list[object]) -> None:
    """Make watch's own `name` log each call as (name, *args) and give the next of `outcomes`: raised when it is an
    exception, else returned."""

    def in_turn(*args: object) -> object:
        events.append((name, *args))
        outcome = outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    monkeypatch.setattr(watch, name, in_turn)


CAPTIONS_ONLY_SOURCE = "\n## Transcript\n\n_Source: captions._\n\n```\n{}\n```\n"


def test_whisper_text_failing_keeps_the_captions_text_and_source(run_watch: Run, answers: dict[str, Any],
                                                                 events: Events, work: Path,
                                                                 monkeypatch: pytest.MonkeyPatch, frames_md: str,
                                                                 footer_md: str) -> None:
    """Captions with no segment but a text, then Whisper's text failing: Whisper's segments are kept beside the
    captions' text and source, as the old code's variables were."""
    answers["parse_vtt"] = []
    answer_in_turn(monkeypatch, events, "format_transcript", ["caption text", SystemExit("cannot format")])
    code, out = run_watch(URL, "--out-dir", str(work))
    assert code == 0
    assert events == [
        *start_events(work),
        ("parse_vtt", "/v/video.en.vtt"),
        ("format_transcript", []),
        *whisper_calls(work),
        ("format_transcript", answers["transcribe_video"][0]),
        ("stderr", "[watch] whisper fallback failed: cannot format"),
    ]
    assert out == (header() + FULL_FRAMES + "- **Transcript:** 1 segments (via captions)\n"
                   + frames_md + CAPTIONS_ONLY_SOURCE.format("caption text") + footer_md)


class _UnnamedBackend:
    """A backend name Whisper gives back that can't be put in text: formatting it raises SystemExit."""

    def __format__(self, format_spec: str, /) -> str:
        raise SystemExit("cannot name the backend")


def test_whisper_source_failing_keeps_whisper_text(run_watch: Run, answers: dict[str, Any], events: Events,
                                                   work: Path, frames_md: str, footer_md: str) -> None:
    """The old code set Whisper's text before it named the source: when naming it fails, the text stays, with no
    source, so the report labels it captions."""
    answers["download"]["subtitle_path"] = None
    answers["transcribe_video"] = ([{"start": 2.0, "end": 3.0, "text": "From audio"}], _UnnamedBackend())
    code, out = run_watch(URL, "--out-dir", str(work))
    assert code == 0
    assert events == [
        *start_events(work),
        *whisper_calls(work),
        ("stderr", "[watch] whisper fallback failed: cannot name the backend"),
    ]
    assert out == (header() + FULL_FRAMES + "- **Transcript:** 1 segments (via captions)\n"
                   + frames_md + CAPTIONS_ONLY_SOURCE.format("[00:02] From audio") + footer_md)
