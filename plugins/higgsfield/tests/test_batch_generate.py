"""Pins _batch_generate.main with everything outside stubbed: its stdout, stderr and exit code, the manifest file after
every chunk, and every call it makes on the page. Nothing reaches Chrome, the network or a credit.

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

import _batch_generate as bg
import pytest
import verify_tts
from _cdp import DOM_AUDIO_JS, run

CE = '[contenteditable="true"]'
VOICE = ("evaluate", bg.READ_VOICE_JS)
DOM = ("evaluate", DOM_AUDIO_JS)
USAGE = "usage: python _batch_generate.py <chunks.json> <audioDir> [SCRIPT.md]\n"
WARNING = ("WARNING: no SCRIPT.md passed - running WITHOUT the script-match gate. "
           "Prefer: python _batch_generate.py <chunks.json> <audioDir> <SCRIPT.md>\n")
ONE_CHUNK = [{"file": "chunk-01.mp3", "text": "one"}]


def exit_code(main: Callable[[], None]) -> object:
    """Run main(): its exit code, or "returned" when it ended without sys.exit."""
    try:
        main()
    except SystemExit as e:
        return e.code
    return "returned"


def start(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, chunks: list[dict[str, str]], *extra: str) -> Path:
    """Write chunks.json and set the command line. Returns the audio folder, which doesn't exist yet."""
    chunks_file = tmp_path / "chunks.json"
    chunks_file.write_text(json.dumps(chunks), encoding="utf-8")
    audio = tmp_path / "out" / "audio"
    monkeypatch.setattr(sys, "argv", ["_batch_generate.py", str(chunks_file), str(audio), *extra])
    return audio


def typed(selector: str, text: str) -> list[tuple[Any, ...]]:
    """The page calls that replace the prompt field's text, once the field (`selector`) is found."""
    return [("click", selector), ("wait", 150), ("press", "Control+A"), ("press", "Delete"), ("wait", 120),
            ("type", text, 8), ("wait", 300)]


@pytest.fixture
def fakes(monkeypatch: pytest.MonkeyPatch, connection: Any, stub: Any) -> SimpleNamespace:
    """Every name _batch_generate imports that would reach Chrome or SCRIPT.md, stubbed in its namespace. By default
    the voice is MIKE-CLONE, the page has a textarea and no <audio>, the gate passes, GENERATE is found and no take
    comes. HF_SCRIPT and HF_VOICE are unset."""
    monkeypatch.delenv("HF_SCRIPT", raising=False)
    monkeypatch.delenv("HF_VOICE", raising=False)
    page = connection.page
    page.answers[bg.READ_VOICE_JS] = ["MIKE-CLONE"]
    page.answers[DOM_AUDIO_JS] = [[]]
    page.elements.add("textarea")
    seen: dict[str, bool] = {}
    ns = SimpleNamespace(page=page, connection=connection, seen=seen, watch=stub(seen),
                         check=stub({"ok": True, "mismatches": []}), click=stub(True), wait=stub(None))
    for name, fake in [("connect", connection), ("watch_mp3s", ns.watch), ("check", ns.check),
                       ("click_generate", ns.click), ("wait_for_new_mp3", ns.wait)]:
        monkeypatch.setattr(bg, name, fake)
    return ns


# ---- the arguments and the script gate: before the browser


def test_fewer_than_two_arguments_print_the_usage_and_exit_1(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(sys, "argv", ["_batch_generate.py", "chunks.json"])
    assert exit_code(bg.main) == 1
    assert capsys.readouterr() == ("", USAGE)
    assert fakes.connection.events == []


def test_a_failed_script_gate_lists_each_mismatch_and_exits_3_before_connecting(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    audio = start(monkeypatch, tmp_path, ONE_CHUNK, "S.md")
    fakes.check.answers = [{"ok": False, "mismatches": [{"n": 2, "reason": "text drift"},
                                                        {"n": 5, "reason": "no matching **Chunk 5** in SCRIPT.md"}]}]
    assert exit_code(bg.main) == 3
    assert capsys.readouterr() == ("", "SCRIPT GATE FAILED - tts-chunks do NOT match S.md (no credits spent):\n"
                                       "  chunk 2: text drift\n  chunk 5: no matching **Chunk 5** in SCRIPT.md\n")
    assert fakes.check.calls == [(("S.md", ONE_CHUNK), {})]
    assert fakes.connection.events == []
    assert audio.is_dir()  # made before any gate
    assert not (audio / "_manifest.json").exists()


@pytest.mark.parametrize(("extra", "hf_script", "first_line", "checked"), [
    (["argv.md"], "env.md", "SCRIPT GATE OK - 2 chunks match argv.md\n", ["argv.md"]),
    ([], "env.md", "SCRIPT GATE OK - 2 chunks match env.md\n", ["env.md"]),
    ([""], "env.md", "SCRIPT GATE OK - 2 chunks match env.md\n", ["env.md"]),
    ([], None, WARNING, []),
    ([""], "", WARNING, []),
])
def test_the_script_is_the_third_argument_else_hf_script_else_none(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str],
        extra: list[str], hf_script: str | None, first_line: str, checked: list[str]) -> None:
    start(monkeypatch, tmp_path, [*ONE_CHUNK, {"file": "chunk-02.mp3", "text": "two"}], *extra)
    if hf_script is not None:
        monkeypatch.setenv("HF_SCRIPT", hf_script)
    fakes.page.answers[bg.READ_VOICE_JS] = ["ANA-2"]  # stop at the voice gate
    assert exit_code(bg.main) == 2
    assert capsys.readouterr().out == first_line + "VOICE: ANA-2\n"
    assert [args[0] for args, _ in fakes.check.calls] == checked


# ---- the voice gate


def test_a_wrong_voice_aborts_with_exit_2_before_anything_is_typed(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    audio = start(monkeypatch, tmp_path, ONE_CHUNK)
    fakes.page.answers[bg.READ_VOICE_JS] = ["ANA-2"]
    assert exit_code(bg.main) == 2
    assert capsys.readouterr() == (WARNING + "VOICE: ANA-2\n", "WRONG VOICE - aborting\n")
    assert fakes.page.calls == [("wait", 500), VOICE]
    assert fakes.connection.events == ["enter", "exit"]
    assert fakes.watch.calls == []
    assert not (audio / "_manifest.json").exists()


@pytest.mark.parametrize(("hf_voice", "shown", "code"), [
    (None, "MIKE-CLONE", "returned"), ("", "MIKE-CLONE", "returned"), ("yuli-1", "YULI-1", "returned"),
    (None, "MIKE", 2), ("yuli-1", "yuli-1", 2), ("yuli-1", "MIKE-CLONE", 2),
])
def test_the_voice_must_be_hf_voice_upper_cased_else_mike_clone(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str],
        hf_voice: str | None, shown: str, code: object) -> None:
    start(monkeypatch, tmp_path, [])
    if hf_voice is not None:
        monkeypatch.setenv("HF_VOICE", hf_voice)
    fakes.page.answers[bg.READ_VOICE_JS] = [shown]
    assert exit_code(bg.main) == code
    out = capsys.readouterr().out
    assert out == WARNING + f"VOICE: {shown}\n" + ("DONE 0/0\n" if code == "returned" else "")


# ---- what is seen already, and the prompt field


def test_seen_is_the_network_watch_seeded_with_the_pages_mp3_srcs_in_any_case(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    start(monkeypatch, tmp_path, [])
    fakes.seen["https://net/first.mp3"] = True
    fakes.page.answers[DOM_AUDIO_JS] = [["https://cdn/OLD.MP3", "https://cdn/clip.wav", "https://net/first.mp3",
                                         "https://cdn/a.mp3?sig=1"]]
    assert exit_code(bg.main) == "returned"
    assert fakes.watch.calls == [((fakes.page, bg.MP3_RE), {})]
    assert list(fakes.seen) == ["https://net/first.mp3", "https://cdn/OLD.MP3", "https://cdn/a.mp3?sig=1"]
    assert fakes.page.calls == [("wait", 500), VOICE, DOM]


@pytest.mark.parametrize(("elements", "queried", "field"), [
    ({"textarea", CE}, ["textarea"], "textarea"),
    ({CE}, ["textarea", CE], CE),
])
def test_the_prompt_field_is_the_textarea_else_the_contenteditable(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
        elements: set[str], queried: list[str], field: str) -> None:
    start(monkeypatch, tmp_path, ONE_CHUNK)
    fakes.page.elements = elements
    fakes.click.answers = [False]
    assert exit_code(bg.main) == "returned"
    assert fakes.page.calls == [("wait", 500), VOICE, DOM, *[("query_selector", q) for q in queried],
                                *typed(field, "one")]


def test_no_prompt_field_raises_its_assertion_and_lets_go_of_the_page(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    start(monkeypatch, tmp_path, ONE_CHUNK)
    fakes.page.elements = set()
    with pytest.raises(AssertionError, match=r"^no prompt field \(textarea or contenteditable\) on the page$"):
        bg.main()
    assert fakes.page.calls[-2:] == [("query_selector", "textarea"), ("query_selector", CE)]
    assert fakes.connection.events == ["enter", "exit"]
    assert fakes.click.calls == []


# ---- a run over three chunks: a take, no GENERATE button, a timeout

CHUNKS = [{"file": "chunk-01-grüße.mp3", "text": "Grüße, eins"}, {"file": "chunk-02.mp3", "text": "two"},
          {"file": "chunk-03.mp3", "text": "three"}]
SEEDED = "https://cdn/seeded.mp3"
LATE = "https://cdn/late.mp3"
TAKE = "https://cdn/take-1.mp3"
ROW_1 = """[
 {
  "file": "chunk-01-grüße.mp3",
  "ok": true,
  "url": "https://cdn/take-1.mp3"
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
    """The run, with `snapshots`: the manifest file's text at each GENERATE click (None before it exists). Each click
    also adds LATE to the watched URLs, as a response landing just after it would."""
    audio = start(monkeypatch, tmp_path, CHUNKS)
    manifest = audio / "_manifest.json"
    snapshots: list[str | None] = []

    def at_click(*_: Any) -> None:
        snapshots.append(manifest.read_text(encoding="utf-8") if manifest.exists() else None)
        fakes.seen.setdefault(LATE, True)

    fakes.page.answers[DOM_AUDIO_JS] = [[SEEDED]]
    fakes.click.answers = [True, False, True]
    fakes.click.effect = at_click
    fakes.wait.answers = [TAKE, None]
    code = exit_code(bg.main)
    return SimpleNamespace(code=code, std=capsys.readouterr(), manifest=manifest, snapshots=snapshots)


def test_three_chunks_print_ok_fail_and_done(three: Any) -> None:
    assert three.code == "returned"
    assert three.std.out == (WARNING + "VOICE: MIKE-CLONE\n"
                             "OK   chunk-01-grüße.mp3 https://cdn/take-1.mp3\nFAIL chunk-03.mp3\nDONE 1/3\n")
    assert three.std.err == ""


def test_three_chunks_make_these_page_calls(fakes: Any, three: Any) -> None:
    assert fakes.page.calls == [
        ("wait", 500), VOICE, DOM,
        ("query_selector", "textarea"), *typed("textarea", "Grüße, eins"), ("wait", 700),
        ("query_selector", "textarea"), *typed("textarea", "two"),  # no button: no 700 ms wait
        ("query_selector", "textarea"), *typed("textarea", "three"), ("wait", 700)]
    assert fakes.connection.events == ["enter", "exit"]


def test_three_chunks_save_the_manifest_in_utf8_after_every_chunk(three: Any) -> None:
    assert three.snapshots == [None, ROW_1 + "\n]", ROW_1 + ROW_2 + "\n]"]
    # the bytes: UTF-8 with the non-ASCII kept, and the line ends of a text-mode write on this system
    assert three.manifest.read_bytes() == (ROW_1 + ROW_2 + ROW_3 + "\n]").replace("\n", os.linesep).encode()


def test_three_chunks_wait_70_s_on_the_live_seen_and_a_set_taken_before_the_click(fakes: Any, three: Any) -> None:
    assert [c[0][3] for c in fakes.wait.calls] == [70, 70]
    assert [c[1] for c in fakes.wait.calls] == [{}, {}]
    assert all(c[0][0] is fakes.page and c[0][1] is fakes.seen for c in fakes.wait.calls)
    befores = [c[0][2] for c in fakes.wait.calls]
    assert all(isinstance(b, set) for b in befores)
    assert befores == [{SEEDED}, {SEEDED, LATE, TAKE}]  # the take is added to seen once it came
    assert list(fakes.seen) == [SEEDED, LATE, TAKE]
    assert [c[0] for c in fakes.click.calls] == [(fakes.page,)] * 3


# ---- what is read when: the OK/FAIL line against the manifest's save, and chunks.json's encoding


def test_the_ok_or_fail_line_is_printed_before_its_row_is_saved(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, printed: Any) -> None:
    audio = start(monkeypatch, tmp_path, CHUNKS)
    out = printed(audio / "_manifest.json")
    fakes.click.answers = [True, False, True]
    fakes.wait.answers = [TAKE, None]
    assert exit_code(bg.main) == "returned"
    assert out.lines == [  # each line, with the manifest's text as it was printed
        (WARNING.rstrip("\n"), None), ("VOICE: MIKE-CLONE", None),
        ("OK   chunk-01-grüße.mp3 https://cdn/take-1.mp3", None),  # a take: printed, then saved
        ("FAIL chunk-03.mp3", ROW_1 + ROW_2 + "\n]"),  # no button: saved, no line; a timeout: printed, then saved
        ("DONE 1/3", ROW_1 + ROW_2 + ROW_3 + "\n]")]


def test_chunks_json_is_read_as_utf8(fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    start(monkeypatch, tmp_path, [])
    (tmp_path / "chunks.json").write_bytes('[{"file": "chunk-01.mp3", "text": "Grüße"}]'.encode())  # not \u escapes
    fakes.click.answers = [False]
    assert exit_code(bg.main) == "returned"
    assert fakes.page.calls == [("wait", 500), VOICE, DOM, ("query_selector", "textarea"), *typed("textarea", "Grüße")]


# ---- a chunk with no "file" or no "text" fails before the step that needs it: no "file" before GENERATE, so no credits
# are spent on it, and no "text" before the prompt field is touched (order T17, 2026-12-24)


def test_a_chunk_with_no_file_is_typed_but_never_generated(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str],
        logged: Any) -> None:
    audio = start(monkeypatch, tmp_path, [{"text": "one"}])
    fakes.click.effect = logged("click_generate")
    fakes.wait.effect = logged("wait_for_new_mp3")
    with pytest.raises(KeyError) as raised:
        bg.main()
    assert raised.value.args == ("file",)
    assert fakes.click.calls == []
    assert fakes.page.calls == [("wait", 500), VOICE, DOM, ("query_selector", "textarea"), *typed("textarea", "one")]
    assert capsys.readouterr() == (WARNING + "VOICE: MIKE-CLONE\n", "")
    assert not (audio / "_manifest.json").exists()
    assert fakes.connection.events == ["enter", "exit"]


def test_a_chunk_with_no_text_fails_before_the_prompt_field_is_looked_for(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str],
        logged: Any) -> None:
    audio = start(monkeypatch, tmp_path, [{"file": "chunk-01.mp3"}])
    fakes.click.effect = logged("click_generate")
    fakes.wait.effect = logged("wait_for_new_mp3")
    with pytest.raises(KeyError) as raised:
        bg.main()
    assert raised.value.args == ("text",)
    assert fakes.click.calls == []
    assert fakes.page.calls == [("wait", 500), VOICE, DOM]
    assert capsys.readouterr() == (WARNING + "VOICE: MIKE-CLONE\n", "")
    assert not (audio / "_manifest.json").exists()
    assert fakes.connection.events == ["enter", "exit"]


# ---- a chunk whose "file" or "text" is there but null, empty or not a text: refused before its GENERATE, through run()'s
# own ERR line and exit 1; the chunks before it keep their rows (order T18, 2026-12-25)

NOT_A_TEXT = [(None, "null"), ("", '""'), (7, "7"), (["two", "zwölf"], '["two", "zwölf"]')]


@pytest.mark.parametrize(("value", "shown"), NOT_A_TEXT)
@pytest.mark.parametrize(("key", "chunk", "touched"), [
    ("file", "chunk 2", [("query_selector", "textarea"), *typed("textarea", "two")]),  # typed, as with no "file"
    ("text", 'chunk 2 ("chunk-02.mp3")', []),  # the prompt field is never looked for, as with no "text"
])
def test_a_value_that_is_not_a_text_stops_the_run_before_that_chunks_generate(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str],
        key: str, chunk: str, touched: list[tuple[Any, ...]], value: Any, shown: str) -> None:
    audio = start(monkeypatch, tmp_path, [CHUNKS[0], {**CHUNKS[1], key: value}, CHUNKS[2]])  # no SCRIPT.md: no gate
    fakes.wait.answers = [TAKE]
    assert exit_code(lambda: run(bg.main)) == 1
    assert capsys.readouterr() == (
        WARNING + "VOICE: MIKE-CLONE\nOK   chunk-01-grüße.mp3 https://cdn/take-1.mp3\n",
        f'ERR {chunk}: stopped before GENERATE, because "{key}" must be a text that is not empty, and is {shown}\n')
    assert (len(fakes.click.calls), len(fakes.wait.calls)) == (1, 1)  # chunk 1's
    assert fakes.page.calls == [("wait", 500), VOICE, DOM, ("query_selector", "textarea"),
                                *typed("textarea", "Grüße, eins"), ("wait", 700), *touched]
    assert (audio / "_manifest.json").read_text(encoding="utf-8") == ROW_1 + "\n]"
    assert fakes.connection.events == ["enter", "exit"]


@pytest.mark.parametrize(("value", "shown"), NOT_A_TEXT[:2])
def test_a_file_that_the_script_gate_lets_through_is_refused_before_generate(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str],
        value: Any, shown: str) -> None:
    script = tmp_path / "SCRIPT.md"
    script.write_text("**Chunk 1 - a**\n> one\n", encoding="utf-8")
    monkeypatch.setattr(bg, "check", verify_tts.check)  # the real gate: it takes such a chunk's place in the list
    audio = start(monkeypatch, tmp_path, [{"file": value, "text": "one"}], str(script))
    assert exit_code(lambda: run(bg.main)) == 1
    assert capsys.readouterr() == (
        f"SCRIPT GATE OK - 1 chunks match {script}\nVOICE: MIKE-CLONE\n",
        f'ERR chunk 1: stopped before GENERATE, because "file" must be a text that is not empty, and is {shown}\n')
    assert (fakes.click.calls, fakes.wait.calls) == ([], [])
    assert not (audio / "_manifest.json").exists()


@pytest.mark.parametrize("file", [None, "", 7])
def test_a_chunk_with_no_usable_file_or_text_is_named_by_its_number_alone(
        fakes: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str],
        file: Any) -> None:
    start(monkeypatch, tmp_path, [{"file": file, "text": ""}])
    assert exit_code(lambda: run(bg.main)) == 1
    assert capsys.readouterr().err == (
        'ERR chunk 1: stopped before GENERATE, because "text" must be a text that is not empty, and is ""\n')
    assert fakes.click.calls == []
