"""Pins frames.py's command line: its options, their defaults, and what an unknown, repeated or broken one does
(roadmap D6, order T17).

Each test runs the file as `python frames.py ...` does, through runpy, and reads the options back from the ffmpeg
command and from the JSON it prints. Nothing live: subprocess.run and shutil.which are stubbed, so ffprobe and ffmpeg
never run.
"""
from __future__ import annotations

import json
import runpy
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

FRAMES = Path(__file__).resolve().parents[1] / "scripts" / "frames.py"
USAGE = ("usage: frames.py <video-path> <out-dir> [--fps F] [--resolution W] "
         "[--max-frames N] [--start T] [--end T]\n")
PROBE = {"streams": [{"codec_type": "video", "codec_name": "h264", "width": 1280, "height": 720}],
         "format": {"duration": "100.0", "size": "1000"}}  # a video of 100 seconds
OPTIONS = ("--fps", "--resolution", "--max-frames", "--start", "--end")

Run = Callable[..., dict[str, Any]]


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Every command frames.py ran, in order. The stand-in ffprobe answers PROBE; the stand-in ffmpeg writes two
    frames where it was told to."""
    ran: list[list[str]] = []

    def fake_run(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        ran.append(cmd)
        if cmd[0] == "ffprobe":
            return subprocess.CompletedProcess(cmd, 0, json.dumps(PROBE), "")
        for number in (1, 2):
            Path(cmd[-1] % number).touch()
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def fake_which(name: str) -> str:
        return f"/bin/{name}"

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(shutil, "which", fake_which)
    return ran


@pytest.fixture
def run_frames(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], calls: list[list[str]],
               tmp_path: Path) -> Run:
    """Run `frames.py <video> <out> <options>` with the outside commands stubbed; the JSON it printed."""

    def run(*options: str) -> dict[str, Any]:
        monkeypatch.setattr(sys, "argv", ["frames.py", str(tmp_path / "v.mp4"), str(tmp_path / "out"), *options])
        runpy.run_path(str(FRAMES), run_name="__main__")
        assert [cmd[0] for cmd in calls] == ["ffprobe", "ffmpeg"]
        return json.loads(capsys.readouterr().out)

    return run


def ffmpeg_command(folder: Path, picture: str, max_frames: str, *time_range: str) -> list[str]:
    """The whole ffmpeg command for this -vf filter, frame limit and range."""
    return ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *time_range,
            "-i", str((folder / "v.mp4").resolve()), "-vf", picture, "-frames:v", max_frames, "-q:v", "4",
            str(folder / "out" / "frame_%04d.jpg")]


@pytest.mark.parametrize(("options", "picture", "max_frames", "time_range", "fps", "target", "focused"), [
    # no option: every default
    ((), "fps=0.6,scale=512:-2", "100", (), 0.6, 60, False),
    # each option alone
    (("--fps", "0.5"), "fps=0.5,scale=512:-2", "100", (), 0.5, 50, False),
    (("--fps", "1"), "fps=1.0,scale=512:-2", "100", (), 1.0, 100, False),
    (("--fps", "0"), "fps=0.0,scale=512:-2", "100", (), 0.0, 1, False),
    # --fps is capped at MAX_FPS (2), and the target follows from the capped one
    (("--fps", "2"), "fps=2.0,scale=512:-2", "100", (), 2.0, 200, False),
    (("--fps", "5"), "fps=2.0,scale=512:-2", "100", (), 2.0, 200, False),
    (("--resolution", "256"), "fps=0.6,scale=256:-2", "100", (), 0.6, 60, False),
    (("--max-frames", "10"), "fps=0.1,scale=512:-2", "10", (), 0.1, 10, False),
    (("--start", "1:20"), "fps=2.0,scale=512:-2", "100", ("-ss", "80.000"), 2.0, 40, True),
    (("--end", "20"), "fps=2.0,scale=512:-2", "100", ("-to", "20.000"), 2.0, 40, True),
    # --max-frames also limits the budget of a range
    (("--start", "80", "--max-frames", "10"), "fps=0.5,scale=512:-2", "10", ("-ss", "80.000"), 0.5, 10, True),
    # all of them, in another order
    (("--end", "0:50", "--max-frames", "9", "--start", "10", "--fps", "0.25", "--resolution", "128"),
     "fps=0.25,scale=128:-2", "9", ("-ss", "10.000", "-to", "50.000"), 0.25, 10, True),
    # an unknown argument is skipped alone: what follows it is read as an option itself
    (("--bogus", "--fps", "0.5"), "fps=0.5,scale=512:-2", "100", (), 0.5, 50, False),
    (("--bogus", "7", "--resolution", "256", "extra"), "fps=0.6,scale=256:-2", "100", (), 0.6, 60, False),
    # neither `--name=value` nor a shortened name is a known option
    (("--fps=0.5", "--res", "256"), "fps=0.6,scale=512:-2", "100", (), 0.6, 60, False),
    # a repeated option: the last one wins
    (("--fps", "0.5", "--resolution", "64", "--fps", "0.25"), "fps=0.25,scale=64:-2", "100", (), 0.25, 25, False),
    (("--start", "10", "--start", "80"), "fps=2.0,scale=512:-2", "100", ("-ss", "80.000"), 2.0, 40, True),
])
def test_the_options_reach_ffmpeg_and_the_report(run_frames: Run, calls: list[list[str]], tmp_path: Path,
                                                 options: tuple[str, ...], picture: str, max_frames: str,
                                                 time_range: tuple[str, ...], fps: float, target: int,
                                                 focused: bool) -> None:
    report = run_frames(*options)
    assert calls[1] == ffmpeg_command(tmp_path, picture, max_frames, *time_range)
    assert (report["fps"], report["target"], report["focused"]) == (fps, target, focused)


def test_the_whole_report(run_frames: Run, tmp_path: Path) -> None:
    """The report's keys and their order, and the frames' times: counted from --start, 1/fps apart."""
    report = run_frames("--start", "10", "--fps", "0.5")
    assert list(report) == ["meta", "fps", "target", "focused", "frames"]
    assert report == {
        "meta": {"duration_seconds": 100.0, "width": 1280, "height": 720, "codec": "h264", "size_bytes": 1000,
                 "has_audio": False},
        "fps": 0.5,
        "target": 45,
        "focused": True,
        "frames": [
            {"index": 0, "timestamp_seconds": 10.0, "path": str(tmp_path / "out" / "frame_0001.jpg")},
            {"index": 1, "timestamp_seconds": 12.0, "path": str(tmp_path / "out" / "frame_0002.jpg")},
        ],
    }


@pytest.mark.parametrize("option", OPTIONS)
def test_an_option_with_no_value_raises(run_frames: Run, calls: list[list[str]], option: str) -> None:
    with pytest.raises(IndexError):
        run_frames("--resolution", "256", option)
    assert calls == []


@pytest.mark.parametrize("options", [
    ("--fps", "fast"),
    ("--resolution", "1.5"),
    ("--max-frames", "ten"),
    ("--fps", "fast", "--fps", "1"),  # each value is read as it comes, also one that a later one replaces
])
def test_a_bad_number_raises_before_anything_runs(run_frames: Run, calls: list[list[str]],
                                                  options: tuple[str, ...]) -> None:
    with pytest.raises(ValueError):
        run_frames(*options)
    assert calls == []


def test_an_option_takes_the_next_argument_whatever_it_is(run_frames: Run, calls: list[list[str]]) -> None:
    """The second --end is the value of --start, not an option of its own, which would raise for want of a value."""
    with pytest.raises(SystemExit) as stop:
        run_frames("--end", "20", "--start", "--end")
    assert stop.value.code == "Cannot parse time value: '--end' (expected SS, MM:SS, or HH:MM:SS)"
    assert [cmd[0] for cmd in calls] == ["ffprobe"]


@pytest.mark.parametrize("arguments", [(), ("v.mp4",)])
def test_fewer_than_two_arguments_prints_the_usage(monkeypatch: pytest.MonkeyPatch,
                                                   capsys: pytest.CaptureFixture[str], calls: list[list[str]],
                                                   arguments: tuple[str, ...]) -> None:
    monkeypatch.setattr(sys, "argv", ["frames.py", *arguments])
    with pytest.raises(SystemExit) as stop:
        runpy.run_path(str(FRAMES), run_name="__main__")
    assert stop.value.code == 2
    assert capsys.readouterr() == ("", USAGE)
    assert calls == []
