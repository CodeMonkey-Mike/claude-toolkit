# ontology

_Mike's own, 2026-12-15 (roadmap K23, "The ontology"; orders T12 and T13)._

## What it does

A repo keeps one file at its root, `ontology.yaml`. It lists the words the site uses, called **terms**. For each term
it says what the word means, what kind of thing it is, which other names it goes by, where it lives in the code, and how
it links to other terms. Mike reads the file and **certifies** each term he agrees with. The file is the master copy:
git shows every change to it line by line, and it changes through pull requests like any code.

`scripts/ontology.py` turns the file into a **graph**: a set of facts, each one a link between two things. It builds
the graph with standard vocabularies (RDF, RDFS, OWL and PROV, each explained below), and then uses standard tools on
it:

- `check` tests the graph against rules written in SHACL, checks that the files and pages it names exist, and checks
  that the glossary is up to date. It is made for a repo's own check, to run on every pull request.
- `build` prints the graph as Turtle, a plain-text format for RDF.
- `query` answers a SPARQL question, after a **reasoner** has added the facts the rules imply.
- `impact` lists what may break if a term changes.
- `glossary` writes a short list of the certified terms into a file such as `CLAUDE.md`, so an agent reads what the
  site's words mean.

The graph is built on demand, each time a command runs, and is never committed.

Agents can ask it too. Where the plugin is switched on, an MCP server (`scripts/onto_mcp.py`) gives every session
three read-only tools: what a term means, what depends on it, and one SPARQL query ("Agents ask it: the MCP server",
below).

**No skill, hook or agent.** The command-line script adds nothing to a session's context: a repo's check runs it
without the plugin being switched on. The MCP server does add to it: where the plugin is on, the three tools'
descriptions and the server's two-sentence instructions load into every session, so they are kept short.

## The standards, and where this plugin uses each

- **RDF and Turtle.** RDF (the Resource Description Framework) stores every fact as a **triple**: a subject, a
  predicate and an object, such as "basket depends-on account". Turtle is a plain-text way to write triples; `build`
  prints the graph in it.
- **IRIs.** An IRI is a global ID that looks like a web address. Every term, kind and relation gets one: the file's
  `base` followed by its id, so `basket` is `https://example.org/bookshop/ontology#basket`. An IRI names the same thing
  wherever it appears, so facts about it from different places join up. RDF doesn't promise the reverse: one thing may
  have two IRIs, and `owl:sameAs` is how a graph says that two IRIs name the same thing.
- **RDFS.** RDF Schema adds **classes**, the kinds of things, and `rdfs:subClassOf`. `A rdfs:subClassOf B` says that
  every member of class A is also a member of class B: every `feature` is a `thing`. A class may have more than one
  parent class, so in RDFS the classes need not form a tree. This file's kinds do form one, because the YAML nests each
  kind under exactly one parent. Each kind in the file is an `rdfs:Class`; a term's meaning is its `rdfs:comment` and
  each of its names an `rdfs:label`.
- **OWL and the reasoner.** OWL (the Web Ontology Language) states rules about relations: a **transitive** relation
  chains (if A depends on B and B on C, A depends on C), a **symmetric** one works both ways, and an **inverse** is the
  same link read backwards. Each relation is an `owl:ObjectProperty`, with `owl:TransitiveProperty`,
  `owl:SymmetricProperty` or `owl:inverseOf` as the file marks it. A reasoner applies the rules and adds every fact
  they imply. This plugin's reasoner is owlrl, which applies OWL 2 RL (the part of OWL that runs as simple if-then
  rules); `build --reasoned`, `query` and `impact` use its output.
- **SHACL.** SHACL (the Shapes Constraint Language) describes what good data looks like, as **shapes**: "every term
  has a meaning", "every link points at a term". A validator reports each thing that breaks a shape. The plugin's
  shapes are in `shapes.ttl`, and `check` runs them with pySHACL, before any reasoning.
- **SPARQL.** SPARQL is the query language for RDF, a SQL for graphs: you write a pattern of triples with blanks
  (variables), and the graph fills the blanks. `query` runs one.
- **PROV.** PROV is the standard vocabulary for **provenance**: where a thing (PROV calls it an **entity**) came from,
  who was responsible for it, when it was made, and when it stopped being valid. Every term is a `prov:Entity`. Its
  `source` becomes `prov:wasDerivedFrom`, and `retired` becomes `prov:invalidatedAtTime`. Its `certified` becomes two
  facts. `prov:wasAttributedTo` names who was responsible for an entity; the plugin uses it for the person who
  certified the term. `prov:generatedAtTime` is the time an entity was made; the plugin uses the date of certification.

## The file: ontology.yaml

A made-up bookshop, in full:

```yaml
# What this site's words mean. Each term is one real thing, with one id.
base: https://example.org/bookshop/ontology#

kinds:                    # a tree of kinds
  thing:
    meaning: Anything the shop names.
    kinds:
      feature:
        meaning: Something a reader can use on the site.
      data:
        meaning: Information the shop keeps or reads.

relations:                # the links terms can have
  depends-on:
    meaning: The first needs the second to work.
    transitive: true
  uses:
    meaning: The first reads or calls the second.
    inverse: used-by
  related-to:
    meaning: The two are often talked about together.
    symmetric: true

terms:
  - id: account
    kind: feature
    meaning: A reader's sign-in and profile.
    names: [account, profile, user]
    lives_in:
      pages: [/account]
      files: [src/lib/account.ts]
    source: https://example.org/bookshop/spec
    certified: {by: Sam, on: 2026-12-15}

  - id: basket
    kind: feature
    meaning: The books a reader has picked but not paid for yet.
    names: [basket, cart]
    rules:
      - A basket belongs to one account.
      - Checkout empties the basket.
    lives_in:
      pages: [/basket]
      files: [src/lib/basket.ts]
      graphql: [BasketQuery, AddToBasket]
    links:
      - depends-on: account
      - uses: stock
    source: https://example.org/bookshop/spec
    certified: {by: Sam, on: 2026-12-15}

  - id: checkout
    kind: feature
    meaning: Paying for the books in a basket.
    lives_in:
      pages: [/checkout]
    links:
      - depends-on: basket
    source: https://example.org/bookshop/spec
    certified: {by: Sam, on: 2026-12-15}

  - id: order
    kind: feature
    meaning: A paid checkout, from payment until the books arrive.
    names: [order, purchase]
    example: Your order has shipped. (Not the sort order of a list.)
    links:
      - depends-on: checkout
    source: the shop owner's notes

  - id: stock
    kind: data
    meaning: How many copies of each book the shop has.
    lives_in:
      files: [src/lib/stock.ts]
      graphql: [StockQuery]
    links:
      - related-to: price
    source: the warehouse notes

  - id: price
    kind: data
    meaning: What one copy of a book costs, before any discount.
    source: the warehouse notes

  - id: book-page
    kind: feature
    meaning: One book's page, with its price and the copies left.
    lives_in:
      pages: ["/books/[slug]"]
    links:
      - uses: basket
      - uses: price
    source: https://example.org/bookshop/spec

  - id: wishlist
    kind: feature
    meaning: Books a reader saved for later. The shop dropped it.
    source: https://example.org/bookshop/spec
    certified: {by: Sam, on: 2026-06-01}
    retired: 2026-12-01
```

| Field | What it holds | In the graph |
|---|---|---|
| `base` | The IRI every id is built on. Required; it ends in `#` or `/` | `:` in Turtle and in queries |
| `kinds` | A tree: each kind may have a `meaning` and `kinds` under it | `rdfs:Class`, `rdfs:subClassOf` its parent |
| `relations` | Each may have a `meaning`, and `transitive` or `symmetric` (true or false), or `inverse: <id>` | `owl:ObjectProperty`, and `owl:TransitiveProperty`, `owl:SymmetricProperty`, `owl:inverseOf` |
| `terms` | A list; `id` is required | an instance of its kind and of `onto:Term` |
| `kind` | One of the kinds | `rdf:type` |
| `meaning` | What the word means, in Mike's words | `rdfs:comment` |
| `names` | Every name the screens, the code and the backend give it | `rdfs:label`, one each |
| `example` | A sentence that shows the term in use; give one when a word has more than one meaning | `onto:example` |
| `rules` | Rules the thing follows, one sentence each | `onto:rule` |
| `lives_in` | `pages` (routes), `files` (paths from the repo's root, in their exact letter case), `graphql` (operation names) | `onto:page`, `onto:file`, `onto:graphql` |
| `links` | One relation and one term id each | one triple each: `:basket :depends-on :account` |
| `source` | Where the meaning comes from: a URL, or a few words | `prov:wasDerivedFrom` the URL, or a node under the base with the words as its label |
| `certified` | `by` (a name) and `on` (a date). A term without it is a draft | `prov:wasAttributedTo` an agent (a `prov:Agent`), `prov:generatedAtTime` |
| `retired` | The date the term stopped being true. It stays in the file | `prov:invalidatedAtTime` |

**Ids** start with a letter or a digit, then letters, digits, `-` and `_`. One id names one thing: two terms, or a
term and a kind, can't share one. **Dates** are written 2026-12-15, or as a full timestamp such as 2026-06-01T10:30:00.
In the graph each is an `xsd:dateTime`, a date and a time: a date on its own becomes that day at midnight
(`2026-12-15T00:00:00`), and a full timestamp keeps its time (and its time zone, if it has one). A blank text counts
as missing.

**Plain values.** YAML has surprises. PyYAML, the reader this plugin uses, follows YAML 1.1, which reads `on`, `yes`
and `no` as true or false, and `12:30` as a number. This plugin's loader reads only `true` and `false`, `null` (or `~`,
or nothing) and dates as anything other than text. Every other plain value is text, numbers too, since no field is a
number. A key given twice in one mapping is reported with its line numbers.

**No tags, anchors or aliases.** YAML lets a file tag a value (`!!timestamp`, `!foo`), name a value with an anchor
(`&x`) and repeat it with an alias (`*x`). No field of this file needs them, and they were what crashed or hung the
first version of the loader: a tagged value carried a broken character past its checks, and aliases nested in aliases
make a small file grow into billions of values. So the first one found is refused, with its line, before any value is
built:

```
FAIL  ontology.yaml: line 38: '*cart' is a YAML alias, and ontology.yaml uses no tags, anchors or aliases; if it is meant as text, put the value in quotes
ONTOLOGY FAILED: 1 failure, 0 warnings
```

If a text starts with `!`, `&` or `*`, put it in quotes: `names: [basket, "*cart"]`. A `&` or `*` inside a text, as in
`R&D`, is fine.

## The commands

Run from the repo's root, or give `--root <folder>` before or after the command. Below, `ontology.py` is short for
`python <toolkit>/plugins/ontology/scripts/ontology.py`, where `<toolkit>` is this repo's folder. The outputs are real:
each ran in a folder holding the example above and the files and pages it names.

Exit codes: 0 done (for `check`, no failure), 1 a failure or a plain error, 2 a command line that doesn't parse.

### check

```
$ ontology.py check
certified: 3 of 7 live terms (1 retired, not counted)
ONTOLOGY OK: 0 failures, 0 warnings
```

With the meaning of `order` deleted, `src/lib/cart.ts` in place of `src/lib/basket.ts`, and `book-page` linked to the
retired `wishlist`:

```
$ ontology.py check
FAIL  term 'basket' names the file src/lib/cart.ts, which doesn't exist
FAIL  term 'order' has no meaning: give it one under meaning
WARN  term 'book-page' links with 'uses' to 'wishlist', which was retired on 2026-12-01
certified: 3 of 7 live terms (1 retired, not counted)
ONTOLOGY FAILED: 2 failures, 1 warning
```

A warning doesn't fail the check. In a folder with no `ontology.yaml`, `check` prints
`ONTOLOGY SKIPPED: no ontology.yaml here` and exits 0, so a repo can run it before it has a file.

What `check` reports, each as one plain line:
- **The file's shape:** not UTF-8, not valid YAML (with the line), a tag, anchor or alias, a key given twice, a wrong
  type, an unknown field, a bad or shared id, a missing or bad `base`.
- **SHACL, on the graph as the file says it:** a term with no kind, a kind the file doesn't define, no meaning, no
  source; a link with a relation the file doesn't define, with no target, or to something that isn't a term; a
  certification without its name or its date; a date that isn't a date. A link from a live term to a retired one is a
  warning.
- **The two relations every file needs:** `depends-on`, transitive, and `uses`, with the inverse `used-by`.
- **In Python:** a file that doesn't exist (or exists in another letter case, is a folder, lies outside the repo, or
  is named by an absolute path), and a page that isn't a route.
- **The glossary:** a section that is out of date, broken markers, markers in a file that isn't UTF-8, a `.md` file
  it can't read.

Then it prints how many live terms are certified. A term is certified when `certified` has both `by` and `on`; a
retired term isn't counted at all.

### build

```
$ ontology.py build --reasoned --out graph.ttl
wrote graph.ttl: 289 triples, reasoned
```

Without `--out` it prints the Turtle. Here is the term `order` in `ontology.py build`:

```
:order a :feature,
        onto:Term ;
    rdfs:label "order",
        "purchase" ;
    rdfs:comment "A paid checkout, from payment until the books arrive." ;
    prov:wasDerivedFrom <https://example.org/bookshop/ontology#source/the%20shop%20owner%27s%20notes> ;
    :depends-on :checkout ;
    onto:example "Your order has shipped. (Not the sort order of a list.)" .
```

and in `ontology.py build --reasoned`, after the reasoner:

```
:order a prov:Entity,
        :feature,
        :thing,
        onto:Term ;
    rdfs:label "order",
        "purchase" ;
    rdfs:comment "A paid checkout, from payment until the books arrive." ;
    owl:sameAs :order ;
    prov:wasDerivedFrom <https://example.org/bookshop/ontology#source/the%20shop%20owner%27s%20notes> ;
    :depends-on :account,
        :basket,
        :checkout ;
    onto:example "Your order has shipped. (Not the sort order of a list.)" .
```

Nobody wrote that an order depends on the account: the reasoner followed the transitive chain order, checkout,
basket, account. It also worked out that an order is a `:thing` (a `feature` is one) and a `prov:Entity` (every
`onto:Term` is one). `owl:sameAs :order` says a thing is itself; OWL 2 RL adds that for everything, and it does no
harm.

### query

The prefixes are bound already: `:` is the file's base, `onto:` the plugin's own vocabulary, and `rdf:`, `rdfs:`,
`owl:`, `prov:` and `xsd:` the standards. A query runs on the reasoned graph. A SELECT prints a header, one
tab-separated line per row and the count:

```
$ ontology.py query "SELECT ?term WHERE { ?term :depends-on :account } ORDER BY ?term"
?term
:basket
:checkout
:order
(3 rows)
```

Who certified what, and when (PROV):

```
$ ontology.py query "SELECT ?term ?by ?on WHERE { ?term prov:wasAttributedTo ?agent ; prov:generatedAtTime ?on . ?agent rdfs:label ?by } ORDER BY ?term"
?term	?by	?on
:account	Sam	2026-12-15T00:00:00
:basket	Sam	2026-12-15T00:00:00
:checkout	Sam	2026-12-15T00:00:00
:wishlist	Sam	2026-06-01T00:00:00
(4 rows)
```

An ASK prints yes or no. The file says only that stock is related to price; `related-to` is symmetric, so:

```
$ ontology.py query "ASK { :price :related-to :stock }"
yes
```

`query --file q.rq` reads the query from a file. A CONSTRUCT or DESCRIBE query prints its graph as Turtle.

### impact

What may break if a term changes: every term that depends on it, directly or through a chain, and every term it is
used by. Both come from the reasoned graph (the transitive `depends-on` and the inverse `used-by`), not from a walk
written by hand:

```
$ ontology.py impact basket
impact of basket
depends on it, directly or through a chain: checkout, order
used by: book-page
```

### glossary

One line per certified live term, in the file's order:

```
$ ontology.py glossary
- **account**: A reader's sign-in and profile. Names: account, profile, user.
- **basket**: The books a reader has picked but not paid for yet. Names: basket, cart.
- **checkout**: Paying for the books in a basket.
```

It leaves out drafts, retired terms, and a certified term with no meaning (`check` fails on that one). Every run of
spaces, tabs and line breaks in a meaning or a name becomes one space, so each term stays on one line. With no
certified term it prints `_No certified terms yet._`.

The glossary goes between two marker lines in a `.md` file, such as the repo's `CLAUDE.md`. A marker counts only as a
whole line that starts in the first column, so the two below are indented and are not markers; write them without the
indent:

```
    <!-- ontology:glossary:start -->
    <!-- ontology:glossary:end -->
```

`glossary --write <file>` replaces what is between them and leaves every other byte of the file as it was, its line
endings (LF or CRLF) and a BOM too. A relative path is taken from the current folder.

```
$ ontology.py glossary --write CLAUDE.md
updated the glossary in CLAUDE.md: 3 certified terms
$ ontology.py glossary --write CLAUDE.md
the glossary in CLAUDE.md is already up to date: 3 certified terms
```

`check` looks in every `.md` file under the root. It skips `.git`, `node_modules`, and any folder below the root
that has its own `.git`, as a worktree has: that is another checkout. A section that differs from what `glossary`
would write fails, and names the command that fixes it. Line endings are no difference, since git may change them.
Here `order` has been certified since the last `--write`:

```
$ ontology.py check
FAIL  CLAUDE.md: the glossary section is out of date; from the repo's root, run: ontology.py glossary --write CLAUDE.md
certified: 4 of 7 live terms (1 retired, not counted)
ONTOLOGY FAILED: 1 failure, 0 warnings
```

With no marker line in any `.md` file, nothing is checked and nothing is printed. `--write` refuses, with one plain
line and the file untouched, a file that doesn't exist, isn't UTF-8 or can't be written; a file with no markers, a
start without an end, an end before its start, or more than one pair; and a file `check` would never read (not a `.md`
file, outside the root, or in a folder `check` skips), since `check` could never see it go stale:

```
$ ontology.py glossary --write README.md
ontology: can't write the glossary to README.md: it has no glossary markers; add these two lines where the glossary goes, each a whole line from the first column: <!-- ontology:glossary:start --> and <!-- ontology:glossary:end -->
```

## Agents ask it: the MCP server

**MCP**, the Model Context Protocol, is how Claude Code gives a session tools that another program provides. That
program is an **MCP server**: Claude Code starts it, asks it which tools it has, and passes each call from the session
to it; the server answers with text. This plugin's server is `scripts/onto_mcp.py`. Its three tools answer from the
repo's `ontology.yaml`, so that an agent can ask "what is this word, what does the code call it, what breaks if I
change it" before it changes code. They only read: nothing writes to the file or anywhere in the repo, and nothing
reaches the network.

The outputs below are real, from the bookshop example above.

### ontology_term

What a term means, its other names, its example, its rules, where it lives, its links, and whether it is certified.
Give its id or any of its names, in any letter case:

```
ontology_term("cart")
basket (feature): certified by Sam on 2026-12-15
meaning: The books a reader has picked but not paid for yet.
names: basket, cart
rules:
- A basket belongs to one account.
- Checkout empties the basket.
lives in:
- pages: /basket
- files: src/lib/basket.ts
- graphql: BasketQuery, AddToBasket
links:
- depends-on account
- uses stock

Sources:
- basket: https://example.org/bookshop/spec; certified by Sam on 2026-12-15
- account: https://example.org/bookshop/spec; certified by Sam on 2026-12-15
- stock: the warehouse notes; draft, not certified
```

What a term doesn't have is left out. The first line says when a term is a draft (`order (feature): draft, not
certified`) and when it was retired (`wishlist (feature): retired on 2026-12-01, no longer in use; certified by Sam on
2026-06-01`). When two terms share a name, both are shown, and the first line says so. A name that isn't there gets up
to three close ids or names (ids that differ only in letter case count as one, and each is shown):

```
ontology_term("baskit")
'baskit' is not in the ontology: no term has that id or name. The closest:
- basket

Sources:
- basket: https://example.org/bookshop/spec; certified by Sam on 2026-12-15
```

### ontology_impact

What may break if a term changes: the three lines `ontology.py impact` prints, unchanged. It takes an id or a name, in
any letter case. An id comes first: the exact id, then an id in another letter case if only one fits; when other
terms have that word as a name, a line after the three gives their ids. Then a name, if only one term has it. A word
that still fits more than one term gets their ids, and a request to ask again with one.

```
ontology_impact("Cart")
'Cart' is a name of basket.
impact of basket
depends on it, directly or through a chain: checkout, order
used by: book-page

Sources:
- basket: https://example.org/bookshop/spec; certified by Sam on 2026-12-15
- checkout: https://example.org/bookshop/spec; certified by Sam on 2026-12-15
- order: the shop owner's notes; draft, not certified
- book-page: https://example.org/bookshop/spec; draft, not certified
```

### ontology_sparql

One query on the reasoned graph, with the same bound prefixes and the same guard as `query`:

```
ontology_sparql("SELECT ?term WHERE { ?term :depends-on :account } ORDER BY ?term")
?term
:basket
:checkout
:order
(3 rows)

Sources:
- account: https://example.org/bookshop/spec; certified by Sam on 2026-12-15
- basket: https://example.org/bookshop/spec; certified by Sam on 2026-12-15
- checkout: https://example.org/bookshop/spec; certified by Sam on 2026-12-15
- order: the shop owner's notes; draft, not certified
```

A query whose answer names no term, such as a count, ends with `Sources: ontology.yaml as a whole; the answer names no
term.`

### Sources

Every answer about terms ends with **Sources**: one line per term the answer names, with its `source` and its
certification (by whom and when, or "draft, not certified"), so an agent can tell a fact Mike agreed with from a
proposal. For SPARQL that means the terms in the result and the terms the query itself names:
`SELECT ?m WHERE { :basket rdfs:comment ?m }` returns only a text, but the fact is basket's.

### What it refuses, and what stops an answer

- **A SPARQL update** (INSERT, DELETE, LOAD, CLEAR and the rest), with the reason:

  ```
  The query is a SPARQL update (INSERT DATA), and this tool only reads: ask with SELECT, ASK, CONSTRUCT or DESCRIBE.
  ```

- **SERVICE, FROM and FROM NAMED**, as `query` refuses them: `the query uses SERVICE, which would fetch from the
  network; query only the repo's own graph`.
- **No `ontology.yaml`:** every tool says `This repo has no ontology: no ontology.yaml in <the repo's folder>.`
- **A file that doesn't load, or that fails a SHACL shape:** every tool answers with the lines `check` prints, after
  one line that says the file has to be fixed first:

  ```
  ontology.yaml has to be fixed first: these are the failures `ontology.py check` prints for it.
  FAIL  term 'order' has no meaning: give it one under meaning
  ```

A SHACL warning, a `lives_in` file that doesn't exist, a page that isn't a route and a stale glossary don't stop an
answer. They are normal halfway through a change, which is when an agent asks; `check` still reports them.

### How it starts, and which repo it reads

The plugin's `.mcp.json` tells Claude Code how to start the server:

```json
{
  "mcpServers": {
    "ontology": {
      "command": "python",
      "args": ["${CLAUDE_PLUGIN_ROOT}/scripts/onto_mcp.py"],
      "alwaysLoad": true
    }
  }
}
```

Claude Code starts it with a session in a repo where the plugin is on, and talks to it over its standard input and
output (stdio). The tools' full names come from the plugin's name and the server's key:
`mcp__plugin_ontology_ontology__ontology_term`, `mcp__plugin_ontology_ontology__ontology_impact` and
`mcp__plugin_ontology_ontology__ontology_sparql`.

**Which repo.** Claude Code sets `CLAUDE_PROJECT_DIR` to the folder the session started in; without it, the server
starts from its current folder. From there it goes up to the nearest folder that has a `.git` (a folder, or the file a
worktree has), so a session started in a subfolder still finds the repo's root; with none, it uses the folder itself.

**It answers from the folder the session was started in.** A kitchen cook or taster works in its own worktree, but
the server belongs to the session that started them, so it reads the main checkout's `ontology.yaml`, not the
worktree's. That matters when a change edits `ontology.yaml` itself: the tools show the file as it was before the
change. To ask about the worktree's file, run `ontology.py query` or `impact` with `--root <the worktree>`.

**When it reloads.** The server builds the graph at the first call, not when it starts, and keeps it with the file's
modification time. The first call after `ontology.yaml` changes builds it again, with no restart, and a file that
appears or disappears between calls is noticed at the next one.

**Why `alwaysLoad`.** Claude Code otherwise hides MCP tools behind its ToolSearch tool: a session finds them only by
searching. The kitchen's cook and taster have a fixed list of tools without ToolSearch, so they would never see these.
With `alwaysLoad` the three tools and their descriptions load into every session where the plugin is on, which is why
the descriptions are short. The cook and taster list the three full names; in a repo without the plugin those names
match nothing and are ignored.

## What isn't obvious

- **Two relations are required.** Every file defines `depends-on` with `transitive: true`, and `uses` with
  `inverse: used-by`. `impact` reads both.
- **Retired terms are kept, and counted apart.** A retired term stays in the file with its end date: facts were true
  for a while. The certified count and the glossary leave it out, and a live term's link to it is a warning.
- **GraphQL operations are not checked.** `lives_in.graphql` is recorded in the graph, and nothing tests that the
  operation exists.
- **Pages are Next.js App Router routes:** a folder under `src/app/` that holds `page.tsx`, `page.ts`, `page.jsx` or
  `page.js`; `/` is `src/app/page.tsx`. A `(group)` or `@slot` folder adds nothing to the URL. A `_private` folder
  and an intercepting folder (`(.)x`, `(..)x`, `(...)x`) are no route, nor is anything under them. `[slug]` is one
  segment, `[...slug]` one or more, `[[...slug]]` none or more; a page may name the pattern (`/books/[slug]`) or a
  path that fits it (`/books/dune`). An API route (`route.ts`) is not a page.
- **Nothing reaches the network.** `query` refuses a query with `SERVICE`, `FROM` or `FROM NAMED`, because rdflib
  would fetch those addresses.
- **SHACL runs before the reasoner.** After reasoning every term is also a `prov:Entity`, which could pass for a kind,
  so the shapes see the graph as the file says it.
- **The plugin's own vocabulary.** None of the standards above has a term for a few facts, so they use the prefix
  `onto:`, the plugin's own namespace (`https://github.com/CodeMonkey-Mike/claude-toolkit/plugins/ontology/vocab#`):
  `onto:Term` (a subclass of `prov:Entity`), `onto:example`, `onto:rule`, `onto:page`, `onto:file` and `onto:graphql`.
  These definitions go into every graph, so a built graph describes itself. A file's `base` may not overlap this
  namespace or a standard one.
- **The graph is never committed.** `ontology.yaml` is the only copy anyone edits; `build --out` writes wherever you
  say, and nothing reads that file back.

## Switch it on in a repo

**The check** needs nothing switched on in Claude Code. A repo runs the script from this toolkit's folder in its own
check:

```
python <toolkit>/plugins/ontology/scripts/ontology.py check
```

It needs:
- Python with four packages at the versions pinned in this repo's `scripts/requirements-check.txt`: PyYAML (reads
  the file), rdflib (the graph and SPARQL), pySHACL (the shapes) and owlrl (the reasoner);
- an `ontology.yaml` at the repo's root;
- if the repo wants the glossary, the two marker lines in its `CLAUDE.md`, then one `glossary --write CLAUDE.md`.

A CI runner needs a copy of this public repo and the same packages.

**The MCP server** needs the plugin installed (`claude plugin install ontology@mike-tools`) and switched on in the
repo's `.claude/settings.json`:

```json
{
  "enabledPlugins": {
    "ontology@mike-tools": true
  }
}
```

and Python on the PATH as `python`, with the same four packages and the `mcp` package (the official MCP Python SDK),
at the versions pinned in `scripts/requirements-check.txt`. It takes effect in the next session started in the repo.

## The code

| File | What it does |
|---|---|
| `scripts/ontology.py` | The command line |
| `scripts/onto_yaml.py` | Reads the YAML strictly: plain values, no tags, anchors or aliases, no key twice |
| `scripts/onto_load.py` | Turns it into typed objects, and reports a broken shape |
| `scripts/onto_graph.py` | Builds the RDF graph, and runs the reasoner |
| `scripts/onto_check.py` | `check`: SHACL, the two relations, files and pages, the glossary, the certified count |
| `scripts/onto_places.py` | Do the files exist, and are the pages routes |
| `scripts/onto_query.py` | `query` and `impact` |
| `scripts/onto_glossary.py` | `glossary`, and its part of `check` |
| `scripts/onto_mcp.py` | The MCP server: `ontology_term`, `ontology_impact` and `ontology_sparql` |
| `.mcp.json` | How Claude Code starts the MCP server |
| `shapes.ttl` | The SHACL shapes, each with the message `check` prints |

## Tests

From the toolkit's root: `python -m pytest -q -p no:cacheprovider plugins/ontology/tests`. They run on a made-up coin
shop in `tests/fixtures/site`, copied to a temp folder for each test, and on this README's example
(`tests/test_readme.py` loads the yaml block above and expects no SHACL or relation finding). `tests/test_mcp.py`
calls the MCP server's three tools as plain functions, and starts the server once over stdio with the SDK's own
client.
