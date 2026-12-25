"""Pins what whisper.py makes of the transcription service's answer: the segments it reads, and what an answer of
another shape ends in (roadmap D6, order T19).

Each test goes through transcribe_video, as watch.py does. Nothing live: urlopen is a stand-in that gives the answer,
and extract_audio one that writes a stand-in audio file, so nothing is uploaded and ffmpeg never runs.
"""
from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path
from urllib.request import Request

import pytest

import whisper  # conftest.py puts the scripts folder on sys.path

Transcribe = Callable[[str], object]
NO_GET = "'{}' object has no attribute 'get'"
NO_STRIP = "'{}' object has no attribute 'strip'"
NOT_A_NUMBER = "float() argument must be a string or a real number, not '{}'"
FINE = {"start": 0, "end": 1, "text": "Fine"}

# The shape of Groq's verbose_json: more fields than the script reads, and a space before each text.
GROQ_ANSWER = {
    "task": "transcribe", "language": "English", "duration": 7.25, "text": " Hello there. Later on.",
    "segments": [
        {"id": 0, "seek": 0, "start": 0, "end": 3.456, "text": " Hello there.", "tokens": [50365, 2425],
         "temperature": 0, "avg_logprob": -0.27, "compression_ratio": 1.2, "no_speech_prob": 0.01},
        {"id": 1, "seek": 0, "start": 3.456, "end": 7.25, "text": " Later on.", "tokens": [50540, 11965],
         "temperature": 0, "avg_logprob": -0.31, "compression_ratio": 1.2, "no_speech_prob": 0.02},
    ],
    "x_groq": {"id": "req_1"},
}


@pytest.fixture
def transcribe(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Transcribe:
    """transcribe_video when the service answers this text: the segments it returns."""

    def run(answer: str) -> object:
        asked: list[str] = []

        def fake_extract(_: str, out_path: Path) -> Path:
            out_path.write_bytes(b"audio")
            return out_path

        def fake_urlopen(request: Request, **_: object) -> io.BytesIO:
            asked.append(request.full_url)
            return io.BytesIO(answer.encode())

        monkeypatch.setattr(whisper, "extract_audio", fake_extract)
        monkeypatch.setattr(whisper, "urlopen", fake_urlopen)
        try:
            segments, backend = whisper.transcribe_video("v.mp4", tmp_path / "audio.mp3", "groq", "test-key")
        finally:
            assert asked == [whisper.GROQ_ENDPOINT]  # asked once: a wrong answer is not asked for again
        assert backend == "groq"
        return segments

    return run


@pytest.mark.parametrize(("answer", "segments"), [
    (GROQ_ANSWER, [{"start": 0.0, "end": 3.46, "text": "Hello there."},
                   {"start": 3.46, "end": 7.25, "text": "Later on."}]),
    # a time that is missing or null is 0, and one written as text counts
    ({"segments": [{"text": "a"}, {"text": "b", "start": None, "end": "2.345678"}]},
     [{"start": 0.0, "end": 0.0, "text": "a"}, {"start": 0.0, "end": 2.35, "text": "b"}]),
    # so is one that is empty, whatever its type
    ({"segments": [{"text": "a", "start": "", "end": []}]}, [{"start": 0.0, "end": 0.0, "text": "a"}]),
    # a segment with no text is left out, whatever its times are
    ({"segments": [{"start": 1, "end": 2}, {"text": None}, {"text": ""}, {"text": " \n", "start": "soon"}, FINE]},
     [{"start": 0.0, "end": 1.0, "text": "Fine"}]),
    # and so is one whose text is empty or 0, whatever its type
    ({"segments": [{"text": 0}, {"text": []}, FINE]}, [{"start": 0.0, "end": 1.0, "text": "Fine"}]),
    # with no segment to use, the whole text is one segment at 0
    ({"text": " All of it. "}, [{"start": 0.0, "end": 0.0, "text": "All of it."}]),
    ({"segments": None, "text": "All"}, [{"start": 0.0, "end": 0.0, "text": "All"}]),
    ({"segments": [], "text": "All"}, [{"start": 0.0, "end": 0.0, "text": "All"}]),
    ({"segments": 0, "text": "All"}, [{"start": 0.0, "end": 0.0, "text": "All"}]),
    ({"segments": [{"text": " "}], "text": "All"}, [{"start": 0.0, "end": 0.0, "text": "All"}]),
    # with a segment to use, the whole text isn't looked at
    ({"segments": [FINE], "text": 7}, [{"start": 0.0, "end": 1.0, "text": "Fine"}]),
])
def test_the_segments_of_an_answer(transcribe: Transcribe, answer: object, segments: list[dict[str, object]]) -> None:
    assert transcribe(json.dumps(answer)) == segments


@pytest.mark.parametrize("answer", [
    {},
    {"segments": [], "text": None},
    {"segments": [{"start": 1, "end": 2}], "text": "  "},
])
def test_an_answer_with_no_text_stops(transcribe: Transcribe, answer: object) -> None:
    with pytest.raises(SystemExit) as stop:
        transcribe(json.dumps(answer))
    assert stop.value.code == "Whisper returned no transcript segments"


@pytest.mark.parametrize(("answer", "error", "message"), [
    # the answer isn't an object
    ([FINE], AttributeError, NO_GET.format("list")),
    ([], AttributeError, NO_GET.format("list")),
    ("Hello", AttributeError, NO_GET.format("str")),
    (7, AttributeError, NO_GET.format("int")),
    (None, AttributeError, NO_GET.format("NoneType")),
    # the segments aren't a list
    ({"segments": 7}, TypeError, "'int' object is not iterable"),
    ({"segments": True}, TypeError, "'bool' object is not iterable"),
    ({"segments": "Hello"}, AttributeError, NO_GET.format("str")),
    ({"segments": {"0": FINE}}, AttributeError, NO_GET.format("str")),
    # a segment isn't an object
    ({"segments": [FINE, None]}, AttributeError, NO_GET.format("NoneType")),
    ({"segments": [[FINE]]}, AttributeError, NO_GET.format("list")),
    # a field has the wrong type
    ({"segments": [FINE, {"text": 7}]}, AttributeError, NO_STRIP.format("int")),
    ({"segments": [{"text": ["Hello"]}]}, AttributeError, NO_STRIP.format("list")),
    ({"segments": [{"text": "a", "start": "soon", "end": [1]}]}, ValueError, "could not convert string to float: 'soon'"),
    ({"segments": [{"text": "a", "start": [1], "end": "soon"}]}, TypeError, NOT_A_NUMBER.format("list")),
    ({"segments": [{"text": "a", "end": {"s": 1}}]}, TypeError, NOT_A_NUMBER.format("dict")),
    ({"text": {"en": "Hello"}}, AttributeError, NO_STRIP.format("dict")),
])
def test_an_answer_of_another_shape_raises(transcribe: Transcribe, answer: object, error: type[Exception],
                                           message: str) -> None:
    """Not a SystemExit: watch.py doesn't catch it, so its run ends in the traceback, whose last line this is."""
    with pytest.raises(error) as stop:
        transcribe(json.dumps(answer))
    assert (type(stop.value), str(stop.value)) == (error, message)


@pytest.mark.parametrize(("answer", "shown"), [
    ("", ""),
    ("<html>" + "x" * 300, "<html>" + "x" * 194),  # its first 200 characters
])
def test_an_answer_that_is_not_json_stops(transcribe: Transcribe, answer: str, shown: str) -> None:
    with pytest.raises(SystemExit) as stop:
        transcribe(answer)
    assert stop.value.code == ("Whisper returned non-JSON response: Expecting value: line 1 column 1 (char 0): "
                               + shown)
