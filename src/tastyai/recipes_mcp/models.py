"""Typed records returned by the recipe tools (design D5).

FastMCP sends each record as structured content, so an agent reads named
fields instead of parsing text. Field descriptions end up in the tool's output
schema.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel, Field

_KCAL = "Calories per serving (estimate). Empty when nutrition is unknown."
_PROTEIN = "Protein in grams per serving (estimate). Empty when nutrition is unknown."
_CARBS = "Carbohydrates in grams per serving (estimate). Empty when nutrition is unknown."
_FAT = "Fat in grams per serving (estimate). Empty when nutrition is unknown."
_MINUTES = "Estimated total time in minutes, preparation included. Empty when the time is unknown."
_TIME_KNOWN = "False when the recipe cooks or waits without a readable duration; total_minutes is then empty."
_KNOWN = "False when nutrition could not be estimated; the four nutrition fields are then empty."
_LOW_CARB = "True when nutrition is known and carbohydrates are at most 20 g per serving."


class RecipeSummary(BaseModel):
    """One search result. Ingredients and directions are left out: use get_recipe for those."""

    id: str = Field(description="Recipe id, for get_recipe and compare_recipes.")
    title: str
    description: str = Field(description="One-sentence summary of the dish.")
    cuisine: str
    meal_type: str
    time_known: bool = Field(description=_TIME_KNOWN)
    total_minutes: int | None = Field(default=None, description=_MINUTES)
    servings: int
    nutrition_known: bool = Field(description=_KNOWN)
    kcal: float | None = Field(default=None, description=_KCAL)
    protein_g: float | None = Field(default=None, description=_PROTEIN)
    carbs_g: float | None = Field(default=None, description=_CARBS)
    fat_g: float | None = Field(default=None, description=_FAT)
    low_carb: bool = Field(description=_LOW_CARB)
    vegetarian: bool
    dairy_free: bool
    score: float = Field(description="How closely the recipe matches the query; higher is closer.")


class SearchResult(BaseModel):
    recipes: list[RecipeSummary] = Field(description="Best match first. Empty when nothing meets the limits.")
    count: int = Field(description="Number of recipes returned.")


class Recipe(BaseModel):
    """The complete catalog record of one recipe."""

    id: str
    raw_id: int = Field(description="Row number in the source dataset.")
    title: str
    description: str
    ingredients: list[str] = Field(description="Ingredient lines with quantities, as written in the recipe.")
    directions: list[str] = Field(description="Steps, in order.")
    ingredient_names: list[str] = Field(description="Ingredient names without quantities.")
    link: str = Field(description="Where the recipe was published.")
    source: str
    cuisine: str
    cuisine_source: str = Field(description='"scored" when the cuisine was detected, "default" when it was assumed.')
    meal_type: str
    time_known: bool = Field(description=_TIME_KNOWN)
    total_minutes: int | None = Field(default=None, description=_MINUTES)
    time_source: str = Field(
        description='"stated" in the directions, "preparation" only (nothing to cook), or unknown: "no_duration", "no_amount", "no_cooking".'
    )
    servings: int
    servings_source: str = Field(description='"stated" in the recipe, estimated from "weight", or "default".')
    nutrition_known: bool = Field(description=_KNOWN)
    kcal: float | None = Field(default=None, description=_KCAL)
    protein_g: float | None = Field(default=None, description=_PROTEIN)
    carbs_g: float | None = Field(default=None, description=_CARBS)
    fat_g: float | None = Field(default=None, description=_FAT)
    nutrition_match_share: float = Field(description="Share of ingredients matched to nutrition data, 0 to 1.")
    low_carb: bool = Field(description=_LOW_CARB)
    vegetarian: bool
    dairy_free: bool


class ComparedRecipe(BaseModel):
    id: str
    title: str
    time_known: bool = Field(description=_TIME_KNOWN)
    total_minutes: int | None = Field(default=None, description=_MINUTES)
    servings: int
    nutrition_known: bool = Field(description=_KNOWN)
    kcal: float | None = Field(default=None, description=_KCAL)
    protein_g: float | None = Field(default=None, description=_PROTEIN)
    carbs_g: float | None = Field(default=None, description=_CARBS)
    fat_g: float | None = Field(default=None, description=_FAT)
    low_carb: bool = Field(description=_LOW_CARB)
    vegetarian: bool
    dairy_free: bool


class Comparison(BaseModel):
    recipes: list[ComparedRecipe] = Field(description="The recipes compared, in the order they were given.")
    fastest_id: str | None = Field(
        default=None,
        description="Id of the recipe with the shortest total time. Empty when no recipe has a known time.",
    )
    fewest_carbs_id: str | None = Field(
        default=None,
        description="Id of the recipe with the fewest carbohydrates per serving. Empty when no recipe has known nutrition.",
    )
    fewest_kcal_id: str | None = Field(
        default=None,
        description="Id of the recipe with the fewest calories per serving. Empty when no recipe has known nutrition.",
    )


def compare(records: Sequence[Mapping[str, Any]]) -> Comparison:
    """Build a comparison from catalog records, in the order given.

    Ties go to the recipe given first. A recipe with unknown nutrition is left
    out of the two nutrition results, and one with unknown time out of the fastest.
    """
    recipes = [ComparedRecipe.model_validate(dict(r)) for r in records]

    def best(field: str) -> str | None:
        known = [r for r in recipes if r.nutrition_known and getattr(r, field) is not None]
        return min(known, key=lambda r: getattr(r, field)).id if known else None  # min keeps the first on ties

    timed = [r for r in recipes if r.time_known and r.total_minutes is not None]
    return Comparison(
        recipes=recipes,
        fastest_id=min(timed, key=lambda r: r.total_minutes or 0).id if timed else None,
        fewest_carbs_id=best("carbs_g"),
        fewest_kcal_id=best("kcal"),
    )
