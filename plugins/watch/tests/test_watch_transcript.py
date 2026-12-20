"""Pins how watch.py's main gets the transcript: captions first, then Whisper, and what it prints when neither gives
one (roadmap D3, order T16). Nothing live: conftest.py stubs every outside call, the transcription API's included."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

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
