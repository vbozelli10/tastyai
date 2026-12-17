"""The recipes MCP server and its three tools (spec recipes-mcp).

A thin layer over `tastyai.data.search` (design D7): the tools check their
inputs, call the search object, and shape the result. One search object is
shared by every call and a lock makes calls run one at a time, because the
local index is not built for parallel use.
"""

from __future__ import annotations

import logging
import threading
from contextlib import contextmanager
from typing import Annotated, Any, Protocol

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from tastyai.data import settings as S
from tastyai.data.search import Filters
from tastyai.recipes_mcp.models import Comparison, Recipe, RecipeSummary, SearchResult, compare

log = logging.getLogger("tastyai.recipes_mcp")

INSTRUCTIONS = (
    "Recipe tools over a catalog of 30,000 recipes written in English. "
    "Use search_recipes to find candidates, get_recipe for the ingredients and directions of one "
    "recipe, and compare_recipes to put several recipes side by side. "
    "Time and nutrition values are estimates. A recipe whose time could not be read from its directions "
    "has time_known false and no total_minutes: do not state a time for it."
)
INTERNAL_ERROR = "The recipe server hit an internal error and the call was not completed. Try again."


class Search(Protocol):
    """What the tools need from `tastyai.data.search.RecipeSearch`."""

    def search(self, query: str, filters: Filters | None = None, limit: int | None = None) -> list[dict]: ...

    def get(self, recipe_id: str) -> dict | None: ...


@contextmanager
def _guard(tool: str):
    """Let tool errors through; turn anything unexpected into a short tool error (design D6)."""
    try:
        yield
    except ToolError:
        raise
    except Exception:
        log.exception("unexpected error in %s", tool)
        raise ToolError(INTERNAL_ERROR) from None


def _positive(name: str, value: float | None) -> None:
    if value is not None and value <= 0:
        raise ToolError(f"{name} must be greater than 0, got {value}. Leave it out for no limit.")


def build_server(search: Search) -> FastMCP:
    """Create the server around an already-open search object (design D3)."""
    mcp = FastMCP(S.MCP_SERVER_NAME, instructions=INSTRUCTIONS, mask_error_details=True)
    lock = threading.Lock()

    @mcp.tool
    def search_recipes(
        query: Annotated[
            str,
            Field(
                description=(
                    "What to look for, in a few words, in any language: dish, ingredients, occasion, "
                    'and the cuisine if one is wanted ("low-carb Italian dinner"). Required.'
                )
            ),
        ],
        max_total_minutes: Annotated[
            int | None,
            Field(
                description=(
                    "Maximum total time in minutes, preparation included. Greater than 0. "
                    "Recipes with unknown time are excluded. Leave out for no limit."
                )
            ),
        ] = None,
        max_carbs_g: Annotated[
            float | None,
            Field(
                description=(
                    "Maximum carbohydrates per serving, in grams. Greater than 0. "
                    "Recipes with unknown nutrition are excluded. Leave out for no limit."
                )
            ),
        ] = None,
        max_kcal: Annotated[
            float | None,
            Field(
                description=(
                    "Maximum calories per serving, in kcal. Greater than 0. "
                    "Recipes with unknown nutrition are excluded. Leave out for no limit."
                )
            ),
        ] = None,
        low_carb: Annotated[
            bool,
            Field(description="True to return only low-carb recipes (at most 20 g of carbohydrates per serving). False means no restriction."),
        ] = False,
        vegetarian: Annotated[
            bool, Field(description="True to return only vegetarian recipes. False means no restriction.")
        ] = False,
        dairy_free: Annotated[
            bool, Field(description="True to return only dairy-free recipes. False means no restriction.")
        ] = False,
        limit: Annotated[
            int | None,
            Field(
                description=(
                    f"How many recipes to return, between {S.MIN_SEARCH_LIMIT} and {S.MAX_SEARCH_LIMIT}. "
                    f"Leave out for {S.DEFAULT_SEARCH_LIMIT}."
                )
            ),
        ] = None,
    ) -> SearchResult:
        """Find recipes by meaning, best match first.

        The query can be in any language; the recipes are in English. There is no
        cuisine filter: put the cuisine in the query text. Every recipe returned
        meets every limit and flag given. An empty list means nothing met them, so
        loosen a limit and search again. Results leave out ingredients and
        directions: call get_recipe for those.
        """
        with _guard("search_recipes"):
            if not query or not query.strip():
                raise ToolError("query is required: describe the dish or meal in a few words.")
            if limit is not None and not S.MIN_SEARCH_LIMIT <= limit <= S.MAX_SEARCH_LIMIT:
                raise ToolError(f"limit must be between {S.MIN_SEARCH_LIMIT} and {S.MAX_SEARCH_LIMIT}, got {limit}.")
            _positive("max_total_minutes", max_total_minutes)
            _positive("max_carbs_g", max_carbs_g)
            _positive("max_kcal", max_kcal)
            filters = Filters(
                max_total_minutes=max_total_minutes,
                max_carbs_g=max_carbs_g,
                max_kcal=max_kcal,
                low_carb=low_carb,
                vegetarian=vegetarian,
                dairy_free=dairy_free,
            )
            with lock:
                hits = search.search(query.strip(), filters, limit)
            recipes = [RecipeSummary.model_validate(h) for h in hits]
            return SearchResult(recipes=recipes, count=len(recipes))

    @mcp.tool
    def get_recipe(
        recipe_id: Annotated[str, Field(description='A recipe id returned by search_recipes, for example "rnlg-949".')],
    ) -> Recipe:
        """Get everything about one recipe: ingredients with quantities, directions, source link,
        time, servings, nutrition per serving and diet flags."""
        with _guard("get_recipe"):
            with lock:
                record = search.get(recipe_id)
            if record is None:
                raise ToolError(f"Recipe {recipe_id} was not found. Use an id returned by search_recipes.")
            return Recipe.model_validate(record)

    @mcp.tool
    def compare_recipes(
        recipe_ids: Annotated[
            list[str],
            Field(
                description=(
                    f"Between {S.MIN_COMPARE_RECIPES} and {S.MAX_COMPARE_RECIPES} recipe ids returned by "
                    "search_recipes, in the order they should be shown."
                )
            ),
        ],
    ) -> Comparison:
        """Put recipes side by side: total time, servings, nutrition per serving and diet flags
        for each, plus which one is fastest and which has the fewest carbohydrates and the fewest
        calories per serving. A recipe with unknown nutrition is left out of the nutrition results,
        and a recipe with unknown time is left out of the fastest."""
        with _guard("compare_recipes"):
            if not S.MIN_COMPARE_RECIPES <= len(recipe_ids) <= S.MAX_COMPARE_RECIPES:
                raise ToolError(
                    f"recipe_ids needs between {S.MIN_COMPARE_RECIPES} and {S.MAX_COMPARE_RECIPES} ids, "
                    f"got {len(recipe_ids)}."
                )
            with lock:
                records: list[dict[str, Any] | None] = [search.get(i) for i in recipe_ids]
            missing = [i for i, r in zip(recipe_ids, records, strict=True) if r is None]
            if missing:
                raise ToolError(
                    f"Not found: {', '.join(missing)}. No comparison was made. Use ids returned by search_recipes."
                )
            return compare([r for r in records if r is not None])

    return mcp
