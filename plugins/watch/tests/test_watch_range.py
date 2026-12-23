"""Pins where watch.py's main stops on a bad --start or --end (after download and get_metadata, before extract), and
how it picks its working folder when --out-dir is not given (roadmap D3, order T16). Nothing live: see conftest.py."""
from __future__ import annotations

import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

Run = Callable[..., tuple[object, str]]
Events = list[tuple[object, ...]]
URL = "https://example.com/v"


@pytest.mark.parametrize(("flags", "message"), [
    (("--start=-5",), "--start must be non-negative"),
    (("--start", "30", "--end", "20"), "--end must be greater than --start"),
    (("--start", "30", "--end", "30"), "--end must be greater than --start"),
    (("--end", "20", "--start", "0:30"), "--end must be greater than --start"),
    (("--start", "100"), "--start 100.0s is past end of video (90.0s)"),
    (("--start", "1:30"), "--start 90.0s is past end of video (90.0s)"),
    (("--start", "abc"), "Cannot parse time value: 'abc' (expected SS, MM:SS, or HH:MM:SS)"),
    (("--end", "1:2:3:4"), "Cannot parse time value: '1:2:3:4' (expected SS, MM:SS, or HH:MM:SS)"),
])
def test_a_bad_range_stops_after_download_and_metadata(run_watch: Run, events: Events, work: Path,
                                                       flags: tuple[str, ...], message: str) -> None:
    code, out = run_watch(URL, *flags, "--out-dir", str(work))
    assert code == message
    assert out == ""
    assert events == [
        ("stderr", f"[watch] working dir: {work}"),
        ("stderr", "[watch] downloading via yt-dlp…"),
        ("download", URL, work / "download"),
        ("get_metadata", "/v/video.mp4"),
    ]


def test_a_start_past_an_unknown_length_goes_on(run_watch: Run, answers: dict[str, Any], events: Events,
                                                work: Path) -> None:
    """A video whose length ffprobe can't tell (0 s) isn't checked against --start: the run goes on to extract, over
    a range that ends at the 0 s length."""
    answers["get_metadata"]["duration_seconds"] = 0.0
    code, _ = run_watch(URL, "--start", "100", "--out-dir", str(work))
    assert code == 0
    assert events[4:6] == [
        ("stderr", "[watch] extracting ~2 frames at 2.000 fps over 01:40-00:00 (0.0s)…"),
        ("extract", "/v/video.mp4", work / "frames",
         {"fps": 2.0, "resolution": 512, "max_frames": 80, "start_seconds": 100.0, "end_seconds": None}),
    ]


def test_with_no_out_dir_it_makes_a_temp_folder(run_watch: Run, monkeypatch: pytest.MonkeyPatch, events: Events,
                                                work: Path, frames_md: str, footer_md: str) -> None:
    """With no --out-dir the working folder is tempfile.mkdtemp(prefix="watch-"), used as it is and made if missing.
    The stub returns the tests' usual folder, so the report's paths are the usual ones."""
    made: list[dict[str, object]] = []

    def fake_mkdtemp(**kwargs: object) -> str:
        made.append(kwargs)
        return str(work)

    monkeypatch.setattr(tempfile, "mkdtemp", fake_mkdtemp)
    code, out = run_watch(URL)
    assert code == 0
    assert made == [{"prefix": "watch-"}]
    assert work.is_dir()
    assert events[:3] == [
        ("stderr", f"[watch] working dir: {work}"),
        ("stderr", "[watch] downloading via yt-dlp…"),
        ("download", URL, work / "download"),
    ]
    assert out.endswith(frames_md + "\n## Transcript\n\n_Source: captions._\n\n```\n[00:01] Hello there\n"
                        "[01:05] Later on\n```\n" + footer_md)
