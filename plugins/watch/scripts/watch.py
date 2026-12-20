#!/usr/bin/env python3
"""/watch entry point: download video, extract frames, parse transcript.

Prints a markdown report to stdout listing frame paths + transcript. Claude
then Reads each frame path to see the video.
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from frames import Frame
    from transcribe import Segment


SCRIPT_DIR = Path(__file__).parent.resolve()
sys.path.insert(0, str(SCRIPT_DIR))

from download import download, is_url  # noqa: E402
from frames import MAX_FPS, auto_fps, auto_fps_focus, extract, format_time, get_metadata, parse_time  # noqa: E402
from transcribe import filter_range, format_transcript, parse_vtt  # noqa: E402
from whisper import load_api_key, transcribe_video  # noqa: E402


class Span(NamedTuple):
    """The part of the video to watch: --start and --end in seconds (None when not given), in a video this long."""

    start: float | None
    end: float | None
    full_duration: float

    @property
    def focused(self) -> bool:
        return self.start is not None or self.end is not None

    @property
    def effective_start(self) -> float:
        return self.start if self.start is not None else 0.0

    @property
    def effective_end(self) -> float:
        return self.end if self.end is not None else self.full_duration

    @property
    def effective_duration(self) -> float:
        return max(0.0, self.effective_end - self.effective_start)


class Transcript(NamedTuple):
    """The transcript's segments (those in the span), its text, and where it came from."""

    segments: list[Segment]
    text: str | None
    source: str | None


def _parse_args() -> argparse.Namespace:
    """The command line: the video, how to sample its frames, and how to get its transcript."""
    ap = argparse.ArgumentParser(
        prog="watch",
        description="Download a video, extract auto-scaled frames, and surface the transcript.",
    )
    ap.add_argument("source", help="Video URL or local file path")
    ap.add_argument("--max-frames", type=int, default=80, help="Cap on frame count (default 80, hard max 100)")
    ap.add_argument("--resolution", type=int, default=512, help="Frame width in pixels (default 512)")
    ap.add_argument("--fps", type=float, default=None, help="Override auto-fps")
    ap.add_argument("--start", type=str, default=None, help="Range start (SS, MM:SS, or HH:MM:SS)")
    ap.add_argument("--end", type=str, default=None, help="Range end (SS, MM:SS, or HH:MM:SS)")
    ap.add_argument("--out-dir", type=str, default=None, help="Working directory (default: tmp)")
    ap.add_argument(
        "--no-whisper",
        action="store_true",
        help="Disable Whisper fallback. Report frames-only if no captions available.",
    )
    ap.add_argument(
        "--whisper",
        choices=["groq", "openai"],
        default=None,
        help="Force a specific Whisper backend. Default: prefer Groq, fall back to OpenAI.",
    )
    return ap.parse_args()


def _make_work_dir(out_dir: str | None) -> Path:
    """The working folder: --out-dir when given, else a new temp folder; made if it is missing."""
    if out_dir:
        work = Path(out_dir).expanduser().resolve()
    else:
        work = Path(tempfile.mkdtemp(prefix="watch-"))
    work.mkdir(parents=True, exist_ok=True)
    return work


def _read_span(start: str | None, end: str | None, full_duration: float) -> Span:
    """The span --start and --end ask for; SystemExit when it is not a range inside this video."""
    start_sec = parse_time(start)
    end_sec = parse_time(end)

    if start_sec is not None and start_sec < 0:
        raise SystemExit("--start must be non-negative")
    if end_sec is not None and start_sec is not None and end_sec <= start_sec:
        raise SystemExit("--end must be greater than --start")
    if full_duration > 0 and start_sec is not None and start_sec >= full_duration:
        raise SystemExit(f"--start {start_sec:.1f}s is past end of video ({full_duration:.1f}s)")
    return Span(start_sec, end_sec, full_duration)


def _frame_rate(span: Span, max_frames: int, fps_override: float | None) -> tuple[float, int]:
    """The fps and the frame budget: scaled to the span's length, or --fps (at most MAX_FPS) when it is given."""
    if span.focused:
        fps, target = auto_fps_focus(span.effective_duration, max_frames=max_frames)
    else:
        fps, target = auto_fps(span.effective_duration, max_frames=max_frames)
    if fps_override is not None:
        fps = min(fps_override, MAX_FPS)
        target = max(1, int(round(fps * span.effective_duration)))
    return fps, target


def _describe_span(span: Span) -> str:
    """The span for the progress line: its start and end when focused, else the whole video's length."""
    if span.focused:
        return f"{format_time(span.effective_start)}-{format_time(span.effective_end)} ({span.effective_duration:.1f}s)"
    return f"full {span.effective_duration:.1f}s"


def _in_span(segments: list[Segment], span: Span) -> list[Segment]:
    """The segments that overlap a focused span; all of them for the whole video."""
    return filter_range(segments, span.start, span.end) if span.focused else segments


def _captions(subtitle_path: str | None, span: Span) -> Transcript:
    """The transcript from the downloaded captions; an empty one when there are none or they don't parse, and their
    segments with no text or source when only the text fails."""
    if not subtitle_path:
        return Transcript([], None, None)
    segments: list[Segment] = []
    try:
        segments = _in_span(parse_vtt(subtitle_path), span)
        return Transcript(segments, format_transcript(segments), "captions")
    except Exception as exc:
        print(f"[watch] subtitle parse failed: {exc}", file=sys.stderr)
        return Transcript(segments, None, None)


def _no_key_hint(backend_choice: str | None) -> str:
    """The stderr line that says Whisper has no API key, and how to add one."""
    hint = (
        f"--whisper {backend_choice} was set but the matching API key is missing"
        if backend_choice else
        "no subtitles and no Whisper API key found"
    )
    setup_py = SCRIPT_DIR / "setup.py"
    return f"[watch] {hint} — run `python3 {setup_py}` to enable the Whisper fallback"


def _whisper(video_path: str, work: Path, span: Span, backend_choice: str | None,
             captions: Transcript) -> Transcript:
    """The transcript from the Whisper API, its audio in the working folder. When there is no key or it fails, the
    reason goes to stderr and the captions' transcript stays, with Whisper's segments and then its text in place of
    theirs once Whisper has given them."""
    backend, api_key = load_api_key(backend_choice)
    if not (backend and api_key):
        print(_no_key_hint(backend_choice), file=sys.stderr)
        return captions
    segments, text = captions.segments, captions.text
    try:
        all_segments, used_backend = transcribe_video(
            video_path,
            work / "audio.mp3",
            backend=backend,
            api_key=api_key,
        )
        segments = _in_span(all_segments, span)
        text = format_transcript(segments)
        return Transcript(segments, text, f"whisper ({used_backend})")
    except SystemExit as exc:
        print(f"[watch] whisper fallback failed: {exc}", file=sys.stderr)
        return Transcript(segments, text, captions.source)


def _get_transcript(subtitle_path: str | None, video_path: str, work: Path, span: Span, no_whisper: bool,
                    backend_choice: str | None) -> Transcript:
    """Captions first; Whisper when they give no segment in the span, unless --no-whisper."""
    captions = _captions(subtitle_path, span)
    if captions.segments or no_whisper:
        return captions
    return _whisper(video_path, work, span, backend_choice, captions)


def _print_video_facts(source: str, title: str | None, uploader: str | None, span: Span) -> None:
    """The report's first facts: the source, its title and uploader when known, its length, and the focus range."""
    print(f"- **Source:** {source}")
    if title:
        print(f"- **Title:** {title}")
    if uploader:
        print(f"- **Uploader:** {uploader}")
    print(f"- **Duration:** {format_time(span.full_duration)} ({span.full_duration:.1f}s)")
    if span.focused:
        print(
            f"- **Focus range:** {format_time(span.effective_start)} → {format_time(span.effective_end)} "
            f"({span.effective_duration:.1f}s)"
        )


def _print_resolution(width: int | None, height: int | None, codec: str | None) -> None:
    """The Resolution fact, when the video's width and height are known."""
    if width and height:
        print(f"- **Resolution:** {width}x{height} ({codec or 'unknown codec'})")


def _print_frame_facts(frame_count: int, fps: float, target: int, max_frames: int, resolution: int,
                       focused: bool) -> None:
    """The Frames and Frame size facts."""
    mode = "focused" if focused else "full"
    print(f"- **Frames:** {frame_count} @ {fps:.3f} fps, {mode} mode (budget {target}, max {max_frames})")
    print(f"- **Frame size:** {resolution}px wide")


def _print_transcript_fact(transcript: Transcript, focused: bool) -> None:
    """The Transcript fact: how many segments, from where, or that there is none."""
    if transcript.segments:
        in_range = " in range" if focused else ""
        print(
            f"- **Transcript:** {len(transcript.segments)} segments{in_range} "
            f"(via {transcript.source or 'captions'})"
        )
    else:
        print("- **Transcript:** none available")


def _print_long_video_warning(full_duration: float) -> None:
    """The warning that frames are sparse over a long video, with how to zoom in."""
    mins = int(full_duration // 60)
    print()
    print(
        f"> **Warning:** This is a {mins}-minute video. Frame coverage is sparse at this length — "
        "accuracy degrades noticeably on anything over 10 minutes. For better results, "
        "re-run with `--start HH:MM:SS --end HH:MM:SS` to zoom into a specific section."
    )


def _print_frames(frames_dir: Path, frames: list[Frame]) -> None:
    """The Frames section: where the frames are, and each frame's path and time in the video."""
    print()
    print("## Frames")
    print()
    print(f"Frames live at: `{frames_dir}`")
    print()
    print(
        "**Read each frame path below with the Read tool to view the image.** "
        "Frames are in chronological order; `t=MM:SS` is the absolute timestamp in the source video."
    )
    print()
    for frame in frames:
        print(f"- `{frame['path']}` (t={format_time(frame['timestamp_seconds'])})")


def _print_transcript(transcript: Transcript, span: Span, subtitle_path: str | None) -> None:
    """The Transcript section: the transcript and its source, or why there is none."""
    print()
    print("## Transcript")
    print()
    if transcript.text:
        label = transcript.source or "captions"
        if span.focused:
            print(f"_Source: {label}. Filtered to {format_time(span.effective_start)} → "
                  f"{format_time(span.effective_end)}:_")
        else:
            print(f"_Source: {label}._")
        print()
        print("```")
        print(transcript.text)
        print("```")
    elif span.focused and subtitle_path:
        print(f"_No transcript lines fell inside {format_time(span.effective_start)} → "
              f"{format_time(span.effective_end)}._")
    else:
        setup_py = SCRIPT_DIR / "setup.py"
        print(
            "_No transcript available — proceed with frames only. "
            "Captions were missing and the Whisper fallback was unavailable "
            "(no API key set, or `--no-whisper` was used). "
            f"Run `python3 {setup_py}` to enable Whisper, then re-run._"
        )


def main() -> int:
    args = _parse_args()
    max_frames = min(args.max_frames, 100)

    work = _make_work_dir(args.out_dir)
    print(f"[watch] working dir: {work}", file=sys.stderr)

    print(
        "[watch] downloading via yt-dlp…" if is_url(args.source) else "[watch] using local file…",
        file=sys.stderr,
    )
    dl = download(args.source, work / "download")
    video_path = dl["video_path"]

    meta = get_metadata(video_path)
    span = _read_span(args.start, args.end, meta["duration_seconds"])

    fps, target = _frame_rate(span, max_frames, args.fps)
    print(f"[watch] extracting ~{target} frames at {fps:.3f} fps over {_describe_span(span)}…", file=sys.stderr)

    frames = extract(
        video_path,
        work / "frames",
        fps=fps,
        resolution=args.resolution,
        max_frames=max_frames,
        start_seconds=span.start,
        end_seconds=span.end,
    )

    transcript = _get_transcript(dl["subtitle_path"], video_path, work, span, args.no_whisper, args.whisper)

    info = dl.get("info") or {}

    print()
    print("# watch: video report")
    print()
    _print_video_facts(args.source, info.get("title"), info.get("uploader"), span)
    _print_resolution(meta.get("width"), meta.get("height"), meta.get("codec"))
    _print_frame_facts(len(frames), fps, target, max_frames, args.resolution, span.focused)
    _print_transcript_fact(transcript, span.focused)
    if not span.focused and span.full_duration > 600:
        _print_long_video_warning(span.full_duration)
    _print_frames(work / "frames", frames)
    _print_transcript(transcript, span, dl["subtitle_path"])

    print()
    print("---")
    print(f"_Work dir: `{work}` — delete when done._")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
