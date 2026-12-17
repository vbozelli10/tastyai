"""Estimated total time from the directions.

Total = cooking durations stated in the directions + a preparation estimate
(design D7, spec "Estimate total time"). Durations in a step that runs in
parallel ("Meanwhile, ...") are not added.

The time is unknown, with no number, when the directions cook or wait but no
duration can be read, when a duration has no amount ("several hours"), or when
a main dish has directions that cook nothing: change fix-unreliable-total-time,
D1 to D5.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from tastyai.data import keywords as K
from tastyai.data import settings as S

_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "forty-five": 45,
    "sixty": 60,
}  # fmt: skip
_NUMBER = r"(\d+\s+\d/\d|\d/\d|\d*\.\d+|\d+|" + "|".join(sorted(_WORDS, key=len, reverse=True)) + ")"
_UNIT = r"(hours?|hrs?|minutes?|mins?|seconds?|secs?)"
_LONG_UNIT = r"(?:hours?|hrs?)"
_BETWEEN = r"(?:more|full|additional|extra|whole)"  # "15 more minutes", "1 full hour"

# "10 minutes", "10-15 minutes", "1 to 1 1/2 hours", "ten minutes", "15 more minutes"
_DURATION = re.compile(
    rf"(?<![\w/.])(?:{_NUMBER}\s*(?:-|to|or)\s*)?{_NUMBER}(?:\s+{_BETWEEN})?[\s-]*{_UNIT}\b", re.IGNORECASE
)
# "an hour", "a minute", "another hour", "half an hour", "a half hour"
_ARTICLE = re.compile(
    rf"\b(?:(half)[\s-]+(?:an?\s+)?|an?\s+(half)[\s-]+|(?:an?|another)\s+(?:{_BETWEEN}\s+)?){_UNIT}\b",
    re.IGNORECASE,
)
_AND_A_HALF = re.compile(rf"\b{_UNIT}\s+and\s+(?:a|one)\s+half\b", re.IGNORECASE)  # "an hour and a half"
_SOME = r"(?:several|a\s+few|few|(?:a\s+)?couple(?:\s+of)?|some|many)\s+(?:more\s+)?"
_VAGUE_MINUTES = re.compile(rf"\b{_SOME}(?:minutes?|mins?)\b", re.IGNORECASE)  # counts as S.VAGUE_MINUTES
_VAGUE_HOURS = re.compile(rf"\b{_SOME}{_LONG_UNIT}\b", re.IGNORECASE)  # no amount: the time is unknown
_OVERNIGHT = re.compile(r"\bover\s?night\b", re.IGNORECASE)
_PARALLEL = re.compile(r"^\s*(?:meanwhile|while)\b", re.IGNORECASE)

# Typing problems in the dataset, repaired before a step is read (D3).
_BEFORE_UNIT = rf"(?=\s*(?:(?:-|to|or)\s*[\dlIO]+\s*)?(?:{_BETWEEN}\s+)?{_UNIT}\b)"
_LETTER_DIGITS = re.compile(rf"(?<![A-Za-z])(?:[lI][O0\d]+|\d+[lIO][lIO\d]*){_BEFORE_UNIT}")  # "l0 hours", "3O minutes"
_GLUED_FRACTION = re.compile(r"(?<![\d/.])(\d{1,2})([1-7]/[2348])(?![\d/])")  # "11/2 hours" is 1 1/2
_HYPHEN_FRACTION = re.compile(r"(?<![\d/.])(\d+)-(\d/\d)(?![\d/])")  # "1-1/2 hours" is 1 1/2
_SLASH_RANGE = re.compile(rf"(?<![\d/.])(\d{{1,3}})/(\d{{2,3}})(?=\s*{_UNIT}\b)")  # "15/20 minutes"

_TAKES_TIME = re.compile(
    K.py_word_regex(K.COOKING_TERMS + K.WAITING_TERMS + K.COOKWARE_TERMS).pattern
    + r"|°|\bbrown\b(?!\s+(?:" + "|".join(K.BROWN_INGREDIENTS) + r")\b)",
    re.IGNORECASE,
)

STATED, PREPARATION = "stated", "preparation"  # the time is known
NO_DURATION, NO_AMOUNT, NO_COOKING = "no_duration", "no_amount", "no_cooking"  # the time is unknown
TIME_SOURCES = (STATED, PREPARATION, NO_DURATION, NO_AMOUNT, NO_COOKING)


@dataclass(frozen=True)
class TimeEstimate:
    minutes: int | None  # None when the time is unknown
    source: str  # one of TIME_SOURCES

    @property
    def known(self) -> bool:
        return self.minutes is not None


def repair(step: str) -> str:
    """Undo the typing problems that hide a duration: "l0 hours", "11/2 hours", "15/20 minutes"."""
    step = _LETTER_DIGITS.sub(lambda m: m.group(0).replace("l", "1").replace("I", "1").replace("O", "0"), step)
    step = _HYPHEN_FRACTION.sub(r"\1 \2", step)
    step = _GLUED_FRACTION.sub(lambda m: m.group(0) if int(m.group(1)) == 0 else f"{m.group(1)} {m.group(2)}", step)
    return _SLASH_RANGE.sub(r"\1 to \2", step)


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
        return float(num) / float(den) if float(den) else 0.0
    return float(text)


def _minutes_per(unit: str) -> float:
    unit = unit.lower()
    return 60.0 if unit.startswith("h") else 1 / 60 if unit.startswith("s") else 1.0


def step_minutes(step: str) -> float:
    """Minutes stated in one step; ranges count at their upper end ("10-15 minutes" -> 15)."""
    step = repair(step)
    total = sum(0.5 * _minutes_per(m.group(1)) for m in _AND_A_HALF.finditer(step))

    def numbered(m: re.Match[str]) -> str:
        nonlocal total
        total += _value(m.group(2)) * _minutes_per(m.group(3))
        return " "

    rest = _DURATION.sub(numbered, step)
    for m in _ARTICLE.finditer(rest):
        total += (0.5 if m.group(1) or m.group(2) else 1.0) * _minutes_per(m.group(3))
    total += S.VAGUE_MINUTES * len(_VAGUE_MINUTES.findall(rest))
    if _OVERNIGHT.search(rest):
        total += S.OVERNIGHT_MINUTES
    return total


def cooking_minutes(directions: list[str]) -> float:
    return sum(step_minutes(s) for s in directions if not _PARALLEL.match(s))


def prep_minutes(n_ingredients: int) -> int:
    return min(S.PREP_BASE_MINUTES + S.PREP_PER_INGREDIENT_MINUTES * n_ingredients, S.PREP_MAX_MINUTES)


def has_duration_without_amount(directions: list[str]) -> bool:
    """"Simmer several hours": a long duration is stated, but not how long."""
    return any(_VAGUE_HOURS.search(repair(s)) for s in directions)


def cooks_or_waits(directions: list[str]) -> bool:
    """The directions bake, simmer, chill, marinate...: there is more to it than preparation."""
    return any(_TAKES_TIME.search(s) for s in directions)


def estimate(directions: list[str], n_ingredients: int) -> TimeEstimate:
    """Total time, or unknown with the reason (D2)."""
    if has_duration_without_amount(directions):
        return TimeEstimate(None, NO_AMOUNT)
    stated = any(step_minutes(s) > 0 for s in directions)  # a "Meanwhile" step is a duration too
    if not stated and cooks_or_waits(directions):
        return TimeEstimate(None, NO_DURATION)
    minutes = int(round(cooking_minutes(directions) + prep_minutes(n_ingredients)))
    return TimeEstimate(minutes, STATED if stated else PREPARATION)


def for_meal_type(estimate: TimeEstimate, meal_type: str) -> TimeEstimate:
    """A main dish whose directions cook nothing: the directions are incomplete (D2, third case)."""
    if estimate.source == PREPARATION and meal_type in S.MAIN_DISH_MEAL_TYPES:
        return TimeEstimate(None, NO_COOKING)
    return estimate


def total_minutes(directions: list[str], n_ingredients: int) -> int | None:
    """Total time in minutes, or None when it is unknown."""
    return estimate(directions, n_ingredients).minutes
