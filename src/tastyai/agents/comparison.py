"""Comparison questions about recipes already shown (add-recipe-comparison, design D3 and D5).

Pure functions: no model and no tool. `select` checks which recipes the model
named before any tool is called. `comparison_text` and `single_text` turn a tool
result into the text of the reply, so every number a person reads is copied or
computed here, never written by the model.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from tastyai.agents import render
from tastyai.agents.render import number
from tastyai.data import settings as S

Recipe = Mapping[str, Any]
Kind = Literal["nothing_shown", "unsupported", "unclear", "one", "several"]


# ---------------------------------------------------------------- which recipes (D3)


@dataclass(frozen=True)
class Selection:
    """What a comparison question turned out to be about, after the checks."""

    kind: Kind
    ids: tuple[str, ...] = ()


def shown_ids(compare_ids: Iterable[str], shown: Sequence[Recipe]) -> list[str]:
    """The ids the model named, without the ones that were never shown and without repeats."""
    known = {recipe["id"] for recipe in shown}
    kept: list[str] = []
    for recipe_id in compare_ids:
        if recipe_id in known and recipe_id not in kept:
            kept.append(recipe_id)
    return kept


def select(compare_ids: Iterable[str], shown: Sequence[Recipe], aspect: str) -> Selection:
    """Decide what the compare step does. Only `one` and `several` lead to a tool call."""
    if not shown:
        return Selection("nothing_shown")
    if aspect == "other":
        return Selection("unsupported")
    ids = shown_ids(compare_ids, shown)
    if not ids or len(ids) > S.COMPARE_MAX_RECIPES:
        return Selection("unclear")
    if len(ids) < S.COMPARE_MIN_RECIPES:
        return Selection("one", tuple(ids))
    return Selection("several", tuple(ids))


def cannot_compare_reply(other_aspect: str) -> str:
    """The reply for an aspect the catalog does not have. The model's word is used only when it is short and has no digit."""
    words = other_aspect.strip().strip(".!?").split()
    usable = 0 < len(words) <= 3 and len(other_aspect) <= 40 and not any(ch.isdigit() for ch in other_aspect)
    return render.CANNOT_COMPARE.format(thing=" ".join(words).lower() if usable else "that")


def without_numbers(sentence: str, fallback: str) -> str:
    """A sentence the model wrote, or the fixed one when it is empty or contains a digit (D6)."""
    sentence = sentence.strip()
    return fallback if not sentence or any(ch.isdigit() for ch in sentence) else sentence


# ---------------------------------------------------------------- the text (D5)


@dataclass(frozen=True)
class Measure:
    """A value recipes can be ranked by."""

    field: str
    heading: str
    unit: str
    best: Literal["lowest", "highest"]
    tool_key: str | None  # where the compare tool names the winner; None when code ranks it
    ahead: str  # "<winner> ... <other>", with {d} for the difference
    top: str  # the winner among three or more
    same: str  # after the names of recipes with the same value
    extreme: str  # "the shortest of these"
    alone: str  # one recipe, with {v} for the value
    nutrition: bool = True  # False for time, which has its own "unknown" marker


MEASURES: dict[str, Measure] = {
    "time": Measure(
        "total_minutes", "Total time", " min", "lowest", "fastest_id",
        "is {d} min faster than", "is the fastest", "take the same time", "the shortest",
        "takes {v} min in total", nutrition=False,
    ),
    "calories": Measure(
        "kcal", "Calories per serving", " kcal", "lowest", "fewest_kcal_id",
        "has {d} kcal less per serving than", "has the fewest calories",
        "have the same calories per serving", "the lowest", "has {v} kcal per serving",
    ),
    "carbs": Measure(
        "carbs_g", "Carbohydrates per serving", " g", "lowest", "fewest_carbs_id",
        "has {d} g fewer carbohydrates per serving than", "has the fewest carbohydrates",
        "have the same carbohydrates per serving", "the lowest", "has {v} g of carbohydrates per serving",
    ),
    "fat": Measure(
        "fat_g", "Fat per serving", " g", "lowest", None,
        "has {d} g less fat per serving than", "has the least fat",
        "have the same fat per serving", "the lowest", "has {v} g of fat per serving",
    ),
    "protein": Measure(
        "protein_g", "Protein per serving", " g", "highest", None,
        "has {d} g more protein per serving than", "has the most protein",
        "have the same protein per serving", "the highest", "has {v} g of protein per serving",
    ),
}  # fmt: skip
FLAGS: dict[str, tuple[str, str]] = {  # heading, and the word after "is" / "is not"
    "low_carb": ("Low-carb", "low-carb"),
    "vegetarian": ("Vegetarian", "vegetarian"),
    "dairy_free": ("Dairy-free", "dairy-free"),
}
NOT_AVAILABLE = "nutrition not available"


def _known(measure: Measure, recipe: Recipe) -> bool:
    if recipe.get(measure.field) is None:
        return False
    return bool(recipe.get("nutrition_known" if measure.nutrition else "time_known"))


def _value(measure: Measure, recipe: Recipe) -> str:
    if _known(measure, recipe):
        return f"{number(recipe[measure.field])}{measure.unit}"
    return NOT_AVAILABLE if measure.nutrition else render.TIME_NOT_STATED


def _names(recipes: Sequence[Recipe]) -> str:
    titles = [recipe["title"] for recipe in recipes]
    return titles[0] if len(titles) == 1 else f"{', '.join(titles[:-1])} and {titles[-1]}"


def _no_nutrition(recipes: Sequence[Recipe]) -> str:
    which = "either" if len(recipes) == 2 else "any"
    return f"Nutrition is not available for {which} of these recipes, so there is nothing to compare."


def _one_known(recipe: Recipe) -> str:
    return f"Nutrition is available only for {recipe['title']}, so there is nothing to compare it with."


def _no_time(recipes: Sequence[Recipe]) -> str:
    which = "either" if len(recipes) == 2 else "any"
    return f"The time is not stated for {which} of these recipes, so there is nothing to compare."


def _one_time(recipe: Recipe) -> str:
    return f"Only {recipe['title']} states its time, so there is nothing to compare it with."


def verdict(measure: Measure, recipes: Sequence[Recipe], tool_winner: str | None = None) -> str:
    """Which recipe is best on a measure and by how much, or that they are the same.

    The winner is the one the compare tool names, when it names one. Recipes whose
    value is not known are left out. Values that read the same count as a tie.
    """
    known = [recipe for recipe in recipes if _known(measure, recipe)]
    if not known:
        return _no_nutrition(recipes) if measure.nutrition else _no_time(recipes)
    if len(known) == 1:
        return _one_known(known[0]) if measure.nutrition else _one_time(known[0])
    # sorted() is stable, so on equal values the recipe given first stays first, as in the tool
    ordered = sorted(known, key=lambda r: r[measure.field], reverse=measure.best == "highest")
    shown_value = number(ordered[0][measure.field])
    tied = [recipe for recipe in ordered if number(recipe[measure.field]) == shown_value]
    if len(tied) > 1:
        scope = "" if len(tied) == len(known) else f", {measure.extreme} of these"
        return f"{_names(tied)} {measure.same}{scope}."
    winner = next((recipe for recipe in known if recipe["id"] == tool_winner), ordered[0])
    runner_up = next(recipe for recipe in ordered if recipe["id"] != winner["id"])
    difference = number(round(abs(runner_up[measure.field] - winner[measure.field]), 1))
    ahead = measure.ahead.format(d=difference)
    if len(known) == 2:
        return f"{winner['title']} {ahead} {runner_up['title']}."
    return f"{winner['title']} {measure.top}: it {ahead} the next one, {runner_up['title']}."


def _everything(recipe: Recipe) -> str:
    """Time, servings and nutrition of one recipe, on one line."""
    start = f"{_value(MEASURES['time'], recipe)}, {recipe['servings']} servings"
    if not _known(MEASURES["calories"], recipe):
        return f"{start}, {NOT_AVAILABLE}"
    return (
        f"{start}, {number(recipe['kcal'])} kcal, {number(recipe['protein_g'])} g protein, "
        f"{number(recipe['carbs_g'])} g carbohydrates and {number(recipe['fat_g'])} g fat per serving"
    )


def _listed(heading: str | None, lines: Iterable[tuple[Recipe, str]]) -> list[str]:
    return ([f"{heading}:"] if heading else []) + [f"- {recipe['title']}: {value}" for recipe, value in lines]


def comparison_text(comparison: Mapping[str, Any], aspect: str) -> str:
    """The text of a comparison, from the result of the `compare_recipes` tool."""
    recipes: list[Recipe] = list(comparison["recipes"])
    if aspect in ("time", "prep_time"):
        measure = MEASURES["time"]
        lines = _listed(measure.heading, [(r, _value(measure, r)) for r in recipes])
        lines.append(verdict(measure, recipes, comparison.get(measure.tool_key or "")))
        if aspect == "prep_time":
            lines.append(render.PREP_TIME_NOTE)
    elif aspect in MEASURES:
        measure = MEASURES[aspect]
        lines = _listed(measure.heading, [(r, _value(measure, r)) for r in recipes])
        lines.append(verdict(measure, recipes, comparison.get(measure.tool_key or "")))
    elif aspect == "servings":
        lines = _listed("Servings", [(r, str(r["servings"])) for r in recipes])
    elif aspect in FLAGS:
        heading, _ = FLAGS[aspect]
        lines = _listed(heading, [(r, "yes" if r[aspect] else "no") for r in recipes])
    else:  # all
        lines = _listed(None, [(r, _everything(r)) for r in recipes])
        lines.append(verdict(MEASURES["time"], recipes, comparison.get("fastest_id")))
        with_nutrition = [r for r in recipes if _known(MEASURES["calories"], r)]
        if len(with_nutrition) < 2:  # said once, not once per measure
            lines.append(_one_known(with_nutrition[0]) if with_nutrition else _no_nutrition(recipes))
        else:
            lines.append(verdict(MEASURES["calories"], recipes, comparison.get("fewest_kcal_id")))
            lines.append(verdict(MEASURES["carbs"], recipes, comparison.get("fewest_carbs_id")))
    return "\n".join(lines)


def single_text(recipe: Recipe, aspect: str) -> str:
    """The answer to a question about one recipe, from the record `get_recipe` returned."""
    title = recipe["title"]
    if aspect in ("time", "prep_time"):
        if not _known(MEASURES["time"], recipe):
            return f"The time of {title} is {render.TOTAL_TIME_NOT_STATED}."
        text = f"{title} {MEASURES['time'].alone.format(v=recipe['total_minutes'])}."
        return f"{text}\n{render.PREP_TIME_NOTE}" if aspect == "prep_time" else text
    if aspect in MEASURES:
        measure = MEASURES[aspect]
        if not _known(measure, recipe):
            return f"Nutrition is not available for {title}."
        return f"{title} {measure.alone.format(v=number(recipe[measure.field]))}."
    if aspect == "servings":
        return f"{title} makes {recipe['servings']} servings."
    if aspect in FLAGS:
        _, word = FLAGS[aspect]
        return f"{title} is {word}." if recipe[aspect] else f"{title} is not {word}."
    return f"{title}: {_everything(recipe)}."
