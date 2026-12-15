"""onto_query.py: the `query` and `impact` commands' work, for the ontology plugin (roadmap K23).

query runs one SPARQL query on the reasoned graph. The prefixes are bound already, so a query needs no PREFIX lines:
`:` is the repo's base (`:wallet`, `:depends-on`), `onto:` the plugin's own vocabulary, and rdf:, rdfs:, owl:, prov:,
xsd: the standards. Nothing is fetched: rdflib would load a FROM or FROM NAMED address and call a SERVICE one by
itself, so a query that has one is refused, as the parsed query shows it (the word inside a string doesn't count).

impact reads two things straight from the reasoned graph: every term that depends on the given one (owl-rl has
already followed each chain, as depends-on is an owl:TransitiveProperty) and every term it is used by (used-by, the
owl:inverseOf uses). A term on a cycle depends on itself; it is not listed as its own dependant.
"""
from __future__ import annotations

import re

import rdflib.plugins.sparql
from rdflib import BNode, Graph, Literal, URIRef
from rdflib.namespace import RDF
from rdflib.plugins.sparql.algebra import translateQuery
from rdflib.plugins.sparql.parser import parseQuery
from rdflib.plugins.sparql.parserutils import CompValue
from rdflib.plugins.sparql.sparql import Query
from rdflib.query import Result, ResultRow
from rdflib.term import Node

from onto_graph import ONTO, local_id, prefixes, relation_problems
from onto_yaml import OntologyError

LOCAL = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]*\Z")
REMOTE = {"ServiceGraphPattern": "SERVICE", "DatasetClause": "FROM or FROM NAMED"}

rdflib.plugins.sparql.SPARQL_LOAD_GRAPHS = False   # a second guard: never load a FROM address


def remote_parts(node: object) -> set[str]:
    """The parts of a parsed query that would reach the network: SERVICE, FROM, FROM NAMED."""
    found: set[str] = set()
    todo = [node]
    while todo:
        item = todo.pop()
        if isinstance(item, CompValue):
            if item.name in REMOTE:
                found.add(REMOTE[item.name])
            todo += list(item.values())
        elif isinstance(item, list | tuple):
            todo += list(item)
    return found


def prepare(text: str, base: str) -> Query:
    """The parsed query with the prefixes bound; OntologyError for bad SPARQL or a part that would go online."""
    try:
        query = translateQuery(parseQuery(text), initNs=prefixes(base))
    except Exception as e:  # pyparsing's ParseException, and rdflib's own for an unknown prefix
        raise OntologyError([f"the query is not valid SPARQL: {e}"]) from None
    remote = remote_parts(query.algebra)
    if remote:
        raise OntologyError([f"the query uses {' and '.join(sorted(remote))}, which would fetch from the network; "
                             "query only the repo's own graph"])
    return query


def shown(node: Node | None, base: str) -> str:
    """A value as a query prints it: an IRI with its prefix when it has one, a literal as its text."""
    if node is None:
        return ""
    if isinstance(node, Literal):
        return str(node)
    if isinstance(node, BNode):
        return f"_:{node}"
    text = str(node)
    for prefix, ns in sorted(prefixes(base).items(), key=lambda item: -len(item[1])):
        if text.startswith(ns) and LOCAL.match(text[len(ns):]):
            return f"{prefix}:{text[len(ns):]}"
    return f"<{text}>"


def result_lines(result: Result, base: str) -> list[str]:
    """For SELECT a header and one tab-separated line per row, for ASK yes or no, for CONSTRUCT and DESCRIBE the
    graph as Turtle."""
    if result.type == "ASK":
        return ["yes" if result.askAnswer else "no"]
    if result.graph is not None:
        return [result.graph.serialize(format="turtle").rstrip("\n")]
    names = [str(v) for v in result.vars or []]
    rows = ["\t".join(shown(row[name], base) for name in names) for row in result if isinstance(row, ResultRow)]
    plural = "" if len(rows) == 1 else "s"
    return ["\t".join(f"?{n}" for n in names), *rows, f"({len(rows)} row{plural})"]


def run_query(graph: Graph, base: str, text: str) -> list[str]:
    """The lines one query prints (result_lines)."""
    query = prepare(text, base)
    try:
        return result_lines(graph.query(query), base)
    except Exception as e:  # rdflib's evaluation errors
        raise OntologyError([f"the query failed: {e}"]) from None


def impact(reasoned: Graph, base: str, term_id: str) -> list[str]:
    """What depends on the term, directly or through a chain, and what it is used by: two reads of the reasoned
    graph."""
    node = URIRef(base + term_id)
    if (node, RDF.type, ONTO.Term) not in reasoned:
        raise OntologyError([f"'{term_id}' is not a term in ontology.yaml"])
    missing = relation_problems(reasoned, base)
    if missing:
        raise OntologyError([f"impact needs both relations: the file's relations {p}" for p in missing])

    def terms(nodes: list[Node]) -> str:
        ids = sorted(local_id(n, base) for n in set(nodes) if n != node and (n, RDF.type, ONTO.Term) in reasoned)
        return ", ".join(ids) if ids else "(none)"

    dependants = list(reasoned.subjects(URIRef(base + "depends-on"), node))
    users = list(reasoned.objects(node, URIRef(base + "used-by")))
    return [f"impact of {term_id}",
            f"depends on it, directly or through a chain: {terms(dependants)}",
            f"used by: {terms(users)}"]
