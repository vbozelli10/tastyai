"""Code that checks what the search agent's model proposes (design D8).

The rules the spec says are never broken live here, not in a prompt: only
recipes the tools returned, values copied from the tools, diet restrictions and
exclusions enforced, and loosened limits worked out from the recipes themselves.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

from tastyai.agents.records import (
    DIET_FLAGS,
    LIMIT_FIELDS,
    LoosenedLimit,
    RecommendedRecipe,
    SearchBrief,
    SearchResult,
)

Ledger = dict[str, dict[str, Any]]
Fetch = Callable[[str], Awaitable[dict[str, Any] | None]]

DEFAULT_REASON = "Matches the request."
STEP_LIMIT_REASON = "A close match found before the search ran out of steps."


def record_tool_result(ledger: Ledger, searches: list[list[str]], tool: str, data: dict[str, Any]) -> None:
    """Remember every recipe a tool returned, with the values it returned."""
    if tool == "get_recipe":
        records, is_search = [data], False
    else:
        records, is_search = list(data.get("recipes", [])), tool == "search_recipes"
    ids = []
    for record in records:
        recipe_id = record.get("id")
        if not recipe_id:
            continue
        ledger[recipe_id] = {**ledger.get(recipe_id, {}), **record}
        ids.append(recipe_id)
    if is_search:
        searches.append(ids)


def _word_forms(word: str) -> set[str]:
    """The word with its simple singular and plural forms."""
    forms = {word, word + "s", word + "es"}
    if word.endswith("ies"):
        forms.add(word[:-3] + "y")
    if word.endswith("es"):
        forms.add(word[:-2])
    if word.endswith("s"):
        forms.add(word[:-1])
    if word.endswith("y"):
        forms.add(word[:-1] + "ies")
    return {f for f in forms if len(f) > 1}


def contains_ingredient(record: dict[str, Any], word: str) -> bool:
    """True when the recipe lists the ingredient, as a whole word, singular or plural, case ignored."""
    texts = [*record.get("ingredient_names", []), *record.get("ingredients", [])]
    pattern = re.compile(
        r"\b(" + "|".join(re.escape(f) for f in sorted(_word_forms(word.lower().strip()))) + r")\b"
    )
    return any(pattern.search(str(text).lower()) for text in texts)


def breaks_restriction(record: dict[str, Any], brief: SearchBrief) -> bool:
    """A diet flag of the brief that the recipe lacks, or a recipe the brief says to leave out."""
    if record.get("id") in brief.exclude_ids:
        return True
    return any(getattr(brief, flag) and not record.get(flag, False) for flag in DIET_FLAGS)


def limit_excess(record: dict[str, Any], brief: SearchBrief) -> dict[str, float | None]:
    """The limits of the brief that the recipe goes over, with the recipe's value (None when unknown)."""
    over: dict[str, float | None] = {}
    for limit, field in LIMIT_FIELDS.items():
        asked = getattr(brief, limit)
        if asked is None:
            continue
        value = record.get(field)
        # unknown time never meets a time limit, as unknown nutrition never meets a nutrition limit
        known = record.get("time_known" if field == "total_minutes" else "nutrition_known", False)
        unknown = value is None or not known
        if unknown:
            over[limit] = None
        elif value > asked:
            over[limit] = float(value)
    return over


def fallback_order(ledger: Ledger, searches: list[list[str]]) -> list[str]:
    """Every recipe found, the last search first, in the order the tools ranked them."""
    ordered: list[str] = []
    for ids in [*reversed(searches), list(ledger)]:
        ordered.extend(i for i in ids if i not in ordered)
    return ordered


async def build_result(
    brief: SearchBrief,
    proposed: list[tuple[str, str]] | None,
    ledger: Ledger,
    searches: list[list[str]],
    fetch: Fetch | None,
    *,
    steps: int = 0,
    tool_calls: int = 0,
) -> SearchResult:
    """Turn what the model proposed into a checked result.

    `proposed` is (recipe id, reason) in the model's order of preference, or None
    when the run ended at the step limit; then every recipe found is a candidate.
    `fetch` gets a recipe's full record to read its ingredients; with None, a
    recipe whose ingredients are not known yet cannot be checked and is left out.
    """
    if proposed is None:
        proposed = [(recipe_id, STEP_LIMIT_REASON) for recipe_id in fallback_order(ledger, searches)]

    kept: list[tuple[dict[str, Any], str]] = []
    seen: set[str] = set()
    for recipe_id, reason in proposed:
        record = ledger.get(recipe_id)
        if record is None or recipe_id in seen:  # not returned by a tool during this run, or repeated
            continue
        seen.add(recipe_id)
        if breaks_restriction(record, brief):
            continue
        if brief.avoid_ingredients:
            if "ingredients" not in record:
                full = await fetch(recipe_id) if fetch is not None else None
                if full is None:
                    continue
                record = ledger[recipe_id] = {**record, **full}
            if any(contains_ingredient(record, word) for word in brief.avoid_ingredients):
                continue
        kept.append((record, (reason or "").strip() or DEFAULT_REASON))

    # A limit may be loosened only when no recipe meets the brief as given.
    within = [(r, why) for r, why in kept if not limit_excess(r, brief)]
    loosened: list[LoosenedLimit] = []
    if within:
        chosen = within[: brief.wanted]
    else:
        comparable = [(r, why) for r, why in kept if None not in limit_excess(r, brief).values()]
        chosen = comparable[: brief.wanted]
        for limit, field in LIMIT_FIELDS.items():
            asked = getattr(brief, limit)
            if asked is None or not chosen:
                continue
            used = max(float(r[field]) for r, _ in chosen)
            if used > asked:
                loosened.append(LoosenedLimit(limit=limit, asked=float(asked), used=used))

    recipes = [RecommendedRecipe.model_validate({**record, "reason": reason}) for record, reason in chosen]
    outcome = "nothing_found" if not recipes else "found_loosened" if loosened else "found"
    return SearchResult(outcome=outcome, recipes=recipes, loosened=loosened, steps=steps, tool_calls=tool_calls)
