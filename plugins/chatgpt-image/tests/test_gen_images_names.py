"""Other scripts import names from gen_images, here and in other repos (roadmap D3, order T16): these tests hold the
ones they use, wherever the code behind them lives, and that importing the scripts needs no Playwright."""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

import chat_pool
import gen_images

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"

# What callers import from gen_images: social-media (lane3_batch.py, render_carousel_v2.py and its probes), and this
# plugin's gen_batch.py, generate_image.py, diag_chatgpt.py and probe_first_prompts.py.
CALLED = ["Generator", "subdir_for", "sweep_once", "composer_loaded", "dismiss_dialog", "upload_ref", "goto_chat",
          "default_images_base"]


def test_the_functions_callers_use_are_there() -> None:
    assert [name for name in CALLED if not callable(getattr(gen_images, name, None))] == []


def test_the_values_callers_read_are_there() -> None:
    assert gen_images.PROFILE_DIR == chat_pool.PROFILE_DIR
    assert gen_images.COMPOSER_SEL == ('#prompt-textarea, div[contenteditable="true"][data-id], '
                                       'div.ProseMirror[contenteditable="true"][role="textbox"]')
    assert gen_images.DIAG_DIR == Path(tempfile.gettempdir()) / "chatgpt-diag"
    assert gen_images.ASSISTANT_TEXTS_JS == getattr(gen_images, "_ASSISTANT_TEXTS_JS")
    assert "data-message-author-role=\"assistant\"" in gen_images.ASSISTANT_TEXTS_JS


def test_importing_the_scripts_needs_no_playwright_and_loads_gen_images_once() -> None:
    # As `python gen_images.py` does, the file is loaded under another name (there: __main__). Nothing it imports may
    # import gen_images back, or the module would load twice. Then gen_batch, as its callers import it.
    code = (
        "import importlib.util, sys\n"
        "sys.modules['playwright'] = None\n"
        "spec = importlib.util.spec_from_file_location('as_a_script', sys.argv[1])\n"
        "assert spec is not None and spec.loader is not None\n"
        "spec.loader.exec_module(importlib.util.module_from_spec(spec))\n"
        "assert 'gen_images' not in sys.modules, 'gen_images was loaded a second time'\n"
        "import gen_batch\n"
        "print('imported', gen_batch.gen_images.__name__)\n"
    )
    done = subprocess.run([sys.executable, "-I", "-c", code, str(SCRIPTS / "gen_images.py")], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=60)
    assert (done.returncode, done.stderr) == (0, "")
    assert done.stdout.endswith("imported gen_images\n")
