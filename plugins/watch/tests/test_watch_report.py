"""Pins what watch.py's main prints and calls for a video with captions: the full video, a focused range, --fps,
--max-frames, the long-video warning, and the header facts that are there or not (roadmap D3, order T16).

Nothing live: conftest.py stubs download, get_metadata, extract, parse_vtt, load_api_key and transcribe_video.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

Run = Callable[..., tuple[object, str]]
Events = list[tuple[object, ...]]
URL = "https://example.com/v"
CAPTIONS_MD = "\n## Transcript\n\n_Source: captions._\n\n```\n[00:01] Hello there\n[01:05] Later on\n```\n"


def test_full_video_with_captions(run_watch: Run, events: Events, work: Path, frames_md: str,
                                  footer_md: str) -> None:
    code, out = run_watch(URL, "--out-dir", str(work))
    assert code == 0
    assert events == [
        ("stderr", f"[watch] working dir: {work}"),
        ("stderr", "[watch] downloading via yt-dlp…"),
        ("download", URL, work / "download"),
        ("get_metadata", "/v/video.mp4"),
        ("stderr", "[watch] extracting ~60 frames at 0.667 fps over full 90.0s…"),
        ("extract", "/v/video.mp4", work / "frames",
         {"fps": 60 / 90, "resolution": 512, "max_frames": 80, "start_seconds": None, "end_seconds": None}),
        ("parse_vtt", "/v/video.en.vtt"),
    ]
    assert work.is_dir()
    assert out == (
        "\n# watch: video report\n\n"
        "- **Source:** https://example.com/v\n"
        "- **Title:** A talk\n"
        "- **Uploader:** Some One\n"
        "- **Duration:** 01:30 (90.0s)\n"
        "- **Resolution:** 1280x720 (h264)\n"
        "- **Frames:** 2 @ 0.667 fps, full mode (budget 60, max 80)\n"
        "- **Frame size:** 512px wide\n"
        "- **Transcript:** 2 segments (via captions)\n"
        + frames_md + CAPTIONS_MD + footer_md
    )


def test_focused_range_of_a_long_local_file(run_watch: Run, answers: dict[str, Any], events: Events, work: Path,
                                            frames_md: str, footer_md: str) -> None:
    """A focused run filters the captions to the range, and gets no long-video warning even past 10 minutes."""
    answers["get_metadata"]["duration_seconds"] = 700.0
    code, out = run_watch("clip.mp4", "--start", "1:00", "--end", "1:20", "--resolution", "256",
                          "--out-dir", str(work))
    assert code == 0
    assert events == [
        ("stderr", f"[watch] working dir: {work}"),
        ("stderr", "[watch] using local file…"),
        ("download", "clip.mp4", work / "download"),
        ("get_metadata", "/v/video.mp4"),
        ("stderr", "[watch] extracting ~40 frames at 2.000 fps over 01:00-01:20 (20.0s)…"),
        ("extract", "/v/video.mp4", work / "frames",
         {"fps": 2.0, "resolution": 256, "max_frames": 80, "start_seconds": 60.0, "end_seconds": 80.0}),
        ("parse_vtt", "/v/video.en.vtt"),
    ]
    assert out == (
        "\n# watch: video report\n\n"
        "- **Source:** clip.mp4\n"
        "- **Title:** A talk\n"
        "- **Uploader:** Some One\n"
        "- **Duration:** 11:40 (700.0s)\n"
        "- **Focus range:** 01:00 → 01:20 (20.0s)\n"
        "- **Resolution:** 1280x720 (h264)\n"
        "- **Frames:** 2 @ 2.000 fps, focused mode (budget 40, max 80)\n"
        "- **Frame size:** 256px wide\n"
        "- **Transcript:** 1 segments in range (via captions)\n"
        + frames_md
        + "\n## Transcript\n\n_Source: captions. Filtered to 01:00 → 01:20:_\n\n```\n[01:05] Later on\n```\n"
        + footer_md
    )


def test_fps_override_is_capped_and_the_budget_recomputed(run_watch: Run, events: Events, work: Path,
                                                          frames_md: str, footer_md: str) -> None:
    """--fps 5 runs at MAX_FPS (2.0), and the budget becomes 2.0 x 90 s = 180, over --max-frames: not capped."""
    code, out = run_watch(URL, "--fps", "5", "--out-dir", str(work))
    assert code == 0
    assert events[4:6] == [
        ("stderr", "[watch] extracting ~180 frames at 2.000 fps over full 90.0s…"),
        ("extract", "/v/video.mp4", work / "frames",
         {"fps": 2.0, "resolution": 512, "max_frames": 80, "start_seconds": None, "end_seconds": None}),
    ]
    assert out == (
        "\n# watch: video report\n\n"
        "- **Source:** https://example.com/v\n"
        "- **Title:** A talk\n"
        "- **Uploader:** Some One\n"
        "- **Duration:** 01:30 (90.0s)\n"
        "- **Resolution:** 1280x720 (h264)\n"
        "- **Frames:** 2 @ 2.000 fps, full mode (budget 180, max 80)\n"
        "- **Frame size:** 512px wide\n"
        "- **Transcript:** 2 segments (via captions)\n"
        + frames_md + CAPTIONS_MD + footer_md
    )


def test_max_frames_is_capped_at_100_and_a_long_video_warns(run_watch: Run, answers: dict[str, Any],
                                                            events: Events, work: Path, frames_md: str,
                                                            footer_md: str) -> None:
    answers["get_metadata"]["duration_seconds"] = 700.0
    code, out = run_watch(URL, "--max-frames", "500", "--out-dir", str(work))
    assert code == 0
    assert events[4:6] == [
        ("stderr", "[watch] extracting ~100 frames at 0.143 fps over full 700.0s…"),
        ("extract", "/v/video.mp4", work / "frames",
         {"fps": 100 / 700, "resolution": 512, "max_frames": 100, "start_seconds": None, "end_seconds": None}),
    ]
    assert out == (
        "\n# watch: video report\n\n"
        "- **Source:** https://example.com/v\n"
        "- **Title:** A talk\n"
        "- **Uploader:** Some One\n"
        "- **Duration:** 11:40 (700.0s)\n"
        "- **Resolution:** 1280x720 (h264)\n"
        "- **Frames:** 2 @ 0.143 fps, full mode (budget 100, max 100)\n"
        "- **Frame size:** 512px wide\n"
        "- **Transcript:** 2 segments (via captions)\n"
        "\n"
        "> **Warning:** This is a 11-minute video. Frame coverage is sparse at this length — accuracy degrades "
        "noticeably on anything over 10 minutes. For better results, re-run with `--start HH:MM:SS --end HH:MM:SS` "
        "to zoom into a specific section.\n"
        + frames_md + CAPTIONS_MD + footer_md
    )


def test_no_title_uploader_or_resolution_and_ten_minutes_does_not_warn(
        run_watch: Run, answers: dict[str, Any], events: Events, work: Path, frames_md: str,
        footer_md: str) -> None:
    """No title or uploader, a width with no height (no Resolution line), and exactly 600 s: no warning."""
    answers["download"]["info"] = {"url": URL}
    answers["get_metadata"].update(duration_seconds=600.0, width=640, height=None)
    code, out = run_watch(URL, "--out-dir", str(work))
    assert code == 0
    assert events[4] == ("stderr", "[watch] extracting ~80 frames at 0.133 fps over full 600.0s…")
    assert out == (
        "\n# watch: video report\n\n"
        "- **Source:** https://example.com/v\n"
        "- **Duration:** 10:00 (600.0s)\n"
        "- **Frames:** 2 @ 0.133 fps, full mode (budget 80, max 80)\n"
        "- **Frame size:** 512px wide\n"
        "- **Transcript:** 2 segments (via captions)\n"
        + frames_md + CAPTIONS_MD + footer_md
    )


def test_a_title_without_uploader_and_no_codec(run_watch: Run, answers: dict[str, Any], work: Path,
                                              frames_md: str, footer_md: str) -> None:
    answers["download"]["info"] = {"title": "clip.mp4", "url": "/abs/clip.mp4"}
    answers["get_metadata"].update(width=640, height=360, codec=None)
    code, out = run_watch("clip.mp4", "--out-dir", str(work))
    assert code == 0
    assert out == (
        "\n# watch: video report\n\n"
        "- **Source:** clip.mp4\n"
        "- **Title:** clip.mp4\n"
        "- **Duration:** 01:30 (90.0s)\n"
        "- **Resolution:** 640x360 (unknown codec)\n"
        "- **Frames:** 2 @ 0.667 fps, full mode (budget 60, max 80)\n"
        "- **Frame size:** 512px wide\n"
        "- **Transcript:** 2 segments (via captions)\n"
        + frames_md + CAPTIONS_MD + footer_md
    )
