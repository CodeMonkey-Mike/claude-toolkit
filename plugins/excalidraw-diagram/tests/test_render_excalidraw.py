"""Pins what render_excalidraw.render does (roadmap D3, order T16): its stderr, exit codes, return value and every
Playwright call, in order, with its arguments. Nothing here starts a browser: Playwright is a fake that records."""
from __future__ import annotations

import importlib.util
import subprocess
import sys
import types
from pathlib import Path
from typing import Any

import pytest

REFERENCES = Path(__file__).resolve().parent.parent / "references"
SCRIPT = REFERENCES / "render_excalidraw.py"
TEMPLATE_URL = (REFERENCES / "render_template.html").as_uri()

_spec = importlib.util.spec_from_file_location("render_excalidraw", SCRIPT)
assert _spec is not None and _spec.loader is not None
rx: Any = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rx)

Call = tuple[str, tuple[object, ...], dict[str, object]]


def call(name: str, *args: object, **kwargs: object) -> Call:
    return (name, args, kwargs)


class Stage:
    """What the fake Playwright answers, and every call it was given, in order."""

    def __init__(self) -> None:
        self.calls: list[Call] = []
        self.launch_error: Exception | None = None
        self.render_result: object = {"success": True}
        self.svg_found = True

    def record(self, name: str, *args: object, **kwargs: object) -> None:
        self.calls.append(call(name, *args, **kwargs))


class FakeSvg:
    def __init__(self, stage: Stage) -> None:
        self.stage = stage

    def screenshot(self, *args: object, **kwargs: object) -> None:
        self.stage.record("svg.screenshot", *args, **kwargs)


class FakePage:
    def __init__(self, stage: Stage) -> None:
        self.stage = stage

    def goto(self, *args: object, **kwargs: object) -> None:
        self.stage.record("page.goto", *args, **kwargs)

    def wait_for_function(self, *args: object, **kwargs: object) -> None:
        self.stage.record("page.wait_for_function", *args, **kwargs)

    def evaluate(self, *args: object, **kwargs: object) -> object:
        self.stage.record("page.evaluate", *args, **kwargs)
        return self.stage.render_result

    def query_selector(self, *args: object, **kwargs: object) -> FakeSvg | None:
        self.stage.record("page.query_selector", *args, **kwargs)
        return FakeSvg(self.stage) if self.stage.svg_found else None


class FakeBrowser:
    def __init__(self, stage: Stage) -> None:
        self.stage = stage

    def new_page(self, *args: object, **kwargs: object) -> FakePage:
        self.stage.record("browser.new_page", *args, **kwargs)
        return FakePage(self.stage)

    def close(self, *args: object, **kwargs: object) -> None:
        self.stage.record("browser.close", *args, **kwargs)


class FakeChromium:
    def __init__(self, stage: Stage) -> None:
        self.stage = stage

    def launch(self, *args: object, **kwargs: object) -> FakeBrowser:
        self.stage.record("chromium.launch", *args, **kwargs)
        if self.stage.launch_error is not None:
            raise self.stage.launch_error
        return FakeBrowser(self.stage)


class FakeSession:
    """What sync_playwright() gives: a context manager whose `p.chromium` launches the fake browser."""

    def __init__(self, stage: Stage) -> None:
        self.stage = stage
        self.chromium = FakeChromium(stage)

    def __enter__(self) -> FakeSession:
        self.stage.record("sync_playwright.__enter__")
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None,
                 tb: types.TracebackType | None) -> None:
        self.stage.record("sync_playwright.__exit__", exc_type)


@pytest.fixture(autouse=True)
def no_real_playwright(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test starts with Playwright missing, so none can reach the real one; `stage` puts the fake in."""
    monkeypatch.setitem(sys.modules, "playwright.sync_api", None)


@pytest.fixture
def stage(monkeypatch: pytest.MonkeyPatch) -> Stage:
    s = Stage()
    fake = types.ModuleType("playwright.sync_api")

    def sync_playwright() -> FakeSession:
        s.record("sync_playwright")
        return FakeSession(s)

    setattr(fake, "sync_playwright", sync_playwright)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", fake)
    return s


@pytest.fixture
def no_template(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """The script seems to live in an empty temp folder, so its template isn't found; returns the path it looks at."""
    folder = tmp_path / "references"
    folder.mkdir()
    monkeypatch.setattr(rx, "__file__", str(folder / "render_excalidraw.py"))
    return folder / "render_template.html"


def diagram(tmp_path: Path, text: str, name: str = "d.excalidraw") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def exit_code(excalidraw_path: Path) -> object:
    with pytest.raises(SystemExit) as stopped:
        rx.render(excalidraw_path)
    return stopped.value.code


SMALL = '{"type":"excalidraw","elements":[{"type":"rectangle","x":0,"y":0,"width":100,"height":100}]}'
SMALL_SCRIPT = ('window.renderDiagram({"type": "excalidraw", "elements": '
                '[{"type": "rectangle", "x": 0, "y": 0, "width": 100, "height": 100}]})')
LAUNCH = [call("sync_playwright"), call("sync_playwright.__enter__"), call("chromium.launch", headless=True)]
EXIT_1 = [call("browser.close"), call("sync_playwright.__exit__", SystemExit)]


def open_page(width: int, height: int, scale: int = 2) -> list[Call]:
    return [
        call("browser.new_page", viewport={"width": width, "height": height}, device_scale_factor=scale),
        call("page.goto", TEMPLATE_URL),
        call("page.wait_for_function", "window.__moduleReady === true", timeout=30000),
    ]


def drawn(script: str) -> list[Call]:
    return [call("page.evaluate", script),
            call("page.wait_for_function", "window.__renderComplete === true", timeout=15000),
            call("page.query_selector", "#root svg")]


def test_without_playwright_it_says_how_to_install_before_reading_the_file(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # The file doesn't exist: reading it would raise FileNotFoundError instead of exiting.
    assert exit_code(tmp_path / "missing.excalidraw") == 1
    assert capsys.readouterr().err == (
        "ERROR: playwright not installed.\n"
        "Run: cd .claude/skills/excalidraw-diagram/references && uv sync && uv run playwright install chromium\n")


@pytest.mark.usefixtures("no_template")
def test_bad_json_is_reported_before_the_template_is_looked_for(
        stage: Stage, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = diagram(tmp_path, "not json")
    assert exit_code(path) == 1
    assert capsys.readouterr().err == f"ERROR: Invalid JSON in {path}: Expecting value: line 1 column 1 (char 0)\n"
    assert stage.calls == []


@pytest.mark.usefixtures("no_template")
def test_an_invalid_diagram_lists_each_error(
        stage: Stage, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert exit_code(diagram(tmp_path, '{"type": "drawing", "elements": []}')) == 1
    assert capsys.readouterr().err == (
        "ERROR: Invalid Excalidraw file:\n"
        "  - Expected type 'excalidraw', got 'drawing'\n"
        "  - 'elements' array is empty \u2014 nothing to render\n")
    assert stage.calls == []


def test_a_missing_template_starts_no_browser(
        stage: Stage, no_template: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert exit_code(diagram(tmp_path, SMALL)) == 1
    assert capsys.readouterr().err == f"ERROR: Template not found at {no_template}\n"
    assert stage.calls == []


@pytest.mark.parametrize("message", ["Executable doesn't exist at C:/x/chrome.exe", "browserType.launch: failed"])
def test_chromium_not_installed_says_how_to_install_it(
        stage: Stage, tmp_path: Path, capsys: pytest.CaptureFixture[str], message: str) -> None:
    stage.launch_error = RuntimeError(message)
    assert exit_code(diagram(tmp_path, SMALL)) == 1
    assert capsys.readouterr().err == (
        "ERROR: Chromium not installed for Playwright.\n"
        "Run: cd .claude/skills/excalidraw-diagram/references && uv run playwright install chromium\n")
    assert stage.calls == [*LAUNCH, call("sync_playwright.__exit__", SystemExit)]


def test_any_other_launch_error_is_raised_again(
        stage: Stage, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    boom = RuntimeError("out of memory")
    stage.launch_error = boom
    with pytest.raises(RuntimeError) as raised:
        rx.render(diagram(tmp_path, SMALL))
    assert raised.value is boom
    assert capsys.readouterr().err == ""
    assert stage.calls == [*LAUNCH, call("sync_playwright.__exit__", RuntimeError)]


@pytest.mark.parametrize(("result", "message"), [
    (None, "renderDiagram returned null"),
    ({}, "renderDiagram returned null"),
    ({"success": False}, "Unknown render error"),
    ({"success": False, "error": "bad element"}, "bad element"),
    ({"error": "bad element"}, "bad element"),
    ({"success": False, "error": None}, "None"),
])
def test_a_failed_render_closes_the_browser_and_exits(
        stage: Stage, tmp_path: Path, capsys: pytest.CaptureFixture[str], result: object, message: str) -> None:
    stage.render_result = result
    assert exit_code(diagram(tmp_path, SMALL)) == 1
    assert capsys.readouterr().err == f"ERROR: Render failed: {message}\n"
    assert stage.calls == [*LAUNCH, *open_page(260, 600), call("page.evaluate", SMALL_SCRIPT), *EXIT_1]


def test_no_svg_after_render_closes_the_browser_and_exits(
        stage: Stage, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    stage.svg_found = False
    assert exit_code(diagram(tmp_path, SMALL)) == 1
    assert capsys.readouterr().err == "ERROR: No SVG element found after render.\n"
    assert stage.calls == [*LAUNCH, *open_page(260, 600), *drawn(SMALL_SCRIPT), *EXIT_1]


def test_it_renders_the_whole_file_beside_it_as_png(
        stage: Stage, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # Read as UTF-8, sent re-encoded (ASCII escapes, ", " and ": "), deleted elements included.
    path = diagram(tmp_path, '{"type":"excalidraw","elements":[{"type":"text","x":10,"y":20,"width":300,'
                             '"height":700,"text":"Caf\u00e9"},{"type":"rectangle","x":9000,"isDeleted":true}]}')
    assert rx.render(path) == tmp_path / "d.png"
    assert capsys.readouterr() == ("", "")
    script = ('window.renderDiagram({"type": "excalidraw", "elements": [{"type": "text", "x": 10, "y": 20, '
              '"width": 300, "height": 700, "text": "Caf\\u00e9"}, {"type": "rectangle", "x": 9000, '
              '"isDeleted": true}]})')
    assert stage.calls == [
        *LAUNCH, *open_page(460, 860), *drawn(script),
        call("svg.screenshot", path=str(tmp_path / "d.png")),
        call("browser.close"),
        call("sync_playwright.__exit__", None),
    ]


def test_it_uses_the_output_path_scale_and_width_given(stage: Stage, tmp_path: Path) -> None:
    out = tmp_path / "out" / "picture.png"
    assert rx.render(diagram(tmp_path, SMALL), out, scale=3, max_width=200) == out
    assert stage.calls == [
        *LAUNCH, *open_page(200, 600, scale=3), *drawn(SMALL_SCRIPT),
        call("svg.screenshot", path=str(out)),
        call("browser.close"),
        call("sync_playwright.__exit__", None),
    ]


@pytest.mark.parametrize(("elements", "max_width", "size"), [
    ('{"type":"rectangle","x":0,"y":0,"width":100,"height":100}', 1920, (260, 600)),
    ('{"type":"rectangle","x":-50,"y":30,"width":100.9,"height":700.9}', 1920, (260, 860)),
    ('{"type":"rectangle","x":0,"y":0,"width":3000,"height":1000}', 1920, (1920, 1160)),
    ('{"type":"rectangle","x":0,"y":0,"width":3000,"height":1000}', 2500, (2500, 1160)),
    ('{"type":"rectangle","x":0,"y":0,"width":100,"height":700},'
     '{"type":"rectangle","x":5000,"y":5000,"width":10,"height":10,"isDeleted":true}', 1920, (260, 860)),
    ('{"type":"arrow","x":10,"y":20,"width":1,"height":1,"points":[[0,0],[300,700]]}', 1920, (460, 860)),
    ('{"type":"rectangle","x":0,"y":0,"width":100,"height":100,"isDeleted":true}', 1920, (960, 760)),
])
def test_the_viewport_is_the_diagram_plus_80_each_side(
        stage: Stage, tmp_path: Path, elements: str, max_width: int, size: tuple[int, int]) -> None:
    rx.render(diagram(tmp_path, f'{{"type":"excalidraw","elements":[{elements}]}}'), max_width=max_width)
    pages = [c for c in stage.calls if c[0] == "browser.new_page"]
    assert pages == [open_page(*size)[0]]


# ---- a file or an answer of another shape than Excalidraw's: what each did before the types (order T19, 2026-12-25)


@pytest.mark.usefixtures("no_template")
def test_an_empty_file_is_reported_as_bad_json(
        stage: Stage, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = diagram(tmp_path, "")
    assert exit_code(path) == 1
    assert capsys.readouterr().err == f"ERROR: Invalid JSON in {path}: Expecting value: line 1 column 1 (char 0)\n"
    assert stage.calls == []


@pytest.mark.usefixtures("no_template")
@pytest.mark.parametrize(("text", "errors"), [
    ("{}", ["Expected type 'excalidraw', got 'None'", "Missing 'elements' array"]),
    ('{"type": 5, "elements": [{}]}', ["Expected type 'excalidraw', got '5'"]),
    ('{"type": "excalidraw"}', ["Missing 'elements' array"]),
    ('{"type": "excalidraw", "elements": null}', ["'elements' must be an array"]),
    ('{"type": "excalidraw", "elements": {"0": {}}}', ["'elements' must be an array"]),
])
def test_a_missing_or_wrong_type_or_elements_is_listed(
        stage: Stage, tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str, errors: list[str]) -> None:
    assert exit_code(diagram(tmp_path, text)) == 1
    assert capsys.readouterr().err == "ERROR: Invalid Excalidraw file:\n" + "".join(f"  - {e}\n" for e in errors)
    assert stage.calls == []


@pytest.mark.usefixtures("no_template")
@pytest.mark.parametrize(("value", "kind"), [
    ("[]", "list"), ("[{}]", "list"), ('"excalidraw"', "str"), ("5", "int"), ("0.5", "float"), ("true", "bool"),
    ("null", "NoneType")])
@pytest.mark.parametrize("text", [
    "%s",  # the whole file
    '{"type": "excalidraw", "elements": [%s]}',
    '{"type": "excalidraw", "elements": [{"x": "a"}, %s]}',  # found before any element is measured
])
def test_a_file_or_an_element_that_is_no_object_is_an_attribute_error(
        stage: Stage, tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str, value: str, kind: str) -> None:
    with pytest.raises(AttributeError) as raised:
        rx.render(diagram(tmp_path, text % value))
    assert str(raised.value) == f"'{kind}' object has no attribute 'get'"
    assert capsys.readouterr() == ("", "")
    assert stage.calls == []


@pytest.mark.usefixtures("no_template")
@pytest.mark.parametrize(("element", "error", "message"), [
    ('{"x": "a"}', TypeError, "'<' not supported between instances of 'str' and 'float'"),
    ('{"y": null}', TypeError, "'<' not supported between instances of 'NoneType' and 'float'"),
    ('{"width": null}', TypeError, "bad operand type for abs(): 'NoneType'"),
    ('{"height": "10"}', TypeError, "bad operand type for abs(): 'str'"),
    ('{"width": Infinity}', OverflowError, "cannot convert float infinity to integer"),
    ('{"type": "arrow", "points": null}', TypeError, "'NoneType' object is not iterable"),
    ('{"type": "arrow", "points": [5]}', TypeError, "cannot unpack non-iterable int object"),
    ('{"type": "line", "points": [[1]]}', ValueError, "not enough values to unpack (expected 2, got 1)"),
    ('{"type": "line", "points": [["1", 2]]}', TypeError, "unsupported operand type(s) for +: 'int' and 'str'"),
    ('{"type": "line", "y": [], "points": [[1, 2]]}', TypeError, 'can only concatenate list (not "int") to list'),
])
def test_a_measure_of_the_wrong_type_fails_where_it_is_counted(
        stage: Stage, tmp_path: Path, capsys: pytest.CaptureFixture[str], element: str, error: type[Exception],
        message: str) -> None:
    with pytest.raises(error) as raised:
        rx.render(diagram(tmp_path, f'{{"type": "excalidraw", "elements": [{element}]}}'))
    assert (type(raised.value), str(raised.value)) == (error, message)
    assert capsys.readouterr() == ("", "")
    assert stage.calls == []


@pytest.mark.parametrize(("elements", "size"), [
    ("{}", (160, 600)),  # each missing measure is 0
    ('{"x": 100, "y": 50, "width": 1000}, {"x": 40, "height": 900}', (1220, 1060)),
    ('{"width": -300, "height": -700}', (460, 860)),
    ('{"x": true, "width": 100}', (260, 600)),
    ('{"type": "arrow", "width": 300, "height": 700}', (460, 860)),  # no points: its box
    ('{"type": "arrow", "width": 300, "points": []}', (960, 760)),  # nothing to measure: 800 x 600
    ('{"type": "line", "width": null, "points": [[-10, -20], [90, 780]]}', (260, 960)),  # its box is not read
    ('{"type": "rectangle", "width": 300, "points": null}', (460, 600)),  # nor are the points of another type
    ('{"width": 300}, {"x": "a", "isDeleted": 1}, {"x": null, "isDeleted": "no"}', (460, 600)),
    ('{"width": 300, "isDeleted": null}, {"height": 700, "isDeleted": 0}', (460, 860)),
])
def test_missing_fields_and_fields_that_are_not_read_still_give_a_viewport(
        stage: Stage, tmp_path: Path, elements: str, size: tuple[int, int]) -> None:
    rx.render(diagram(tmp_path, f'{{"type": "excalidraw", "elements": [{elements}]}}'))
    assert [c for c in stage.calls if c[0] == "browser.new_page"] == [open_page(*size)[0]]


def test_fields_the_script_does_not_read_reach_the_page(stage: Stage, tmp_path: Path) -> None:
    text = ('{"type": "excalidraw", "version": 2, "elements": [{"id": "a", "boundElements": [{"id": "b"}], "x": 1.5}], '
            '"appState": {"viewBackgroundColor": null}, "files": {}}')
    rx.render(diagram(tmp_path, text))
    assert [c for c in stage.calls if c[0] == "page.evaluate"] == [call("page.evaluate", f"window.renderDiagram({text})")]


@pytest.mark.parametrize(("result", "message"), [
    ("", "renderDiagram returned null"),
    (0, "renderDiagram returned null"),
    (False, "renderDiagram returned null"),
    ([], "renderDiagram returned null"),
    ({"success": 0, "error": ["bad", 1]}, "['bad', 1]"),
    ({"success": None, "width": "10"}, "Unknown render error"),
])
def test_an_empty_answer_or_an_error_that_is_no_text_is_a_failed_render(
        stage: Stage, tmp_path: Path, capsys: pytest.CaptureFixture[str], result: object, message: str) -> None:
    stage.render_result = result
    assert exit_code(diagram(tmp_path, SMALL)) == 1
    assert capsys.readouterr().err == f"ERROR: Render failed: {message}\n"
    assert stage.calls[-3:] == [call("page.evaluate", SMALL_SCRIPT), *EXIT_1]


@pytest.mark.parametrize(("result", "kind"), [("drawn", "str"), (5, "int"), (True, "bool"), ([{"success": True}], "list")])
def test_an_answer_that_is_no_object_is_an_attribute_error(
        stage: Stage, tmp_path: Path, capsys: pytest.CaptureFixture[str], result: object, kind: str) -> None:
    stage.render_result = result
    with pytest.raises(AttributeError) as raised:
        rx.render(diagram(tmp_path, SMALL))
    assert str(raised.value) == f"'{kind}' object has no attribute 'get'"
    assert capsys.readouterr() == ("", "")
    # the browser is not closed by the script: Playwright's own exit does it
    assert stage.calls[-2:] == [call("page.evaluate", SMALL_SCRIPT), call("sync_playwright.__exit__", AttributeError)]


@pytest.mark.parametrize("success", [1, "yes", [0]])
def test_any_truthy_success_is_a_drawn_diagram(stage: Stage, tmp_path: Path, success: object) -> None:
    stage.render_result = {"success": success, "error": "not read"}
    assert rx.render(diagram(tmp_path, SMALL)) == tmp_path / "d.png"
    assert call("svg.screenshot", path=str(tmp_path / "d.png")) in stage.calls


def test_importing_the_script_needs_no_playwright(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "playwright", None)
    spec = importlib.util.spec_from_file_location("render_excalidraw_again", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert callable(getattr(module, "render"))


def test_help_runs_isolated_and_starts_no_browser() -> None:
    # SKILL.md runs the script with -I, which leaves its own folder off sys.path: it can import nothing beside it.
    done = subprocess.run([sys.executable, "-I", str(SCRIPT), "--help"], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0
    assert done.stdout.startswith("usage: render_excalidraw.py")
