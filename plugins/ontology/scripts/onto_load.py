"""onto_load.py: read a repo's ontology.yaml into plain Python objects, for the ontology plugin (roadmap K23).

The file, `ontology.yaml` at the repo's root, is the master copy: the RDF graph is built from it on demand and never
committed. Its shape:

    base: https://github.com/CodeMonkey-Mike/example-site/ontology#

    kinds:                          # a tree: each kind is an rdfs:Class, rdfs:subClassOf the kind it sits under
      feature:
        meaning: Something a member can use.       # optional, rdfs:comment
        kinds:
          page-feature: {}
      account:                      # nothing to say: leave it empty

    relations:                      # each is an owl:ObjectProperty
      depends-on:                   # required, and transitive
        meaning: The first needs the second to work.
        transitive: true            # owl:TransitiveProperty
      uses:                         # required, with the inverse used-by
        inverse: used-by            # owl:inverseOf; enough to create used-by
      related-to:
        symmetric: true             # owl:SymmetricProperty

    terms:
      - id: wallet
        kind: feature               # an id from kinds
        meaning: Where a member keeps their coins.   # rdfs:comment
        names: [wallet, purse]      # rdfs:label, one each
        example: Open your wallet to see the balance.
        rules:
          - A wallet belongs to one member.
        lives_in:
          pages: [/wallet, "/wallet/[id]"]   # Next.js App Router routes under src/app/
          files: [src/lib/wallet.ts]         # paths from the repo's root, in their exact letter case
          graphql: [WalletQuery]             # operation names, not checked
        links:                      # one relation and one term id each
          - depends-on: account
          - uses: price-feed
        source: https://example.org/spec     # prov:wasDerivedFrom: a URL, or a few words
        certified: {by: Mike, on: 2026-12-15}  # prov:wasAttributedTo and prov:generatedAtTime
        retired: 2026-12-20                  # prov:invalidatedAtTime; the term stays in the file

The fields:
- **base** (required): the IRI every id is built on (`base` + id). It ends in `#` or `/`.
- **ids**: a letter or digit, then letters, digits, `-` and `_`. One id names one thing: two terms, or a term, a
  kind and a relation, may not share it. A relation's `inverse` creates that relation if the file doesn't define it.
- **kinds** and **relations**: mappings from id to their fields (or to nothing). A relation's `transitive` and
  `symmetric` are true or false. The file must define `depends-on` (transitive) and `uses` (inverse `used-by`).
- **terms**: a list. `id` is required; the checks report a missing `kind`, `meaning`, `source`, link target or
  certification date. A term without `certified` is a draft. `example` is optional: give one when a term has more
  than one meaning, so a reader can tell which one the site uses. A blank text counts as missing.
- **dates** (`certified.on`, `retired`): 2026-12-15, or a full timestamp.

Every plain value is text except true/false, null and dates (onto_yaml.py says why). The file holds no YAML tag
(`!!str`, `!foo`), anchor (`&x`) or alias (`*x`): no field needs one, and the first is refused with its line. A text
that starts with `!`, `&` or `*` goes in quotes. This module reports only a broken file shape: a wrong type, an unknown
field, a bad or shared id. What the file means is checked on the graph.
"""
from __future__ import annotations

import datetime
import re
from dataclasses import dataclass, field
from pathlib import Path

from onto_yaml import OntologyError, read_yaml

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\Z")
BASE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s<>\"{}|\\^`]+[#/]\Z")
TOP_FIELDS = ("base", "kinds", "relations", "terms")
KIND_FIELDS = ("meaning", "kinds")
RELATION_FIELDS = ("meaning", "transitive", "symmetric", "inverse")
TERM_FIELDS = ("id", "kind", "meaning", "names", "example", "rules", "lives_in", "links", "source", "certified",
               "retired")
PLACE_FIELDS = ("pages", "files", "graphql")
CERTIFIED_FIELDS = ("by", "on")

When = datetime.date | str  # a datetime is a date too


@dataclass
class Kind:
    id: str
    parent: str | None = None
    meaning: str | None = None


@dataclass
class Relation:
    id: str
    meaning: str | None = None
    transitive: bool = False
    symmetric: bool = False
    inverse: str | None = None


@dataclass
class Link:
    relation: str
    target: str | None


@dataclass
class Term:
    id: str
    kind: str | None = None
    meaning: str | None = None
    names: list[str] = field(default_factory=list[str])
    example: str | None = None
    rules: list[str] = field(default_factory=list[str])
    pages: list[str] = field(default_factory=list[str])
    files: list[str] = field(default_factory=list[str])
    graphql: list[str] = field(default_factory=list[str])
    links: list[Link] = field(default_factory=list[Link])
    source: str | None = None
    certified_by: str | None = None
    certified_on: When | None = None
    retired: When | None = None


@dataclass
class Ontology:
    base: str
    kinds: list[Kind]
    relations: list[Relation]
    terms: list[Term]


class Reader:
    """Turns the YAML's values into typed ones, collecting one plain sentence per broken piece in `problems`."""

    def __init__(self) -> None:
        self.problems: list[str] = []

    def mapping(self, value: object, where: str, fields: tuple[str, ...] | None) -> dict[str, object]:
        """A mapping with text keys; nothing is an empty one. fields: the keys it may have (None: any)."""
        if value is None:
            return {}
        if not isinstance(value, dict):
            self.problems.append(f"{where} should be a mapping (key: value lines)")
            return {}
        out: dict[str, object] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                self.problems.append(f"{where}: the key {key!r} should be text")
            elif fields is not None and key not in fields:
                self.problems.append(f"{where}: unknown field '{key}' (known: {', '.join(fields)})")
            else:
                out[key] = item
        return out

    def items(self, value: object, where: str) -> list[object]:
        if value is None:
            return []
        if not isinstance(value, list):
            self.problems.append(f"{where} should be a list")
            return []
        return list(value)

    def text(self, value: object, where: str) -> str | None:
        """Text, stripped; None when missing or blank."""
        if value is None:
            return None
        if not isinstance(value, str):
            self.problems.append(f"{where} should be text, not {shown(value)}")
            return None
        return value.strip() or None

    def texts(self, value: object, where: str) -> list[str]:
        out: list[str] = []
        for i, item in enumerate(self.items(value, where), 1):
            got = self.text(item, f"{where} item {i}")
            if got is not None:
                out.append(got)
            elif item is None or isinstance(item, str):
                self.problems.append(f"{where} item {i} is empty")
        return out

    def ident(self, value: object, where: str) -> str | None:
        got = self.text(value, where)
        if got is not None and not ID.match(got):
            self.problems.append(f"{where}: '{got}' is not a valid id (a letter or digit, then letters, digits, - and "
                                 f"_; it becomes part of an IRI)")
            return None
        return got

    def flag(self, value: object, where: str) -> bool:
        if value is None:
            return False
        if not isinstance(value, bool):
            self.problems.append(f"{where} should be true or false, not {shown(value)}")
            return False
        return value

    def when(self, value: object, where: str) -> When | None:
        """A date, or text the checks will call not a date. Blank is missing."""
        if isinstance(value, datetime.date):
            return value
        if isinstance(value, bool):
            return str(value).lower()
        return self.text(value, where)


def shown(value: object) -> str:
    """What a value that has the wrong type is, in a word or two."""
    if isinstance(value, datetime.date):
        return f"the date {value.isoformat()}"
    kinds = {list: "a list", dict: "a mapping", bool: "true or false"}
    return next((name for kind, name in kinds.items() if isinstance(value, kind)), repr(value))


def read_kinds(r: Reader, value: object, parent: str | None, out: list[Kind]) -> None:
    where = f"the kinds under '{parent}'" if parent else "kinds"
    for key, fields in r.mapping(value, where, None).items():
        kid = r.ident(key, f"{where}: the kind '{key}'")
        if kid is None:
            continue
        body = r.mapping(fields, f"kind '{kid}'", KIND_FIELDS)
        out.append(Kind(kid, parent, r.text(body.get("meaning"), f"kind '{kid}': meaning")))
        read_kinds(r, body.get("kinds"), kid, out)


def read_relations(r: Reader, value: object) -> list[Relation]:
    out: list[Relation] = []
    for key, fields in r.mapping(value, "relations", None).items():
        rid = r.ident(key, f"relations: the relation '{key}'")
        if rid is None:
            continue
        body = r.mapping(fields, f"relation '{rid}'", RELATION_FIELDS)
        where = f"relation '{rid}'"
        out.append(Relation(rid, r.text(body.get("meaning"), f"{where}: meaning"),
                            r.flag(body.get("transitive"), f"{where}: transitive"),
                            r.flag(body.get("symmetric"), f"{where}: symmetric"),
                            r.ident(body.get("inverse"), f"{where}: inverse")))
    return out


def read_links(r: Reader, value: object, where: str) -> list[Link]:
    out: list[Link] = []
    for i, item in enumerate(r.items(value, f"{where}: links"), 1):
        at = f"{where}: links item {i}"
        pair = r.mapping(item, at, None)
        if len(pair) != 1:
            if isinstance(item, dict):
                r.problems.append(f"{at} should be one relation and one term id, as `- depends-on: wallet`")
            continue
        (key, target), = pair.items()
        relation = r.ident(key, f"{at}: the relation")
        if relation is not None:
            out.append(Link(relation, r.ident(target, f"{at}: the target of {relation}")))
    return out


def read_certified(r: Reader, term: Term, value: object, where: str) -> None:
    if value is None:
        return
    body = r.mapping(value, f"{where}: certified", CERTIFIED_FIELDS)
    if isinstance(value, dict) and not value:
        r.problems.append(f"{where}: certified is empty; give by and on, or leave it out for a draft")
    term.certified_by = r.text(body.get("by"), f"{where}: certified.by")
    term.certified_on = r.when(body.get("on"), f"{where}: certified.on")


def read_term(r: Reader, value: object, n: int) -> Term | None:
    if not isinstance(value, dict):
        r.problems.append(f"terms item {n} should be a mapping with an id, a kind, a meaning and the rest")
        return None
    body = r.mapping(value, f"terms item {n}", TERM_FIELDS)
    if body.get("id") is None:
        r.problems.append(f"terms item {n} has no id")
        return None
    tid = r.ident(body.get("id"), f"terms item {n}: id")
    if tid is None:
        return None
    where = f"term '{tid}'"
    term = Term(tid, kind=r.ident(body.get("kind"), f"{where}: kind"),
                meaning=r.text(body.get("meaning"), f"{where}: meaning"),
                names=r.texts(body.get("names"), f"{where}: names"),
                example=r.text(body.get("example"), f"{where}: example"),
                rules=r.texts(body.get("rules"), f"{where}: rules"),
                links=read_links(r, body.get("links"), where),
                source=r.text(body.get("source"), f"{where}: source"),
                retired=r.when(body.get("retired"), f"{where}: retired"))
    places = r.mapping(body.get("lives_in"), f"{where}: lives_in", PLACE_FIELDS)
    term.pages = r.texts(places.get("pages"), f"{where}: lives_in.pages")
    term.files = r.texts(places.get("files"), f"{where}: lives_in.files")
    term.graphql = r.texts(places.get("graphql"), f"{where}: lives_in.graphql")
    read_certified(r, term, body.get("certified"), where)
    return term


def read_base(r: Reader, value: object, reserved: tuple[str, ...]) -> str:
    base = r.text(value, "base")
    if base is None:
        if value is None:
            r.problems.append("base is missing: the IRI every id is built on, ending in # or /")
        return "urn:x-ontology:missing#"
    if not BASE.match(base):
        r.problems.append(f"base '{base}' should be an absolute IRI with no spaces, ending in # or /")
    elif any(base.startswith(ns) or ns.startswith(base) for ns in reserved):
        r.problems.append(f"base '{base}' overlaps a namespace the plugin uses; give the repo's own")
    return base


def one_id_one_thing(r: Reader, onto: Ontology) -> None:
    """A duplicate id, or one id for two things (term, kind, relation), is a broken file."""
    owner: dict[str, str] = {}

    def claim(ident: str, what: str) -> None:
        had = owner.get(ident)
        if had is None:
            owner[ident] = what
        elif had == what:
            r.problems.append(f"the {what} id '{ident}' is defined twice")
        else:
            r.problems.append(f"the id '{ident}' is used for a {had} and a {what}: one id names one thing")

    for kind in onto.kinds:
        claim(kind.id, "kind")
    for relation in onto.relations:
        claim(relation.id, "relation")
    defined = {relation.id for relation in onto.relations}
    for relation in onto.relations:
        if relation.inverse is not None and relation.inverse not in defined:
            defined.add(relation.inverse)
            claim(relation.inverse, "relation")
    for term in onto.terms:
        claim(term.id, "term")


def parse(data: object, reserved: tuple[str, ...] = ()) -> Ontology:
    """The file's content as an Ontology, or OntologyError listing every broken piece of its shape.
    reserved: namespaces the base may not overlap."""
    r = Reader()
    if not isinstance(data, dict):
        raise OntologyError(["the file should be a mapping with base, kinds, relations and terms"])
    top = r.mapping(data, "the top level", TOP_FIELDS)
    base = read_base(r, top.get("base"), reserved)
    kinds: list[Kind] = []
    read_kinds(r, top.get("kinds"), None, kinds)
    terms = [t for n, item in enumerate(r.items(top.get("terms"), "terms"), 1) if (t := read_term(r, item, n))]
    onto = Ontology(base, kinds, read_relations(r, top.get("relations")), terms)
    one_id_one_thing(r, onto)
    if r.problems:
        raise OntologyError(r.problems)
    return onto


def load(path: Path, reserved: tuple[str, ...] = ()) -> Ontology:
    """Read and parse one ontology.yaml; OntologyError when it can't be used, each problem after the file's name."""
    try:
        return parse(read_yaml(path), reserved)
    except OntologyError as e:
        raise OntologyError([f"{path.name}: {problem}" for problem in e.problems]) from None
