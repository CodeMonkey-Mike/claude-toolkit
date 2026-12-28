# Order T14: agents ask the ontology (an MCP server)

_From: Mike, 2026-12-16, roadmap K24 ("Agents ask the ontology"; the roadmap is
`C:/Users/mnede/Documents/Claude/workflow-enhancements/ROADMAP.md`, read the K23 and K24 items). The plan Mike approved
is `C:/Users/mnede/Documents/Claude/workflow-enhancements/k24-ontology-mcp-plan.md`: read it in full first. Start it
with `python plugins/kitchen/scripts/run_order.py .claude/kitchen/orders/t14-ontology-mcp.md`._

## What I want

An MCP server in the `ontology` plugin, so any session or kitchen agent can ask a repo's ontology by itself, instead
of a person running `ontology.py query` or `impact`. It is a thin layer over the code K23 already has
(`plugins/ontology/scripts/`): it reuses the loading, the graph, the reasoner, the query guard and `impact`, and adds
no second way of doing any of them.

**The package:** the official MCP Python SDK, `mcp==2.3.0`. Mike approved it as a new dependency on 2026-12-16; it is
pinned in `scripts/requirements-check.txt` (toolkit PR #55) and installed on this machine. In version 2 the server
class is `MCPServer` (`from mcp.server.mcpserver import MCPServer`), not v1's `FastMCP`: read the installed package to
see its API, and don't copy v1 examples. Use nothing else outside the standard library and the five pinned packages.

**The server,** `plugins/ontology/scripts/onto_mcp.py`, over stdio:
- It finds the repo the session runs in, reads that repo's `ontology.yaml`, builds the reasoned graph once and keeps
  it. When the file changes (its modification time), it rebuilds on the next call. Find out how Claude Code starts a
  plugin's MCP server (its working folder, and the `CLAUDE_PROJECT_DIR` variable) and say in the README which one it
  relies on.
- With no `ontology.yaml`, every tool answers plainly that this repo has no ontology. It doesn't crash, and it
  doesn't fail the session.
- A file that doesn't load (bad YAML, a SHACL failure) gives the same plain message `check` would print, as the tool's
  answer.

**Three tools, all read-only:**
- `ontology_term`: a term by its id or any of its `names` (`isPremiumMember` finds `premium`; matching ignores case).
  It answers with:
  - the meaning, names, example, rules, `lives_in`, and links;
  - whether Mike certified it, and when. A draft says so in its first line;
  - for a retired term, its end date.

  An unknown name says it isn't in the ontology and suggests up to three close ids or names.
- `ontology_impact`: what depends on a term, directly or through a chain, and what uses it: the same answer as
  `ontology.py impact`, from the reasoned graph.
- `ontology_sparql`: a SPARQL query on the reasoned graph, with the same prefixes and the same guard as `query`. No
  `SERVICE`, `FROM` or `FROM NAMED`, and no update (`INSERT`, `DELETE`, `LOAD`, `CLEAR`, ...): a refused query says
  why.

Every answer ends with where its facts came from: each term's `source`, and its certification (who and when). That
way a wrong answer can be traced back. Each tool's description tells an agent when to call it ("before you change code
that a term names...").

**Starting it:** a `.mcp.json` in the plugin that starts the server with Python through `${CLAUDE_PLUGIN_ROOT}`, the
way Claude Code's plugin docs describe. The plugin stays off by default.

**The kitchen:** one line in `plugins/kitchen/agents/cook.md`, in step 1: if the repo has an `ontology.yaml` and the
ontology tools are there, ask them about each term the ticket names before changing code. One line in `taster.md` for
the scope check: use them to see whether the change touches a term whose rules it must keep. If an agent's `tools:`
list would block the MCP tools, add the ontology tools to it by name. Find the exact names Claude Code gives a
plugin's MCP tools, and don't open up anything else. Nothing else in the kitchen changes: not `ledger.py`, not
`run_order.py`, not the chef.

## Rules for this order

- **What may change:**
  - `plugins/ontology/`: the server, `.mcp.json`, tests, README, and the version in `.claude-plugin/plugin.json`
    (0.1.0 to 0.2.0);
  - `plugins/kitchen/agents/cook.md` and `taster.md`, the lines above only, with the kitchen plugin's version bumped
    one patch;
  - this repo's README line for the ontology plugin, if it describes what the plugin does.

  No other plugin changes, and neither do the check settings (they are protected files).
- **New code meets every check as it stands:**
  - strict types with no baseline entry;
  - Ruff;
  - code limits: 500 lines a file, 80 a function, complexity 12, nesting 4.

  `Any` or `cast` is allowed only at calls into packages that ship no types. Name each one in the PR body.
- **Tests** go in `plugins/ontology/tests/`, using the existing fixtures or a new small one. They call the tool
  functions directly (no live client needed), and also start the server once over stdio with the SDK's own client.
  Together they show:
  - each tool's answer on a known term;
  - a lookup by a code name;
  - a draft marked as one;
  - an unknown name with suggestions;
  - `impact` matching `ontology.py impact`;
  - a SPARQL `SERVICE` query and an update both refused;
  - no `ontology.yaml`, answered plainly;
  - an edited file picked up without a restart;
  - the source and certification at the end of each answer;
  - the stdio start listing exactly three tools.
- **Nothing live:** no network, and no outside service. The server never writes to `ontology.yaml` or anywhere in the
  repo.
- **The known flaky test:** `plugins/pr-review/tests/test_set_claude_token.py`'s terminal test fails on this machine
  under load, but passes in CI. It isn't a taster fail for this order; CI on the PR is its gate.
- Anything Mike must decide goes on the Waiting line as a question.

## The pieces

One ticket, one PR: the server, `.mcp.json`, tests, the README section ("Agents ask it: the MCP server", written for a
reader new to MCP, like the rest of that README), the cook and taster lines, and the two version bumps.

## Done means

- `python scripts/check.py` passes (apart from the flaky test, which CI decides). `claude plugin validate
  plugins/ontology` and `claude plugin validate plugins/kitchen` pass.
- The taster starts the server itself over stdio, in a folder holding its own small `ontology.yaml` (not the test
  fixture), and calls each tool:
  - a term by a code name;
  - `impact` on a two-step chain, checked against what it worked out by hand;
  - one SPARQL SELECT;
  - one refused query.
- The taster then breaks the name lookup (the smallest change), shows its test go red for the right reason, and
  restores it.

## Merge

Merge on `claude[bot]`'s approval and a passing CI `check`, as this repo's kitchen file says. Mike runs one kitchen
at a time, so no other order should be running. After the merge, the session switches the plugin on in cryptorich-web
by hand, and runs the with-and-without test from the plan.

## How it ended (2026-12-17)

One ticket, merged as PR #56. The checker passed; there were no failed checks and no review rounds. There were 2 cook rounds,
because the chef, reading the script before the tasting, found and reproduced a bug: `ontology_impact` refused a term's
own id when another term had that id as a name. The chef ran from 02:13Z to 03:05Z. Afterwards the session installed
the plugin (switched off at user scope) and switched it on in cryptorich-web (PR #85). The with-and-without test
showed no measurable gain there: the generated glossary in CLAUDE.md already carries the certified words to every
session. Found, not fixed:
- the plugin's descriptions in `plugin.json` and `marketplace.json` don't mention the server;
- a SPARQL query has no time limit, and one lock covers each answer;
- `claude plugin list` reads `monkeystack` plugins from this folder, so a merge may be live at once, while the docs say
  plugins load from a cache.
