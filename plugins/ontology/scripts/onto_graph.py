"""onto_graph.py: build the standard RDF graph from a loaded ontology.yaml, and reason over it (roadmap K23).

The graph uses the standards by their own names:
- **kinds:** each is an rdfs:Class, rdfs:subClassOf the kind it sits under.
- **relations:** each is an owl:ObjectProperty; `transitive` adds owl:TransitiveProperty, `symmetric`
  owl:SymmetricProperty, `inverse: x` owl:inverseOf x (and makes x an owl:ObjectProperty).
- **terms:** each is an instance (rdf:type) of its kind and of the plugin's own class onto:Term. meaning ->
  rdfs:comment, names -> rdfs:label, links -> one triple each, with the relation as the property.
- **PROV:** source -> prov:wasDerivedFrom: the URL itself when it is one, else a node minted under the base
  (`<base>source/<the text, %-encoded>`) with the text as its rdfs:label. certified -> prov:wasAttributedTo an agent
  node (`<base>agent/<name>`, a prov:Agent with the name as rdfs:label) and prov:generatedAtTime. retired ->
  prov:invalidatedAtTime. Both times are xsd:dateTime, as PROV-O defines them; a date is its midnight.
- **The plugin's own vocabulary** (prefix onto:, its own namespace, never a repo's base), for what no standard term
  covers: onto:Term (rdfs:subClassOf prov:Entity), onto:example, onto:rule, and lives_in's onto:page, onto:file and
  onto:graphql. Its triples go into every graph, so a built graph describes itself.

reason() runs owlrl's OWL-RL closure on a copy: it derives each two-step depends-on (owl:TransitiveProperty), each
used-by (owl:inverseOf), each type up the kinds' tree. It drops the triples OWL-RL adds with a literal as the subject
(`"x" owl:sameAs "x"`): standard Turtle can't hold them.
"""
from __future__ import annotations

import datetime
import re
from pathlib import Path
from urllib.parse import quote

import owlrl
from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.namespace import OWL, PROV, RDF, RDFS, XSD
from rdflib.term import Node

from onto_load import Ontology, Term, When, load

ONTO = Namespace("https://github.com/CodeMonkey-Mike/claude-toolkit/plugins/ontology/vocab#")
SH = "http://www.w3.org/ns/shacl#"
STANDARD = {"rdf": Namespace(str(RDF)), "rdfs": Namespace(str(RDFS)), "owl": Namespace(str(OWL)),
            "prov": Namespace(str(PROV)), "xsd": Namespace(str(XSD))}
RESERVED = (str(ONTO), SH, *(str(ns) for ns in STANDARD.values()))
URL = re.compile(r"https?://[^\s<>\"{}|\\^`]+\Z")

VOCABULARY = [
    (ONTO.Term, RDF.type, RDFS.Class),
    (ONTO.Term, RDFS.subClassOf, PROV.Entity),
    (ONTO.Term, RDFS.label, Literal("Term")),
    (ONTO.Term, RDFS.comment, Literal("An entry in a repo's ontology.yaml: a word the site uses, and what it means.")),
    (ONTO.example, RDF.type, OWL.AnnotationProperty),
    (ONTO.example, RDFS.comment, Literal("A sentence that shows the term in use, for a word with more than one "
                                         "meaning.")),
    (ONTO.rule, RDF.type, OWL.AnnotationProperty),
    (ONTO.rule, RDFS.comment, Literal("One rule, in a sentence, that the thing the term names follows.")),
    (ONTO.page, RDF.type, OWL.DatatypeProperty),
    (ONTO.page, RDFS.comment, Literal("A route of the repo's Next.js app (src/app/) where the term lives.")),
    (ONTO.file, RDF.type, OWL.DatatypeProperty),
    (ONTO.file, RDFS.comment, Literal("A file, from the repo's root, where the term lives.")),
    (ONTO.graphql, RDF.type, OWL.DatatypeProperty),
    (ONTO.graphql, RDFS.comment, Literal("A GraphQL operation where the term lives.")),
]


def prefixes(base: str) -> dict[str, Namespace]:
    """The prefixes every graph and query binds: the repo's base as the empty prefix, onto:, and the standards."""
    return {"": Namespace(base), "onto": ONTO, **STANDARD}


def new_graph(base: str) -> Graph:
    g = Graph(bind_namespaces="core")
    for prefix, ns in prefixes(base).items():
        g.bind(prefix, ns, override=True, replace=True)
    return g


def when_literal(value: When) -> Literal:
    """An xsd:dateTime, or plain text when it isn't a date: shapes.ttl's sh:datatype reports that."""
    if isinstance(value, datetime.datetime):
        return Literal(value, datatype=XSD.dateTime)
    if isinstance(value, datetime.date):
        return Literal(datetime.datetime(value.year, value.month, value.day), datatype=XSD.dateTime)
    try:
        return Literal(datetime.datetime.fromisoformat(value), datatype=XSD.dateTime)
    except ValueError:
        return Literal(value)


def add_provenance(g: Graph, base: Namespace, node: URIRef, term: Term) -> None:
    if term.source is not None:
        is_url = URL.match(term.source) is not None
        source = URIRef(term.source) if is_url else base["source/" + quote(term.source, safe="")]
        g.add((node, PROV.wasDerivedFrom, source))
        g.add((source, RDF.type, PROV.Entity))
        if not is_url:
            g.add((source, RDFS.label, Literal(term.source)))
    if term.certified_by is not None:
        agent = base["agent/" + quote(term.certified_by, safe="")]
        g.add((node, PROV.wasAttributedTo, agent))
        g.add((agent, RDF.type, PROV.Agent))
        g.add((agent, RDFS.label, Literal(term.certified_by)))
    if term.certified_on is not None:
        g.add((node, PROV.generatedAtTime, when_literal(term.certified_on)))
    if term.retired is not None:
        g.add((node, PROV.invalidatedAtTime, when_literal(term.retired)))


def add_term(g: Graph, base: Namespace, term: Term) -> None:
    node = base[term.id]
    g.add((node, RDF.type, ONTO.Term))
    if term.kind is not None:
        g.add((node, RDF.type, base[term.kind]))
    if term.meaning is not None:
        g.add((node, RDFS.comment, Literal(term.meaning)))
    if term.example is not None:
        g.add((node, ONTO.example, Literal(term.example)))
    texts = [(RDFS.label, term.names), (ONTO.rule, term.rules), (ONTO.page, term.pages), (ONTO.file, term.files),
             (ONTO.graphql, term.graphql)]
    for prop, values in texts:
        for value in values:
            g.add((node, prop, Literal(value)))
    for link in term.links:
        target: Node = base[link.target] if link.target is not None else BNode()
        g.add((node, base[link.relation], target))
    add_provenance(g, base, node, term)


def build_graph(onto: Ontology) -> Graph:
    """The graph of one ontology.yaml, as the file says it: nothing derived yet."""
    g = new_graph(onto.base)
    base = Namespace(onto.base)
    for triple in VOCABULARY:
        g.add(triple)
    for kind in onto.kinds:
        g.add((base[kind.id], RDF.type, RDFS.Class))
        if kind.parent is not None:
            g.add((base[kind.id], RDFS.subClassOf, base[kind.parent]))
        if kind.meaning is not None:
            g.add((base[kind.id], RDFS.comment, Literal(kind.meaning)))
    for relation in onto.relations:
        prop = base[relation.id]
        g.add((prop, RDF.type, OWL.ObjectProperty))
        if relation.transitive:
            g.add((prop, RDF.type, OWL.TransitiveProperty))
        if relation.symmetric:
            g.add((prop, RDF.type, OWL.SymmetricProperty))
        if relation.inverse is not None:
            g.add((prop, OWL.inverseOf, base[relation.inverse]))
            g.add((base[relation.inverse], RDF.type, OWL.ObjectProperty))
        if relation.meaning is not None:
            g.add((prop, RDFS.comment, Literal(relation.meaning)))
    for term in onto.terms:
        add_term(g, base, term)
    return g


def reason(graph: Graph, base: str) -> Graph:
    """OWL-RL's closure of a copy of the graph, without the triples whose subject is a literal."""
    out = new_graph(base)
    for triple in graph:
        out.add(triple)
    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(out)
    for subject in {s for s in out.subjects() if isinstance(s, Literal)}:
        out.remove((subject, None, None))
    return out


def load_graph(path: Path) -> tuple[Ontology, Graph]:
    """Load ontology.yaml (OntologyError when its shape is broken) and build its graph."""
    onto = load(path, RESERVED)
    return onto, build_graph(onto)


def local_id(node: Node, base: str) -> str:
    """The id of a node under the base, else the node as text (a full IRI, a literal's value)."""
    text = str(node)
    return text[len(base):] if isinstance(node, URIRef) and text.startswith(base) else text


def relation_problems(graph: Graph, base: str) -> list[str]:
    """What the file lacks of the two relations every file must have: depends-on, transitive, and uses, with the
    inverse used-by. impact reads both."""
    depends_on, uses, used_by = URIRef(base + "depends-on"), URIRef(base + "uses"), URIRef(base + "used-by")
    found: list[str] = []
    if (depends_on, RDF.type, OWL.ObjectProperty) not in graph:
        found.append("have no depends-on; the file must define it, with transitive: true")
    elif (depends_on, RDF.type, OWL.TransitiveProperty) not in graph:
        found.append("have depends-on without transitive: true; give it that mark")
    if (uses, RDF.type, OWL.ObjectProperty) not in graph:
        found.append("have no uses; the file must define it, with inverse: used-by")
    elif (uses, OWL.inverseOf, used_by) not in graph and (used_by, OWL.inverseOf, uses) not in graph:
        found.append("have uses without inverse: used-by; give it that mark")
    return found
