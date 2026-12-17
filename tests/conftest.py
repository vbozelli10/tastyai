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


# ---------------------------------------------------------------- live tests (real models, spend credit)


def pytest_addoption(parser):
    parser.addoption(
        "--live",
        action="store_true",
        default=False,
        help="run the tests that call the real models through OpenRouter (spends credit)",
    )


def live_skip_reason(live_requested: bool, key: str | None) -> str | None:
    """Why a `live` test is skipped, or None when it may run."""
    if not live_requested:
        return "live test: run with --live to call the real models"
    if not (key or "").strip():
        return "live test: OPENROUTER_API_KEY is not set"
    return None


def pytest_collection_modifyitems(config, items):
    import os

    from tastyai.agents.llm import load_env
    from tastyai.data import settings as S

    live_requested = config.getoption("--live")
    if live_requested:
        load_env()  # the .env file of the folder pytest is run from
    reason = live_skip_reason(live_requested, os.environ.get(S.API_KEY_VAR))
    if reason:
        for item in items:
            if "live" in item.keywords:
                item.add_marker(pytest.mark.skip(reason=reason))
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


@pytest.fixture(scope="module")
def recipe_search(full_paths):
    """The real index. Module-scoped: only one process and one client can have it open,
    so it is closed before the next test module (or a child-process server) needs it."""
    from tastyai.data.search import RecipeSearch

    if not full_paths.qdrant.exists():
        pytest.skip("search index missing: run `tastyai-data run index`")
    s = RecipeSearch(full_paths)
    yield s
    s.close()


# ---------------------------------------------------------------- recipes MCP server

# Hand-written catalog rows with exact values, for the compare scenarios.
QUICK_ID, SLOW_ID, UNKNOWN_ID, TIE_ID = "rnlg-9100001", "rnlg-9100002", "rnlg-9100003", "rnlg-9100004"
# Recipes whose total time is unknown (change fix-unreliable-total-time).
TIMELESS_ID, TIMELESS_TOO_ID = "rnlg-9100005", "rnlg-9100006"


def _mcp_row(raw_id, title, minutes, kcal, carbs, **over):
    """`minutes` None: the recipe's time is unknown."""
    known = kcal is not None
    row = {
        "id": f"rnlg-{raw_id}", "raw_id": raw_id, "title": title,
        "description": "Italian main dish" + (f", ready in about {minutes} minutes." if minutes else "."),
        "ingredients": ["1 lb. chicken breasts", "1 cup tomato sauce", "1/2 cup parmesan"],
        "directions": ["Brown the chicken in a skillet.", "Add the sauce and simmer until done."],
        "ingredient_names": ["chicken breasts", "tomato sauce", "parmesan"],
        "link": f"example.test/recipe/{raw_id}", "source": "Fixture",
        "cuisine": "italian", "cuisine_source": "scored", "meal_type": "dinner",
        "time_known": minutes is not None, "total_minutes": minutes,
        "time_source": "stated" if minutes is not None else "no_duration",
        "servings": 4, "servings_source": "stated",
        "nutrition_known": known, "kcal": kcal, "protein_g": 30.0 if known else None,
        "carbs_g": carbs, "fat_g": 12.0 if known else None,
        "nutrition_match_share": 1.0 if known else 0.4,
        "low_carb": bool(known and carbs <= 20), "vegetarian": False, "dairy_free": False,
    }
    return {**row, **over}


MCP_ROWS = [
    _mcp_row(9100001, "Low-Carb Italian Chicken Parmesan Skillet Dinner", 20, 310.0, 9.0),
    _mcp_row(9100002, "Baked Ziti With Italian Sausage", 45, 520.0, 60.0),
    _mcp_row(9100003, "Grandma's Mystery Stew", 30, None, None),
    _mcp_row(9100004, "Low-Carb Italian Garlic Butter Shrimp Dinner", 20, 310.0, 9.0),
]
# Not low-carb, so the searches of the other tests do not return them.
TIMELESS_ROWS = [
    _mcp_row(9100005, "Slow Simmered Beef Ragu With Pappardelle", None, 640.0, 55.0),
    _mcp_row(9100006, "Baked Rigatoni With Beef Ragu", None, 700.0, 70.0),
]


@pytest.fixture(scope="session")
def small_index(fixture_catalog_paths, tmp_path_factory) -> dict[str, Paths]:
    """A small search index built once: 120 fixture recipes plus the hand-written rows
    (four with exact values, two with unknown time).

    Returns two identical copies: "main" for in-process tests and "child" for tests
    that start the server as a child process (an index can be open only once).
    """
    import polars as pl

    from tastyai.data import index

    catalog = pl.read_parquet(fixture_catalog_paths.catalog)
    small = pl.concat([catalog.head(120), pl.DataFrame(MCP_ROWS + TIMELESS_ROWS, schema=catalog.schema)])
    main = Paths(tmp_path_factory.mktemp("mcp_main") / "data")
    main.catalog.parent.mkdir(parents=True)
    small.write_parquet(main.catalog)
    index.run(main)
    child = Paths(tmp_path_factory.mktemp("mcp_child") / "data")
    shutil.copytree(main.data_dir, child.data_dir)
    return {"main": main, "child": child}


@pytest.fixture(scope="session")
def small_search(small_index):
    """The server's own startup path (index check, model load, warm-up) on the small index."""
    from tastyai.recipes_mcp.__main__ import open_search

    s = open_search(small_index["main"])
    yield s
    s.close()


class McpTestClient:
    """FastMCP's in-memory client with a synchronous face: no child process, real tool definitions."""

    def __init__(self, server):
        self.server = server

    def _run(self, fn):
        import asyncio

        from fastmcp import Client

        async def go():
            async with Client(self.server) as client:
                return await fn(client)

        return asyncio.run(go())

    def list_tools(self):
        return self._run(lambda c: c.list_tools())

    def call(self, tool: str, **arguments):
        """The tool result; errors are returned (is_error), not raised."""
        return self._run(lambda c: c.call_tool(tool, arguments, raise_on_error=False))

    def call_together(self, calls: list[tuple[str, dict]]):
        import asyncio

        return self._run(
            lambda c: asyncio.gather(*(c.call_tool(t, a, raise_on_error=False) for t, a in calls))
        )


def error_text(result) -> str:
    assert result.is_error, "expected a tool error"
    return " ".join(getattr(part, "text", "") for part in result.content)


@pytest.fixture(scope="session")
def mcp(small_search) -> McpTestClient:
    from tastyai.recipes_mcp.server import build_server

    return McpTestClient(build_server(small_search))


# ---------------------------------------------------------------- conversation agents


@pytest.fixture(scope="session")
def with_recipe_tools(small_search):
    """Run an async function that is given the recipe tools on the small index.

    The tools are real: the recipes MCP server, reached through FastMCP's in-memory client.
    Usage: `with_recipe_tools(lambda tools: some_coroutine(tools))`.
    """
    import asyncio

    from fastmcp import Client

    from tastyai.agents.tools import RecipeTools
    from tastyai.recipes_mcp.server import build_server

    server = build_server(small_search)

    def run(fn):
        async def go():
            async with Client(server) as client:
                return await fn(RecipeTools(client))

        return asyncio.run(go())

    return run
