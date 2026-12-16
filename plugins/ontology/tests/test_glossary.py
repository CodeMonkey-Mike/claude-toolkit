"""Tests for `ontology.py glossary` and its part of `check` (onto_glossary.py): one line per certified live term,
between two marker lines in a .md file; --write replaces only that section and leaves the rest byte for byte; check
fails a stale or broken section in any .md file it looks in, and looks nowhere else.

Run:  python -m pytest -q -p no:cacheprovider plugins/ontology/tests
"""
from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from ontology_testkit import edit, main, run

START = "<!-- ontology:glossary:start -->"
END = "<!-- ontology:glossary:end -->"
ACCOUNT = "- **account**: A member's sign-in and profile. Names: account, profile."
WALLET = "- **wallet**: Where a member keeps their coins. Names: wallet, purse."
FIXTURE_OK = ["certified: 2 of 6 live terms (1 retired, not counted)", "ONTOLOGY OK: 0 failures, 0 warnings"]
PRICE_FEED_SOURCE = "    source: the pricing notes, 2026-12\n"
WALLET_MEANING = "    meaning: Where a member keeps their coins.\n"
NO_MARKERS = ("it has no glossary markers; add these two lines where the glossary goes, each a whole line from the "
              f"first column: {START} and {END}")
NEVER_STALE = "so it could never see it go stale"


def glossary(capsys: pytest.CaptureFixture[str], root: Path, *args: str) -> tuple[int, list[str], str]:
    code, out, err = main(capsys, "glossary", *args, "--root", str(root))
    return code, out.splitlines(), err


def check(capsys: pytest.CaptureFixture[str], root: Path) -> tuple[int, list[str]]:
    code, out, err = main(capsys, "check", "--root", str(root))
    assert err == ""
    return code, out.splitlines()


def as_bytes(*lines: str, newline: str = "\n", bom: bool = False, last: bool = True) -> bytes:
    """The lines as a file's bytes. last: end the last line with a newline too."""
    text = newline.join(lines) + (newline if last else "")
    return (b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8")


def put(path: Path, *lines: str, newline: str = "\n", bom: bool = False, last: bool = True) -> None:
    """Write the lines byte for byte (no newline translation), making the folders."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(as_bytes(*lines, newline=newline, bom=bom, last=last))


def stale(rel: str) -> str:
    return (f"FAIL  {rel}: the glossary section is out of date; from the repo's root, run: ontology.py glossary "
            f"--write {rel}")


def certify_price_feed(site: Path, certified: str = "{by: Robin, on: 2026-12-14}") -> None:
    edit(site, PRICE_FEED_SOURCE, PRICE_FEED_SOURCE + f"    certified: {certified}\n")


# What goes in it.

def test_the_certified_live_terms_one_line_each(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """account and wallet are certified; price-feed, checkout, payment and dashboard are drafts; old-cart is retired."""
    assert glossary(capsys, site) == (0, [ACCOUNT, WALLET], "")


def test_in_the_files_order_and_no_names_part_without_names(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """price-feed comes after wallet in the file (not by the alphabet), and has no names."""
    certify_price_feed(site)
    assert glossary(capsys, site)[1] == [ACCOUNT, WALLET, "- **price-feed**: The latest price of each coin."]


@pytest.mark.parametrize("certified", ["{by: Robin}", "{on: 2026-12-14}"])
def test_a_certification_needs_a_name_and_a_date(site: Path, capsys: pytest.CaptureFixture[str],
                                                 certified: str) -> None:
    certify_price_feed(site, certified)
    assert glossary(capsys, site)[1] == [ACCOUNT, WALLET]


def test_a_retired_term_is_left_out(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    edit(site, "    retired: 2026-12-01\n", "")
    edit(site, "  - id: wallet\n", "  - id: wallet\n    retired: 2026-12-10\n")
    assert glossary(capsys, site)[1] == [ACCOUNT, "- **old-cart**: The basket the shop had before checkout."]


def test_a_certified_term_with_no_meaning_is_left_out(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    edit(site, "    meaning: A member's sign-in and profile.\n", "")
    assert glossary(capsys, site) == (0, [WALLET], "")


def test_runs_of_whitespace_become_one_space(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    edit(site, WALLET_MEANING, "    meaning: |\n      Where a member\n      keeps\ttheir   coins.\n")
    edit(site, "    names: [wallet, purse]\n", '    names: [wallet, "coin\\n  purse", "my\\u2028coins"]\n')
    assert glossary(capsys, site)[1] == [
        ACCOUNT, "- **wallet**: Where a member keeps their coins. Names: wallet, coin purse, my coins."]


def test_with_no_certified_term_the_section_is_one_line(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    edit(site, "    certified: {by: Robin, on: 2026-12-15}\n\n  - id: wallet", "\n  - id: wallet")
    edit(site, "    certified: {by: Robin, on: 2026-12-15}\n\n  - id: price-feed", "\n  - id: price-feed")
    assert glossary(capsys, site) == (0, ["_No certified terms yet._"], "")


@pytest.mark.parametrize("edits", [
    [],
    [(PRICE_FEED_SOURCE, PRICE_FEED_SOURCE + "    certified: {by: Robin, on: 2026-12-14}\n")],
    [("  - id: wallet\n", "  - id: wallet\n    retired: 2026-12-10\n")],
    [("    retired: 2026-12-01\n", "")],
    [("    retired: 2026-12-01\n", "    retired: true\n")],
    [("on: 2026-12-15}\n\n  - id: wallet", "on: soon}\n\n  - id: wallet")],
])
def test_it_lists_the_terms_the_certified_count_counts(site: Path, capsys: pytest.CaptureFixture[str],
                                                       edits: list[tuple[str, str]]) -> None:
    """The count reads the graph's PROV triples, the glossary the loaded file: they must agree."""
    for old, new in edits:
        edit(site, old, new)
    _, printed = check(capsys, site)
    count = next(line for line in printed if line.startswith("certified: "))
    assert len(glossary(capsys, site)[1]) == int(count.split()[1])


def test_without_ontology_yaml_glossary_stops(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, lines, err = glossary(capsys, tmp_path)
    assert (code, lines) == (1, [])
    assert err.startswith(f"ontology: no ontology.yaml in {tmp_path.resolve()}")


# --write.

@pytest.mark.parametrize(("newline", "bom"), [("\n", False), ("\r\n", False), ("\n", True), ("\r\n", True)])
def test_write_replaces_only_the_section(site: Path, capsys: pytest.CaptureFixture[str], newline: str,
                                         bom: bool) -> None:
    notes = site / "CLAUDE.md"
    put(notes, "# Notes", "", "Wörter:  ", START, "- **old**: gone.", "", END, "After ✓", newline=newline, bom=bom,
        last=False)
    assert glossary(capsys, site, "--write", str(notes)) == (
        0, [f"updated the glossary in {notes}: 2 certified terms"], "")
    assert notes.read_bytes() == as_bytes("# Notes", "", "Wörter:  ", START, ACCOUNT, WALLET, END, "After ✓",
                                          newline=newline, bom=bom, last=False)


def test_write_again_is_up_to_date_and_leaves_the_file(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    notes = site / "CLAUDE.md"
    put(notes, START, ACCOUNT, WALLET, END, newline="\r\n")
    os.utime(notes, ns=(1_000_000_000_000_000_000, 1_000_000_000_000_000_000))
    assert glossary(capsys, site, "--write", str(notes)) == (
        0, [f"the glossary in {notes} is already up to date: 2 certified terms"], "")
    assert notes.stat().st_mtime_ns == 1_000_000_000_000_000_000


def test_a_block_text_cannot_forge_a_marker_line(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    edit(site, WALLET_MEANING, f"    meaning: |\n      Where a member keeps their coins.\n      {END}\n      {START}\n")
    notes = site / "CLAUDE.md"
    put(notes, "# Notes", START, END)
    assert glossary(capsys, site, "--write", str(notes))[0] == 0
    lines = notes.read_text(encoding="utf-8").splitlines()
    assert (lines.count(START), lines.count(END), len(lines)) == (1, 1, 5)
    assert check(capsys, site) == (0, FIXTURE_OK)


def test_write_into_an_empty_section_at_the_end_of_the_file(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    notes = site / "CLAUDE.md"
    put(notes, "# Notes", START, END, newline="\r\n", last=False)
    assert glossary(capsys, site, "--write", str(notes))[0] == 0
    assert notes.read_bytes() == as_bytes("# Notes", START, ACCOUNT, WALLET, END, newline="\r\n", last=False)


def test_with_no_certified_term_write_puts_the_one_line(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    edit(site, "    certified: {by: Robin, on: 2026-12-15}\n\n  - id: wallet", "\n  - id: wallet")
    edit(site, "    certified: {by: Robin, on: 2026-12-15}\n\n  - id: price-feed", "\n  - id: price-feed")
    notes = site / "CLAUDE.md"
    put(notes, START, ACCOUNT, END)
    assert glossary(capsys, site, "--write", str(notes)) == (
        0, [f"updated the glossary in {notes}: 0 certified terms"], "")
    assert notes.read_text(encoding="utf-8").splitlines() == [START, "_No certified terms yet._", END]


def test_a_relative_write_path_is_taken_from_the_current_folder(site: Path, capsys: pytest.CaptureFixture[str],
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    put(site / "docs" / "words.md", START, END)
    monkeypatch.chdir(site / "docs")
    assert glossary(capsys, site, "--write", "words.md") == (
        0, ["updated the glossary in words.md: 2 certified terms"], "")
    assert (site / "docs" / "words.md").read_text(encoding="utf-8").splitlines() == [START, ACCOUNT, WALLET, END]


def snapshot(folder: Path) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def refused(capsys: pytest.CaptureFixture[str], site: Path, target: Path, why: str) -> None:
    """glossary --write target fails with one plain line, and no file under the test's temp folder changes."""
    before = snapshot(site.parent)
    code, lines, err = glossary(capsys, site, "--write", str(target))
    assert (code, lines, err) == (1, [], f"ontology: can't write the glossary to {target}: {why}\n")
    assert snapshot(site.parent) == before


@pytest.mark.parametrize(("lines", "why"), [
    (["# Notes", "Words."], NO_MARKERS),
    (["# Notes", f"  {START}", f"  {END}"], NO_MARKERS),   # indented: text, not markers
    (["# Notes", f"{START} ", f"{END} x"], NO_MARKERS),    # more on the line: text, not markers
    (["# Notes", "", START, "x"], "the start marker on line 3 has no end marker after it"),
    (["# Notes", END, "x"], "the end marker on line 2 has no start marker before it"),
    (["# Notes", END, START], "the end marker on line 2 comes before the start marker on line 3"),
    ([START, "a", END, "", START, "b", END],
     "the markers are there more than once (start on lines 1, 5; end on lines 3, 7): keep one pair"),
    ([START, START, END], "the markers are there more than once (start on lines 1, 2; end on line 3): keep one pair"),
])
def test_write_needs_one_good_pair_of_markers(site: Path, capsys: pytest.CaptureFixture[str], lines: list[str],
                                             why: str) -> None:
    notes = site / "CLAUDE.md"
    put(notes, *lines)
    refused(capsys, site, notes, why)


def test_write_refuses_a_missing_file(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    refused(capsys, site, site / "CLAUDE.md", "it doesn't exist")


def test_write_refuses_a_folder(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (site / "docs.md").mkdir()
    refused(capsys, site, site / "docs.md", "it is a folder")


def test_write_refuses_a_file_that_is_not_utf8(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    notes = site / "CLAUDE.md"
    notes.write_bytes(f"# Caf\xe9\n{START}\n{END}\n".encode("cp1252"))
    refused(capsys, site, notes, "it is not UTF-8 text (byte 5)")


def test_write_refuses_a_file_it_cannot_write(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    notes = site / "CLAUDE.md"
    put(notes, START, END)
    os.chmod(notes, stat.S_IREAD)
    try:
        refused(capsys, site, notes, "it can't be written: Permission denied")
    finally:
        os.chmod(notes, stat.S_IREAD | stat.S_IWRITE)


def test_write_refuses_a_file_it_cannot_read(site: Path, capsys: pytest.CaptureFixture[str],
                                             monkeypatch: pytest.MonkeyPatch) -> None:
    notes = site / "CLAUDE.md"
    put(notes, START, END)
    real = Path.read_bytes

    def locked(path: Path) -> bytes:
        if path.name == "CLAUDE.md":
            raise PermissionError(13, "Permission denied")
        return real(path)

    monkeypatch.setattr(Path, "read_bytes", locked)
    assert glossary(capsys, site, "--write", str(notes)) == (
        1, [], f"ontology: can't write the glossary to {notes}: it can't be read: Permission denied\n")
    monkeypatch.undo()
    assert notes.read_bytes() == as_bytes(START, END)


def test_write_refuses_a_file_that_is_not_markdown(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    notes = site / "CLAUDE.txt"
    put(notes, START, END)
    refused(capsys, site, notes, f"it is not a .md file: check reads only .md files, {NEVER_STALE}")


def test_write_refuses_a_file_outside_the_root(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    notes = site.parent / "CLAUDE.md"
    put(notes, START, END)
    refused(capsys, site, notes, f"it lies outside the repo's root ({site.resolve()}): check looks only under the "
                                 f"root, {NEVER_STALE}")


SKIPPED = [   # (the file, a folder that holds a .git file or folder, its kind, the folder check skips, why)
    (".git/notes.md", None, None, ".git", "a .git folder"),
    ("node_modules/pkg/README.md", None, None, "node_modules", "a node_modules folder"),
    (".claude/worktrees/agent-1/CLAUDE.md", ".claude/worktrees/agent-1", "file", ".claude/worktrees/agent-1",
     "another checkout: it has its own .git"),
    ("vendor/lib/docs/notes.md", "vendor/lib", "folder", "vendor/lib", "another checkout: it has its own .git"),
]


def make_skipped(site: Path, file: str, checkout: str | None, kind: str | None) -> Path:
    path = site / file
    put(path, "# Notes", START, "stale", END)
    if checkout is not None:
        git = site / checkout / ".git"
        if kind == "file":
            git.write_text("gitdir: ../../../.git/worktrees/agent-1\n", encoding="utf-8")
        else:
            git.mkdir()
    return path


@pytest.mark.parametrize(("file", "checkout", "kind", "folder", "why"), SKIPPED)
def test_write_refuses_a_file_where_check_does_not_look(site: Path, capsys: pytest.CaptureFixture[str], file: str,
                                                       checkout: str | None, kind: str | None, folder: str,
                                                       why: str) -> None:
    path = make_skipped(site, file, checkout, kind)
    refused(capsys, site, path, f"it lies in {folder}, which check skips ({why}), {NEVER_STALE}")


# Its part of check.

@pytest.mark.parametrize("rel", ["CLAUDE.md", "docs/team/words.md", "NOTES.MD"])
def test_a_stale_glossary_fails_check_and_write_fixes_it(site: Path, capsys: pytest.CaptureFixture[str],
                                                         rel: str) -> None:
    put(site / rel, "# Words", START, ACCOUNT, END)
    assert check(capsys, site) == (1, [stale(rel), FIXTURE_OK[0], "ONTOLOGY FAILED: 1 failure, 0 warnings"])
    assert glossary(capsys, site, "--write", str(site / rel))[0] == 0
    assert check(capsys, site) == (0, FIXTURE_OK)


def test_a_changed_term_makes_the_glossary_stale(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    put(site / "CLAUDE.md", "# Notes", START, ACCOUNT, WALLET, END)
    assert check(capsys, site) == (0, FIXTURE_OK)
    edit(site, WALLET_MEANING, "    meaning: Where a member keeps coins.\n")
    code, lines = check(capsys, site)
    assert (code, lines[0]) == (1, stale("CLAUDE.md"))


def test_line_endings_are_not_a_difference(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    put(site / "CLAUDE.md", "# Notes", START, ACCOUNT, WALLET, END, newline="\r\n", bom=True)
    put(site / "docs" / "words.md", START, ACCOUNT, WALLET, END, last=False)
    assert check(capsys, site) == (0, FIXTURE_OK)


def test_md_files_without_markers_change_nothing(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    put(site / "README.md", "# Shop", f"  {START}", f"Text {END}", f"{START} ")   # none is a whole marker line
    (site / "docs").mkdir()
    (site / "docs" / "old.md").write_bytes("caf\xe9 notes\n".encode("cp1252"))   # not UTF-8, and no markers
    put(site / "words.txt", START, "stale", END)   # not a .md file
    assert check(capsys, site) == (0, FIXTURE_OK)


def test_a_marked_file_that_is_not_utf8_fails(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (site / "CLAUDE.md").write_bytes(f"caf\xe9\n{START}\n{END}\n".encode("cp1252"))
    code, lines = check(capsys, site)
    assert (code, lines[0]) == (1, "FAIL  CLAUDE.md: has glossary markers, but is not UTF-8 text (byte 3)")


@pytest.mark.parametrize(("lines", "problem"), [
    (["# Notes", START, ACCOUNT], "the start marker on line 2 has no end marker after it"),
    (["# Notes", ACCOUNT, END], "the end marker on line 3 has no start marker before it"),
    ([END, ACCOUNT, START], "the end marker on line 1 comes before the start marker on line 3"),
    ([START, ACCOUNT, WALLET, END, START, END],
     "the markers are there more than once (start on lines 1, 5; end on lines 4, 6): keep one pair"),
])
def test_broken_markers_fail_check(site: Path, capsys: pytest.CaptureFixture[str], lines: list[str],
                                   problem: str) -> None:
    put(site / "docs" / "words.md", *lines)
    code, printed = check(capsys, site)
    assert code == 1
    assert printed == [f"FAIL  docs/words.md: the glossary markers are broken: {problem}", FIXTURE_OK[0],
                       "ONTOLOGY FAILED: 1 failure, 0 warnings"]


def test_the_fix_command_quotes_a_path_with_a_space(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    put(site / "team notes" / "Read Me.md", START, END)
    code, lines = check(capsys, site)
    assert (code, lines[0]) == (1, "FAIL  team notes/Read Me.md: the glossary section is out of date; from the repo's "
                                   'root, run: ontology.py glossary --write "team notes/Read Me.md"')
    assert glossary(capsys, site, "--write", str(site / "team notes" / "Read Me.md"))[0] == 0
    assert check(capsys, site) == (0, FIXTURE_OK)


def test_a_md_file_check_cannot_read_fails(site: Path, capsys: pytest.CaptureFixture[str],
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    """It might hold a stale glossary: check can't call it fine without reading it."""
    put(site / "CLAUDE.md", "# Notes")
    real = Path.read_bytes

    def locked(path: Path) -> bytes:
        if path.name == "CLAUDE.md":
            raise PermissionError(13, "Permission denied")
        return real(path)

    monkeypatch.setattr(Path, "read_bytes", locked)
    code, lines = check(capsys, site)
    assert (code, lines[0]) == (1, "FAIL  CLAUDE.md: can't be read to look for glossary markers: Permission denied")


@pytest.mark.parametrize(("file", "checkout", "kind", "folder", "why"), SKIPPED)
def test_check_does_not_look_where_it_skips(site: Path, capsys: pytest.CaptureFixture[str], file: str,
                                            checkout: str | None, kind: str | None, folder: str, why: str) -> None:
    make_skipped(site, file, checkout, kind)
    assert check(capsys, site) == (0, FIXTURE_OK)


def test_without_ontology_yaml_check_is_only_skipped(site: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (site / "ontology.yaml").unlink()
    put(site / "CLAUDE.md", START, "stale", END)
    put(site / "docs" / "broken.md", START)
    assert check(capsys, site) == (0, ["ONTOLOGY SKIPPED: no ontology.yaml here"])


def test_glossary_as_a_command(site: Path) -> None:
    """Exit codes and output of the real command: write, write again, a refusal, then check."""
    put(site / "CLAUDE.md", "# Notes", START, END)
    done = run("glossary", "--write", "CLAUDE.md", cwd=site)
    assert (done.returncode, done.stdout, done.stderr) == (0, "updated the glossary in CLAUDE.md: 2 certified terms\n",
                                                           "")
    again = run("glossary", "--write", "CLAUDE.md", cwd=site)
    assert (again.returncode, again.stdout) == (0, "the glossary in CLAUDE.md is already up to date: 2 certified terms\n")
    missing = run("glossary", "--write", "NOTES.md", cwd=site)
    assert (missing.returncode, missing.stdout, missing.stderr) == (
        1, "", "ontology: can't write the glossary to NOTES.md: it doesn't exist\n")
    printed = run("glossary", cwd=site)
    assert (printed.returncode, printed.stdout) == (0, f"{ACCOUNT}\n{WALLET}\n")
    assert run("check", cwd=site).returncode == 0
