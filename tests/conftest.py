"""Shared fixtures.

- Fixture tests run the pipeline on tests/fixtures/raw_sample.csv in a temp folder.
- `full_data` tests check the real outputs in data/ and are skipped when missing.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from tastyai.data.settings import PROJECT_ROOT, Paths

FIXTURES = PROJECT_ROOT / "tests" / "fixtures"
RAW_SAMPLE = FIXTURES / "raw_sample.csv"


def make_fixture_paths(root: Path) -> Paths:
    paths = Paths(root / "data")
    paths.raw_csv.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(RAW_SAMPLE, paths.raw_csv)
    return paths


@pytest.fixture
def fixture_paths(tmp_path: Path) -> Paths:
    return make_fixture_paths(tmp_path)


@pytest.fixture(scope="session")
def fixture_catalog_paths(tmp_path_factory) -> Paths:
    """The full pipeline (read -> report, without the index) run once on the fixture."""
    from tastyai.data import clean, dedupe, pool, read, report, select
    from tastyai.data.enrich import stage as enrich

    paths = make_fixture_paths(tmp_path_factory.mktemp("fixture_run"))
    for stage in (read, clean, dedupe, pool, enrich, select, report):
        stage.run(paths)
    return paths


@pytest.fixture(scope="session")
def full_paths() -> Paths:
    paths = Paths()
    if not paths.catalog.exists():
        pytest.skip("full pipeline output missing: run `tastyai-data run all`")
    return paths


@pytest.fixture(scope="session")
def recipe_search(full_paths):
    from tastyai.data.search import RecipeSearch

    if not full_paths.qdrant.exists():
        pytest.skip("search index missing: run `tastyai-data run index`")
    s = RecipeSearch(full_paths)
    yield s
    s.close()
