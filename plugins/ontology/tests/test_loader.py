"""Tests for reading ontology.yaml (onto_yaml.py, onto_load.py): YAML 1.1's traps, duplicate keys, YAML tags, anchors
and aliases refused, one id for one thing, and a broken file shape reported in plain sentences, while what SHACL checks
gets through to it.

Run:  python -m pytest -q -p no:cacheprovider plugins/ontology/tests
"""
from __future__ import annotations

import datetime
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from ontology_testkit import SCRIPTS, module

loader = module("onto_load")
graphs = module("onto_graph")
OntologyError = module("onto_yaml").OntologyError

MINIMAL = """\
base: https://example.org/shop/ontology#
kinds:
  feature: {}
relations:
  depends-on: {transitive: true}
  uses: {inverse: used-by}
terms:
  - id: wallet
    kind: feature
    meaning: Where a member keeps their coins.
    source: the shop's notes
"""


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "ontology.yaml"
    path.write_text(textwrap.dedent(text), encoding="utf-8")
    return path


def problems(tmp_path: Path, text: str) -> list[str]:
    with pytest.raises(OntologyError) as caught:
        loader.load(write(tmp_path, text), graphs.RESERVED)
    return list(caught.value.problems)


def test_the_key_on_stays_a_key(tmp_path: Path) -> None:
    """YAML 1.1 reads `on` as True: {by: Robin, on: ...} would lose its date."""
    onto = loader.load(write(tmp_path, MINIMAL + "    certified: {by: Robin, on: 2026-12-15}\n"))
    term = onto.terms[0]
    assert (term.certified_by, term.certified_on) == ("Robin", datetime.date(2026, 12, 15))


def test_yaml_1_1_words_and_numbers_stay_text(tmp_path: Path) -> None:
    onto = loader.load(write(tmp_path, MINIMAL + "    names: [yes, No, on, OFF, y, 12:30, 0x1F, 1e3, 007]\n"))
    assert onto.terms[0].names == ["yes", "No", "on", "OFF", "y", "12:30", "0x1F", "1e3", "007"]


def test_true_and_false_are_the_only_booleans(tmp_path: Path) -> None:
    onto = loader.load(write(tmp_path, MINIMAL.replace("{transitive: true}", "{transitive: True, symmetric: FALSE}")))
    relation = onto.relations[0]
    assert (relation.transitive, relation.symmetric) == (True, False)
    assert problems(tmp_path, MINIMAL.replace("{transitive: true}", "{transitive: yes}")) == [
        "ontology.yaml: relation 'depends-on': transitive should be true or false, not 'yes'"]


def test_a_key_given_twice_is_reported_with_its_lines(tmp_path: Path) -> None:
    text = MINIMAL + "    meaning: A second meaning.\n"
    assert problems(tmp_path, text) == [
        "ontology.yaml: line 12: the key 'meaning' is given twice in one mapping (first on line 10); YAML would keep "
        "only the last"]


def test_a_key_given_twice_deep_in_the_kinds_is_reported(tmp_path: Path) -> None:
    text = MINIMAL.replace("  feature: {}\n", "  feature: {}\n  feature:\n    meaning: Again.\n")
    assert problems(tmp_path, text) == [
        "ontology.yaml: line 4: the key 'feature' is given twice in one mapping (first on line 3); YAML would keep "
        "only the last"]


@pytest.mark.parametrize(("change", "problem"), [
    ("  - id: wallet\n    kind: feature\n    meaning: Again.\n    source: notes\n",
     "the term id 'wallet' is defined twice"),
    ("  - id: feature\n    kind: feature\n    meaning: A kind and a term.\n    source: notes\n",
     "the id 'feature' is used for a kind and a term: one id names one thing"),
    ("  - id: uses\n    kind: feature\n    meaning: A relation and a term.\n    source: notes\n",
     "the id 'uses' is used for a relation and a term: one id names one thing"),
    ("  - id: used-by\n    kind: feature\n    meaning: An inverse and a term.\n    source: notes\n",
     "the id 'used-by' is used for a relation and a term: one id names one thing"),
])
def test_one_id_names_one_thing(tmp_path: Path, change: str, problem: str) -> None:
    assert problems(tmp_path, MINIMAL + change) == [f"ontology.yaml: {problem}"]


def test_a_kind_and_a_relation_may_not_share_an_id(tmp_path: Path) -> None:
    text = MINIMAL.replace("  uses: {inverse: used-by}\n", "  uses: {inverse: used-by}\n  feature: {}\n")
    assert problems(tmp_path, text) == [
        "ontology.yaml: the id 'feature' is used for a kind and a relation: one id names one thing"]


def test_a_kind_may_sit_in_the_tree_once(tmp_path: Path) -> None:
    text = MINIMAL.replace("  feature: {}\n", "  thing:\n    kinds:\n      feature: {}\n  feature: {}\n")
    assert problems(tmp_path, text) == ["ontology.yaml: the kind id 'feature' is defined twice"]


@pytest.mark.parametrize("bad", ["my wallet", "wallet#2", "wallet/old", "-wallet", "wäl"])
def test_an_id_must_be_safe_in_an_iri(tmp_path: Path, bad: str) -> None:
    assert problems(tmp_path, MINIMAL.replace("id: wallet", f"id: '{bad}'")) == [
        f"ontology.yaml: terms item 1: id: '{bad}' is not a valid id (a letter or digit, then letters, digits, - and "
        "_; it becomes part of an IRI)"]


@pytest.mark.parametrize("value", ["2026-02-29", "2026-13-01", "2026-12-15 25:00:00", "2026-12-15T10:00:00+99:00",
                                   "0000-01-01"])
def test_a_date_that_does_not_exist_stays_text(tmp_path: Path, value: str) -> None:
    """PyYAML can't make a date of it (ValueError): the text goes on, and shapes.ttl calls it not a date."""
    onto = loader.load(write(tmp_path, MINIMAL + f"    retired: {value}\n    certified: {{by: Robin, on: {value}}}\n"))
    assert (onto.terms[0].retired, onto.terms[0].certified_on) == (value, value)


def refused(line: int, found: str, what: str) -> str:
    """The one sentence a YAML tag, anchor or alias gets, after the file's name."""
    return (f"ontology.yaml: line {line}: '{found}' is a YAML {what}, and ontology.yaml uses no tags, anchors or "
            "aliases; if it is meant as text, put the value in quotes")


@pytest.mark.parametrize(("text", "line", "found", "what"), [
    (MINIMAL + "    retired: !!timestamp 2026-12-15\n", 12, "!!timestamp", "tag"),
    (MINIMAL + "    retired: !!timestamp soon\n", 12, "!!timestamp", "tag"),
    (MINIMAL + "    example: !!str Open your wallet.\n", 12, "!!str", "tag"),
    (MINIMAL + "    example: !foo Open your wallet.\n", 12, "!foo", "tag"),
    (MINIMAL + "    example: !<tag:yaml.org,2002:str> Open your wallet.\n", 12, "!<tag:yaml.org,2002:str>", "tag"),
    (MINIMAL + "    example: ! Open your wallet.\n", 12, "!", "tag"),
    (MINIMAL + "    example: !!int abc\n", 12, "!!int", "tag"),
    (MINIMAL + "    example: !!float x\n", 12, "!!float", "tag"),
    (MINIMAL.replace("{transitive: true}", "{transitive: !!bool maybe}"), 5, "!!bool", "tag"),
    (MINIMAL + "    example: &ex Open your wallet.\n", 12, "&ex", "anchor"),
    (MINIMAL + "    example: *new\n", 12, "*new", "alias"),
    (MINIMAL + "    names: [wallet]\n    rules: [Only the first is named.]\n    example: *ex\n    retired: !!str x\n",
     14, "*ex", "alias"),
    (MINIMAL.replace("  feature: {}\n", "  feature: &f\n    kinds: {again: *f}\n"), 3, "&f", "anchor"),
])
def test_a_yaml_tag_anchor_or_alias_is_refused_with_its_line(tmp_path: Path, text: str, line: int, found: str,
                                                             what: str) -> None:
    """No field needs one: the first is refused before any value is built, so a tag can't slip a value past its type
    and an alias can't make the content hold itself."""
    assert problems(tmp_path, text) == [refused(line, found, what)]


def laughs(levels: int, width: int) -> str:
    """'Billion laughs' in the kinds: each kind holds `width` copies of the one before it, through aliases."""
    nested = ["  l0: &l0 {}"]
    for n in range(1, levels + 1):
        copies = ", ".join(f"k{i}: *l{n - 1}" for i in range(width))
        nested.append(f"  l{n}: &l{n} {{kinds: {{{copies}}}}}")
    return MINIMAL.replace("  feature: {}\n", "  feature: {}\n" + "\n".join(nested) + "\n")


LOAD_IN_A_CHILD = """\
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import onto_load
try:
    onto_load.load(Path(sys.argv[2]))
except onto_load.OntologyError as e:
    print("\\n".join(e.problems))
"""


def test_nested_aliases_are_refused_quickly(tmp_path: Path) -> None:
    """9 levels of 9 copies: followed, the aliases make 9**9 kinds, and reading them would never end. In a child
    process with a short timeout, so a hang fails this test instead of hanging the suite."""
    path = write(tmp_path, laughs(9, 9))
    done = subprocess.run([sys.executable, "-c", LOAD_IN_A_CHILD, str(SCRIPTS), str(path)], capture_output=True,
                          encoding="utf-8", timeout=10)
    assert (done.returncode, done.stdout, done.stderr) == (0, refused(4, "&l0", "anchor") + "\n", "")


def test_text_that_only_looks_like_a_tag_anchor_or_alias_stays_text(tmp_path: Path) -> None:
    """Quoted, inside a line, or in a block text, !, & and * are plain characters: the refusal reads YAML's own
    tokens, not the text."""
    onto = loader.load(write(tmp_path, MINIMAL + "    names: [\"!foo\", '&x', \"*x\", R&D]\n"
                                                 "    rules:\n      - R&D * 2 !ok\n"
                                                 "    example: |\n      *new in 2026\n      &more\n      !important\n"))
    term = onto.terms[0]
    assert (term.names, term.rules, term.example) == (["!foo", "&x", "*x", "R&D"], ["R&D * 2 !ok"],
                                                      "*new in 2026\n&more\n!important")


def test_what_shacl_checks_gets_through_the_loader(tmp_path: Path) -> None:
    """No kind, meaning or source, a link with no target, a certification with no date: SHACL reports them."""
    onto = loader.load(write(tmp_path, MINIMAL.replace(
        "    kind: feature\n    meaning: Where a member keeps their coins.\n    source: the shop's notes\n",
        "    links:\n      - depends-on:\n    certified: {by: Robin}\n")))
    term = onto.terms[0]
    assert (term.kind, term.meaning, term.source, term.certified_on) == (None, None, None, None)
    assert [(link.relation, link.target) for link in term.links] == [("depends-on", None)]


@pytest.mark.parametrize(("text", "problem"), [
    ("- just a list\n", "the file should be a mapping with base, kinds, relations and terms"),
    (MINIMAL.replace("  - id: wallet\n    kind: feature", "  - kind: feature"), "terms item 1 has no id"),
    (MINIMAL + "    meanng: typo\n", "terms item 1: unknown field 'meanng' (known: id, kind, meaning, names, example, "
                                     "rules, lives_in, links, source, certified, retired)"),
    (MINIMAL + "    names: wallet\n", "term 'wallet': names should be a list"),
    (MINIMAL + "    example: [one, two]\n", "term 'wallet': example should be text, not a list"),
    (MINIMAL + "    example: 2026-12-15\n", "term 'wallet': example should be text, not the date 2026-12-15"),
    (MINIMAL + "    links:\n      - {depends-on: a, uses: b}\n",
     "term 'wallet': links item 1 should be one relation and one term id, as `- depends-on: wallet`"),
    (MINIMAL + "    links:\n      - depends-on: [a, b]\n",
     "term 'wallet': links item 1: the target of depends-on should be text, not a list"),
    (MINIMAL + "    certified: Robin\n", "term 'wallet': certified should be a mapping (key: value lines)"),
    (MINIMAL + "    certified: {}\n", "term 'wallet': certified is empty; give by and on, or leave it out for a draft"),
    (MINIMAL + "    certified: {by: Robin, date: 2026-12-15}\n",
     "term 'wallet': certified: unknown field 'date' (known: by, on)"),
    (MINIMAL + "    lives_in: {routes: [/]}\n", "term 'wallet': lives_in: unknown field 'routes' (known: pages, files, "
                                                "graphql)"),
    (MINIMAL + "  - just text\n", "terms item 2 should be a mapping with an id, a kind, a meaning and the rest"),
    (MINIMAL.replace("base: https://example.org/shop/ontology#\n", ""),
     "base is missing: the IRI every id is built on, ending in # or /"),
    (MINIMAL.replace("ontology#", "ontology"),
     "base 'https://example.org/shop/ontology' should be an absolute IRI with no spaces, ending in # or /"),
    (MINIMAL.replace("https://example.org/shop/ontology#", "http://www.w3.org/ns/prov#"),
     "base 'http://www.w3.org/ns/prov#' overlaps a namespace the plugin uses; give the repo's own"),
    (MINIMAL + "colour: blue\n", "the top level: unknown field 'colour' (known: base, kinds, relations, terms)"),
    ("terms: [\n", "not valid YAML: line 2: while parsing a flow node expected the node content, but found "
                   "'<stream end>'"),
    (MINIMAL.replace("coins.", "co\x01ins."), "not valid YAML: line 10: the character U+0001 is not allowed in YAML; "
                                             "delete it"),
    ("# a bell \x07\n" + MINIMAL, "not valid YAML: line 1: the character U+0007 is not allowed in YAML; delete it"),
    (MINIMAL.replace("source: the shop's notes", 'source: "\\ud83d\\ude00"'),   # quote() can't encode it
     "not valid YAML: line 11: U+D83D is half of a UTF-16 pair, not a character: write the character itself"),
    (MINIMAL + "    example: " + "[" * 1000 + "]" * 1000 + "\n", "not valid YAML: nested too deeply to read"),
    (MINIMAL + "    example: *bold* words\n", "not valid YAML: line 12: while scanning an alias expected alphabetic or "
                                              "numeric character, but found '*'"),
])
def test_a_broken_file_shape_is_one_plain_sentence(tmp_path: Path, text: str, problem: str) -> None:
    assert problems(tmp_path, text) == [f"ontology.yaml: {problem}"]


def test_a_file_that_is_not_utf8(tmp_path: Path) -> None:
    path = tmp_path / "ontology.yaml"
    text = MINIMAL.replace("coins", "co\xefns")
    path.write_bytes(text.encode("cp1252"))   # one byte a letter, so the byte is the letter's place
    with pytest.raises(OntologyError) as caught:
        loader.load(path)
    assert caught.value.problems == [f"ontology.yaml: not UTF-8 text (byte {text.index(chr(0xef))})"]
