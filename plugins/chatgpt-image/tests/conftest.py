"""chatgpt-image's tests. They import the scripts by name, as the scripts' callers do, so the scripts folder goes
first on sys.path. Nothing here may reach the live ChatGPT account: Playwright is missing in every test (a fake page
is passed in instead), and the chat registry and the screenshots go into the test's own temp folder.

The `world` fixture (roadmap D3, order T16) is everything gen_images' Generator touches outside itself, faked: the
page, the clock, the random draws, chat_pool, chat_delete, project_folders and what is printed. Each call is one event
in one ordered list, which the tests of Generator.gen_one and Generator.run compare whole: a call that moves, a wait
that goes or a line printed earlier fails them. No test really waits: the page's waits move the fake clock."""
from __future__ import annotations

import builtins
import random
import sys
import tempfile
import time
import types
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import chat_delete  # noqa: E402
import chat_pool  # noqa: E402
import gen_images  # noqa: E402
import gen_notice  # noqa: E402
import project_folders  # noqa: E402

Event = tuple[object, ...]
EPOCH = 1_750_000_000.0  # time.time() is this plus the fake clock
PROMPT = "a cat"
CONV = "https://chatgpt.com/c/conv-1"
HOME = "https://chatgpt.com/"
BORN = "https://chatgpt.com/c/born-1"
OLD = "https://files.oaiusercontent.com/f?id=file_old1"  # on the page before the send
NEW = "https://chatgpt.com/backend-api/estuary/content?id=file_new1&sig=a"  # the render
RENDER = b"R" * 6000  # what fetching NEW gives: 5 KB
POOL_CALLS = ("get_active_url", "mark_dead", "count_for", "cap", "confirm_and_register", "record_image",
              "journal_start", "journal_end", "count_for_url", "retire_url", "launch_profile")
SELECTORS = {gen_images.COMPOSER_SEL: "composer", 'input[type="file"][multiple]': "files", 'input[type="file"]': "file",
             'button[data-testid="send-button"], button[aria-label*="Send"]': "send",
             'div[role="dialog"][data-state="open"], div[role="dialog"]': "dialog", "body": "body"}
SCRIPTS = {gen_notice.PAGE_NOTICES_JS: "notices", gen_images.GET_GEN_IMGS_JS: "imgs", gen_images.ASSISTANT_TEXTS_JS: "texts",
           gen_images.CONV_IMAGES_JS: "conv", gen_images.FILE_URL_JS: "file", gen_images.NEWEST_CONV_JS: "newest",
           "() => window.scrollTo(0, document.body.scrollHeight)": "scroll"}


@pytest.fixture(autouse=True)
def nothing_live(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setitem(sys.modules, "playwright", None)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", None)
    monkeypatch.setattr(chat_pool, "REG", tmp_path / "chatgpt-image-chats.json")
    # The temp folder is the test's own, and DIAG_DIR lies in it where it lies in the real one.
    diag_dir = tmp_path / gen_images.DIAG_DIR.relative_to(tempfile.gettempdir())
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(gen_images, "DIAG_DIR", diag_dir)


def take(answers: dict[Any, Any], call: object) -> object:
    """The next answer of a scripted call: one per call, and the last one repeats. An exception is raised, and a
    function is called (an answer that depends on the clock). What is left goes back as a new list: the scripted one
    stays whole, for it may be a @parametrize row that the same test reads again."""
    answer, *left = answers[call]
    answers[call] = left or [answer]
    if isinstance(answer, BaseException):
        raise answer
    return answer() if callable(answer) else answer


class World:
    """The fakes, their scripted answers, and every call they got (`events`)."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.tmp, self.monkeypatch = tmp_path, monkeypatch
        self.events: list[Event] = []
        self.now = Fraction(0)  # the fake clock, in seconds: exact, so a loop's 80 s edge can't flip on rounding
        self.page = Page(self)
        self.browser = Browser(self)
        self.answers: dict[str, list[object]] = {
            "get_active_url": [None], "mark_dead": [None], "count_for": [3], "cap": [30],
            "confirm_and_register": [{"url": BORN}], "record_image": [None], "journal_start": ["run-1"],
            "journal_end": [None], "count_for_url": [1], "retire_url": [True], "launch_profile": [self.browser],
            "sweep_retired": [{"deleted": 0}], "folders": [[]]}

    def log(self, *event: object) -> None:
        self.events.append(event)

    def stub(self, name: str) -> Callable[..., object]:
        """A stand-in for chat_pool.<name> and the like: logs (name, its arguments) and gives the scripted answer."""
        def call(*args: object, **kwargs: object) -> object:
            self.log(name, *args, *([kwargs] if kwargs else []))
            return take(self.answers, name)
        return call

    def install(self) -> None:
        mp = self.monkeypatch
        for name in POOL_CALLS:
            mp.setattr(chat_pool, name, self.stub(name))
        mp.setattr(chat_delete, "sweep_retired", self.stub("sweep_retired"))
        mp.setattr(project_folders, "folders", self.stub("folders"))
        mp.setattr(time, "monotonic", lambda: self.now)
        mp.setattr(time, "time", self.time)
        mp.setattr(time, "sleep", self.sleep)
        mp.setattr(time, "strftime", self.strftime)
        mp.setattr(random, "randint", self.randint)
        mp.setattr(builtins, "print", Out(self).print)  # pytest puts its own sys.stdout back for each test

    @staticmethod
    def strftime(fmt: str, *_: object) -> str:
        return f"<{fmt}>"

    def time(self) -> float:
        self.log("time")
        return float(EPOCH + self.now)

    def sleep(self, seconds: float) -> None:
        self.log("sleep", seconds)
        self.now += Fraction(seconds)

    def randint(self, lo: int, hi: int) -> int:
        self.log("randint", lo, hi)
        return lo

    def playwright(self) -> None:
        """run() imports sync_playwright late: give it a stand-in whose start and stop are logged."""
        module = types.ModuleType("playwright.sync_api")
        setattr(module, "sync_playwright", lambda: Session(self))
        self.monkeypatch.setitem(sys.modules, "playwright.sync_api", module)

    def generator(self, cls: type[gen_images.Generator] = gen_images.Generator, **kwargs: Any) -> gen_images.Generator:
        options: dict[str, Any] = {"outdir": self.tmp / "out", "registry": self.tmp / "reg.json", **kwargs}
        made = cls("x-tweets", **options)
        fake: Any = self.page  # stands in for a Playwright page
        made.page = fake
        return made

    def response(self, src: str, ok: bool = True, body: bytes = RENDER) -> Response:
        return Response(self, src, ok, body)

    @staticmethod
    def item(**more: object) -> dict[str, object]:
        return {"image_id": "ab12cd34", "slug": "my-slug", "prompt": PROMPT, **more}


class Out:
    """What is printed: each line is an event ("print", line)."""

    def __init__(self, world: World) -> None:
        self.world, self.partial = world, ""

    def write(self, text: str) -> int:
        self.partial += text
        while "\n" in self.partial:
            line, self.partial = self.partial.split("\n", 1)
            self.world.log("print", line)
        return len(text)

    def print(self, *values: object, sep: str | None = " ", end: str | None = "\n", **_: object) -> None:
        self.write((" " if sep is None else sep).join(map(str, values)) + ("\n" if end is None else end))


class Page:
    """The ChatGPT page. The composer holds what was typed; Enter and the send button empty it (the message went)
    unless told otherwise. page.url, evaluate, request.get and any (action, what) can be scripted."""

    def __init__(self, world: World) -> None:
        self.world = world
        self.keyboard = Keyboard(self)
        self.request = Request(self)
        self.composer = ""
        self.enter_sends = True
        self.button_sends = True
        self.urls: list[object] = [CONV]
        self.evals: dict[str, list[object]] = {"imgs": [[OLD], [OLD], [OLD, NEW]], "texts": [[]]}
        self.renders: dict[str, list[object]] = {}
        self.script: dict[tuple[str, str], list[object]] = {}

    def act(self, action: str, what: str, *args: object) -> object:
        self.world.log(action, what, *args)
        return take(self.script, (action, what)) if self.script.get((action, what)) else None

    @property
    def url(self) -> object:
        value = take(vars(self), "urls")
        self.world.log("url", value)
        return value

    def locator(self, selector: str, **kwargs: object) -> Locator:
        name = SELECTORS.get(selector, selector)
        self.world.log("locator", name, *([kwargs] if kwargs else []))
        return Locator(self, name)

    def evaluate(self, script: str, *args: object) -> object:
        name = SCRIPTS.get(script, script)
        self.world.log("evaluate", name, *args)
        return take(self.evals, name) if self.evals.get(name) else None

    def wait_for_timeout(self, ms: int) -> None:
        self.world.log("wait", ms)
        self.world.now += Fraction(ms, 1000)

    def goto(self, url: str) -> None:
        self.act("goto", url)

    def wait_for_load_state(self, state: str) -> None:
        self.world.log("load_state", state)

    def reload(self) -> None:
        self.world.log("reload")

    def route(self, pattern: str, handler: object) -> None:
        self.world.log("route", pattern)

    def unroute(self, pattern: str) -> None:
        self.world.log("unroute", pattern)

    def screenshot(self, path: str) -> None:
        self.world.log("screenshot", Path(path).name)


class Locator:
    def __init__(self, page: Page, name: str) -> None:
        self.page, self.name = page, name

    @property
    def first(self) -> Locator:
        self.page.world.log("first", self.name)
        return self

    def click(self, **kwargs: object) -> None:
        self.page.act("click", self.name, kwargs)
        if self.name == "send" and self.page.button_sends:
            self.page.composer = ""

    def inner_text(self, **kwargs: object) -> str:
        got = self.page.act("inner_text", self.name, kwargs)
        return self.page.composer if got is None else str(got)

    def wait_for(self, **kwargs: object) -> None:
        self.page.act("wait_for", self.name, kwargs)

    def count(self) -> int:
        got = self.page.act("count", self.name)
        return 0 if got is None else int(str(got))

    def set_input_files(self, files: object, **kwargs: object) -> None:
        self.page.act("set_input_files", self.name, files, kwargs)


class Keyboard:
    def __init__(self, page: Page) -> None:
        self.page = page

    def press(self, key: str) -> None:
        self.page.act("press", key)
        if key == "Delete" or (key == "Enter" and self.page.enter_sends):
            self.page.composer = ""

    def type(self, text: str) -> None:
        self.page.world.log("type", text)
        self.page.composer += text


class Request:
    def __init__(self, page: Page) -> None:
        self.page = page

    def get(self, src: str) -> object:
        self.page.world.log("get", src)
        if not self.page.renders.get(src):
            return Response(self.page.world, src, True, RENDER)
        return take(self.page.renders, src)


class Response:
    def __init__(self, world: World, src: str, ok: bool, body: bytes) -> None:
        self.world, self.src, self.ok, self.buf = world, src, ok, body

    def body(self) -> bytes:
        self.world.log("body", self.src)
        return self.buf


class Browser:
    def __init__(self, world: World) -> None:
        self.world = world

    def new_page(self) -> Page:
        self.world.log("new_page")
        return self.world.page

    def close(self) -> None:
        self.world.log("close")


class Session:
    """What sync_playwright() gives: a context manager whose start and stop are logged."""

    def __init__(self, world: World) -> None:
        self.world = world

    def __enter__(self) -> str:
        self.world.log("playwright start")
        return "the playwright"

    def __exit__(self, *exc: object) -> None:
        self.world.log("playwright stop")


class Steps:
    """What Generator.gen_one does, step by step, as the events the world logs: the default scenario has no
    reference, the prompt is typed at once, Enter sends it, the page is on CONV, and NEW shows up at the first look."""

    PROMPT, CONV, HOME, BORN, OLD, NEW, RENDER, EPOCH = PROMPT, CONV, HOME, BORN, OLD, NEW, RENDER, EPOCH

    @staticmethod
    def no_dialog() -> list[Event]:
        return [("locator", "dialog"), ("count", "dialog")]

    @staticmethod
    def opened() -> list[Event]:
        """dismiss_dialog finds no dialog, the composer takes its click, then 600 ms."""
        return [*Steps.no_dialog(), ("locator", "composer"), ("first", "composer"),
                ("click", "composer", {"timeout": 30000}), ("wait", 600)]

    @staticmethod
    def attached(ref: str) -> list[Event]:
        """One reference attached by upload_ref, then 5 s for the editor."""
        return [("locator", "files"), ("locator", "file"), ("first", "file"),
                ("wait_for", "file", {"state": "attached", "timeout": 8000}),
                ("set_input_files", "file", ref, {"timeout": 8000}), ("wait", 4000), ("wait", 5000)]

    @staticmethod
    def baseline() -> list[Event]:
        """The images on the page and the assistant's replies, before the prompt is typed."""
        return [("evaluate", "imgs"), ("evaluate", "texts")]

    @staticmethod
    def read() -> list[Event]:
        return [("locator", "composer"), ("first", "composer"), ("inner_text", "composer", {})]

    @staticmethod
    def typed(prompt: str = PROMPT) -> list[Event]:
        """One try at typing the prompt: clear the composer, type each character with its random wait, read it."""
        keys = [e for ch in prompt for e in (("type", ch), ("randint", 45, 69), ("wait", 45))]
        return [("locator", "composer"), ("first", "composer"), ("click", "composer", {}), ("wait", 400),
                ("press", "Control+A"), ("press", "Delete"), ("wait", 400), ("click", "composer", {}),
                ("press", "End"), *keys, ("wait", 1000), *Steps.read()]

    @staticmethod
    def entered() -> list[Event]:
        """The random wait, the send time, Enter, and the look at the composer 2 s later."""
        return [("randint", 6000, 9999), ("wait", 6000), ("time",), ("press", "Enter"), ("wait", 2000),
                *Steps.read()]

    @staticmethod
    def rebaselined() -> list[Event]:
        return [("wait", 3000), ("evaluate", "imgs")]

    @staticmethod
    def sent(prompt: str = PROMPT) -> list[Event]:
        """Everything before the capture, in the default scenario."""
        return [*Steps.opened(), *Steps.baseline(), *Steps.typed(prompt), *Steps.entered(), ("url", CONV),
                *Steps.rebaselined()]

    @staticmethod
    def kept(src: str = NEW, kb: int = 5) -> list[Event]:
        """finish(src) fetches it at once, finds no reference and no sibling with its bytes, and writes it."""
        return [("get", src), ("body", src), ("folders", "reference_dirs"), ("print", f"OK my-slug ({kb} KB)")]

    @staticmethod
    def caught(src: str = NEW) -> list[Event]:
        """A round of phase 1 that sees src, looks again 3 s later, keeps it, and waits 2 s."""
        return [("wait", 5000), ("evaluate", "imgs"), ("wait", 3000), ("evaluate", "imgs"), *Steps.kept(src),
                ("wait", 2000)]

    @staticmethod
    def quiet() -> list[Event]:
        """A round of phase 1 with no new image and no image-cap reply."""
        return [("wait", 5000), ("evaluate", "imgs"), ("evaluate", "texts")]

    @staticmethod
    def hung() -> list[Event]:
        return [("print", "   >80s no new image in live DOM (hung) -> reloading to capture my-slug")]

    @staticmethod
    def goto_chat(url: str) -> list[Event]:
        return [("goto", url), ("load_state", "domcontentloaded"), ("locator", "composer"), ("first", "composer"),
                ("wait_for", "composer", {"timeout": 30000}), ("wait", 3000), ("evaluate", "scroll"), ("wait", 500)]


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> World:
    made = World(tmp_path, monkeypatch)
    made.install()
    return made


@pytest.fixture
def steps() -> type[Steps]:
    return Steps


# chat_delete's own fake (order T16, ticket T8a). The names of its three scripts, and the chat_pool calls it logs.
CHAT_SCRIPTS = {getattr(chat_delete, "_GET_CHAT_JS"): "get", chat_delete.HIDE_JS: "hide",
                chat_delete.RENAME_JS: "rename"}
POOL_PASSED = ("status", "requeue_gate_skipped", "get_retired", "remove_retired", "record_gate_skip")


class ChatPage:
    """The page chat_delete drives, and what it prints: each call is one event in `events`, such as ("evaluate",
    "get", id), ("goto", url, kwargs), ("wait", ms), ("locator", selector), ("press", key) or ("print", line). A
    call's answer is the next of `answers[(action, what)]` (as `take` gives it; unscripted: None). A call into
    chat_pool is logged as ("pool", name, *args) and goes on to the real one. wait_for_url asks the function it is
    given about each of `landings` in turn, logs what it said, and times out if it never said yes."""

    def __init__(self) -> None:
        self.events: list[Event] = []
        self.answers: dict[tuple[object, object], list[object]] = {}
        self.landings: list[object] = [HOME]
        self.keyboard = self

    def act(self, action: str, what: object, *more: object) -> object:
        self.events.append((action, what, *more))
        return take(self.answers, (action, what)) if self.answers.get((action, what)) else None

    def evaluate(self, script: str, arg: object) -> object:
        return self.act("evaluate", CHAT_SCRIPTS.get(script, script), arg)

    def goto(self, url: object, **kwargs: object) -> None:
        self.act("goto", url, kwargs)

    def wait_for_timeout(self, ms: int) -> None:
        self.act("wait", ms)

    def locator(self, selector: str) -> ChatLocator:
        self.act("locator", selector)
        return ChatLocator(self, selector)

    def press(self, key: str) -> None:
        self.act("press", key)

    def wait_for_url(self, url: Callable[[object], bool], **kwargs: object) -> None:
        said: list[bool] = []
        for landing in self.landings:
            said.append(url(landing))
            if said[-1]:
                break
        self.act("wait_for_url", tuple(said), kwargs)
        if not any(said):
            raise TimeoutError(f"Timeout {kwargs.get('timeout')}ms exceeded.")

    def print(self, *values: object, **kwargs: object) -> None:
        self.events.append(("print", " ".join(map(str, values)), *([kwargs] if kwargs else [])))

    def passing(self, name: str, real: Callable[..., object]) -> Callable[..., object]:
        def call(*args: object) -> object:
            self.events.append(("pool", name, *args))
            return real(*args)
        return call


class ChatLocator:
    def __init__(self, page: ChatPage, selector: str) -> None:
        self.page, self.selector = page, selector

    @property
    def first(self) -> ChatLocator:
        self.page.act("first", self.selector)
        return self

    def wait_for(self, **kwargs: object) -> None:
        self.page.act("wait_for", self.selector, kwargs)

    def click(self, **kwargs: object) -> None:
        self.page.act("click", self.selector, kwargs)


@pytest.fixture
def chat(monkeypatch: pytest.MonkeyPatch) -> ChatPage:
    """chat_delete's page, with print and chat_pool's registry calls logged in its events, and a fixed clock."""
    made = ChatPage()
    monkeypatch.setattr(builtins, "print", made.print)
    monkeypatch.setattr(chat_pool, "now_iso_z", lambda: "<now>")
    for name in POOL_PASSED:
        monkeypatch.setattr(chat_pool, name, made.passing(name, getattr(chat_pool, name)))
    return made
