"""Tests for the graph (onto_graph.py) and the build command: the standards by their own names (RDFS kinds, OWL
relations, PROV provenance), the plugin's own vocabulary for the rest, and owlrl's OWL-RL reasoning on a copy.

Run:  python -m pytest -q -p no:cacheprovider plugins/ontology/tests
"""
from __future__ import annotations

from pathlib import Path

import pytest
from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import OWL, PROV, RDF, RDFS, XSD

from ontology_testkit import FIXTURE, edit, main, module

graphs = module("onto_graph")
ONTO = Namespace("https://github.com/CodeMonkey-Mike/claude-toolkit/plugins/ontology/vocab#")
SHOP = Namespace("https://example.org/coin-shop/ontology#")
STANDARD = [str(RDF), str(RDFS), str(OWL), str(PROV)]


@pytest.fixture(scope="module")
def built() -> tuple[Graph, Graph]:
    """(the fixture's graph as the file says it, the same graph reasoned)."""
    onto, graph = graphs.load_graph(FIXTURE / "ontology.yaml")
    return graph, graphs.reason(graph, onto.base)


def test_the_plugin_vocabulary_is_its_own_namespace() -> None:
    assert str(graphs.ONTO) == str(ONTO)
    assert not str(ONTO).startswith(str(SHOP))


def test_kinds_are_rdfs_classes_in_a_tree(built: tuple[Graph, Graph]) -> None:
    graph, _ = built
    assert (SHOP.feature, RDF.type, RDFS.Class) in graph
    assert (SHOP.feature, RDFS.subClassOf, SHOP.thing) in graph
    assert (SHOP.feature, RDFS.comment, Literal("Something a member can use.")) in graph
    assert not list(graph.objects(SHOP.thing, RDFS.subClassOf))


def test_a_term_is_its_kind_and_a_term(built: tuple[Graph, Graph]) -> None:
    graph, _ = built
    assert set(graph.objects(SHOP.wallet, RDF.type)) == {SHOP.feature, ONTO.Term}
    assert (SHOP.wallet, RDFS.comment, Literal("Where a member keeps their coins.")) in graph
    assert set(graph.objects(SHOP.wallet, RDFS.label)) == {Literal("wallet"), Literal("purse")}
    assert (ONTO.Term, RDFS.subClassOf, PROV.Entity) in graph


def test_relations_are_owl_object_properties(built: tuple[Graph, Graph]) -> None:
    graph, _ = built
    assert set(graph.objects(SHOP["depends-on"], RDF.type)) == {OWL.ObjectProperty, OWL.TransitiveProperty}
    assert set(graph.objects(SHOP["related-to"], RDF.type)) == {OWL.ObjectProperty, OWL.SymmetricProperty}
    assert (SHOP.uses, OWL.inverseOf, SHOP["used-by"]) in graph
    assert (SHOP["used-by"], RDF.type, OWL.ObjectProperty) in graph   # made by `inverse: used-by` alone
    assert (SHOP.wallet, SHOP["depends-on"], SHOP.account) in graph


def test_provenance_is_prov(built: tuple[Graph, Graph]) -> None:
    graph, _ = built
    assert (SHOP.wallet, PROV.wasDerivedFrom, URIRef("https://example.org/coin-shop/spec")) in graph
    notes = graph.value(SHOP["price-feed"], PROV.wasDerivedFrom)
    assert notes == SHOP["source/the%20pricing%20notes%2C%202026-12"]
    assert (notes, RDFS.label, Literal("the pricing notes, 2026-12")) in graph
    robin = graph.value(SHOP.wallet, PROV.wasAttributedTo)
    assert (robin, RDF.type, PROV.Agent) in graph and (robin, RDFS.label, Literal("Robin")) in graph
    assert graph.value(SHOP.wallet, PROV.generatedAtTime) == Literal("2026-12-15T00:00:00", datatype=XSD.dateTime)
    assert graph.value(SHOP["old-cart"], PROV.invalidatedAtTime) == Literal("2026-12-01T00:00:00",
                                                                           datatype=XSD.dateTime)


def test_a_timestamp_keeps_its_time(site: Path) -> None:
    edit(site, "{by: Robin, on: 2026-12-15}\n\n  - id: wallet", "{by: Robin, on: 2026-12-15T10:30:00Z}\n\n  - id: wallet")
    _, graph = graphs.load_graph(site / "ontology.yaml")
    assert graph.value(SHOP.account, PROV.generatedAtTime) == Literal("2026-12-15T10:30:00+00:00",
                                                                      datatype=XSD.dateTime)


def test_the_rest_uses_the_plugin_vocabulary(built: tuple[Graph, Graph]) -> None:
    graph, _ = built
    assert (SHOP.wallet, ONTO.example, Literal("Open your wallet to see the balance.")) in graph
    assert (SHOP.wallet, ONTO.rule, Literal("A wallet belongs to one account.")) in graph
    assert set(graph.objects(SHOP.wallet, ONTO.page)) == {Literal("/wallet"), Literal("/wallet/[id]")}
    assert (SHOP.wallet, ONTO.file, Literal("src/lib/wallet.ts")) in graph
    assert (SHOP.wallet, ONTO.graphql, Literal("WalletQuery")) in graph


def test_no_home_made_property_stands_in_for_a_standard_one(built: tuple[Graph, Graph]) -> None:
    """Every property is a standard one, one of the plugin's five, or a relation the file defines."""
    graph, _ = built
    relations = set(graph.subjects(RDF.type, OWL.ObjectProperty))
    own = {ONTO.example, ONTO.rule, ONTO.page, ONTO.file, ONTO.graphql}
    for prop in set(graph.predicates()):
        assert any(str(prop).startswith(ns) for ns in STANDARD) or prop in own or prop in relations, prop


def test_the_reasoner_derives_the_chain_and_the_inverse(built: tuple[Graph, Graph]) -> None:
    graph, reasoned = built
    two_steps = (SHOP.payment, SHOP["depends-on"], SHOP.wallet)       # payment -> checkout -> wallet
    three_steps = (SHOP.payment, SHOP["depends-on"], SHOP.account)    # ... -> account
    used_by = (SHOP["price-feed"], SHOP["used-by"], SHOP.wallet)      # wallet uses price-feed
    symmetric = (SHOP.account, SHOP["related-to"], SHOP.dashboard)
    up_the_tree = (SHOP.wallet, RDF.type, SHOP.thing)
    for triple in (two_steps, three_steps, used_by, symmetric, up_the_tree):
        assert triple not in graph
        assert triple in reasoned


def test_reasoning_leaves_the_graph_alone(built: tuple[Graph, Graph]) -> None:
    graph, reasoned = built
    _, again = graphs.load_graph(FIXTURE / "ontology.yaml")
    assert len(graph) == len(again) < len(reasoned)


def test_the_reasoned_graph_has_no_literal_subject(built: tuple[Graph, Graph]) -> None:
    _, reasoned = built
    assert not [s for s in reasoned.subjects() if isinstance(s, Literal)]


def test_build_prints_the_graph_as_turtle(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, err = main(capsys, "build", "--root", str(site))
    assert (code, err) == (0, "")
    printed = Graph().parse(data=out, format="turtle")
    _, graph = graphs.load_graph(site / "ontology.yaml")
    assert set(printed) == set(graph)
    assert out.startswith("@prefix : <https://example.org/coin-shop/ontology#> .")


def test_build_reasoned_writes_standard_turtle(site: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out_file = tmp_path / "graph.ttl"
    code, out, _ = main(capsys, "build", "--reasoned", "--out", str(out_file), "--root", str(site))
    assert code == 0
    written = Graph().parse(out_file, format="turtle")
    assert out == f"wrote {out_file}: {len(written)} triples, reasoned\n"
    assert (SHOP.payment, SHOP["depends-on"], SHOP.account) in written
    assert not [s for s in written.subjects() if isinstance(s, Literal)]
