#!/usr/bin/env python
"""ontology.py: what a repo's words mean, as a standard RDF graph built from its ontology.yaml (roadmap K23).

    python ontology.py check                    validate ontology.yaml; exit 1 on any failure
    python ontology.py build [--out g.ttl] [--reasoned]   the graph as Turtle, to stdout or the file
    python ontology.py query "<SPARQL>"         run a query on the reasoned graph and print the rows
    python ontology.py query --file q.rq        the same, the query read from a file
    python ontology.py impact <id>              what depends on the term (directly or through a chain), what uses it
    python ontology.py glossary [--write f.md]  the certified terms as a short glossary, or put it in the file
    --root <dir>                                the repo (default: the current folder), before or after the command

The plugin's README.md explains each command and each standard, with a full example of the file. The file's shape is
also in onto_load.py; the graph it becomes (RDF, RDFS, OWL, PROV) in onto_graph.py. ontology.yaml is the master copy:
the graph is built on demand, never committed.

check: pySHACL validates the graph against the plugin's shapes.ttl before any reasoning (shapes.ttl says what each
shape asks), then Python checks that every lives_in file exists and every page is a route under src/app/
(onto_places.py), and that every glossary section in a .md file is up to date (onto_glossary.py). It prints one line
per failure and per warning, naming the term's id or the file, then how many live terms are certified. A warning
doesn't fail. With no ontology.yaml it prints `ONTOLOGY SKIPPED: no ontology.yaml here` and exits 0. build, query,
impact and glossary need the file: without it they stop with a plain error.

query and impact work on the reasoned graph (owlrl's OWL-RL closure); onto_query.py lists the bound prefixes and why
a SERVICE, FROM or FROM NAMED query is refused. Nothing here reaches the network.

glossary prints one line per certified live term; with --write (a path from the current folder) it replaces what is
between the two marker lines in a .md file under the root, and leaves the rest of the file as it was.

Exit codes: 0 done (check: no failure), 1 a failure or an error, 2 a command line argparse refuses.
"""
from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable
from pathlib import Path

from onto_glossary import glossary_lines, write_glossary
from onto_graph import RESERVED, load_graph, reason
from onto_load import load
from onto_query import impact, run_query
from onto_yaml import OntologyError

FILE = "ontology.yaml"
SKIPPED = "ONTOLOGY SKIPPED: no ontology.yaml here"


def utf8_output() -> None:
    """Windows consoles default to cp1252: a term's meaning may not fit it."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def ontology_file(root: Path) -> Path | None:
    """<root>/ontology.yaml, in that exact letter case, or None."""
    try:
        return root / FILE if FILE in os.listdir(root) and (root / FILE).is_file() else None
    except OSError:
        return None


def required_file(root: Path) -> Path:
    path = ontology_file(root)
    if path is None:
        raise OntologyError([f"no {FILE} in {root}: write one first (onto_load.py describes it)"])
    return path


def cmd_check(args: argparse.Namespace, root: Path) -> int:
    from onto_check import Finding, check   # here: pySHACL takes a second to import, and only check needs it

    path = ontology_file(root)
    if path is None:
        print(SKIPPED)
        return 0
    try:
        onto, graph = load_graph(path)
    except OntologyError as e:
        found, certified = [Finding("FAIL", "", problem) for problem in e.problems], ""
    else:
        found, certified = check(root, onto, graph)
    fails = sum(1 for f in found if f.severity == "FAIL")
    warns = len(found) - fails
    for finding in found:
        print(finding.line())
    if certified:
        print(certified)
    counts = f"{fails} failure{'' if fails == 1 else 's'}, {warns} warning{'' if warns == 1 else 's'}"
    print(f"ONTOLOGY {'FAILED' if fails else 'OK'}: {counts}")
    return 1 if fails else 0


def write_out(out: Path, text: str) -> None:
    """build's --out file, or OntologyError saying why it can't be written. A missing folder is never created."""
    try:
        out.write_text(text, encoding="utf-8")
    except OSError as e:
        if not out.parent.exists():
            why = f"the folder {out.parent} doesn't exist"
        elif out.is_dir():
            why = "it is a folder"
        else:
            why = e.strerror or str(e)
        raise OntologyError([f"can't write {out}: {why}"]) from None


def cmd_build(args: argparse.Namespace, root: Path) -> int:
    onto, graph = load_graph(required_file(root))
    if args.reasoned:
        graph = reason(graph, onto.base)
    text = graph.serialize(format="turtle")
    if args.out:
        write_out(Path(args.out), text)
        print(f"wrote {args.out}: {len(graph)} triples{', reasoned' if args.reasoned else ''}")
    else:
        sys.stdout.write(text)
    return 0


def cmd_query(args: argparse.Namespace, root: Path) -> int:
    if (args.sparql is None) == (args.file is None):
        raise OntologyError(["query takes one query: as text, or --file <path>"])
    try:
        text = args.sparql if args.sparql is not None else Path(args.file).read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as e:
        raise OntologyError([f"can't read the query file {args.file}: not UTF-8 text (byte {e.start})"]) from None
    except OSError as e:
        raise OntologyError([f"can't read the query file {args.file}: {e.strerror or e}"]) from None
    onto, graph = load_graph(required_file(root))
    for line in run_query(reason(graph, onto.base), onto.base, text):
        print(line)
    return 0


def cmd_impact(args: argparse.Namespace, root: Path) -> int:
    onto, graph = load_graph(required_file(root))
    for line in impact(reason(graph, onto.base), onto.base, args.id):
        print(line)
    return 0


def cmd_glossary(args: argparse.Namespace, root: Path) -> int:
    lines = glossary_lines(load(required_file(root), RESERVED).terms)
    if args.write is None:
        for line in lines:
            print(line)
    else:
        print(write_glossary(root, args.write, lines))
    return 0


COMMANDS: dict[str, Callable[[argparse.Namespace, Path], int]] = {
    "check": cmd_check, "build": cmd_build, "query": cmd_query, "impact": cmd_impact, "glossary": cmd_glossary}


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(add_help=False)
    root.add_argument("--root", default=argparse.SUPPRESS, help="the repo (default: the current folder)")
    ap = argparse.ArgumentParser(prog="ontology.py", parents=[root],
                                 description="A repo's ontology.yaml as a standard RDF graph.")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("check", parents=[root], help="validate ontology.yaml")
    build = sub.add_parser("build", parents=[root], help="the graph as Turtle")
    build.add_argument("--out", help="write the Turtle to this file instead of stdout")
    build.add_argument("--reasoned", action="store_true", help="run owlrl's OWL-RL closure first")
    query = sub.add_parser("query", parents=[root], help="run a SPARQL query on the reasoned graph")
    query.add_argument("sparql", nargs="?", help="the query (the prefixes are bound)")
    query.add_argument("--file", help="read the query from this file")
    imp = sub.add_parser("impact", parents=[root], help="what depends on a term, and what uses it")
    imp.add_argument("id", help="the term's id")
    glossary = sub.add_parser("glossary", parents=[root], help="the certified terms as a short glossary")
    glossary.add_argument("--write", metavar="FILE",
                          help="put it between the glossary markers in this .md file instead of printing it")
    return ap


def main(argv: list[str] | None = None) -> int:
    utf8_output()
    args = parser().parse_args(argv)
    root = Path(getattr(args, "root", ".")).resolve()
    if not root.is_dir():
        print(f"ontology: --root {root} is not a folder", file=sys.stderr)
        return 1
    try:
        return COMMANDS[args.command](args, root)
    except OntologyError as e:
        for problem in e.problems:
            print(f"ontology: {problem}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
