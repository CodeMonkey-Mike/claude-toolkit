"""Tests for lives_in's pages and files (onto_places.py): Next.js App Router routes under src/app/, and files that
exist inside the repo in their exact letter case. The fixture's src/app holds one of each kind of folder.

Run:  python -m pytest -q -p no:cacheprovider plugins/ontology/tests
"""
from __future__ import annotations

from pathlib import Path

import pytest

from ontology_testkit import FIXTURE, module

places = module("onto_places")
ROUTES = places.routes(FIXTURE)


@pytest.mark.parametrize("page", [
    "/",                      # src/app/page.tsx
    "/wallet", "/wallet/",    # (shop) adds nothing to the URL
    "/wallet/[id]", "/wallet/42",
    "/docs/[...slug]", "/docs/a", "/docs/a/b/c",
    "/help", "/help/[[...topic]]", "/help/checkout", "/help/a/b",
    "/login",                 # @modal adds nothing to the URL
])
def test_a_route(page: str) -> None:
    assert places.page_problem(ROUTES, page) is None


@pytest.mark.parametrize("page", [
    "/docs",                  # [...slug] needs one segment at least
    "/wallet/[walletId]",     # a pattern must be named as the folder names it
    "/wallet/1/2",
    "/Wallet",                # a URL keeps its letter case
    "/shop/wallet", "/(shop)/wallet",
    "/_parts/secret", "/secret",   # a _private folder is no route
    "/api/prices",            # route.ts is an API route, not a page
    "/feed/photo", "/photo", "/feed/(..)photo",   # an intercepting folder is no route of its own
    "/modal/login", "/@modal/login",
])
def test_not_a_route(page: str) -> None:
    assert places.page_problem(ROUTES, page) == (f"names the page {page}, which is not a route under src/app/ (no "
                                                 "page.tsx, .ts, .jsx or .js fits it)")


def test_a_page_starts_with_a_slash() -> None:
    assert places.page_problem(ROUTES, "wallet") == "names the page wallet, which should start with /"


def test_a_repo_without_src_app_has_no_route(tmp_path: Path) -> None:
    assert places.routes(tmp_path) == []


@pytest.mark.parametrize("page_file", ["page.ts", "page.jsx", "page.js"])
def test_each_page_file_makes_a_route(tmp_path: Path, page_file: str) -> None:
    (tmp_path / "src" / "app" / "about").mkdir(parents=True)
    (tmp_path / "src" / "app" / "about" / page_file).write_text("export default 1;\n", encoding="utf-8")
    assert places.page_problem(places.routes(tmp_path), "/about") is None


@pytest.mark.parametrize("path", ["src/lib/wallet.ts", "src\\lib\\wallet.ts", "./src/lib/wallet.ts",
                                  "src/../src/lib/wallet.ts", "ontology.yaml"])
def test_a_file_that_exists(path: str) -> None:
    assert places.file_problem(FIXTURE, path) is None


@pytest.mark.parametrize(("path", "problem"), [
    ("src/lib/Wallet.ts", "which doesn't exist: on disk it is wallet.ts, in another letter case"),
    ("Src/lib/wallet.ts", "which doesn't exist: on disk it is src, in another letter case"),
    ("src/lib/missing.ts", "which doesn't exist"),
    ("src/nowhere/wallet.ts", "which doesn't exist"),
    ("src/lib/wallet.ts/x", "which doesn't exist"),
    ("../site/src/lib/wallet.ts", "which is outside the repo"),
    ("src/../../site/ontology.yaml", "which is outside the repo"),
    ("src/lib", "which is a folder"),
])
def test_a_file_that_does_not(path: str, problem: str) -> None:
    assert places.file_problem(FIXTURE, path) == f"names the file {path}, {problem}"


@pytest.mark.parametrize("path", ["/src/lib/wallet.ts", "\\src\\lib\\wallet.ts", "C:/src/lib/wallet.ts", "c:wallet.ts"])
def test_an_absolute_path_is_refused(path: str) -> None:
    assert places.file_problem(FIXTURE, path) == (f"names the file {path} by an absolute path; give it from the "
                                                  "repo's root")
