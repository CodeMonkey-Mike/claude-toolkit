"""registry_types and gen_types hold types only (roadmap D6, order T19): the type checker reads them, and no script loads
them when it runs. Each script is imported in a fresh Python, as its callers in other repos do."""
from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
TYPES_ONLY = ["gen_types", "registry_types"]
USERS = ["chat_pool", "chat_delete", "delete_chats", "reconcile_chats", "list_chats_api", "gen_images", "gen_batch",
         "gen_capture", "gen_fake", "gen_keep", "generate_image", "generate_asset"]


@pytest.mark.parametrize("name", USERS)
def test_importing_a_script_loads_no_types_module(name: str) -> None:
    code = ("import sys\nsys.modules['playwright'] = None\nsys.path.insert(0, sys.argv[1])\n__import__(sys.argv[2])\n"
            "print(*sorted(m for m in sys.argv[2:] if m in sys.modules))\n")
    done = subprocess.run([sys.executable, "-I", "-c", code, str(SCRIPTS), name, *TYPES_ONLY], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=60)
    assert (done.returncode, done.stdout, done.stderr) == (0, f"{name}\n", "")


@pytest.mark.parametrize("name", TYPES_ONLY)
def test_a_types_module_defines_nothing_that_runs(name: str) -> None:
    """Only imports, classes of annotated fields, and names for types: no function, and nothing done on import."""
    tree = ast.parse((SCRIPTS / f"{name}.py").read_text(encoding="utf-8"))
    classes = [node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]
    assert classes and {type(node) for c in classes for node in c.body} <= {ast.Expr, ast.AnnAssign}
    assert {type(node) for node in tree.body} <= {ast.ImportFrom, ast.ClassDef, ast.Assign, ast.If}
    assert not any(isinstance(node, (ast.Call, ast.FunctionDef, ast.Lambda)) for node in ast.walk(tree))


def test_the_types_modules_can_be_imported_by_a_plain_python() -> None:
    code = "import sys\nsys.path.insert(0, sys.argv[1])\nfor name in sys.argv[2:]:\n    print(__import__(name).__name__)\n"
    done = subprocess.run([sys.executable, "-I", "-c", code, str(SCRIPTS), *TYPES_ONLY], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=60)
    assert (done.returncode, done.stdout, done.stderr) == (0, "gen_types\nregistry_types\n", "")
