"""Tests for the plugin's README.md: its full example of ontology.yaml is one ```yaml block that uses every field the
file has and passes the SHACL and relation checks. Not the file and page checks: the files it names don't exist here.

Run:  python -m pytest -q -p no:cacheprovider plugins/ontology/tests
"""
from __future__ import annotations

import re
from pathlib import Path

from ontology_testkit import PLUGIN, module

checks = module("onto_check")
graphs = module("onto_graph")
loader = module("onto_load")
yamls = module("onto_yaml")

README = PLUGIN / "README.md"
YAML_BLOCK = re.compile(r"^```yaml\n(.*?)^```$", re.MULTILINE | re.DOTALL)


def example(tmp_path: Path) -> Path:
    """The README's one ```yaml block, written as ontology.yaml in the test's temp folder."""
    blocks = YAML_BLOCK.findall(README.read_text(encoding="utf-8"))
    assert len(blocks) == 1, f"README.md should hold one ```yaml block, the full example; it holds {len(blocks)}"
    path = tmp_path / "ontology.yaml"
    path.write_text(blocks[0], encoding="utf-8")
    return path


def test_the_full_example_passes_the_checks(tmp_path: Path) -> None:
    onto, graph = graphs.load_graph(example(tmp_path))
    assert checks.shacl_findings(graph, onto.base) + checks.relation_findings(graph, onto.base) == []


def keys(value: object) -> set[str]:
    return {str(key) for key in value} if isinstance(value, dict) else set()


def test_the_full_example_shows_every_field(tmp_path: Path) -> None:
    data = yamls.read_yaml(example(tmp_path))
    assert isinstance(data, dict)
    kinds, relations, terms = data.get("kinds"), data.get("relations"), data.get("terms")
    assert isinstance(kinds, dict) and isinstance(relations, dict) and isinstance(terms, list)
    used = {
        "top": keys(data),
        "kind": set[str]().union(*(keys(body) for body in kinds.values())),
        "relation": set[str]().union(*(keys(body) for body in relations.values())),
        "term": set[str]().union(*(keys(term) for term in terms)),
        "lives_in": set[str]().union(*(keys(term.get("lives_in")) for term in terms if isinstance(term, dict))),
        "certified": set[str]().union(*(keys(term.get("certified")) for term in terms if isinstance(term, dict))),
    }
    assert used == {"top": set(loader.TOP_FIELDS), "kind": set(loader.KIND_FIELDS),
                    "relation": set(loader.RELATION_FIELDS), "term": set(loader.TERM_FIELDS),
                    "lives_in": set(loader.PLACE_FIELDS), "certified": set(loader.CERTIFIED_FIELDS)}

