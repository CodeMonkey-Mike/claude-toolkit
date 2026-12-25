"""Pins _gen_model.main with everything outside stubbed: its stdout, stderr and exit code, the manifest file after every
chunk, and every call it makes on the page. list_tts (the higgsfield CLI) and download (a URL fetch) are stubs, so
nothing reaches Chrome, the CLI, the network or a credit.

conftest.py puts the skill's folder on sys.path and gives the fakes.
Run:  python -m pytest -q -p no:cacheprovider plugins/higgsfield/tests
"""
from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import _gen_model as gm
import pytest
from _cdp import IS_VIS, OPEN_MODEL_SELECTOR_JS, run

CE = '[contenteditable="true"]'
MODEL = "Seed Audio 1.0"
SHOWN = ("evaluate", gm.MODEL_SHOWN_JS, [MODEL, IS_VIS])
OPEN = ("evaluate", OPEN_MODEL_SELECTOR_JS, IS_VIS)
BOX = ("evaluate", gm.MODEL_BOX_JS, [MODEL, IS_VIS])
TYPED = ("evaluate", gm.TYPED_JS)
TYPED_LINE = 'typed: {"script":"s","details":null}\n'
USAGE = 'usage: python _gen_model.py "<model name>" <chunks.json> <outDir> ["voice details"]\n'
ONE_CHUNK = [{"file": "chunk-01.mp3", "text": "one"}]


def exit_code(main: Callable[[], None]) -> object:
    """Run main(): its exit code, or "returned" when it ended without sys.exit."""
    try:
        main()
    except SystemExit as e:
        return e.code
    return "returned"


def start(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, chunks: list[dict[str, str]], *extra: str) -> Path:
    """Write chunks.json and set the command line for MODEL. Returns the output folder, which doesn't exist yet."""
    chunks_file = tmp_path / "chunks.json"
    chunks_file.write_text(json.dumps(chunks), encoding="utf-8")
    out = tmp_path / "out" / "takes"
    monkeypatch.setattr(sys, "argv", ["_gen_model.py", MODEL, str(chunks_file), str(out), *extra])
    return out


def script_typed(text: str) -> list[tuple[Any, ...]]:
    """The page calls that type one chunk into the script box, then look for the details textarea."""
    return [("query_selector", CE), ("click", CE), ("press", "Control+A"), ("press", "Delete"), ("type", text, 6),
            ("wait", 300), ("query_selector", "textarea")]


def details_typed(details: str) -> list[tuple[Any, ...]]:
    """The page calls that type the voice details into the textarea."""
    return [("click", "textarea"), ("press", "Control+A"), ("press", "Delete"), ("type", details, 4), ("wait", 300)]


@pytest.fixture
def fakes(monkeypatch: pytest.MonkeyPatch, connection: Any, stub: Any) -> SimpleNamespace:
    """Every name _gen_model uses that would reach Chrome, the CLI or the network, stubbed in its namespace. By default
    the model is shown already, the page has a script box and no textarea, GENERATE is found and the CLI lists no
    job."""
    page = connection.page
    page.answers[gm.MODEL_SHOWN_JS] = [True]
    page.answers[OPEN_MODEL_SELECTOR_JS] = ["BUTTON"]
    page.answers[gm.TYPED_JS] = [{"script": "s", "details": None}]
    page.elements.add(CE)
    ns = SimpleNamespace(page=page, connection=connection, click=stub(True), list_tts=stub([]), download=stub(None))
    for name, fake in [("connect", connection), ("click_generate", ns.click), ("list_tts", ns.list_tts),
                       ("download", ns.download)]:
        monkeypatch.setattr(gm, name, fake)
    return ns


def test_fewer_than_three_arguments_print_the_usage_and_exit_1(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sys, "argv", ["_gen_model.py", MODEL, "chunks.json"])
    assert exit_code(gm.main) == 1
    assert capsys.readouterr() == ("", USAGE)
    assert fakes.connection.events == []


# ---- the model


def test_a_model_shown_already_is_not_picked_again(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = start(monkeypatch, tmp_path, [])
    assert exit_code(gm.main) == "returned"
    assert capsys.readouterr() == ("model: Seed Audio 1.0\nDONE 0/0\n", "")
    assert fakes.page.calls == [SHOWN]
    assert out.is_dir()


def test_a_model_not_shown_is_picked_from_the_selector(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    start(monkeypatch, tmp_path, [])
    fakes.page.answers[gm.MODEL_SHOWN_JS] = [False]
    fakes.page.answers[gm.MODEL_BOX_JS] = [{"x": 30, "y": 40}]
    assert exit_code(gm.main) == "returned"
    assert capsys.readouterr() == ("model: Seed Audio 1.0\nDONE 0/0\n", "")
    assert fakes.page.calls == [SHOWN, OPEN, ("wait", 2000), BOX, ("mouse.click", 30, 40), ("wait", 2500)]


def test_a_model_not_in_the_selector_exits_2(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    start(monkeypatch, tmp_path, ONE_CHUNK)
    fakes.page.answers[gm.MODEL_SHOWN_JS] = [False]
    fakes.page.answers[gm.MODEL_BOX_JS] = [None]
    assert exit_code(gm.main) == 2
    assert capsys.readouterr() == ("", "MODEL NOT FOUND Seed Audio 1.0\n")
    assert fakes.page.calls == [SHOWN, OPEN, ("wait", 2000), BOX]
    assert fakes.connection.events == ["enter", "exit"]


# ---- typing a chunk


def test_no_script_box_exits_3(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    start(monkeypatch, tmp_path, ONE_CHUNK)
    fakes.page.elements = set()
    assert exit_code(gm.main) == 3
    assert capsys.readouterr() == ("model: Seed Audio 1.0\n", "no script box\n")
    assert fakes.page.calls == [SHOWN, ("query_selector", CE)]
    assert fakes.connection.events == ["enter", "exit"]
    assert fakes.list_tts.calls == []


@pytest.mark.parametrize(("extra", "elements", "details_calls"), [
    (["warm, slow"], {CE, "textarea"}, details_typed("warm, slow")),
    (["warm, slow"], {CE}, []),
    ([], {CE, "textarea"}, []),
    ([""], {CE, "textarea"}, []),
])
def test_the_details_are_typed_only_when_given_and_the_textarea_is_there(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
        extra: list[str], elements: set[str], details_calls: list[tuple[Any, ...]]) -> None:
    start(monkeypatch, tmp_path, ONE_CHUNK, *extra)
    fakes.page.elements = elements
    fakes.click.answers = [False]
    assert exit_code(gm.main) == "returned"
    assert fakes.page.calls == [SHOWN, *script_typed("one"), *details_calls, TYPED]


@pytest.mark.parametrize(("typed", "line"), [
    ({"script": "héllo", "details": None}, 'typed: {"script":"héllo","details":null}'),
    ({"script": "x" * 300, "details": "d"}, 'typed: {"script":"' + "x" * 149),  # cut at 160 characters
])
def test_the_typed_line_is_compact_json_cut_at_160(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str],
        typed: dict[str, Any], line: str) -> None:
    start(monkeypatch, tmp_path, ONE_CHUNK)
    fakes.page.answers[gm.TYPED_JS] = [typed]
    fakes.click.answers = [False]
    assert exit_code(gm.main) == "returned"
    assert capsys.readouterr().out == "model: Seed Audio 1.0\n" + line + "\nDONE 0/1\n"


# ---- a run over three chunks: a take, no GENERATE button, a timeout

CHUNKS = [{"file": "chunk-01.mp3", "text": "one"}, {"file": "chunk-02.mp3", "text": "two"},
          {"file": "chunk-03.mp3", "text": "three"}]
TAKE = "https://r/täke.mp3"
OLD_JOB = {"id": "old", "status": "completed", "result_url": "https://r/old.mp3"}
NOT_YET = [OLD_JOB, {"id": "n1", "status": "processing", "result_url": "https://r/n1.mp3"},
           {"id": "n2", "status": "COMPLETED", "result_url": ""}, {"id": "n3", "result_url": "https://r/n3.mp3"}]
DONE_JOBS = [{"id": "n4", "status": "Completed", "result_url": TAKE},
             {"id": "n5", "status": "completed", "result_url": "https://r/n5.mp3"}]
ROW_1 = """[
 {
  "file": "chunk-01.mp3",
  "ok": true,
  "url": "https://r/täke.mp3",
  "id": "n4"
 }"""
ROW_2 = """,
 {
  "file": "chunk-02.mp3",
  "ok": false,
  "err": "no-generate-btn"
 }"""
ROW_3 = """,
 {
  "file": "chunk-03.mp3",
  "ok": false,
  "err": "timeout"
 }"""


@pytest.fixture
def three(fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
          capsys: pytest.CaptureFixture[str]) -> SimpleNamespace:
    """The run, with `snapshots`: the manifest file's text at each GENERATE click and each download (None before it
    exists). The CLI's answers, in order: before chunk 1; three polls (a failed call, nothing new and done, the take);
    before chunk 2 (a failed call, tried once more); before chunk 3, and every poll after it (nothing new)."""
    out = start(monkeypatch, tmp_path, CHUNKS)
    manifest = out / "_manifest.json"
    snapshots: list[str | None] = []

    def snapshot(*_: Any, **__: Any) -> None:
        snapshots.append(manifest.read_text(encoding="utf-8") if manifest.exists() else None)

    fakes.click.answers = [True, False, True]
    fakes.click.effect = snapshot
    fakes.download.effect = snapshot
    fakes.list_tts.answers = [[OLD_JOB], None, NOT_YET, DONE_JOBS, None, DONE_JOBS]
    code = exit_code(gm.main)
    return SimpleNamespace(code=code, std=capsys.readouterr(), out=out, manifest=manifest, snapshots=snapshots)


def test_three_chunks_print_ok_fail_and_done(three: Any) -> None:
    assert three.code == "returned"
    assert three.std.out == ("model: Seed Audio 1.0\n" + TYPED_LINE + "OK   chunk-01.mp3 https://r/täke.mp3\n"
                             + TYPED_LINE + TYPED_LINE + "FAIL chunk-03.mp3\nDONE 1/3\n")
    assert three.std.err == ""


def test_three_chunks_make_these_page_calls(fakes: Any, three: Any) -> None:
    assert fakes.page.calls == [
        SHOWN,
        *script_typed("one"), TYPED, *[("wait", 2000)] * 3, ("wait", 800),
        *script_typed("two"), TYPED, ("wait", 2000),  # the listing's second try; no button: no polls, no 800 ms wait
        *script_typed("three"), TYPED, *[("wait", 2000)] * 90]
    assert fakes.connection.events == ["enter", "exit"]


def test_three_chunks_save_the_manifest_in_utf8_after_every_chunk(three: Any) -> None:
    assert three.snapshots == [None, None, ROW_1 + "\n]", ROW_1 + ROW_2 + "\n]"]
    # the bytes: UTF-8 with the non-ASCII kept, and the line ends of a text-mode write on this system
    assert three.manifest.read_bytes() == (ROW_1 + ROW_2 + ROW_3 + "\n]").replace("\n", os.linesep).encode()


def test_three_chunks_ask_the_cli_and_download_only_the_new_finished_take(fakes: Any, three: Any) -> None:
    assert len(fakes.list_tts.calls) == 1 + 3 + 2 + 1 + 90
    assert all(c == ((), {}) for c in fakes.list_tts.calls)
    assert fakes.click.calls == [((fakes.page,), {"min_height": 0})] * 3
    assert fakes.download.calls == [((TAKE, three.out / "chunk-01.mp3"), {})]


# ---- what is read when: the OK/FAIL line against the manifest's save, and chunks.json's encoding


def test_a_take_prints_ok_before_its_row_is_saved_and_a_timeout_prints_fail_after(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, printed: Any) -> None:
    out = start(monkeypatch, tmp_path, CHUNKS)
    lines = printed(out / "_manifest.json")
    fakes.click.answers = [True, False, True]
    fakes.list_tts.answers = [[OLD_JOB], DONE_JOBS, []]  # the take on chunk 1's first poll; nothing after
    assert exit_code(gm.main) == "returned"
    typed_line = TYPED_LINE.rstrip("\n")
    assert lines.lines == [  # each line, with the manifest's text as it was printed
        ("model: Seed Audio 1.0", None), (typed_line, None),
        ("OK   chunk-01.mp3 https://r/täke.mp3", None),  # a take: printed, then saved
        (typed_line, ROW_1 + "\n]"), (typed_line, ROW_1 + ROW_2 + "\n]"),  # no button: saved, nothing printed
        ("FAIL chunk-03.mp3", ROW_1 + ROW_2 + ROW_3 + "\n]"),  # a timeout: saved, then printed
        ("DONE 1/3", ROW_1 + ROW_2 + ROW_3 + "\n]")]


def test_chunks_json_is_read_as_utf8(fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    start(monkeypatch, tmp_path, [])
    (tmp_path / "chunks.json").write_bytes('[{"file": "chunk-01.mp3", "text": "@ana-2 Grüße"}]'.encode())  # no \u
    fakes.click.answers = [False]
    assert exit_code(gm.main) == "returned"
    assert fakes.page.calls == [SHOWN, *script_typed("@ana-2 Grüße"), TYPED]


# ---- a chunk with no "file" or no "text" fails before the step that needs it: no "file" before GENERATE, so no credits
# are spent on it, and no "text" before the script box is looked for (order T17, 2026-12-24)


def test_a_chunk_with_no_file_is_typed_but_never_generated(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str],
        logged: Any) -> None:
    out = start(monkeypatch, tmp_path, [{"text": "one"}])
    fakes.click.effect = logged("click_generate")
    fakes.list_tts.effect = logged("list_tts")
    fakes.download.effect = logged("download")
    with pytest.raises(KeyError) as raised:
        gm.main()
    assert raised.value.args == ("file",)
    assert fakes.click.calls == []
    assert fakes.page.calls == [SHOWN, *script_typed("one"), TYPED]
    assert capsys.readouterr() == ("model: Seed Audio 1.0\n" + TYPED_LINE, "")
    assert not (out / "_manifest.json").exists()
    assert fakes.connection.events == ["enter", "exit"]


@pytest.mark.parametrize("elements", [{CE}, set[str]()])  # without the script box too: the missing "text" comes first
def test_a_chunk_with_no_text_fails_before_the_script_box_is_looked_for(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str], logged: Any,
        elements: set[str]) -> None:
    out = start(monkeypatch, tmp_path, [{"file": "chunk-01.mp3"}])
    fakes.page.elements = elements
    fakes.click.effect = logged("click_generate")
    fakes.list_tts.effect = logged("list_tts")
    fakes.download.effect = logged("download")
    with pytest.raises(KeyError) as raised:
        gm.main()
    assert raised.value.args == ("text",)
    assert fakes.click.calls == []
    assert fakes.page.calls == [SHOWN]
    assert capsys.readouterr() == ("model: Seed Audio 1.0\n", "")
    assert not (out / "_manifest.json").exists()
    assert fakes.connection.events == ["enter", "exit"]


# ---- a chunk whose "file" or "text" is there but null, empty or not a text: refused before its GENERATE, through run()'s
# own ERR line and exit 1; the chunks before it keep their rows (order T18, 2026-12-25)


@pytest.mark.parametrize(("value", "shown"), [
    (None, "null"), ("", '""'), (7, "7"), (["two", "zwölf"], '["two", "zwölf"]')])
@pytest.mark.parametrize(("key", "chunk", "touched"), [
    ("file", "chunk 2", [*script_typed("two"), TYPED]),  # typed, as with no "file"
    ("text", 'chunk 2 ("chunk-02.mp3")', []),  # the script box is never looked for, as with no "text"
])
def test_a_value_that_is_not_a_text_stops_the_run_before_that_chunks_generate(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str],
        key: str, chunk: str, touched: list[tuple[Any, ...]], value: Any, shown: str) -> None:
    out = start(monkeypatch, tmp_path, [CHUNKS[0], {**CHUNKS[1], key: value}, CHUNKS[2]])
    fakes.list_tts.answers = [[OLD_JOB], DONE_JOBS, DONE_JOBS, [{**DONE_JOBS[0], "id": "n6"}]]  # a take for each click
    assert exit_code(lambda: run(gm.main)) == 1
    assert capsys.readouterr() == (
        "model: Seed Audio 1.0\n" + TYPED_LINE + "OK   chunk-01.mp3 https://r/täke.mp3\n"
        + (TYPED_LINE if touched else ""),
        f'ERR {chunk}: stopped before GENERATE, because "{key}" must be a text that is not empty, and is {shown}\n')
    assert len(fakes.click.calls) == 1  # chunk 1's
    assert len(fakes.list_tts.calls) == 2  # chunk 1's: before it, and the poll that found its take
    assert fakes.download.calls == [((TAKE, out / "chunk-01.mp3"), {})]
    assert fakes.page.calls == [SHOWN, *script_typed("one"), TYPED, ("wait", 2000), ("wait", 800), *touched]
    assert (out / "_manifest.json").read_text(encoding="utf-8") == ROW_1 + "\n]"
    assert fakes.connection.events == ["enter", "exit"]


# ---- the CLI's listing before GENERATE tells an old take from the new one: a failed one (None) is tried once more, and
# without one nothing is generated (order T18, 2026-12-25)


def test_a_before_listing_that_fails_once_is_tried_again_and_an_old_take_is_not_the_new_one(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = start(monkeypatch, tmp_path, ONE_CHUNK)
    fakes.list_tts.answers = [None, [OLD_JOB], [OLD_JOB], [*DONE_JOBS, OLD_JOB]]  # before, again, two polls
    assert exit_code(lambda: run(gm.main)) == "returned"
    assert capsys.readouterr() == ("model: Seed Audio 1.0\n" + TYPED_LINE + "OK   chunk-01.mp3 https://r/täke.mp3\n"
                                   "DONE 1/1\n", "")
    assert fakes.download.calls == [((TAKE, out / "chunk-01.mp3"), {})]
    assert (out / "_manifest.json").read_text(encoding="utf-8") == ROW_1 + "\n]"
    assert len(fakes.list_tts.calls) == 4
    assert len(fakes.click.calls) == 1
    assert fakes.page.calls == [SHOWN, *script_typed("one"), TYPED, ("wait", 2000),  # then the second try
                                *[("wait", 2000)] * 2, ("wait", 800)]


def test_a_before_listing_that_fails_twice_stops_the_run_before_generate(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = start(monkeypatch, tmp_path, CHUNKS)
    fakes.list_tts.answers = [[OLD_JOB], DONE_JOBS, None, None, DONE_JOBS]  # chunk 1's two; chunk 2's; a later one
    assert exit_code(lambda: run(gm.main)) == 1
    assert capsys.readouterr() == (
        "model: Seed Audio 1.0\n" + TYPED_LINE + "OK   chunk-01.mp3 https://r/täke.mp3\n" + TYPED_LINE,
        "ERR stopped before GENERATE, because `higgsfield generate list` failed twice, and without it an old take can "
        "pass for the new one: chunk-02.mp3\n")
    assert len(fakes.list_tts.calls) == 4
    assert len(fakes.click.calls) == 1  # chunk 1's
    assert fakes.download.calls == [((TAKE, out / "chunk-01.mp3"), {})]
    assert (out / "_manifest.json").read_text(encoding="utf-8") == ROW_1 + "\n]"
    assert fakes.connection.events == ["enter", "exit"]


def test_a_before_listing_with_no_takes_is_an_answer_and_is_not_tried_again(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    out = start(monkeypatch, tmp_path, ONE_CHUNK)
    fakes.list_tts.answers = [[], DONE_JOBS]
    assert exit_code(lambda: run(gm.main)) == "returned"
    assert len(fakes.list_tts.calls) == 2  # before GENERATE, and the poll that found the take
    assert len(fakes.click.calls) == 1
    assert fakes.download.calls == [((TAKE, out / "chunk-01.mp3"), {})]
    assert fakes.page.calls == [SHOWN, *script_typed("one"), TYPED, ("wait", 2000), ("wait", 800)]


# ---- the CLI's answer: anything it can print, and what each gave before the types (order T19, 2026-12-25)

VOICE = {"id": "v", "job_type": "text2speech_v2"}
SEED = {"display_name": "Seed AUDIO 1.0", "status": 5}
ELEVEN = {"id": None, "model": ["elevenlabs", {"tts": 3}]}
OTHERS = [{"id": "i", "job_type": "image", "display_name": None, "model": 7}, {}, {"status": "voice", "id": "tts"}]


def cli_answers(monkeypatch: pytest.MonkeyPatch, cli: Any) -> None:
    """The next `higgsfield` call goes to `cli`, a stand-in for subprocess.run; the CLI itself is out of reach."""
    monkeypatch.setattr(gm, "subprocess", SimpleNamespace(run=cli))


@pytest.mark.parametrize(("answer", "jobs"), [
    ([VOICE, *OTHERS, SEED, ELEVEN], [VOICE, SEED, ELEVEN]),
    ({"items": [SEED, *OTHERS, VOICE]}, [SEED, VOICE]),
    ({"jobs": [ELEVEN, VOICE], "total": 2}, [ELEVEN, VOICE]),
    ({"items": [VOICE], "jobs": [SEED]}, [VOICE]),
    ({"items": [VOICE], "jobs": "not read"}, [VOICE]),
    ({"items": [], "jobs": [SEED]}, [SEED]),
    ({"items": None, "jobs": [SEED]}, [SEED]),
    ([], []), (OTHERS, []), ({}, []), ({"items": {}, "jobs": 0}, []),
    ({"error": "not logged in"}, []),  # counts as an empty listing (known, not fixed in T19)
])
def test_the_tts_jobs_are_taken_from_a_list_or_from_items_or_jobs(
        monkeypatch: pytest.MonkeyPatch, stub: Any, answer: object, jobs: list[object]) -> None:
    cli = stub(SimpleNamespace(stdout=json.dumps(answer).encode()))
    cli_answers(monkeypatch, cli)
    assert gm.list_tts() == jobs
    assert cli.calls == [(("higgsfield generate list --json",), {"shell": True, "capture_output": True, "check": True})]


@pytest.mark.parametrize("out", [
    b"", b"not json", b"null", b"true", b"5", b'"speech"', b'""',  # an empty text is no empty listing
    b"[null]", b"[1]", b'["speech"]', b"[[]]", b'[{"model": "tts"}, "tts"]',  # one entry that is no object fails it all
    b'{"items": {"model": "tts"}}', b'{"items": 5}', b'{"items": "tts"}', b'{"items": [null]}',
    b'{"items": 5, "jobs": [{"model": "tts"}]}', b'{"jobs": true}', b'{"jobs": [{"model": "tts"}, 1]}',
])
def test_an_answer_that_is_no_list_of_jobs_is_a_failed_call(
        monkeypatch: pytest.MonkeyPatch, stub: Any, out: bytes) -> None:
    cli_answers(monkeypatch, stub(SimpleNamespace(stdout=out)))
    assert gm.list_tts() is None


@pytest.mark.parametrize("answer", [None, "tts", "", [None], [{}, "tts"], {"items": 5}, {"jobs": [1]}])
def test_only_a_list_of_objects_is_taken_as_jobs(answer: object) -> None:
    with pytest.raises(TypeError):
        gm.jobs_listed(answer)


def test_a_cli_that_fails_is_none_and_a_bad_byte_in_its_answer_is_not(monkeypatch: pytest.MonkeyPatch, stub: Any) -> None:
    def fail(*_: object, **__: object) -> None:
        raise OSError("no such command")

    cli_answers(monkeypatch, fail)
    assert gm.list_tts() is None
    cli_answers(monkeypatch, stub(SimpleNamespace(stdout=b'[{"model": "tts \xff"}]')))
    assert gm.list_tts() == [{"model": "tts \ufffd"}]


READY: dict[str, object] = {"id": "a", "status": "completed", "result_url": "u"}
NOT_TEXT: dict[str, object] = {**READY, "status": 5}  # a status that is no text: a TypeError when it is looked at


@pytest.mark.parametrize(("jobs", "before", "found"), [
    (None, [], None), ([], [], None), ([{}], [], None),
    ([READY], [], 0), ([READY], ["a"], None), ([READY], [None], 0),
    ([{"status": "Job COMPLETED", "result_url": "u"}], [], 0),  # no id: new, unless an old one had none either
    ([{"status": "completed", "result_url": "u"}], [None], None),
    *[([{**READY, "status": s}, {**READY, "id": "b"}], [], 1) for s in (None, "", 0, False, [], "failed")],
    *[([{**READY, "result_url": u}, {**READY, "id": "b"}], [], 1) for u in (None, "", 0)],
    ([{"id": "a", "result_url": "u"}, {"id": "b", "status": "completed"}], [], None),
    ([{**READY, "result_url": 5}], [], 0),
    ([NOT_TEXT, {**READY, "id": "b"}], ["a"], 1), ([READY, NOT_TEXT], [], 0),  # not looked at: old, and after the take
])
def test_the_finished_job_is_the_first_new_one_completed_with_a_url(jobs: Any, before: list[object], found: int | None) -> None:
    assert gm.finished_job(jobs, before) is (None if found is None else jobs[found])


@pytest.mark.parametrize("job", [NOT_TEXT, {"id": "a", "status": 5}])  # no URL either: the status is looked at first
def test_a_new_job_whose_status_is_no_text_stops_the_run_after_generate(  # known, not fixed in T19
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str],
        job: dict[str, object]) -> None:
    out = start(monkeypatch, tmp_path, ONE_CHUNK)
    fakes.list_tts.answers = [[], [job]]
    assert exit_code(lambda: run(gm.main)) == 1
    assert capsys.readouterr() == ("model: Seed Audio 1.0\n" + TYPED_LINE,
                                   "ERR expected string or bytes-like object, got 'int'\n")
    assert len(fakes.click.calls) == 1
    assert fakes.download.calls == []
    assert not (out / "_manifest.json").exists()


def test_a_take_with_no_id_and_a_url_that_is_no_text_is_passed_on_as_it_is(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = start(monkeypatch, tmp_path, ONE_CHUNK)
    fakes.list_tts.answers = [[OLD_JOB], [{"status": "completed", "result_url": 5}]]
    assert exit_code(gm.main) == "returned"
    assert capsys.readouterr().out == "model: Seed Audio 1.0\n" + TYPED_LINE + "OK   chunk-01.mp3 5\nDONE 1/1\n"
    assert fakes.download.calls == [((5, out / "chunk-01.mp3"), {})]
    assert json.loads((out / "_manifest.json").read_text(encoding="utf-8")) == [
        {"file": "chunk-01.mp3", "ok": True, "url": 5, "id": None}]


def test_a_job_without_an_id_counts_as_none_in_the_listing_before_generate(fakes: Any) -> None:
    fakes.list_tts.answers = [[{"status": "failed"}, OLD_JOB]]
    assert gm.ids_before(fakes.page, "chunk-01.mp3") == [None, "old"]
