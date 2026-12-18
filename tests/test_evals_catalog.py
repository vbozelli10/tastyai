"""The evaluation catalog (add-evaluation-suite, tasks 3.x; spec conversation-evaluation)."""

from __future__ import annotations

import shutil

import polars as pl
import pytest

from tests.conftest import QUICK_ID, TIMELESS_ID
from tastyai.data.search import Filters
from tastyai.evals import catalog as C
from tastyai.evals.cases import parse_cases


def _cases():
    return parse_cases(
        [
            {
                "id": "italian",
                "language": "en",
                "about": "x",
                "sessions": [
                    {
                        "messages": [
                            {"say": "a low-carb Italian chicken dinner", "states": {"diet": ["low_carb"]},
                             "expect": {"action": "search"}},
                            {"say": "quicker", "query": "quick Italian dinner", "expect": {"action": "search", "quicker": True}},
                            {"say": "the first", "expect": {"action": "present"}},
                        ]
                    }
                ],
            },
            {
                "id": "avoid",
                "language": "en",
                "about": "x",
                "extra_ids": [TIMELESS_ID],
                "sessions": [
                    {"messages": [{"say": "pasta without tomato", "query": "pasta dinner",
                                   "states": {"avoid": ["tomato"]}, "expect": {"action": "search"}}]}
                ],
            },
        ]
    )


class FakeSearch:
    """Returns ids in a fixed order, and records what it was asked."""

    def __init__(self, ids):
        self.ids = ids
        self.asked: list[tuple[str, Filters, int]] = []

    def search(self, query, filters=None, limit=None):
        self.asked.append((query, filters, limit))
        return [{"id": i} for i in self.ids[:limit]]


# ---------------------------------------------------------------- without the index


def test_searches_follow_the_case():
    searches = C.searches(_cases()[0])
    assert [(t, c.diet, limit) for t, c, limit in searches] == [
        ("a low-carb Italian chicken dinner", ("low_carb",), None),
        ("quick Italian dinner", ("low_carb",), None),
        ("quick Italian dinner", ("low_carb",), 30),  # recipes quick enough for "something quicker"
    ]


def test_wanted_ids_leave_out_avoided_ingredients_and_add_the_extra_ids():
    names = {"a": ["tomato sauce"], "b": ["pasta"], "c": ["cherry tomatoes"], "d": ["basil"]}
    search = FakeSearch(["a", "b", "c", "d"])
    ids = C.wanted_ids([_cases()[1]], search, names)
    assert ids == ["b", "d", TIMELESS_ID]
    assert search.asked[0][2] == 100  # four times the ids wanted, when some will be left out


def test_distractors_are_seeded_and_balanced():
    rows = [{"id": f"r{i:03}", "cuisine": ["italian", "thai"][i % 2], "meal_type": ["dinner", "side", "dessert"][i % 3]}
            for i in range(120)]
    first = C.distractors(rows, {"r000", "r001"}, 30)
    assert first == C.distractors(rows, {"r000", "r001"}, 30)
    assert first != C.distractors(rows, {"r000", "r001"}, 30, seed=7)
    assert len(set(first)) == 30 and not {"r000", "r001"} & set(first)
    groups = {}
    for i in first:
        row = rows[int(i[1:])]
        groups[(row["cuisine"], row["meal_type"])] = groups.get((row["cuisine"], row["meal_type"]), 0) + 1
    assert len(groups) == 6 and max(groups.values()) - min(groups.values()) <= 1


def test_the_catalog_is_missing(tmp_path):
    """Scenario: The catalog is missing."""
    with pytest.raises(C.CatalogMissing, match="tastyai-eval build-catalog"):
        C.require(tmp_path / "catalog.parquet")
    with pytest.raises(C.CatalogMissing):
        C.ensure_index(tmp_path / "catalog.parquet", root=tmp_path / "index")


# ---------------------------------------------------------------- on the small test index


@pytest.fixture(scope="module")
def small_copy(small_index, tmp_path_factory):
    """A copy of the small index of its own: an index can be open only once."""
    from tastyai.data.search import RecipeSearch
    from tastyai.data.settings import Paths

    paths = Paths(tmp_path_factory.mktemp("eval_small") / "data")
    shutil.copytree(small_index["child"].data_dir, paths.data_dir)
    search = RecipeSearch(paths)
    yield paths, search
    search.close()


@pytest.mark.slow
def test_build_holds_every_case_id_and_keeps_the_size(small_copy, tmp_path):
    paths, search = small_copy
    out = tmp_path / "catalog.parquet"
    built = C.build(_cases(), search, paths.catalog, out, max_rows=80)
    subset = pl.read_parquet(out)
    assert built.rows == subset.height == 80
    assert built.wanted + built.distractors == 80
    ids = subset["id"].to_list()
    assert ids == sorted(ids)
    assert QUICK_ID in ids and TIMELESS_ID in ids
    source = pl.read_parquet(paths.catalog)
    names = dict(zip(source["id"], source["ingredient_names"], strict=True))
    wanted = C.wanted_ids(_cases(), search, names)
    assert set(wanted) <= set(ids)
    assert subset.schema == pl.read_parquet(paths.catalog).schema
    info = __import__("json").loads(C.info_path(out).read_text())
    assert info["rows"] == 80 and info["source_rows"] == 126 and info["cases"] == ["avoid", "italian"]


@pytest.mark.slow
def test_building_the_catalog_twice(small_copy, tmp_path):
    """Scenario: Building the catalog twice."""
    paths, search = small_copy
    first = C.build(_cases(), search, paths.catalog, tmp_path / "one.parquet", max_rows=70)
    second = C.build(_cases(), search, paths.catalog, tmp_path / "two.parquet", max_rows=70)
    assert pl.read_parquet(first.path).equals(pl.read_parquet(second.path))


@pytest.mark.slow
def test_too_many_wanted_ids_are_refused(small_copy, tmp_path):
    paths, search = small_copy
    with pytest.raises(ValueError, match="more than the 10"):
        C.build(_cases(), search, paths.catalog, tmp_path / "c.parquet", max_rows=10)


@pytest.mark.slow
def test_the_index_is_built_once_and_reused(small_copy, tmp_path):
    paths, search = small_copy
    catalog = C.build(_cases(), search, paths.catalog, tmp_path / "catalog.parquet", max_rows=60).path
    built_paths, built = C.ensure_index(catalog, root=tmp_path / "index")
    assert built and built_paths.qdrant.exists()
    assert built_paths.data_dir.name == C.file_hash(catalog)[:16]
    again, built_again = C.ensure_index(catalog, root=tmp_path / "index")
    assert again == built_paths and not built_again

    from tastyai.recipes_mcp.__main__ import open_search

    opened = open_search(built_paths)  # the recipes server can open it
    try:
        assert opened.get(QUICK_ID)["id"] == QUICK_ID
    finally:
        opened.close()
