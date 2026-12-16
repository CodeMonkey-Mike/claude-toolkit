"""Tests for the query and impact commands (onto_query.py): SPARQL on the reasoned graph with the prefixes bound,
nothing fetched from the network, and impact read straight from the reasoned graph.

Run:  python -m pytest -q -p no:cacheprovider plugins/ontology/tests
"""
from __future__ import annotations

from pathlib import Path

import pytest

from ontology_testkit import edit, main

NETWORK = "which would fetch from the network; query only the repo's own graph"


def query(capsys: pytest.CaptureFixture[str], root: Path, *args: str) -> tuple[int, list[str], str]:
    code, out, err = main(capsys, "query", *args, "--root", str(root))
    return code, out.splitlines(), err


def impact(capsys: pytest.CaptureFixture[str], root: Path, term: str) -> tuple[int, list[str], str]:
    code, out, err = main(capsys, "impact", term, "--root", str(root))
    return code, out.splitlines(), err


def test_a_query_needs_no_prefix_lines(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, lines, err = query(capsys, site, "SELECT ?t WHERE { ?t :depends-on :account } ORDER BY ?t")
    assert (code, err) == (0, "")
    assert lines == ["?t", ":checkout", ":payment", ":wallet", "(3 rows)"]


def test_a_query_reads_the_reasoned_graph(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, lines, _ = query(capsys, site, "SELECT ?t ?when WHERE { :price-feed :used-by ?t . "
                                         "OPTIONAL { ?t prov:generatedAtTime ?when } } ORDER BY ?t")
    assert code == 0
    assert lines == ["?t\t?when", ":checkout\t", ":wallet\t2026-12-15T00:00:00", "(2 rows)"]


def test_a_query_from_a_file(site: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    file = tmp_path / "kinds.rq"
    file.write_text("SELECT ?k WHERE { ?k rdfs:subClassOf :thing . FILTER (?k != :thing) } ORDER BY ?k\n",
                    encoding="utf-8")
    code, lines, _ = query(capsys, site, "--file", str(file))
    assert code == 0
    assert lines == ["?k", ":data", ":feature", "(2 rows)"]


def test_ask_answers_yes_or_no(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert query(capsys, site, "ASK { :payment :depends-on :account }")[:2] == (0, ["yes"])
    assert query(capsys, site, "ASK { :account :depends-on :payment }")[:2] == (0, ["no"])


@pytest.mark.parametrize(("sparql", "part"), [
    ("SELECT * WHERE { SERVICE <http://127.0.0.1:9/sparql> { ?s ?p ?o } }", "SERVICE"),
    ("SELECT * WHERE { { SELECT ?s WHERE { SERVICE SILENT <http://127.0.0.1:9/q> { ?s ?p ?o } } } }", "SERVICE"),
    ("SELECT * FROM <http://127.0.0.1:9/g.ttl> WHERE { ?s ?p ?o }", "FROM or FROM NAMED"),
    ("SELECT * FROM NAMED <http://127.0.0.1:9/g.ttl> WHERE { GRAPH ?g { ?s ?p ?o } }", "FROM or FROM NAMED"),
])
def test_a_query_that_would_go_online_is_refused(site: Path, capsys: pytest.CaptureFixture[str], sparql: str,
                                                 part: str) -> None:
    code, lines, err = query(capsys, site, sparql)
    assert (code, lines) == (1, [])
    assert err == f"ontology: the query uses {part}, {NETWORK}\n"


def test_the_words_inside_a_string_are_not_refused(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, lines, _ = query(capsys, site, 'SELECT ?t WHERE { ?t rdfs:comment ?c FILTER (CONTAINS(?c, "SERVICE FROM '
                                         'NAMED <http://x>")) }')
    assert (code, lines) == (0, ["?t", "(0 rows)"])


@pytest.mark.parametrize(("args", "problem"), [
    (("SELEC ?t WHERE { }",), "ontology: the query is not valid SPARQL: "),
    (("SELECT ?t WHERE { ?t a nope:Thing }",), "ontology: the query is not valid SPARQL: Unknown namespace prefix"),
    ((), "ontology: query takes one query: as text, or --file <path>"),
    (("SELECT * WHERE { ?s ?p ?o }", "--file", "q.rq"), "ontology: query takes one query: as text, or --file <path>"),
])
def test_a_bad_query_is_a_plain_error(site: Path, capsys: pytest.CaptureFixture[str], args: tuple[str, ...],
                                      problem: str) -> None:
    code, _, err = query(capsys, site, *args)
    assert code == 1
    assert err.startswith(problem)
    assert "Traceback" not in err


def test_impact_lists_the_chain_and_the_users(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert impact(capsys, site, "wallet") == (0, ["impact of wallet",
                                                 "depends on it, directly or through a chain: checkout, payment",
                                                 "used by: dashboard"], "")
    assert impact(capsys, site, "account")[1][1] == ("depends on it, directly or through a chain: checkout, "
                                                     "payment, wallet")
    assert impact(capsys, site, "price-feed")[1][1:] == ["depends on it, directly or through a chain: (none)",
                                                        "used by: checkout, wallet"]


def test_impact_on_a_cycle_leaves_out_the_term_itself(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    edit(site, "      pages: [/login]\n", "      pages: [/login]\n    links:\n      - depends-on: payment\n")
    code, lines, _ = impact(capsys, site, "account")
    assert code == 0
    assert lines[1] == "depends on it, directly or through a chain: checkout, payment, wallet"


@pytest.mark.parametrize("term", ["nobody", "feature", "depends-on"])
def test_impact_of_an_unknown_id_is_a_plain_error(site: Path, capsys: pytest.CaptureFixture[str], term: str) -> None:
    assert impact(capsys, site, term) == (1, [], f"ontology: '{term}' is not a term in ontology.yaml\n")


def test_impact_needs_the_transitive_mark(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    edit(site, "    transitive: true\n", "")
    code, lines, err = impact(capsys, site, "wallet")
    assert (code, lines) == (1, [])
    assert err == ("ontology: impact needs both relations: the file's relations have depends-on without transitive: "
                   "true; give it that mark\n")


@pytest.mark.parametrize("args", [("build",), ("query", "ASK { ?s ?p ?o }"), ("impact", "wallet")])
def test_without_ontology_yaml_the_other_commands_stop(tmp_path: Path, capsys: pytest.CaptureFixture[str],
                                                       args: tuple[str, ...]) -> None:
    code, out, err = main(capsys, *args, "--root", str(tmp_path))
    assert (code, out) == (1, "")
    assert err == f"ontology: no ontology.yaml in {tmp_path.resolve()}: write one first (onto_load.py describes it)\n"
