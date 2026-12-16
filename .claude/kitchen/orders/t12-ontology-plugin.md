# Order T12: the ontology plugin

_From: Mike, 2026-12-15, roadmap K23 ("The ontology"; the roadmap is
`C:/Users/mnede/Documents/Claude/workflow-enhancements/ROADMAP.md`, read the whole K23 item). The standards come from
video 17, Syed Humair's "Ontology Explained"; its notes are
`C:/Users/mnede/Documents/Claude/workflow-enhancements/video-notes/17-ontology-explained-syed-humair.md`. Read C4 to
C11, C17 and C19 first. Start it with
`python plugins/kitchen/scripts/run_order.py .claude/kitchen/orders/t12-ontology-plugin.md`._

## What I want

A new toolkit plugin, `ontology`. It reads a repo's `ontology.yaml`, builds a standard graph from it and checks it on
every PR. Each repo keeps its own `ontology.yaml`. cryptorich-web is first, in a later order (W7), and nothing in this
order touches it.

Mike has two reasons:
- our agents should know what the site's words mean;
- he wants hands-on experience with the standard tools, to talk about in job interviews.

So use the standards by their real names: RDF, RDFS, OWL, a reasoner, SHACL, SPARQL, PROV. A home-made version that
only looks like them doesn't count.

**The YAML stays the master copy.** Mike reads it and certifies it, and git shows each change line by line. The graph
is built from it on demand and never committed. The packages are in `scripts/requirements-check.txt` and installed on
this machine (toolkit PR #51, Mike's OK on 2026-12-15): pyyaml 6.0.3, rdflib 7.6.0, pyshacl 0.40.2, owlrl 7.6.2. Use
nothing else outside the standard library.

**The file, `ontology.yaml`.** Design the exact shape, and document it in the plugin's README with a full example. It
needs at least these fields:
- `base`: the IRI every ID is built on, such as `https://github.com/CodeMonkey-Mike/<repo>/ontology#`. This gives one
  ID per real thing (video 17, C4 and C15).
- `kinds`: the kinds of thing, as a tree. Each becomes an RDFS class, with `rdfs:subClassOf` for its parent.
- `relations`: the links terms can have. Each becomes an OWL object property and may be marked `transitive`,
  `symmetric` or `inverse: <id>`. At least these two:
  - `depends-on`, transitive;
  - `uses`, with the inverse `used-by`.
- `terms`, each with:
  - `id` and `kind`;
  - `meaning`, in Mike's words;
  - `names`: every name the site's screens, the code and the backend give it;
  - `example`, needed when a term has more than one meaning;
  - `rules`, in plain sentences;
  - `lives_in`: pages, files and GraphQL operations;
  - `links`: a relation and a term id;
  - `source`: where the fact came from;
  - `certified: {by, on}`. A term without it is a draft;
  - `retired: <date>`, optional. A retired term stays in the file with its end date and is never deleted.

**The command,** `plugins/ontology/scripts/ontology.py`, run from a repo's root (or with `--root`):
- `check`:
  - builds the graph;
  - validates it with pySHACL against the plugin's own `shapes.ttl` (the SHACL shapes): every term has a kind, a
    meaning and a source, every link points at a term the file defines, and every certification has a date;
  - checks in Python what SHACL can't see: every file a term names exists, and every page a term names is a route
    under `src/app/`;
  - checks the generated glossary is up to date (below);
  - prints how many terms are certified, out of how many;
  - exits 1 on any failure, with a plain message for each.

  With no `ontology.yaml` it prints `ONTOLOGY SKIPPED: no ontology.yaml here` and exits 0.
- `build [--out file.ttl] [--reasoned]` writes the graph as Turtle. `--reasoned` runs the OWL-RL reasoner (owlrl)
  first.
- `query "<SPARQL>"` (or `--file`) runs a SPARQL query on the reasoned graph and prints the rows.
- `impact <id>` prints everything that depends on the term, directly or through a chain, and everything it is used
  by. That is what may break if it changes. The answer must come from the reasoner (the transitive `depends-on` and
  the inverse `used-by`), not from a hand-written walk.
- `glossary [--write <file>]` makes a short glossary from the certified terms: id, meaning and names. It goes between
  two marker lines in a file such as `CLAUDE.md`. `check` fails when that section differs from what `glossary` would
  write. With no markers in the repo, nothing is checked.

**Provenance (video 17, C19):**
- each term's `source` and `certified` become PROV statements in the graph (`prov:wasDerivedFrom`,
  `prov:wasAttributedTo`, a date);
- a retired term gets an end date, not a delete;
- a link to a retired term is a SHACL warning, not an error.

**The README** is written for a reader who has never used these tools, because Mike will use it to learn them. It
covers:
- what the plugin does;
- the file's shape, with a full example;
- each command;
- one or two plain sentences on each standard and where this plugin uses it: RDF and Turtle, IRIs, RDFS, OWL and the
  reasoner, SHACL, SPARQL, PROV;
- how a repo switches it on.

## Rules for this order

- **What may change:**
  - the new `plugins/ontology/` folder (`.claude-plugin/plugin.json` at 0.1.0, `README.md`, `scripts/`, `shapes.ttl`,
    `tests/`);
  - its entry in `.claude-plugin/marketplace.json`;
  - a line for it wherever the repo's README lists the plugins.

  It is off by default, like every plugin here. No other plugin changes, and neither do the check settings (they are
  protected files).
- **New code meets every check as it stands:**
  - strict types with no baseline entry;
  - Ruff;
  - code limits: 500 lines a file, 80 a function, complexity 12, nesting 4. Split the script into modules if it grows.

  pyshacl and owlrl ship no types, so `Any` or `cast` is allowed only at the calls into them. Name each one in the PR
  body.
- **Tests** go in `plugins/ontology/tests/`, with a small made-up ontology in fixtures. They prove each of these:
  - a missing meaning fails SHACL;
  - a link to an undefined term fails;
  - a missing file fails;
  - a page that isn't a route fails;
  - a retired target only warns;
  - the reasoner derives a two-step `depends-on` and the inverse `used-by`;
  - `impact` lists both;
  - a SPARQL query returns the expected rows;
  - a stale glossary fails `check`, and `glossary --write` fixes it;
  - no `ontology.yaml` means skipped;
  - the certified count is right.
- **Nothing live:** no network at run time, and no outside service.
- **The known flaky test:** `plugins/pr-review/tests/test_set_claude_token.py`'s terminal test fails on this machine
  under load, but it passes in CI. It isn't a taster fail for this order; CI on the PR is its gate.
- Anything Mike must decide goes on the Waiting line as a question.

## The pieces

Two tickets, the second after the first merges:
- **A, the core:**
  - loading the YAML;
  - the graph (RDF, RDFS, OWL, PROV);
  - the SHACL shapes;
  - the reasoner;
  - `check`, `build`, `query` and `impact`;
  - their tests;
  - the plugin's files and its marketplace entry.
- **B, the rest:**
  - `glossary` and its part of `check`;
  - the README (written last, so it describes what A and B built);
  - the remaining tests.

## Done means

- `python scripts/check.py` passes (apart from the flaky test, which CI decides), and
  `claude plugin validate plugins/ontology` passes.
- The taster builds its own small `ontology.yaml` (not the test fixture), with:
  - a three-step `depends-on` chain;
  - a `uses` link;
  - a retired term;
  - one term with no meaning.

  It shows `check` fail on the missing meaning with a clear message. Once the meaning is fixed, `check` passes. Then
  it shows that `impact` and a `query` give the answers it worked out by hand.
- The taster reads the Turtle that `build --reasoned` writes and confirms it uses the standard vocabularies:
  `rdfs:subClassOf`, `owl:TransitiveProperty`, `owl:inverseOf`, `prov:` terms. A home-made property standing in for
  any of these is a FAIL.
- The taster puts one wrong annotation into a new file, shows the type check go red, then restores it.

## Merge

Merge on `claude[bot]`'s approval and a passing CI `check`, as this repo's kitchen file says. Mike runs one kitchen
at a time, so no other order should be running. After the last merge, the Waiting line lists anything the agents
weren't sure of. Order W7 in cryptorich-web follows: its `ontology.yaml`, with the session wiring the check into
that repo by hand.

## How it ended (2026-12-15)

Blocked with 0 of 2 merged: ticket A was built (branch `kitchen/t12-a-ontology-core` at 1d251fe), but two tastings
crashed it on bad values in `ontology.yaml`, patched one kind at a time. Mike chose the chef's way out, refusing YAML
tags, anchors and aliases, and order T13 (`t13-ontology-finish.md`) finished both tickets.
