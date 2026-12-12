"""Tests for code_limits.py: each measure is seen to fail once, and the baseline is seen to hold and to shrink.

Run:  python -m pytest plugins/code-limits/tests -q
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parents[1]
SCRIPT = PLUGIN / "scripts" / "code_limits.py"
sys.path.insert(0, str(PLUGIN / "scripts"))
import code_limits as cl  # noqa: E402

LIMITS = {"file_lines": 30, "function_lines": 10, "complexity": 4, "nesting": 2}


def run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(SCRIPT), "--root", str(root), *args], capture_output=True, text=True,
                          encoding="utf-8", timeout=60)


def write(root: Path, rel: str, text: str, track: bool = True) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(textwrap.dedent(text), encoding="utf-8")
    if track:
        subprocess.run(["git", "-C", str(root), "add", rel], check=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / ".claude").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    rules = {"files": ["**/*.py", "**/*.ts"], "exclude": ["vendor/**"], "limits": LIMITS}
    (root / ".claude" / "code-limits.json").write_text(json.dumps(rules), encoding="utf-8")
    write(root, "ok.py", "def f(x):\n    return x\n")
    return root


def long_function(name: str, lines: int) -> str:
    return f"def {name}():\n" + "".join(f"    a{i} = {i}\n" for i in range(lines - 1))


# ---------------------------------------------------------------- the measures


def fn(src: str) -> ast.FunctionDef:
    node = ast.parse(textwrap.dedent(src)).body[0]
    assert isinstance(node, ast.FunctionDef)
    return node


def test_complexity_counts_each_branch() -> None:
    f = fn("""
        def f(a, b, xs):
            if a and b:            # if +1, and +1
                pass
            elif a:                # elif +1
                pass
            for x in xs:           # loop +1
                y = 1 if x else 2  # conditional expression +1
            try:
                pass
            except ValueError:     # except +1
                pass
            return [x for x in xs if x]  # comprehension for +1, its if +1
        """)
    assert cl.complexity(f) == 1 + 8


def test_nested_function_counts_on_its_own() -> None:
    f = fn("""
        def outer(a):
            def inner(b):
                if b:
                    return 1
                return 2
            return inner(a)
        """)
    assert cl.complexity(f) == 1


def test_nesting_elif_is_no_deeper_than_its_if() -> None:
    f = fn("""
        def f(a):
            if a == 1:
                pass
            elif a == 2:
                pass
            elif a == 3:
                for x in range(a):
                    pass
        """)
    assert cl.nesting(f.body) == 2


def test_nesting_counts_try_with_and_match() -> None:
    f = fn("""
        def f(a):
            with open(a) as h:
                try:
                    match a:
                        case 1:
                            pass
                except OSError:
                    pass
        """)
    assert cl.nesting(f.body) == 3  # with, try, match: a case is no deeper than its match, like an elif


def test_function_names_follow_classes_and_repeat_with_a_number() -> None:
    tree = ast.parse(textwrap.dedent("""
        class A:
            def m(self):
                def helper():
                    pass
        def g(): pass
        def g(): pass
        """))
    assert [name for name, _ in cl.functions(tree)] == ["A.m", "A.m.helper", "g", "g#2"]


# ---------------------------------------------------------------- the check


def test_clean_repo_passes(repo: Path) -> None:
    r = run(repo)
    assert r.returncode == 0, r.stdout + r.stderr


def test_long_file_fails(repo: Path) -> None:
    write(repo, "big.ts", "x\n" * 31)
    r = run(repo)
    assert r.returncode == 1 and "big.ts: 31 lines (limit 30)" in r.stdout


def test_long_function_fails(repo: Path) -> None:
    write(repo, "a.py", long_function("long", 11))
    r = run(repo)
    assert r.returncode == 1 and "a.py::long: 11 lines (limit 10)" in r.stdout


def test_complex_function_fails(repo: Path) -> None:
    write(repo, "a.py", "def f(a, b, c, d):\n    return a and b and c and d and a\n")
    r = run(repo)
    assert r.returncode == 1 and "a.py::f: complexity 5 branches (limit 4)" in r.stdout


def test_deep_function_fails(repo: Path) -> None:
    write(repo, "a.py", "def f(a):\n    if a:\n        if a:\n            if a:\n                pass\n")
    r = run(repo)
    assert r.returncode == 1 and "nesting 3 levels deep (limit 2)" in r.stdout


def test_excluded_and_untracked_files_are_skipped(repo: Path) -> None:
    write(repo, "vendor/big.py", "x = 1\n" * 40)
    write(repo, "scratch.py", "x = 1\n" * 40, track=False)
    assert run(repo).returncode == 0


def test_given_files_are_the_only_ones_checked(repo: Path) -> None:
    write(repo, "a.py", long_function("long", 11))
    assert run(repo, "ok.py").returncode == 0
    assert run(repo, str(repo / "a.py")).returncode == 1  # an absolute path works too
    assert run(repo, "../outside.py").returncode == 0  # outside the repo: nothing to check


def test_unparsable_python_still_gets_its_file_length_checked(repo: Path) -> None:
    write(repo, "broken.py", "def (:\n" + "x\n" * 30)
    r = run(repo)
    assert r.returncode == 1 and "broken.py: 31 lines" in r.stdout
    assert "can't parse" in r.stderr


# ---------------------------------------------------------------- the baseline


def test_record_lets_todays_code_pass(repo: Path) -> None:
    write(repo, "a.py", long_function("long", 12))
    assert run(repo).returncode == 1
    r = run(repo, "--record")
    assert r.returncode == 0 and "recorded 1 item(s)" in r.stdout
    data = json.loads((repo / cl.BASELINE).read_text(encoding="utf-8"))
    assert data["function_lines"] == {"a.py::long": 12}
    assert run(repo).returncode == 0


def test_recorded_item_may_not_grow(repo: Path) -> None:
    write(repo, "a.py", long_function("long", 12))
    run(repo, "--record")
    write(repo, "a.py", long_function("long", 13))
    r = run(repo)
    assert r.returncode == 1 and "recorded at 12, and it may not grow" in r.stdout


def test_new_item_fails_even_with_a_baseline(repo: Path) -> None:
    write(repo, "a.py", long_function("long", 12))
    run(repo, "--record")
    write(repo, "b.py", long_function("other", 11))
    r = run(repo)
    assert r.returncode == 1 and "b.py::other" in r.stdout and "a.py::long" not in r.stdout


def test_record_refuses_to_replace_a_baseline(repo: Path) -> None:
    run(repo, "--record")
    r = run(repo, "--record")
    assert r.returncode == 2 and "only shrinks" in r.stderr


def test_shrink_lowers_and_drops_but_never_adds(repo: Path) -> None:
    write(repo, "a.py", long_function("long", 14) + "\n" + long_function("gone", 12))
    run(repo, "--record")
    write(repo, "a.py", long_function("long", 12) + "\n" + long_function("new", 11))
    r = run(repo, "--shrink")
    assert r.returncode == 0 and "1 item(s) dropped" in r.stdout and "1 lowered" in r.stdout
    data = json.loads((repo / cl.BASELINE).read_text(encoding="utf-8"))
    assert data["function_lines"] == {"a.py::long": 12}  # "new" was not added
    assert run(repo).returncode == 1  # and so it still fails


def test_broken_rules_file_is_exit_2(repo: Path) -> None:
    (repo / cl.RULES).write_text('{"files": ["**/*.py"], "limits": {"file_lines": 5}}', encoding="utf-8")
    r = run(repo)
    assert r.returncode == 2 and "function_lines" in r.stderr


def test_report_lists_the_largest(repo: Path) -> None:
    write(repo, "a.py", long_function("long", 12))
    r = run(repo, "--report")
    assert r.returncode == 0 and "a.py::long" in r.stdout
