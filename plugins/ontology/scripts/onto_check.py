"""onto_check.py: the `check` command's work, for the ontology plugin (roadmap K23).

1. pySHACL validates the graph as the file says it, before any reasoning (an OWL-RL inference could add a type that
   hides an undefined link target), against the plugin's shapes.ttl. Each result's own sh:resultSeverity decides:
   sh:Violation fails the check, sh:Warning is printed and doesn't.
2. The relations every file must have: depends-on, transitive, and uses, with the inverse used-by.
3. In Python: every lives_in file exists and every page is a route (onto_places.py).
4. Every glossary section in a .md file under the root is what `glossary` would write (onto_glossary.py). With no
   marker line in any .md file, nothing is checked and nothing is printed.
5. How many live terms are certified: a prov:wasAttributedTo and a prov:generatedAtTime, and no
   prov:invalidatedAtTime. A retired term isn't counted.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

import pyshacl
from pyshacl.errors import ValidationFailure
from rdflib import Graph, Namespace, plugin
from rdflib.namespace import PROV, RDF
from rdflib.plugins.sparql.algebra import translateQuery
from rdflib.plugins.sparql.parser import parseQuery
from rdflib.plugins.sparql.processor import SPARQLProcessor
from rdflib.plugins.sparql.sparql import Query
from rdflib.query import Processor
from rdflib.term import Identifier, Node

from onto_glossary import glossary_problems
from onto_graph import ONTO, SH, local_id, relation_problems
from onto_load import Ontology, Term
from onto_places import file_problem, page_problem, routes
from onto_yaml import OntologyError

SHAPES = Path(__file__).resolve().parent.parent / "shapes.ttl"
SHACL = Namespace(SH)
FAIL, WARN = "FAIL", "WARN"


@dataclass(frozen=True, order=True)
class Finding:
    severity: str   # FAIL or WARN
    where: str      # "term 'wallet'", "relations", or "" when the message names its place
    message: str

    def line(self) -> str:
        return f"{self.severity}  {self.where} {self.message}" if self.where else f"{self.severity}  {self.message}"


def shorten(text: str, base: str) -> str:
    """The repo's IRIs as 'id', and a midnight dateTime as its date."""
    text = re.sub(re.escape(base) + r"([A-Za-z0-9_-]+)", r"'\1'", text)
    return re.sub(r"\b(\d{4}-\d{2}-\d{2})T00:00:00\b", r"\1", text)


class ParseOnceProcessor(SPARQLProcessor):
    """rdflib's SPARQL processor, parsing each query text once. pySHACL sends a SHACL-SPARQL constraint's text again
    for every focus node, and rdflib parses it each time: a 200-term file took 42 s to check, and 4 s with this. A
    parsed query is reused as rdflib's own prepareQuery reuses one, with new bindings each time."""

    parsed: ClassVar[dict[tuple[str, str | None, tuple[tuple[str, str], ...]], Query]] = {}

    def query(self, strOrQuery: str | Query, initBindings: Mapping[str, Identifier] | None = None,
              initNs: Mapping[str, object] | None = None, base: str | None = None,
              DEBUG: bool = False) -> Mapping[str, object]:
        if isinstance(strOrQuery, str):
            key = (strOrQuery, base, tuple(sorted((k, str(v)) for k, v in (initNs or {}).items())))
            if key not in self.parsed:
                self.parsed[key] = translateQuery(parseQuery(strOrQuery), base, initNs)
            strOrQuery = self.parsed[key]
        return super().query(strOrQuery, initBindings, initNs, base, DEBUG)


def shacl_report(graph: Graph) -> Graph:
    """pySHACL's report graph for the graph against shapes.ttl. No inference, no owl:imports, nothing fetched. rdflib's
    SPARQL processor is ParseOnceProcessor for the length of the call, then rdflib's own again."""
    shapes = Graph().parse(SHAPES, format="turtle")
    plugin.register("sparql", Processor, __name__, ParseOnceProcessor.__name__)
    try:
        result = pyshacl.validate(graph, shacl_graph=shapes, inference="none", allow_warnings=False,
                                  allow_infos=False, abort_on_first=False, do_owl_imports=False)
    finally:
        plugin.register("sparql", Processor, SPARQLProcessor.__module__, SPARQLProcessor.__name__)
    report = result[1] if isinstance(result, tuple) else None
    if isinstance(report, ValidationFailure):
        raise OntologyError([f"pySHACL couldn't validate the graph: {report.message}"])
    if not isinstance(report, Graph):
        raise OntologyError(["pySHACL gave no report graph"])
    return report


def message_of(report: Graph, result: Node, base: str) -> str:
    text = str(report.value(result, SHACL.resultMessage) or "breaks a shape in shapes.ttl")
    for placeholder, prop in (("{?value}", SHACL.value), ("{?path}", SHACL.resultPath)):
        value = report.value(result, prop)
        if placeholder in text and value is not None:
            text = text.replace(placeholder, str(value))
    return shorten(text, base)


def shacl_findings(graph: Graph, base: str) -> list[Finding]:
    report = shacl_report(graph)
    found: list[Finding] = []
    for result in report.subjects(RDF.type, SHACL.ValidationResult):
        severity = report.value(result, SHACL.resultSeverity)
        focus = report.value(result, SHACL.focusNode)
        where = f"term '{local_id(focus, base)}'" if focus is not None else "the graph"
        found.append(Finding(FAIL if severity == SHACL.Violation else WARN, where, message_of(report, result, base)))
    return found


def relation_findings(graph: Graph, base: str) -> list[Finding]:
    return [Finding(FAIL, "relations", problem) for problem in relation_problems(graph, base)]


def place_findings(root: Path, terms: list[Term]) -> list[Finding]:
    known = routes(root)
    found: list[Finding] = []
    for term in terms:
        problems = [file_problem(root, f) for f in term.files] + [page_problem(known, p) for p in term.pages]
        found += [Finding(FAIL, f"term '{term.id}'", p) for p in problems if p is not None]
    return found


def glossary_findings(root: Path, terms: list[Term]) -> list[Finding]:
    return [Finding(FAIL, "", problem) for problem in glossary_problems(root, terms)]


def certified_count(graph: Graph) -> tuple[int, int, int]:
    """(certified live terms, live terms, retired terms)."""
    terms = set(graph.subjects(RDF.type, ONTO.Term))
    retired = {t for t in terms if (t, PROV.invalidatedAtTime, None) in graph}
    live = terms - retired
    certified = [t for t in live if (t, PROV.wasAttributedTo, None) in graph and (t, PROV.generatedAtTime, None) in graph]
    return len(certified), len(live), len(retired)


def check(root: Path, onto: Ontology, graph: Graph) -> tuple[list[Finding], str]:
    """Every finding, worst first, and the certified line."""
    found = (shacl_findings(graph, onto.base) + relation_findings(graph, onto.base) + place_findings(root, onto.terms)
             + glossary_findings(root, onto.terms))
    certified, live, retired = certified_count(graph)
    line = f"certified: {certified} of {live} live terms"
    if retired:
        line += f" ({retired} retired, not counted)"
    return sorted(set(found)), line
