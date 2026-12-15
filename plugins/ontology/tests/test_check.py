"""Tests for `ontology.py check`: SHACL against shapes.ttl before any reasoning, the two relations every file needs,
the files and pages in Python, the certified count, and the skip when a repo has no ontology.yaml.

Run:  python -m pytest -q -p no:cacheprovider plugins/ontology/tests
"""
from __future__ import annotations

from pathlib import Path

import pytest
from rdflib import URIRef
from rdflib.namespace import PROV, RDF

from ontology_testkit import edit, main, module

graphs = module("onto_graph")

PAYMENT_LINKS = "    links:\n      - depends-on: checkout\n"


def check(capsys: pytest.CaptureFixture[str], root: Path) -> tuple[int, list[str]]:
    code, out, err = main(capsys, "check", "--root", str(root))
    assert err == ""
    return code, out.splitlines()


def test_the_fixture_passes(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, lines = check(capsys, site)
    assert code == 0, lines
    assert lines == ["certified: 2 of 6 live terms (1 retired, not counted)", "ONTOLOGY OK: 0 failures, 0 warnings"]


def test_no_ontology_yaml_is_skipped(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, lines = check(capsys, tmp_path)
    assert (code, lines) == (0, ["ONTOLOGY SKIPPED: no ontology.yaml here"])


def test_a_file_named_in_another_letter_case_is_not_the_ontology(site: Path,
                                                                 capsys: pytest.CaptureFixture[str]) -> None:
    (site / "ontology.yaml").rename(site / "Ontology.yaml")
    assert check(capsys, site) == (0, ["ONTOLOGY SKIPPED: no ontology.yaml here"])


@pytest.mark.parametrize(("old", "new", "line"), [
    ("    meaning: One transfer of money for an order.\n", "",
     "FAIL  term 'payment' has no meaning: give it one under meaning"),
    ("    meaning: One transfer of money for an order.\n", "    meaning: '  '\n",
     "FAIL  term 'payment' has no meaning: give it one under meaning"),
    ("      - depends-on: checkout\n", "      - depends-on: ghost\n",
     "FAIL  term 'payment' links with 'depends-on' to 'ghost', which is not a term the file defines"),
    ("      - depends-on: checkout\n", "      - depends-on: feature\n",
     "FAIL  term 'payment' links with 'depends-on' to 'feature', which is not a term the file defines"),
    ("      - depends-on: checkout\n", "      - depends-on:\n",
     "FAIL  term 'payment' has a 'depends-on' link with no target"),
    ("      - depends-on: checkout\n", "      - needs: checkout\n",
     "FAIL  term 'payment' links with 'needs', which is not a relation the file defines"),
    ("  - id: payment\n    kind: feature\n", "  - id: payment\n",
     "FAIL  term 'payment' has no kind: give it one of the kinds the file defines"),
    ("  - id: payment\n    kind: feature\n", "  - id: payment\n    kind: widget\n",
     "FAIL  term 'payment' has the kind 'widget', which the file doesn't define under kinds"),
    ("    links:\n      - depends-on: checkout\n    source: https://example.org/coin-shop/spec\n",
     "    links:\n      - depends-on: checkout\n",
     "FAIL  term 'payment' has no source: say where its meaning comes from, under source"),
    ("    certified: {by: Robin, on: 2026-12-15}\n\n  - id: wallet", "    certified: {by: Robin}\n\n  - id: wallet",
     "FAIL  term 'account' is certified with no date: give certified.on"),
    ("    certified: {by: Robin, on: 2026-12-15}\n\n  - id: wallet", "    certified: {on: 2026-12-15}\n\n  - id: wallet",
     "FAIL  term 'account' is certified with no name: give certified.by"),
    ("    certified: {by: Robin, on: 2026-12-15}\n\n  - id: wallet",
     "    certified: {by: Robin, on: soon}\n\n  - id: wallet",
     "FAIL  term 'account' certified.on 'soon' is not a date: write it as 2026-12-15"),
    ("    retired: 2026-12-01\n", "    retired: true\n",
     "FAIL  term 'old-cart' retired 'true' is not a date: write it as 2026-12-15"),
    ("    certified: {by: Robin, on: 2026-12-15}\n\n  - id: wallet",
     "    certified: {by: Robin, on: 2026-02-29}\n\n  - id: wallet",   # 2026 is no leap year
     "FAIL  term 'account' certified.on '2026-02-29' is not a date: write it as 2026-12-15"),
    ("    retired: 2026-12-01\n", "    retired: 2026-13-01\n",
     "FAIL  term 'old-cart' retired '2026-13-01' is not a date: write it as 2026-12-15"),
    ("    retired: 2026-12-01\n", "    retired: 2026-12-01 25:00:00\n",
     "FAIL  term 'old-cart' retired '2026-12-01 25:00:00' is not a date: write it as 2026-12-15"),
    ("    retired: 2026-12-01\n", "    retired: !!timestamp soon\n",
     "FAIL  term 'old-cart' retired 'soon' is not a date: write it as 2026-12-15"),
])
def test_shacl_failures_name_the_term(site: Path, capsys: pytest.CaptureFixture[str], old: str, new: str,
                                      line: str) -> None:
    """Each reaches SHACL (the loader takes it without complaint) and comes back as one plain line with the id."""
    edit(site, old, new)
    code, lines = check(capsys, site)
    assert code == 1
    assert line in lines
    assert lines[-1] == "ONTOLOGY FAILED: 1 failure, 0 warnings"
    assert not any("https://" in printed for printed in lines)


def test_a_missing_kind_is_caught_before_reasoning_would_hide_it(site: Path,
                                                                capsys: pytest.CaptureFixture[str]) -> None:
    """After OWL-RL every term is also a prov:Entity (onto:Term is its subclass), which would pass for a kind."""
    edit(site, "  - id: payment\n    kind: feature\n", "  - id: payment\n")
    onto, graph = graphs.load_graph(site / "ontology.yaml")
    payment = URIRef(onto.base + "payment")
    assert (payment, RDF.type, PROV.Entity) in graphs.reason(graph, onto.base)   # what a late check would have seen
    code, lines = check(capsys, site)
    assert code == 1
    assert "FAIL  term 'payment' has no kind: give it one of the kinds the file defines" in lines


def test_a_link_to_a_retired_term_only_warns(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    edit(site, PAYMENT_LINKS, PAYMENT_LINKS + "      - uses: old-cart\n")
    code, lines = check(capsys, site)
    assert code == 0
    assert lines[0] == "WARN  term 'payment' links with 'uses' to 'old-cart', which was retired on 2026-12-01"
    assert lines[-1] == "ONTOLOGY OK: 0 failures, 1 warning"


def test_a_retired_term_linking_to_a_retired_term_is_quiet(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    edit(site, "    retired: 2026-12-01\n", "    retired: 2026-12-01\n    links:\n      - depends-on: old-cart\n")
    code, lines = check(capsys, site)
    assert (code, lines[-1]) == (0, "ONTOLOGY OK: 0 failures, 0 warnings")


@pytest.mark.parametrize(("old", "new", "line"), [
    ("  depends-on:\n    meaning: The first needs the second to work.\n    transitive: true\n", "",
     "FAIL  relations have no depends-on; the file must define it, with transitive: true"),
    ("    transitive: true\n", "    transitive: false\n",
     "FAIL  relations have depends-on without transitive: true; give it that mark"),
    ("    inverse: used-by\n", "",
     "FAIL  relations have uses without inverse: used-by; give it that mark"),
])
def test_the_two_relations_every_file_needs(site: Path, capsys: pytest.CaptureFixture[str], old: str, new: str,
                                            line: str) -> None:
    edit(site, old, new)
    code, lines = check(capsys, site)
    assert code == 1
    assert line in lines


def test_used_by_may_carry_the_inverse_instead(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    edit(site, "    inverse: used-by\n", "")
    edit(site, "  related-to:\n", "  used-by:\n    inverse: uses\n  related-to:\n")
    code, lines = check(capsys, site)
    assert (code, lines[-1]) == (0, "ONTOLOGY OK: 0 failures, 0 warnings")


@pytest.mark.parametrize(("files", "line"), [
    ("[src/lib/nope.ts]", "FAIL  term 'price-feed' names the file src/lib/nope.ts, which doesn't exist"),
    ("[src/lib/Prices.ts]", "FAIL  term 'price-feed' names the file src/lib/Prices.ts, which doesn't exist: on disk "
                            "it is prices.ts, in another letter case"),
    ("[SRC/lib/prices.ts]", "FAIL  term 'price-feed' names the file SRC/lib/prices.ts, which doesn't exist: on disk "
                            "it is src, in another letter case"),
    ("[../site/src/lib/prices.ts]", "FAIL  term 'price-feed' names the file ../site/src/lib/prices.ts, which is "
                                    "outside the repo"),
    ("[/src/lib/prices.ts]", "FAIL  term 'price-feed' names the file /src/lib/prices.ts by an absolute path; give it "
                             "from the repo's root"),
    ("[src/lib]", "FAIL  term 'price-feed' names the file src/lib, which is a folder"),
])
def test_a_named_file_must_exist_as_written(site: Path, capsys: pytest.CaptureFixture[str], files: str,
                                            line: str) -> None:
    edit(site, "      files: [src/lib/prices.ts]\n", f"      files: {files}\n")
    code, lines = check(capsys, site)
    assert code == 1
    assert line in lines


def test_an_absolute_windows_path_fails(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    edit(site, "      files: [src/lib/prices.ts]\n", f"      files: ['{(site / 'src/lib/prices.ts').as_posix()}']\n")
    code, lines = check(capsys, site)
    assert code == 1
    assert any("by an absolute path" in line for line in lines)


def test_a_page_that_is_not_a_route_fails(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    edit(site, "      pages: [/help/checkout]\n", "      pages: [/help/checkout, /api/prices, /docs]\n")
    code, lines = check(capsys, site)
    assert code == 1
    assert [line for line in lines if line.startswith("FAIL")] == [
        "FAIL  term 'checkout' names the page /api/prices, which is not a route under src/app/ (no page.tsx, .ts, "
        ".jsx or .js fits it)",
        "FAIL  term 'checkout' names the page /docs, which is not a route under src/app/ (no page.tsx, .ts, .jsx or "
        ".js fits it)"]


def test_the_certified_count(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Certified: a name and a date, and not retired. A retired term isn't counted at all."""
    edit(site, "    source: the pricing notes, 2026-12\n",
         "    source: the pricing notes, 2026-12\n    certified: {by: Robin, on: 2026-12-14}\n")
    edit(site, "  - id: wallet\n", "  - id: wallet\n    retired: 2026-12-10\n")
    code, lines = check(capsys, site)
    assert code == 0, lines
    assert "certified: 2 of 5 live terms (2 retired, not counted)" in lines


def test_the_certified_count_with_none_retired(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    edit(site, "    retired: 2026-12-01\n", "")
    code, lines = check(capsys, site)
    assert code == 0, lines
    assert "certified: 3 of 7 live terms" in lines


def test_a_broken_file_shape_is_plain_lines(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    edit(site, "  - id: payment\n", "  - id: payment\n    meanng: typo\n")
    code, lines = check(capsys, site)
    assert code == 1
    assert lines == ["FAIL  ontology.yaml: terms item 5: unknown field 'meanng' (known: id, kind, meaning, names, "
                     "example, rules, lives_in, links, source, certified, retired)",
                     "ONTOLOGY FAILED: 1 failure, 0 warnings"]
