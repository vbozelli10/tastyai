"""Short description from a template (design D12)."""

from __future__ import annotations

from tastyai.data import keywords as K

_METHODS = [(phrase, K.py_word_regex(terms)) for phrase, terms in K.METHODS]
_STAPLES = {
    "salt", "pepper", "black pepper", "water", "oil", "vegetable oil", "cooking spray", "ice",
    "salt and pepper", "pam",
}
_MEAL_PHRASE = {
    "dinner": "main dish", "side": "side dish", "dessert": "dessert", "breakfast": "breakfast dish",
    "soup": "soup", "salad": "salad", "sauce": "sauce", "bread": "bread", "appetizer": "appetizer",
    "drink": "drink", "other": "dish",
}
_CUISINE_NAME = {"middle_eastern": "Middle Eastern"}


def cooking_method(directions: list[str]) -> str | None:
    text = " ".join(directions)
    for phrase, pattern in _METHODS:
        if pattern.search(text):
            return phrase
    return None


def main_ingredients(ner: list[str], n: int = 3) -> list[str]:
    seen: list[str] = []
    for name in ner:
        key = name.strip().lower()
        if key and key not in _STAPLES and key not in seen:
            seen.append(key)
        if len(seen) == n:
            break
    return seen


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def describe(cuisine: str, meal_type: str, ner: list[str], directions: list[str], minutes: int | None) -> str:
    """One sentence on the dish. `minutes` is None when the time is unknown: no time is given then."""
    dish = _MEAL_PHRASE.get(meal_type, "dish")
    if cuisine != "other":
        dish = f"{_CUISINE_NAME.get(cuisine, cuisine.title())} {dish}"
    text = dish[0].upper() + dish[1:]
    ingredients = main_ingredients(ner)
    if ingredients:
        text += f" made with {_join(ingredients)}"
    method = cooking_method(directions)
    text += f", cooked {method}" if method else ", no cooking needed"
    return text + (f", ready in about {minutes} minutes." if minutes is not None else ".")
