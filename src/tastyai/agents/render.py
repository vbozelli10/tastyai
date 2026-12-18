"""Replies written by code (design D10).

Every recipe fact a person reads (title, time, servings, nutrition, ingredients,
directions) is copied here from a tool result. The model only writes the
sentences around them.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from tastyai.agents.records import LoosenedLimit, Preferences, RecommendedRecipe, SearchResult
from tastyai.data import settings as S

DEFAULT_OPENING = "Here are some options from the catalog:"
DEFAULT_CLOSING = "Would you like the full recipe for one of them, or should I look for something different?"
SEARCH_FAILED = "Sorry, I can't search recipes right now. Please try again in a moment."
MODEL_FAILED = "Sorry, I'm having trouble answering right now. Please send your message again."
REPHRASE = "Sorry, I didn't understand that. Could you say it another way?"
WHICH_RECIPE = "Which of the recipes would you like? Tell me its name or its number in the list."
RECIPE_UNAVAILABLE = "Sorry, I couldn't load that recipe right now. Please try again in a moment."
FALLBACK_ANSWER = "I can help you find a meal to cook. What are you in the mood for?"
_QUESTION_MARKS = "?？؟"  # also the full-width and the Arabic one


def first_question(reply: str) -> str:
    """A clarifying question as it is sent: the reply up to its first question mark (add-recipe-image D16).

    The model is asked for one question and sometimes writes two. A reply with one
    question mark, or none, comes back as it was.
    """
    ends = [reply.index(mark) for mark in _QUESTION_MARKS if mark in reply]
    return reply[: min(ends) + 1].strip() if ends else reply
GREETING = (
    "Hi, I'm TastyAI. Tell me what you feel like eating, and anything that matters: "
    "time, diet, ingredients to avoid."
)

# Comparison questions (add-recipe-comparison, design D10)
# Memory across sessions (add-session-memory, design D11, D12). Every line is written from typed values.
WELCOME_BACK = "Welcome back! Here is what I remember from earlier sessions:"
WELCOME_CLOSING = "Tell me if any of this has changed, or ask me to forget it. What would you like to eat today?"
REMEMBERED_OPENING = "Here is what I remember about you:"
REMEMBERED_CLOSING = (
    "I also keep the language we talk in. I don't keep your messages. "
    "Tell me if any of this has changed, or ask me to forget it."
)
NOTHING_REMEMBERED = (
    "I don't remember anything about you yet. When you tell me about your diet or the ingredients you avoid, "
    "or choose a recipe, I will remember it for next time."
)
FORGOTTEN = (
    "Done. I deleted everything I remembered about you: your diet, the ingredients you avoid, "
    "the recipes you chose and your earlier sessions. What you tell me from now on, I will remember again."
)
FORGET_FAILED = "Sorry, I couldn't delete what I remember about you right now. Please try again in a moment."
NOTHING_KEPT = "I keep nothing between sessions here: memory is switched off, so there is nothing to show or to forget."
DIET_WORDS = {"low_carb": "low-carb", "vegetarian": "vegetarian", "dairy_free": "dairy-free"}


def _diet_lines(restrictions: Sequence[str], avoid: Sequence[str]) -> list[str]:
    lines = []
    if restrictions:
        lines.append("- Diet: " + ", ".join(DIET_WORDS[name] for name in restrictions))
    if avoid:
        lines.append("- Ingredients to avoid: " + ", ".join(avoid))
    return lines


def _session_words(session: dict[str, Any], chosen: Sequence[dict[str, Any]]) -> str:
    """What happened in a session: what was looked for, and the recipes chosen in it."""
    parts = []
    if session.get("description"):
        parts.append(f'you looked for "{session["description"]}"')
    titles = [recipe["title"] for recipe in chosen if recipe.get("session_id") == session["session_id"]]
    if titles:
        parts.append("chose " + " and ".join(titles) if parts else "you chose " + " and ".join(titles))
    return " and ".join(parts)


def welcome(remembered: dict[str, Any]) -> str:
    """The first thing a returning person reads: what is remembered, and that it can be changed (D11).

    `remembered` is the person's memory as a plain record. A line with nothing to say is left out.
    """
    lines = [WELCOME_BACK]
    restrictions = [name for name in DIET_WORDS if remembered.get(name)]
    lines += _diet_lines(restrictions, remembered.get("avoid_ingredients") or [])
    chosen, sessions = remembered.get("chosen") or [], remembered.get("sessions") or []
    named: set[str] = set()
    if sessions:
        last = sessions[0]
        words = _session_words(last, chosen)
        if words:
            lines.append(f"- Last session ({last['started_at'][:10]}): {words}.")
            named = {recipe["id"] for recipe in chosen if recipe.get("session_id") == last["session_id"]}
    if chosen and chosen[0]["id"] not in named:
        lines.append(f"- Last recipe you chose: {chosen[0]['title']} ({chosen[0]['chosen_at'][:10]})")
    return "\n".join([*lines, WELCOME_CLOSING])


def remembered_reply(preferences: Preferences, remembered: dict[str, Any]) -> str:
    """The answer to "what do you remember about me?": the values in force, and what the file holds (D12)."""
    restrictions = [name for name in DIET_WORDS if getattr(preferences, name)]
    lines = _diet_lines(restrictions, preferences.avoid_ingredients)
    chosen, sessions = remembered.get("chosen") or [], remembered.get("sessions") or []
    if chosen:
        lines.append("- Recipes you chose:")
        lines += [f"  - {recipe['title']} ({recipe['chosen_at'][:10]})" for recipe in chosen]
    looked = [(s["started_at"][:10], s["description"]) for s in sessions if s.get("description")]
    if looked:
        lines.append("- What you looked for:")
        lines += [f'  - {date}: "{words}"' for date, words in looked]
    if not lines:
        return NOTHING_REMEMBERED
    return "\n".join([REMEMBERED_OPENING, *lines, REMEMBERED_CLOSING])


DEFAULT_COMPARISON_OPENING = "Here is what the catalog says:"
DEFAULT_COMPARISON_CLOSING = "Would you like the full recipe for one of them, or should I look for something different?"
# The sentences code falls back to: always English, so a translation must change them.
FIXED_SENTENCES = frozenset({DEFAULT_OPENING, DEFAULT_CLOSING, DEFAULT_COMPARISON_OPENING, DEFAULT_COMPARISON_CLOSING})
NOTHING_TO_COMPARE = (
    "I haven't suggested any recipes yet, so there is nothing to compare. "
    "Tell me what you feel like eating and I'll find some."
)
WHICH_TO_COMPARE = "Which recipes do you mean? Tell me their names or their numbers in the list."
COMPARE_FAILED = "Sorry, I couldn't compare the recipes right now. Please try again in a moment."
CAN_COMPARE = (
    "total time, servings, calories, protein, carbohydrates, fat, "
    "and whether a recipe is low-carb, vegetarian or dairy-free"
)
CANNOT_COMPARE = "I can't compare {thing}: the catalog has no information on it. I can compare " + CAN_COMPARE + "."
PREP_TIME_NOTE = "The catalog has total time only (preparation and cooking together), so that is what this shows."


def number(value: float) -> str:
    """A value as the catalog holds it, without a trailing .0"""
    return f"{round(float(value), 1):g}"


def nutrition_short(recipe: RecommendedRecipe) -> str:
    if not recipe.nutrition_known or recipe.kcal is None or recipe.carbs_g is None:
        return "nutrition not available"
    return f"{number(recipe.kcal)} kcal and {number(recipe.carbs_g)} g carbs per serving"


TIME_NOT_STATED = "time not stated"
TOTAL_TIME_NOT_STATED = "not stated in the recipe"


def time_short(time_known: bool, total_minutes: int | None) -> str:
    """A recipe's total time, or that the recipe does not state it. Never a number for unknown time."""
    return f"{total_minutes} min" if time_known and total_minutes is not None else TIME_NOT_STATED


def suggestion_line(position: int, recipe: RecommendedRecipe) -> str:
    time = time_short(recipe.time_known, recipe.total_minutes)
    return f"{position}. {recipe.title} - {time}, {nutrition_short(recipe)}. {recipe.reason}"


_LOOSENED = {
    "max_total_minutes": "I found nothing within {asked} minutes, so these suggestions take up to {used} minutes.",
    "max_carbs_g": (
        "I found nothing with {asked} g of carbohydrates or less per serving, so these suggestions have up to {used} g."
    ),
    "max_kcal": "I found nothing with {asked} kcal or less per serving, so these suggestions have up to {used} kcal.",
}


def loosened_note(loosened: list[LoosenedLimit]) -> str:
    return " ".join(
        _LOOSENED[item.limit].format(asked=number(item.asked), used=number(item.used)) for item in loosened
    )


FOUND_ONLY = "I found {count} {recipes} that {fit}."
AT_MOST = "I show at most {most} recipes at a time."


def count_note(asked: int | None, found: int) -> str:
    """What the reply says about the number of recipes, when the person asked for one (fix-evaluation-findings D6).

    Nothing when no number was asked for: with the default, a shorter list says nothing, as before.
    """
    if asked is None or asked < S.MIN_RECIPES_WANTED:
        return ""
    notes = []
    if found < min(asked, S.MAX_RECIPES_WANTED):
        notes.append(FOUND_ONLY.format(count=found, recipes="recipe" if found == 1 else "recipes", fit="fits" if found == 1 else "fit"))
    if asked > S.MAX_RECIPES_WANTED:
        notes.append(AT_MOST.format(most=S.MAX_RECIPES_WANTED))
    return " ".join(notes)


def suggestions_reply(opening: str, result: SearchResult, closing: str, asked: int | None = None) -> str:
    parts = [opening.strip() or DEFAULT_OPENING]
    if result.loosened:
        parts.append(loosened_note(result.loosened))
    parts.append("\n".join(suggestion_line(i, recipe) for i, recipe in enumerate(result.recipes, start=1)))
    note = count_note(asked, len(result.recipes))
    if note:
        parts.append(note)
    parts.append(closing.strip() or DEFAULT_CLOSING)
    return "\n\n".join(parts)


def comparison_reply(opening: str, body: str, closing: str) -> str:
    """A comparison written by code, between the two sentences the model wrote."""
    return "\n\n".join([opening.strip() or DEFAULT_COMPARISON_OPENING, body, closing.strip() or DEFAULT_COMPARISON_CLOSING])


def nothing_found_reply(preferences: Preferences) -> str:
    """No recipe fits: say so, and name one condition the person could relax."""
    if preferences.max_total_minutes is not None:
        hint = f"You could allow more than {preferences.max_total_minutes} minutes."
    elif preferences.max_carbs_g is not None:
        hint = f"You could allow more than {number(preferences.max_carbs_g)} g of carbohydrates per serving."
    elif preferences.max_kcal is not None:
        hint = f"You could allow more than {number(preferences.max_kcal)} kcal per serving."
    elif preferences.avoid_ingredients:
        hint = f"You could allow one of the ingredients you asked to avoid ({', '.join(preferences.avoid_ingredients)})."
    elif preferences.low_carb or preferences.vegetarian or preferences.dairy_free:
        hint = "You could drop one of the diet restrictions."
    else:
        hint = "You could describe the dish in a different way."
    return f"I couldn't find a recipe in the catalog that fits all of that. {hint}"


def full_recipe(record: dict[str, Any]) -> str:
    """The chosen recipe, complete, from the record `get_recipe` returned."""
    lines = [
        record["title"],
        "",
        "Total time: "
        + (
            f"{record['total_minutes']} min"
            if record.get("time_known") and record.get("total_minutes") is not None
            else TOTAL_TIME_NOT_STATED
        ),
        f"Servings: {record['servings']}",
    ]
    if record.get("nutrition_known") and record.get("kcal") is not None:
        lines.append(
            "Nutrition per serving (estimate): "
            f"{number(record['kcal'])} kcal, {number(record['protein_g'])} g protein, "
            f"{number(record['carbs_g'])} g carbohydrates, {number(record['fat_g'])} g fat"
        )
    else:
        lines.append("Nutrition: not available for this recipe.")
    lines += ["", "Ingredients:"]
    lines += [f"- {ingredient}" for ingredient in record.get("ingredients", [])]
    lines += ["", "Directions:"]
    lines += [f"{i}. {step}" for i, step in enumerate(record.get("directions", []), start=1)]
    if record.get("link"):
        lines += ["", f"Source: {record['link']}"]
    return "\n".join(lines)
