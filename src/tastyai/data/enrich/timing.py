"""Estimated total time from the directions (design D7, spec "Estimate total time").

Total = cooking durations stated in the directions + a preparation estimate.
Durations in a step that runs in parallel ("Meanwhile, ...") are not added.
"""

from __future__ import annotations

import re

from tastyai.data import settings as S

_NUMBER = r"(\d+(?:\.\d+)?|\d+\s+\d/\d|\d/\d|one|two|three|four|five|six|eight|ten|twelve|fifteen|twenty|thirty|forty|forty-five|sixty)"
_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "eight": 8, "ten": 10,
    "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "forty-five": 45,
    "sixty": 60,
}
_DURATION = re.compile(
    rf"\b{_NUMBER}(?:\s*(?:-|to|or)\s*{_NUMBER})?\s*(hours?|hrs?|minutes?|mins?)\b\.?",
    re.IGNORECASE,
)
_OVERNIGHT = re.compile(r"\bovernight\b", re.IGNORECASE)
_PARALLEL = re.compile(r"^\s*(?:meanwhile|while)\b", re.IGNORECASE)


def _value(text: str | None) -> float:
    if not text:
        return 0.0
    text = text.lower().strip()
    if text in _WORDS:
        return float(_WORDS[text])
    if " " in text:  # "1 1/2"
        whole, frac = text.split()
        num, den = frac.split("/")
        return float(whole) + float(num) / float(den)
    if "/" in text:
        num, den = text.split("/")
        return float(num) / float(den)
    return float(text)


def step_minutes(step: str) -> float:
    """Minutes stated in one step; ranges count at their upper end ("10-15 minutes" -> 15)."""
    total = 0.0
    for m in _DURATION.finditer(step):
        amount = _value(m.group(2)) or _value(m.group(1))
        total += amount * (60 if m.group(3).lower().startswith("h") else 1)
    if _OVERNIGHT.search(step):
        total += S.OVERNIGHT_MINUTES
    return total


def cooking_minutes(directions: list[str]) -> float:
    return sum(step_minutes(s) for s in directions if not _PARALLEL.match(s))


def prep_minutes(n_ingredients: int) -> int:
    return min(S.PREP_BASE_MINUTES + S.PREP_PER_INGREDIENT_MINUTES * n_ingredients, S.PREP_MAX_MINUTES)


def total_minutes(directions: list[str], n_ingredients: int) -> int:
    return int(round(cooking_minutes(directions) + prep_minutes(n_ingredients)))
