"""What conftest.py promises every test here (order T18): no test's screenshot can land in this PC's real temp folder,
and the lists a test scripts its answers with stay whole, so a @pytest.mark.parametrize row gives the same answers when
its test runs twice in one process."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import chat_pool
import gen_images


def test_the_screenshot_folder_is_the_tests_own_without_asking_for_it(world: Any, tmp_path: Path) -> None:
    assert gen_images.DIAG_DIR.is_relative_to(tmp_path)
    getattr(world.generator(), "_diag_shot")("my-slug", "composer-1")
    assert [folder.name for folder in tmp_path.iterdir() if folder.name != "out"] == ["chatgpt-diag"]


def test_a_list_scripted_twice_gives_the_same_answers_twice_and_stays_whole(world: Any, chat: Any) -> None:
    page = world.page
    for scripted, key, call in [
            (world.answers, "cap", chat_pool.cap),
            (page.script, ("press", "End"), lambda: page.act("press", "End")),
            (page.evals, "texts", lambda: page.evaluate(gen_images.ASSISTANT_TEXTS_JS)),
            (vars(page), "urls", lambda: page.url),
            (page.renders, "a render", lambda: page.request.get("a render")),
            (chat.answers, ("press", "Escape"), lambda: chat.act("press", "Escape"))]:
        answers = [1, 2, 3]
        given: list[list[object]] = []
        for _ in range(2):
            scripted[key] = answers
            given.append([call() for _ in range(4)])
        assert (key, given, answers) == (key, [[1, 2, 3, 3], [1, 2, 3, 3]], [1, 2, 3])
