"""Tests for the ontology plugin's MCP server (onto_mcp.py): three read-only tools that answer from the repo's
ontology.yaml. Most call the tools as plain functions (the SDK's decorator returns each one unchanged), with
CLAUDE_PROJECT_DIR set as Claude Code sets it; one starts the server over stdio with the SDK's own client.

Run:  python -m pytest -q -p no:cacheprovider plugins/ontology/tests
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest
from mcp import Client, StdioServerParameters
from mcp.types import TextContent

from ontology_testkit import SCRIPTS, edit, main, module

onto_mcp = module("onto_mcp")

SPEC = "https://example.org/coin-shop/spec"
ROBIN = "certified by Robin on 2026-12-15"
STOP = "ontology.yaml has to be fixed first"
NO_TERM = "Sources: ontology.yaml as a whole; the answer names no term."


@pytest.fixture
def repo(site: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The made-up site as the repo the server answers for, named by CLAUDE_PROJECT_DIR as Claude Code names it."""
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(site))
    return site


def term(name: str) -> list[str]:
    return str(onto_mcp.ontology_term(name)).splitlines()


def impact(name: str) -> list[str]:
    return str(onto_mcp.ontology_impact(name)).splitlines()


def sparql(query: str) -> list[str]:
    return str(onto_mcp.ontology_sparql(query)).splitlines()


def fails_of_check(capsys: pytest.CaptureFixture[str], root: Path) -> list[str]:
    """The FAIL lines `ontology.py check` prints for the repo."""
    code, out, _ = main(capsys, "check", "--root", str(root))
    assert code == 1
    return [line for line in out.splitlines() if line.startswith("FAIL")]


def test_term_answers_with_everything_the_term_has(repo: Path) -> None:
    assert term("wallet") == [
        f"wallet (feature): {ROBIN}",
        "meaning: Where a member keeps their coins.",
        "names: wallet, purse",
        "example: Open your wallet to see the balance.",
        "rules:", "- A wallet belongs to one account.",
        "lives in:", "- pages: /wallet, /wallet/[id]", "- files: src/lib/wallet.ts", "- graphql: WalletQuery",
        "links:", "- depends-on account", "- uses price-feed",
        "",
        "Sources:",
        f"- wallet: {SPEC}; {ROBIN}",
        f"- account: {SPEC}; {ROBIN}",
        "- price-feed: the pricing notes, 2026-12; draft, not certified"]


def test_term_leaves_out_what_the_term_does_not_have(repo: Path) -> None:
    assert term("payment") == ["payment (feature): draft, not certified",
                               "meaning: One transfer of money for an order.",
                               "links:", "- depends-on checkout",
                               "", "Sources:",
                               f"- payment: {SPEC}; draft, not certified",
                               f"- checkout: {SPEC}; draft, not certified"]


def test_impact_answers_a_known_term(repo: Path) -> None:
    assert impact("wallet") == ["impact of wallet",
                                "depends on it, directly or through a chain: checkout, payment",
                                "used by: dashboard",
                                "", "Sources:",
                                f"- wallet: {SPEC}; {ROBIN}",
                                f"- checkout: {SPEC}; draft, not certified",
                                f"- payment: {SPEC}; draft, not certified",
                                f"- dashboard: {SPEC}; draft, not certified"]


def test_sparql_answers_with_the_terms_of_the_result_and_of_the_query(repo: Path) -> None:
    assert sparql("SELECT ?t WHERE { ?t :depends-on :account } ORDER BY ?t") == [
        "?t", ":checkout", ":payment", ":wallet", "(3 rows)",
        "", "Sources:",
        f"- account: {SPEC}; {ROBIN}",
        f"- wallet: {SPEC}; {ROBIN}",
        f"- checkout: {SPEC}; draft, not certified",
        f"- payment: {SPEC}; draft, not certified"]


def test_a_fact_the_query_names_is_sourced_though_the_result_names_no_term(repo: Path) -> None:
    assert sparql("SELECT ?m WHERE { :wallet rdfs:comment ?m }") == [
        "?m", "Where a member keeps their coins.", "(1 row)", "", "Sources:", f"- wallet: {SPEC}; {ROBIN}"]


@pytest.mark.parametrize("query", ["SELECT (COUNT(?t) AS ?n) WHERE { ?t a onto:Term }",
                                   "SELECT ?t WHERE { ?t rdfs:label \"wallet\" FILTER (isLiteral(?t)) }"])
def test_sparql_with_no_term_says_the_facts_come_from_the_whole_file(repo: Path, query: str) -> None:
    lines = sparql(query)
    assert lines[-2:] == ["", NO_TERM]


def test_every_tool_ends_with_the_sources(repo: Path) -> None:
    answers = {"term": term("checkout"), "impact": impact("checkout"),
               "sparql": sparql("ASK { :checkout :depends-on :account }")}
    for tool, lines in answers.items():
        assert "Sources:" in lines, tool
        sources = lines[lines.index("Sources:") + 1:]
        assert f"- checkout: {SPEC}; draft, not certified" in sources, tool
        assert all(line.startswith("- ") and ": " in line for line in sources), tool


@pytest.mark.parametrize("name", ["PURSE", "  Purse ", "purse", "WALLET", " Wallet"])
def test_a_term_is_found_by_any_of_its_names_in_any_letter_case(repo: Path, name: str) -> None:
    assert term(name) == term("wallet")


def test_impact_by_a_name_says_whose_name_it_is(repo: Path) -> None:
    assert impact("Purse")[:4] == ["'Purse' is a name of wallet.", *impact("wallet")[:3]]


def test_a_draft_says_so_in_the_first_line(repo: Path) -> None:
    assert term("checkout")[0] == "checkout (feature): draft, not certified"
    assert term("account")[0] == f"account (feature): {ROBIN}"


def test_a_retired_term_gives_its_end_date_in_the_first_line(repo: Path) -> None:
    assert term("old-cart")[0] == ("old-cart (feature): retired on 2026-12-01, no longer in use; certified by Robin on "
                                   "2026-11-01")


def test_two_terms_with_one_name_are_both_shown(repo: Path) -> None:
    edit(repo, "    meaning: The latest price of each coin.\n",
         "    meaning: The latest price of each coin.\n    names: [price-feed, purse]\n")
    lines = term("purse")
    assert lines[0] == "'purse' names 2 terms: wallet, price-feed. Each is below."
    assert f"wallet (feature): {ROBIN}" in lines
    assert "price-feed (data): draft, not certified" in lines
    assert impact("purse") == ["'purse' names more than one term: wallet, price-feed. Ask again with one of these ids.",
                               "", "Sources:", f"- wallet: {SPEC}; {ROBIN}",
                               "- price-feed: the pricing notes, 2026-12; draft, not certified"]


def test_two_terms_with_one_name_are_laid_out_one_after_the_other(repo: Path) -> None:
    wallet = term("wallet")
    edit(repo, "    meaning: The latest price of each coin.\n",
         "    meaning: The latest price of each coin.\n    names: [price-feed, purse]\n")
    assert term(" purse ") == [
        "'purse' names 2 terms: wallet, price-feed. Each is below.",
        "", *wallet[:wallet.index("")],
        "", "price-feed (data): draft, not certified", "meaning: The latest price of each coin.",
        "names: price-feed, purse", "lives in:", "- files: src/lib/prices.ts", "- graphql: PricesQuery",
        "", "Sources:", f"- wallet: {SPEC}; {ROBIN}", f"- account: {SPEC}; {ROBIN}",
        "- price-feed: the pricing notes, 2026-12; draft, not certified"]


@pytest.mark.parametrize("asked", ["wallet", " wallet ", "Wallet", "WALLET"])
def test_impact_answers_an_id_that_another_term_has_as_a_name(repo: Path, capsys: pytest.CaptureFixture[str],
                                                               asked: str) -> None:
    edit(repo, "    meaning: The member's first page after sign-in.\n",
         "    meaning: The member's first page after sign-in.\n    names: [Wallet]\n")
    code, out, err = main(capsys, "impact", "wallet", "--root", str(repo))
    assert (code, err) == (0, "")
    assert impact(asked) == [*out.splitlines(), f"'{asked.strip()}' is also a name of dashboard.",
                             "", "Sources:",
                             f"- wallet: {SPEC}; {ROBIN}",
                             f"- checkout: {SPEC}; draft, not certified",
                             f"- payment: {SPEC}; draft, not certified",
                             f"- dashboard: {SPEC}; draft, not certified"]


def test_impact_takes_an_id_in_any_letter_case_before_a_name(repo: Path) -> None:
    """payment has no names, so only dashboard has "Payment" as a name: the id still wins."""
    edit(repo, "    meaning: The member's first page after sign-in.\n",
         "    meaning: The member's first page after sign-in.\n    names: [Payment]\n")
    for asked in ("payment", "PAYMENT"):
        assert impact(asked)[:4] == ["impact of payment", "depends on it, directly or through a chain: (none)",
                                     "used by: (none)", f"'{asked}' is also a name of dashboard."]


def test_ids_that_differ_only_in_letter_case_are_each_answered(repo: Path) -> None:
    edit(repo, "  - id: old-cart\n", "  - id: Wallet\n    kind: data\n    meaning: A coin's address on its chain.\n"
         "    names: [wallet]\n    source: the chain notes\n\n  - id: old-cart\n")
    assert impact("WALLET") == ["'WALLET' names more than one term: wallet, Wallet. Ask again with one of these ids.",
                                "", "Sources:", f"- wallet: {SPEC}; {ROBIN}",
                                "- Wallet: the chain notes; draft, not certified"]
    assert impact("wallet")[:4] == ["impact of wallet", "depends on it, directly or through a chain: checkout, payment",
                                    "used by: dashboard", "'wallet' is also a name of Wallet."]
    assert impact("Wallet")[:4] == ["impact of Wallet", "depends on it, directly or through a chain: (none)",
                                    "used by: (none)", "'Wallet' is also a name of wallet."]


def test_an_unknown_name_gets_close_ids_and_names(repo: Path) -> None:
    assert term("walet")[:2] == ["'walet' is not in the ontology: no term has that id or name. The closest:",
                                 "- wallet"]
    assert term("purs")[:2] == ["'purs' is not in the ontology: no term has that id or name. The closest:",
                                "- purse (a name of wallet)"]
    assert term("purs")[-2:] == ["Sources:", f"- wallet: {SPEC}; {ROBIN}"]
    assert impact("chekout")[:2] == ["'chekout' is not in the ontology: no term has that id or name. The closest:",
                                     "- checkout"]


def test_at_most_three_suggestions(repo: Path) -> None:
    edit(repo, "    meaning: The latest price of each coin.\n",
         "    meaning: The latest price of each coin.\n    names: [prices, pricing, price list]\n")
    lines = term("price")
    suggested = lines[1:lines.index("")]
    assert len(suggested) == 3
    assert all(line.startswith("- ") for line in suggested)
    assert "- prices (a name of price-feed)" in suggested


def test_an_unknown_name_with_nothing_close(repo: Path) -> None:
    assert term("zzzz") == ["'zzzz' is not in the ontology: no term has that id or name, nor one close to it."]


def test_a_near_miss_of_an_id_that_is_also_a_name_is_suggested_once(repo: Path) -> None:
    """Asked in capitals and with outer spaces: the answer drops the spaces and still finds the id."""
    assert term("          WALET ") == [
        "'WALET' is not in the ontology: no term has that id or name. The closest:", "- wallet",
        "", "Sources:", f"- wallet: {SPEC}; {ROBIN}"]


def test_an_id_and_a_name_in_capitals_are_found_and_shown_as_the_file_writes_them(repo: Path) -> None:
    edit(repo, "  - id: payment\n", "  - id: VAT\n    names: [GST RATE, Gst rate]\n")
    assert term("vat")[0] == "VAT (feature): draft, not certified"
    assert term("vatt")[1:3] == ["- VAT", ""]
    assert term("gst ratee")[1:3] == ["- GST RATE (a name of VAT)", ""]


def test_a_near_miss_of_an_id_with_capitals_has_that_term_s_own_source(repo: Path) -> None:
    edit(repo, "  - id: old-cart\n", "  - id: Member\n    kind: data\n    meaning: One person who signed up.\n"
         "    source: the members' guide\n\n  - id: old-cart\n")
    assert term("Membr") == [
        "'Membr' is not in the ontology: no term has that id or name. The closest:", "- Member",
        "", "Sources:", "- Member: the members' guide; draft, not certified"]


def test_a_near_miss_of_two_ids_that_differ_only_in_letter_case_gives_both(repo: Path) -> None:
    edit(repo, "  - id: old-cart\n", "  - id: member\n    kind: data\n    meaning: One person who signed up.\n"
         "    source: the members' guide\n\n  - id: Member\n    kind: feature\n    meaning: The page about one person.\n"
         "    source: the page notes\n\n  - id: old-cart\n")
    both = ["'membr' is not in the ontology: no term has that id or name. The closest:", "- member", "- Member",
            "", "Sources:", "- member: the members' guide; draft, not certified",
            "- Member: the page notes; draft, not certified"]
    assert term("membr") == both
    assert impact("membr") == both


def test_two_ids_that_differ_only_in_letter_case_count_as_one_of_the_three_suggestions(repo: Path) -> None:
    """At most three words are suggested, and `member` and `Member` are one word: four lines here is right."""
    edit(repo, "  - id: old-cart\n", "  - id: member\n    kind: data\n    meaning: One person who signed up.\n"
         "    names: [members, membrane]\n    source: the members' guide\n\n  - id: Member\n    kind: feature\n"
         "    meaning: The page about one person.\n    source: the page notes\n\n  - id: old-cart\n")
    lines = term("membr")
    assert lines[1:lines.index("")] == ["- member", "- Member", "- members (a name of member)",
                                        "- membrane (a name of member)"]


def test_a_close_name_that_two_terms_have_gives_both(repo: Path) -> None:
    edit(repo, "    meaning: The latest price of each coin.\n",
         "    meaning: The latest price of each coin.\n    names: [purse]\n")
    assert term("purs")[1:] == ["- purse (a name of wallet, price-feed)",
                                "", "Sources:", f"- wallet: {SPEC}; {ROBIN}",
                                "- price-feed: the pricing notes, 2026-12; draft, not certified"]


def test_impact_holds_the_lines_of_the_command(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for name in ("wallet", "account", "price-feed"):
        code, out, err = main(capsys, "impact", name, "--root", str(repo))
        assert (code, err) == (0, "")
        assert impact(name)[:3] == out.splitlines()


def test_impact_without_the_transitive_mark_says_so(repo: Path) -> None:
    edit(repo, "    transitive: true\n", "")
    assert impact("wallet") == ["impact needs both relations: the file's relations have depends-on without "
                                "transitive: true; give it that mark"]


@pytest.mark.parametrize("query", ["SELECT * WHERE { SERVICE <http://127.0.0.1:9/sparql> { ?s ?p ?o } }",
                                   "SELECT * FROM <http://127.0.0.1:9/g.ttl> WHERE { ?s ?p ?o }"])
def test_sparql_refuses_the_network_and_says_why(repo: Path, query: str) -> None:
    lines = sparql(query)
    assert len(lines) == 1
    assert lines[0].endswith("which would fetch from the network; query only the repo's own graph")


@pytest.mark.parametrize(("query", "kind"), [
    ('INSERT DATA { :wallet rdfs:comment "gone" }', "INSERT DATA"),
    ("DELETE WHERE { :wallet ?p ?o }", "DELETE WHERE"),
    ("DELETE { :wallet ?p ?o } WHERE { :wallet ?p ?o }", "DELETE"),
    ("INSERT { ?t :uses :wallet } WHERE { ?t a onto:Term }", "INSERT"),
    ("LOAD <http://127.0.0.1:9/g.ttl>", "LOAD"),
    ("CLEAR ALL ; DROP DEFAULT", "CLEAR, DROP"),
])
def test_sparql_refuses_an_update_and_says_why(repo: Path, query: str, kind: str) -> None:
    assert sparql(query) == [f"The query is a SPARQL update ({kind}), and this tool only reads: ask with SELECT, ASK, "
                             "CONSTRUCT or DESCRIBE."]
    assert term("wallet")[1] == "meaning: Where a member keeps their coins."


@pytest.mark.parametrize("query", ["", "   ", "PREFIX x: <http://example.org/x#>", "SELEC ?t WHERE { }"])
def test_empty_text_and_a_lone_prefix_are_not_called_updates(repo: Path, query: str) -> None:
    lines = sparql(query)
    assert len(lines) == 1
    assert lines[0].startswith("the query is not valid SPARQL: ")


def test_no_ontology_yaml_is_said_plainly_by_every_tool(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    plain = [f"This repo has no ontology: no ontology.yaml in {tmp_path.resolve()}."]
    assert term("wallet") == impact("wallet") == sparql("ASK { ?s ?p ?o }") == plain


def test_a_file_that_does_not_load_stops_every_tool(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    edit(repo, "  - id: payment\n", "  - id: payment\n    colour: red\n")
    fails = fails_of_check(capsys, repo)
    assert fails == ["FAIL  ontology.yaml: terms item 5: unknown field 'colour' (known: id, kind, meaning, names, "
                     "example, rules, lives_in, links, source, certified, retired)"]
    for lines in (term("wallet"), impact("wallet"), sparql("ASK { ?s ?p ?o }")):
        assert lines[0].startswith(STOP)
        assert lines[1:] == fails


def test_a_file_that_fails_shacl_stops_every_tool(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    edit(repo, "    meaning: Where a member keeps their coins.\n", "")
    edit(repo, "    source: the pricing notes, 2026-12\n", "")
    fails = fails_of_check(capsys, repo)
    assert fails == ["FAIL  term 'price-feed' has no source: say where its meaning comes from, under source",
                     "FAIL  term 'wallet' has no meaning: give it one under meaning"]
    for lines in (term("account"), impact("account"), sparql("ASK { ?s ?p ?o }")):
        assert lines[0].startswith(STOP)
        assert lines[1:] == fails


def test_a_warning_a_missing_file_and_an_unknown_page_do_not_stop_an_answer(repo: Path,
                                                                            capsys: pytest.CaptureFixture[str]) -> None:
    edit(repo, "      - related-to: account\n", "      - related-to: old-cart\n")
    edit(repo, "      files: [src/lib/wallet.ts]\n", "      files: [src/lib/purse.ts]\n")
    edit(repo, "      pages: [/login]\n", "      pages: [/sign-in]\n")
    code, out, _ = main(capsys, "check", "--root", str(repo))
    assert code == 1 and "WARN  " in out and out.count("FAIL  ") == 2
    assert term("wallet")[0] == f"wallet (feature): {ROBIN}"
    assert "- files: src/lib/purse.ts" in term("wallet")


def test_an_edited_file_is_read_again_without_a_restart(repo: Path) -> None:
    path = repo / "ontology.yaml"
    assert term("wallet")[1] == "meaning: Where a member keeps their coins."
    before = path.stat().st_mtime_ns
    edit(repo, "Where a member keeps their coins.", "Where a member keeps coins and tokens.")
    os.utime(path, ns=(before + 2_000_000_000, before + 2_000_000_000))
    assert term("wallet")[1] == "meaning: Where a member keeps coins and tokens."


def test_a_file_that_goes_and_comes_back(repo: Path) -> None:
    path = repo / "ontology.yaml"
    assert term("wallet")[1] == "meaning: Where a member keeps their coins."
    path.rename(repo / "kept.yaml")
    assert term("wallet") == [f"This repo has no ontology: no ontology.yaml in {repo.resolve()}."]
    (repo / "kept.yaml").rename(path)
    assert term("wallet")[1] == "meaning: Where a member keeps their coins."


def test_a_session_in_a_subfolder_answers_from_the_nearest_folder_with_git(site: Path,
                                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(site / "src" / "lib"))
    assert term("wallet") == [f"This repo has no ontology: no ontology.yaml in {(site / 'src' / 'lib').resolve()}."]
    (site / ".git").mkdir()
    assert term("wallet")[0] == f"wallet (feature): {ROBIN}"


def test_a_worktree_s_git_file_marks_the_repo_too(site: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (site / ".git").write_text("gitdir: ../elsewhere/.git/worktrees/site\n", encoding="utf-8")
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(site / "src"))
    assert term("wallet")[0] == f"wallet (feature): {ROBIN}"


def test_without_claude_project_dir_the_current_folder_is_the_start(site: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    monkeypatch.chdir(site)
    assert term("wallet")[0] == f"wallet (feature): {ROBIN}"


async def over_stdio(root: Path) -> tuple[list[str], list[bool | None], str]:
    """Start onto_mcp.py as Claude Code does, list its tools and call one: (names, read-only hints, the answer)."""
    params = StdioServerParameters(command=sys.executable, args=[str(SCRIPTS / "onto_mcp.py")],
                                   env={"CLAUDE_PROJECT_DIR": str(root)}, cwd=str(root))
    async with Client(params, read_timeout_seconds=60) as client:
        listed = (await client.list_tools()).tools
        called = await client.call_tool("ontology_term", {"name": "Purse"})
    assert not called.is_error
    assert called.structured_content is None
    texts = [block.text for block in called.content if isinstance(block, TextContent)]
    assert len(texts) == len(called.content) == 1
    hints = [tool.annotations.read_only_hint if tool.annotations else None for tool in listed]
    return [tool.name for tool in listed], hints, texts[0]


def test_the_server_over_stdio_lists_three_tools_and_answers(site: Path) -> None:
    names, hints, text = asyncio.run(over_stdio(site))
    assert sorted(names) == ["ontology_impact", "ontology_sparql", "ontology_term"]
    assert hints == [True, True, True]
    assert text.splitlines()[:2] == [f"wallet (feature): {ROBIN}", "meaning: Where a member keeps their coins."]
