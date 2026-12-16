"""Tests for ontology.py as a command: where --root may go, the exit codes, UTF-8 output on a console that defaults
to cp1252, and a broken file, a query file that isn't UTF-8 or an --out it can't write reported without a traceback.

Run:  python -m pytest -q -p no:cacheprovider plugins/ontology/tests
"""
from __future__ import annotations

from pathlib import Path

import pytest

from ontology_testkit import edit, run


def test_root_goes_before_or_after_the_command(site: Path) -> None:
    before = run("--root", str(site), "impact", "wallet")
    after = run("impact", "wallet", "--root", str(site))
    assert (before.returncode, after.returncode) == (0, 0)
    assert before.stdout == after.stdout
    assert "depends on it, directly or through a chain: checkout, payment" in before.stdout


def test_from_the_repo_root_no_root_is_needed(site: Path) -> None:
    done = run("check", cwd=site)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.splitlines()[-1] == "ONTOLOGY OK: 0 failures, 0 warnings"


def test_no_ontology_yaml_is_skipped(tmp_path: Path) -> None:
    done = run("check", "--root", str(tmp_path))
    assert (done.returncode, done.stdout, done.stderr) == (0, "ONTOLOGY SKIPPED: no ontology.yaml here\n", "")


def test_a_failed_check_exits_1(site: Path) -> None:
    edit(site, "    meaning: One transfer of money for an order.\n", "")
    done = run("check", "--root", str(site))
    assert done.returncode == 1
    assert "FAIL  term 'payment' has no meaning: give it one under meaning" in done.stdout.splitlines()


def test_output_is_utf8_on_a_cp1252_console(site: Path) -> None:
    """A Windows pipe defaults to cp1252, which has no check mark: without UTF-8 the print would crash."""
    edit(site, "    names: [account, profile]\n", "    names: [account, \"✓ verified\", 账户]\n")
    done = run("query", "SELECT ?n WHERE { :account rdfs:label ?n } ORDER BY ?n", "--root", str(site))
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines() == ["?n", "account", "✓ verified", "账户", "(3 rows)"]


def test_a_broken_file_is_plain_lines_never_a_traceback(site: Path) -> None:
    (site / "ontology.yaml").write_text("base: https://example.org/x#\nterms: [\n", encoding="utf-8")
    for args in (("check",), ("build",), ("impact", "wallet")):
        done = run(*args, "--root", str(site))
        assert done.returncode == 1
        assert "not valid YAML: line 3" in done.stdout + done.stderr
        assert "Traceback" not in done.stdout + done.stderr


def test_a_date_that_does_not_exist_is_never_a_traceback(site: Path) -> None:
    """2026-02-29 and 2026-13-01 look like dates to YAML, and Python can't make either: check names the term, and
    build, query and impact go on with the text."""
    edit(site, "on: 2026-12-15}\n\n  - id: wallet", "on: 2026-02-29}\n\n  - id: wallet")
    edit(site, "    retired: 2026-12-01\n", "    retired: 2026-13-01\n")
    check = run("check", "--root", str(site))
    assert check.returncode == 1, check.stderr
    assert "FAIL  term 'account' certified.on '2026-02-29' is not a date: write it as 2026-12-15" in check.stdout
    assert "FAIL  term 'old-cart' retired '2026-13-01' is not a date: write it as 2026-12-15" in check.stdout
    query = run("query", "SELECT ?when WHERE { :old-cart prov:invalidatedAtTime ?when }", "--root", str(site))
    assert (query.returncode, query.stdout.splitlines(), query.stderr) == (0, ["?when", "2026-13-01", "(1 row)"], "")
    for args in (("build",), ("impact", "account")):
        done = run(*args, "--root", str(site))
        assert (done.returncode, done.stderr) == (0, ""), done.stderr


HALF_PAIR = '!!timestamp "\\ud83d"'   # YAML reads the escape as half of a UTF-16 pair


@pytest.mark.parametrize(("old", "new", "line"), [
    ("    source: the pricing notes, 2026-12\n", f"    source: {HALF_PAIR}\n", 57),
    ("    certified: {by: Robin, on: 2026-11-01}\n", f"    certified: {{by: {HALF_PAIR}, on: 2026-11-01}}\n", 90),
])
def test_a_broken_character_behind_a_tag_is_refused_never_a_traceback(site: Path, old: str, new: str,
                                                                      line: int) -> None:
    """T12's second tasting: behind !!timestamp the half pair stayed text, and quote() crashed on it as the graph was
    built (onto_graph.py add_provenance), in every command. The tag is refused first."""
    edit(site, old, new)
    problem = (f"ontology.yaml: line {line}: '!!timestamp' is a YAML tag, and ontology.yaml uses no tags, anchors or "
               "aliases; if it is meant as text, put the value in quotes")
    check = run("check", "--root", str(site))
    assert (check.returncode, check.stdout, check.stderr) == (
        1, f"FAIL  {problem}\nONTOLOGY FAILED: 1 failure, 0 warnings\n", "")
    build = run("build", "--root", str(site))
    assert (build.returncode, build.stdout, build.stderr) == (1, "", f"ontology: {problem}\n")


def test_a_query_file_that_is_not_utf8(site: Path, tmp_path: Path) -> None:
    query = tmp_path / "q.rq"
    text = "SELECT ?t WHERE { ?t rdfs:comment ?m }   # the caf\xe9 terms\n"
    query.write_bytes(text.encode("cp1252"))   # one byte a letter, so the byte is the letter's place
    done = run("query", "--file", str(query), "--root", str(site))
    assert (done.returncode, done.stdout, done.stderr) == (
        1, "", f"ontology: can't read the query file {query}: not UTF-8 text (byte {text.index(chr(0xe9))})\n")


def test_build_out_into_a_missing_folder(site: Path, tmp_path: Path) -> None:
    folder = tmp_path / "missing"
    out = folder / "graph.ttl"
    done = run("build", "--out", str(out), "--root", str(site))
    assert (done.returncode, done.stdout, done.stderr) == (
        1, "", f"ontology: can't write {out}: the folder {folder} doesn't exist\n")
    assert not folder.exists()


def test_build_out_onto_a_folder(site: Path, tmp_path: Path) -> None:
    done = run("build", "--out", str(tmp_path), "--root", str(site))
    assert (done.returncode, done.stdout, done.stderr) == (1, "", f"ontology: can't write {tmp_path}: it is a folder\n")


def test_a_root_that_is_no_folder(tmp_path: Path) -> None:
    done = run("check", "--root", str(tmp_path / "missing"))
    assert done.returncode == 1
    assert done.stderr == f"ontology: --root {tmp_path / 'missing'} is not a folder\n"


def test_a_command_line_argparse_refuses_exits_2() -> None:
    assert run("no-such-command").returncode == 2
