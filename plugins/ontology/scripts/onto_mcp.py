#!/usr/bin/env python
"""onto_mcp.py: the ontology plugin's MCP server (roadmap K24): three read-only tools that answer from the repo's
ontology.yaml, so an agent can ask about a term before it changes the code that names it.

    ontology_term(name)     what a term means, its names, rules, places and links, and whether it is certified
    ontology_impact(term)   what depends on the term, directly or through a chain, and what uses it
    ontology_sparql(query)  one read-only SPARQL query on the reasoned graph

Claude Code starts it from the plugin's .mcp.json and talks to it over stdio, so stdout is the protocol: nothing here
prints. It is a thin layer over the scripts beside it, with no second way of doing any of their work: loading and the
reasoner (onto_graph.py), the query guard and impact (onto_query.py), the SHACL findings (onto_check.py).

- **The repo:** CLAUDE_PROJECT_DIR, which Claude Code sets for a stdio server it starts, else the current folder; from
  there up to the nearest folder that has a .git (a folder, or a worktree's file), else that folder itself. It is read
  at each call.
- **The graph:** built on the first call, not at start, and kept with the file's modification time; the first call
  after an edit builds it again. One lock covers a whole answer: the SDK runs each call in a worker thread, and pySHACL
  swaps rdflib's SPARQL processor while it runs.
- **What stops an answer:** no ontology.yaml; a file that doesn't load, or a SHACL failure, answered with the lines
  `ontology.py check` prints. A SHACL warning, a missing lives_in file, an unknown page or a stale glossary doesn't
  stop one: they are normal halfway through a change, which is when an agent asks.
- **Sources:** an answer about terms ends with one line per term it names (term and impact: in the answer's order;
  SPARQL: in the file's order), with the term's source and its certification.

Nothing writes to ontology.yaml or anywhere in the repo, and nothing reaches the network.
"""
from __future__ import annotations

import datetime
import difflib
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from rdflib import Graph, URIRef
from rdflib.plugins.sparql.parser import parseUpdate
from rdflib.plugins.sparql.parserutils import CompValue
from rdflib.plugins.sparql.sparql import Query
from rdflib.query import Result, ResultRow

from onto_graph import load_graph, reason
from onto_load import Ontology, Term, When
from onto_query import impact, prepare, result_lines
from onto_yaml import OntologyError
from ontology import FILE, ontology_file

STOP = f"{FILE} has to be fixed first: these are the failures `ontology.py check` prints for it."
UPDATES = {"InsertData": "INSERT DATA", "DeleteData": "DELETE DATA", "DeleteWhere": "DELETE WHERE", "Load": "LOAD",
           "Clear": "CLEAR", "Drop": "DROP", "Create": "CREATE", "Add": "ADD", "Move": "MOVE", "Copy": "COPY"}

INSTRUCTIONS = ("Answers from this repo's ontology.yaml: what its words (terms) mean, what the code calls them, and "
                "what depends on them. Before you change code that a term names, ask ontology_term about it.")
TERM_ABOUT = ("Before you change code that a term names, or when a ticket uses a word that may be one of this repo's "
              "terms: what it means, its other names (in the code, the screens, the backend), its rules, the pages, "
              "files and GraphQL operations it lives in, its links, and whether it is certified or a draft. Give its "
              "id or any of its names, in any letter case.")
IMPACT_ABOUT = ("Before you change, rename or remove what a term names: every term that depends on it, directly or "
                "through a chain, and every term that uses it. Give its id or any of its names.")
SPARQL_ABOUT = ("When ontology_term and ontology_impact don't answer the question: one read-only SPARQL query "
                "(SELECT, ASK, CONSTRUCT or DESCRIBE) on this repo's ontology graph, after OWL-RL reasoning. Bound "
                "prefixes: `:` (the repo's terms, kinds and relations), onto: (example, rule, page, file, graphql), "
                "rdf:, rdfs: (comment is a meaning, label a name), owl:, prov:, xsd:. Example: "
                "SELECT ?t WHERE { ?t :depends-on :account }")
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)


@dataclass(frozen=True)
class Ready:
    """A file that loaded and broke no SHACL shape: its terms, and its reasoned graph."""
    onto: Ontology
    reasoned: Graph

    def term(self, term_id: str) -> Term | None:
        return next((t for t in self.onto.terms if t.id == term_id), None)


@dataclass(frozen=True)
class Reply:
    """An answer's lines, and the ids of the terms it names: None for an answer with no Sources part (a refusal), an
    empty list for one whose facts come from the file as a whole."""
    lines: list[str]
    named: list[str] | None = None


LOCK = threading.Lock()
KEPT: dict[Path, tuple[int, Ready | str]] = {}   # per file: its modification time, and what it loaded as


def repo_root() -> Path:
    """The folder whose ontology.yaml answers: from CLAUDE_PROJECT_DIR (else the current folder) up to the nearest
    folder with a .git, else that folder itself."""
    start = Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).resolve()
    return next((folder for folder in (start, *start.parents) if (folder / ".git").exists()), start)


def loaded(path: Path) -> Ready | str:
    """The file's terms and reasoned graph, or the text that stops every answer: the FAIL lines `check` prints for a
    file that doesn't load or breaks a SHACL shape."""
    from onto_check import FAIL, Finding, shacl_findings   # here: pySHACL takes a second to import

    try:
        onto, graph = load_graph(path)
        fails = sorted({f for f in shacl_findings(graph, onto.base) if f.severity == FAIL})
    except OntologyError as e:
        fails = [Finding(FAIL, "", problem) for problem in e.problems]
    else:
        if not fails:
            return Ready(onto, reason(graph, onto.base))
    return "\n".join([STOP, *(finding.line() for finding in fails)])


def current() -> Ready | str:
    """The repo's ontology as it is now: loaded again when the file's modification time changed."""
    root = repo_root()
    path = ontology_file(root)
    try:
        stamp = path.stat().st_mtime_ns if path is not None else None
    except OSError:
        stamp = None
    if path is None or stamp is None:
        return f"This repo has no ontology: no {FILE} in {root}."
    kept = KEPT.get(path)
    if kept is None or kept[0] != stamp:
        kept = KEPT[path] = (stamp, loaded(path))
    return kept[1]


def day(when: When) -> str:
    return when.isoformat() if isinstance(when, datetime.date) else when


def certification(term: Term) -> str:
    if term.certified_by is not None and term.certified_on is not None:
        return f"certified by {term.certified_by} on {day(term.certified_on)}"
    return "draft, not certified"


def sources(ready: Ready, named: list[str]) -> list[str]:
    """The Sources part: one line per term the answer names, with its source and its certification."""
    terms = [t for t in (ready.term(tid) for tid in dict.fromkeys(named)) if t is not None]
    if not terms:
        return ["Sources: ontology.yaml as a whole; the answer names no term."]
    return ["Sources:", *(f"- {t.id}: {t.source or 'no source given'}; {certification(t)}" for t in terms)]


def answer(build: Callable[[Ready], Reply]) -> str:
    """One tool's answer, under the lock: what stops it, or the reply with its Sources part."""
    with LOCK:
        state = current()
        if isinstance(state, str):
            return state
        reply = build(state)
        lines = reply.lines if reply.named is None else [*reply.lines, "", *sources(state, reply.named)]
        return "\n".join(lines)


def has_name(term: Term, key: str) -> bool:
    """Whether one of the term's names is the key, a casefolded word."""
    return key in {n.casefold() for n in term.names}


def matches(terms: list[Term], name: str) -> list[Term]:
    """The terms whose id or one of whose names is the name, ignoring letter case and outer spaces."""
    key = name.strip().casefold()
    return [t for t in terms if key == t.id.casefold() or has_name(t, key)]


def chosen(terms: list[Term], name: str) -> Term | None:
    """The one term ontology_impact answers for, first hit wins: the exact id (outer spaces ignored); an id ignoring
    letter case, if only one fits; a name ignoring letter case, if only one term has it. None when none settles it."""
    asked = name.strip()
    key = asked.casefold()
    exact = [t for t in terms if t.id == asked]
    by_id = [t for t in terms if t.id.casefold() == key]
    by_name = [t for t in terms if has_name(t, key)]
    return next((found[0] for found in (exact, by_id, by_name) if len(found) == 1), None)


def unknown(terms: list[Term], name: str) -> Reply:
    """No term has the name: up to three close ids or names (difflib), a name with the ids of its terms. Ids that
    differ only in letter case count as one, and each gets its line."""
    ids: dict[str, list[str]] = {}
    names: dict[str, tuple[str, list[str]]] = {}
    for t in terms:
        ids.setdefault(t.id.casefold(), []).append(t.id)
        for n in t.names:
            owners = names.setdefault(n.casefold(), (n, []))[1]
            if t.id not in owners:
                owners.append(t.id)
    names = {key: value for key, value in names.items() if key not in ids}   # a name that is an id: the id says it
    close = difflib.get_close_matches(name.strip().casefold(), [*ids, *names], n=3)
    head = f"'{name.strip()}' is not in the ontology: no term has that id or name"
    if not close:
        return Reply([f"{head}, nor one close to it."])
    lines, named = [f"{head}. The closest:"], list[str]()
    for key in close:
        if key in ids:
            lines += [f"- {term_id}" for term_id in ids[key]]
            named += ids[key]
        else:
            shown, owners = names[key]
            lines.append(f"- {shown} (a name of {', '.join(owners)})")
            named += owners
    return Reply(lines, named)


def listed(title: str, items: list[str]) -> list[str]:
    return [f"{title}:", *(f"- {item}" for item in items)] if items else []


def described(term: Term) -> list[str]:
    """One term as ontology_term shows it, leaving out what it doesn't have. The first line says whether it is a
    draft, and when it was retired."""
    status = certification(term)
    if term.retired is not None:
        status = f"retired on {day(term.retired)}, no longer in use; {status}"
    lines = [f"{term.id} ({term.kind or 'no kind'}): {status}"]
    for title, text in (("meaning", term.meaning), ("names", ", ".join(term.names)), ("example", term.example)):
        lines += [f"{title}: {text}"] if text else []
    places = [f"{where}: {', '.join(values)}" for where, values in
              (("pages", term.pages), ("files", term.files), ("graphql", term.graphql)) if values]
    return [*lines, *listed("rules", term.rules), *listed("lives in", places),
            *listed("links", [f"{link.relation} {link.target}" for link in term.links if link.target is not None])]


def term_reply(onto: Ontology, name: str) -> Reply:
    found = matches(onto.terms, name)
    if not found:
        return unknown(onto.terms, name)
    lines: list[str] = []
    if len(found) > 1:
        lines = [f"'{name.strip()}' names {len(found)} terms: {', '.join(t.id for t in found)}. Each is below.", ""]
    named: list[str] = []
    for term in found:
        lines += ([""] if term is not found[0] else []) + described(term)
        named += [term.id, *(link.target for link in term.links if link.target is not None)]
    return Reply(lines, named)


def not_one(onto: Ontology, name: str) -> Reply:
    """No single term settles the name: close ids and names when none fits, else the ids of every term it fits, each of
    which chosen() takes as an exact id."""
    found = matches(onto.terms, name)
    if not found:
        return unknown(onto.terms, name)
    ids = [t.id for t in found]
    return Reply([f"'{name.strip()}' names more than one term: {', '.join(ids)}. Ask again with one of these ids."],
                 ids)


def impact_reply(ready: Ready, name: str) -> Reply:
    """impact()'s lines for the one term chosen() picks. A name gets a line before them saying whose it is; an id that
    other terms have as a name gets one after them, with their ids."""
    term = chosen(ready.onto.terms, name)
    if term is None:
        return not_one(ready.onto, name)
    try:
        lines = impact(ready.reasoned, ready.onto.base, term.id)
    except OntologyError as e:   # a missing depends-on or uses relation
        return Reply(e.problems)
    known = {t.id for t in ready.onto.terms}
    listed_ids = [tid for line in lines[1:] for tid in line.split(": ", 1)[-1].split(", ") if tid in known]
    asked = name.strip()
    key = asked.casefold()
    head = [] if key == term.id.casefold() else [f"'{asked}' is a name of {term.id}."]
    sharing = [t.id for t in ready.onto.terms if t.id != term.id and has_name(t, key)]
    note = [f"'{asked}' is also a name of {', '.join(sharing)}."] if sharing else []
    return Reply([*head, *lines, *note], [term.id, *listed_ids, *sharing])


def update_kinds(text: str) -> list[str]:
    """What a SPARQL update does (INSERT DATA, LOAD, ...), or nothing when the text isn't one. parseUpdate accepts
    empty text and a lone PREFIX line too, with no request: they are no update."""
    try:
        parsed = parseUpdate(text)
    except Exception:  # pyparsing's ParseException: not an update
        return []
    requests = dict.get(parsed, "request")   # CompValue.get makes up a value for a missing key
    kinds: list[str] = []
    for request in requests if isinstance(requests, list) else []:
        if isinstance(request, CompValue):
            parts = [part.upper() for part in ("delete", "insert") if dict.get(request, part) is not None]
            kinds.append(UPDATES.get(request.name) or " and ".join(parts) or request.name)
    return list(dict.fromkeys(kinds))


def nodes_in(query: Query) -> list[URIRef]:
    """Every IRI the parsed query names."""
    found: list[URIRef] = []
    todo: list[object] = [query.algebra]
    while todo:
        item = todo.pop()
        if isinstance(item, URIRef):
            found.append(item)
        elif isinstance(item, dict):
            todo += list(item.values())
        elif isinstance(item, list | tuple | set | frozenset):
            todo += list(item)
    return found


def nodes_of(result: Result) -> list[object]:
    """Every value in the result: the rows of a SELECT, the triples of a CONSTRUCT or DESCRIBE; none for an ASK."""
    if result.graph is not None:
        return [node for triple in result.graph for node in triple]
    return [node for row in result if isinstance(row, ResultRow) for node in row]


def sparql_reply(ready: Ready, text: str) -> Reply:
    base = ready.onto.base
    try:
        query = prepare(text, base)
    except OntologyError as e:   # prepare is the guard; this only says why an update is refused
        kinds = update_kinds(text)
        if kinds:
            return Reply([f"The query is a SPARQL update ({', '.join(kinds)}), and this tool only reads: ask with "
                          "SELECT, ASK, CONSTRUCT or DESCRIBE."])
        return Reply(e.problems)
    try:
        result = ready.reasoned.query(query)
        lines = result_lines(result, base)
    except Exception as e:  # rdflib's evaluation errors, as run_query reports them
        return Reply([f"the query failed: {e}"])
    named = {str(node) for node in [*nodes_of(result), *nodes_in(query)] if isinstance(node, URIRef)}
    return Reply(lines, [t.id for t in ready.onto.terms if base + t.id in named])


server = MCPServer(name="ontology", instructions=INSTRUCTIONS, log_level="WARNING")


@server.tool(name="ontology_term", description=TERM_ABOUT, annotations=READ_ONLY, structured_output=False)
def ontology_term(name: str) -> str:
    return answer(lambda ready: term_reply(ready.onto, name))


@server.tool(name="ontology_impact", description=IMPACT_ABOUT, annotations=READ_ONLY, structured_output=False)
def ontology_impact(term: str) -> str:
    return answer(lambda ready: impact_reply(ready, term))


@server.tool(name="ontology_sparql", description=SPARQL_ABOUT, annotations=READ_ONLY, structured_output=False)
def ontology_sparql(query: str) -> str:
    return answer(lambda ready: sparql_reply(ready, query))


if __name__ == "__main__":
    server.run()
