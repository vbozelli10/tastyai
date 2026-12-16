"""Ingredient parsing, gram conversion and nutrition per serving (design D8, D9).

Each ingredient line is parsed into (food name, amounts) with ingredient-parser-nlp,
the name is mapped to a USDA food, the amount is converted to grams, and the
recipe's totals are divided by its servings. Nutrition is "unknown" when fewer
than 70% of the recipe's ingredient lines can be matched (spec).
"""

from __future__ import annotations

import os
import re
import statistics
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from fractions import Fraction

import polars as pl

from tastyai.data import settings as S
from tastyai.data.enrich import usda

# ---------------------------------------------------------------- units

MASS_G = {"gram": 1.0, "kilogram": 1000.0, "milligram": 0.001, "ounce": 28.3495, "pound": 453.592}
VOLUME_ML = {
    "cup": 236.588, "tablespoon": 14.787, "teaspoon": 4.929, "fluid_ounce": 29.574,
    "pint": 473.176, "quart": 946.353, "gallon": 3785.41, "milliliter": 1.0, "liter": 1000.0,
    "deciliter": 100.0, "dessertspoon": 10.0,
}
# Grams for count units when USDA has no matching portion for the food.
COUNT_DEFAULT_G = {
    "clove": 3.0, "slice": 28.0, "stick": 113.0, "can": 400.0, "package": 250.0, "jar": 450.0,
    "bottle": 350.0, "box": 400.0, "envelope": 28.0, "packet": 28.0, "container": 450.0,
    "carton": 950.0, "head": 500.0, "bunch": 100.0, "dash": 0.3, "pinch": 0.3, "sprig": 1.0,
    "piece": 50.0, "large": 150.0, "medium": 110.0, "small": 70.0, "stalk": 40.0, "handful": 30.0,
    "bag": 450.0, "loaf": 450.0, "leaf": 0.5, "drop": 0.05, "sheet": 20.0, "strip": 15.0,
    "ear": 100.0, "splash": 5.0, "sprinkle": 0.5, "fillet": 150.0, "breast": 175.0, "thigh": 110.0,
    "": 100.0,
}
_UNIT_ALIASES = {
    "cloves": "clove", "slices": "slice", "sticks": "stick", "cans": "can", "packages": "package",
    "pkg": "package", "pkgs": "package", "jars": "jar", "bottles": "bottle", "boxes": "box",
    "env": "envelope", "envelopes": "envelope", "packets": "packet", "containers": "container",
    "cartons": "carton", "heads": "head", "bunches": "bunch", "dashes": "dash", "pinches": "pinch",
    "sprigs": "sprig", "pieces": "piece", "fl oz": "fluid_ounce", "fluid ounce": "fluid_ounce",
}


_IRREGULAR = {"leaves": "leaf", "loaves": "loaf", "ribs": "stalk", "rib": "stalk", "stalks": "stalk"}


def normalize_unit(unit: object) -> str:
    """"large cloves" -> "clove", "Tbsps" stays tablespoon (the parser already maps it)."""
    text = str(unit or "").strip().lower().rstrip(".")
    if text in _UNIT_ALIASES:
        return _UNIT_ALIASES[text]
    if text in MASS_G or text in VOLUME_ML:
        return text
    word = text.split()[-1] if text else ""  # drop size words: "thin slices" -> "slices"
    if word in _IRREGULAR:
        return _IRREGULAR[word]
    word = _UNIT_ALIASES.get(word, word)
    if word.endswith("s") and word[:-1] in COUNT_DEFAULT_G:
        word = word[:-1]
    return word


# ---------------------------------------------------------------- parsing (task 8.2)


@dataclass(frozen=True)
class ParsedLine:
    name: str  # first food name, as written
    quantity: float | None
    unit: str  # normalized unit ("" when the amount is a plain count)
    multiplier: float  # "2 (16 oz.) pkg." -> 2 packages of 16 oz
    size: str  # "large", "medium", "small" or ""


def _to_float(value: object) -> float | None:
    if isinstance(value, (int, float, Fraction)):
        return float(value)
    try:
        return float(Fraction(str(value)))
    except (ValueError, ZeroDivisionError):
        return None


def parse_line(line: str) -> ParsedLine:
    from ingredient_parser import parse_ingredient  # imported lazily: slow to load

    p = parse_ingredient(line)
    name = p.name[0].text if p.name else ""
    amounts = []
    for a in p.amount:
        for sub in getattr(a, "amounts", None) or [a]:  # composite "1 lb 2 oz"
            amounts.append((_to_float(sub.quantity), normalize_unit(sub.unit)))
    size = (p.size.text.lower() if p.size else "").strip()
    # Prefer an amount with a mass or volume unit; a preceding plain count multiplies it.
    for i, (q, u) in enumerate(amounts):
        if u in MASS_G or u in VOLUME_ML:
            mult = amounts[0][0] if i > 0 and amounts[0][1] == "" and amounts[0][0] else 1.0
            return ParsedLine(name, q, u, mult, size)
    if amounts:
        q, u = amounts[0]
        return ParsedLine(name, q, u, 1.0, size)
    return ParsedLine(name, None, "", 1.0, size)


def _parse_many(lines: list[str]) -> list[tuple]:
    out = []
    for line in lines:
        try:
            p = parse_line(line)
            out.append((line, p.name, p.quantity, p.unit, p.multiplier, p.size))
        except Exception:  # a single unparseable line must not stop the run
            out.append((line, "", None, "", 1.0, ""))
    return out


def parse_unique_lines(lines: list[str], workers: int | None = None) -> pl.DataFrame:
    """Parse each distinct line once, in parallel. Returns one row per distinct line."""
    unique = sorted(set(lines))
    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    chunks = [unique[i : i + 2000] for i in range(0, len(unique), 2000)]
    rows: list[tuple] = []
    if workers == 1 or len(chunks) == 1:
        for chunk in chunks:
            rows.extend(_parse_many(chunk))
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for part in pool.map(_parse_many, chunks):
                rows.extend(part)
    return pl.DataFrame(
        rows,
        schema={"line": pl.String, "name": pl.String, "quantity": pl.Float64, "unit": pl.String,
                "multiplier": pl.Float64, "size": pl.String},
        orient="row",
    )


# ---------------------------------------------------------------- grams (task 8.5)


class GramConverter:
    """Converts a parsed line for a given USDA food into grams."""

    def __init__(self, portions: pl.DataFrame | None = None):
        portions = usda.load_portions() if portions is None else portions
        self._g_per_ml: dict[int, float] = {}
        self._count_g: dict[tuple[int, str], float] = {}
        per_ml: dict[int, list[float]] = {}
        for fdc_id, amount, unit, _modifier, grams in portions.iter_rows():
            amount = amount or 1.0
            if unit in VOLUME_ML:
                per_ml.setdefault(fdc_id, []).append(grams / (amount * VOLUME_ML[unit]))
            elif unit and unit not in MASS_G:
                self._count_g.setdefault((fdc_id, unit), grams / amount)
        self._g_per_ml = {k: statistics.median(v) for k, v in per_ml.items()}

    def grams(self, fdc_id: int, quantity: float | None, unit: str, multiplier: float = 1.0, size: str = "") -> float:
        if quantity is None:  # "salt to taste": negligible amount
            return 0.0
        q = quantity * (multiplier or 1.0)
        if unit in MASS_G:
            return q * MASS_G[unit]
        if unit in VOLUME_ML:
            return q * VOLUME_ML[unit] * self._g_per_ml.get(fdc_id, 1.0)
        for key in (unit, size, "medium", "large", "small", "piece", "unit", "each", "whole", "fruit", "item"):
            if key and (fdc_id, key) in self._count_g:
                return q * self._count_g[(fdc_id, key)]
        return q * COUNT_DEFAULT_G.get(unit or size, COUNT_DEFAULT_G[""])


# ---------------------------------------------------------------- per recipe (task 8.6)

NUTRITION_FIELDS = ("kcal", "protein_g", "carbs_g", "fat_g")
_SERVINGS = re.compile(
    r"\b(?:serves|servings?:?|yields?:?|makes)\s*(?:about\s*)?(\d{1,2})(?:\s*(?:-|to)\s*(\d{1,2}))?"
    r"|(\d{1,2})(?:\s*(?:-|to)\s*\d{1,2})?\s+servings\b",
    re.IGNORECASE,
)


def servings_from_directions(directions: list[str]) -> int | None:
    """Servings stated in the directions ("Serves 4", "Yields 6 servings"), if any."""
    for step in directions:
        m = _SERVINGS.search(step)
        if m:
            n = int(m.group(1) or m.group(3))
            if S.MIN_SERVINGS <= n <= 50:
                return n
    return None


def estimate_servings(directions: list[str], total_grams: float | None) -> tuple[int, str]:
    """Servings and where the number came from: stated, weight or default (D8)."""
    stated = servings_from_directions(directions)
    if stated:
        return stated, "stated"
    if total_grams:
        n = round(total_grams / S.GRAMS_PER_SERVING)
        return min(max(n, S.MIN_SERVINGS), S.MAX_SERVINGS), "weight"
    return S.DEFAULT_SERVINGS, "default"


@dataclass
class RecipeNutrition:
    matched_share: float
    total_grams: float
    totals: dict[str, float]
    known: bool


def recipe_nutrition(
    lines: list[ParsedLine], mapping: dict[str, int], foods: dict[int, dict[str, float]], conv: GramConverter
) -> RecipeNutrition:
    totals = dict.fromkeys(NUTRITION_FIELDS, 0.0)
    matched = 0
    grams_total = 0.0
    counted = [p for p in lines if p.name]
    for p in counted:
        fdc_id = next((mapping[k] for k in usda.lookup_keys(p.name) if k in mapping), None)
        if fdc_id is None or fdc_id not in foods:
            continue
        matched += 1
        g = conv.grams(fdc_id, p.quantity, p.unit, p.multiplier, p.size)
        grams_total += g
        for field in NUTRITION_FIELDS:
            totals[field] += foods[fdc_id][field] * g / 100.0
    share = matched / len(counted) if counted else 0.0
    return RecipeNutrition(share, grams_total, totals, share >= S.NUTRITION_MIN_MATCH_SHARE)


def per_serving(n: RecipeNutrition, servings: int) -> dict[str, float | None]:
    if not n.known:
        return {"nutrition_known": False, **dict.fromkeys(NUTRITION_FIELDS)}
    return {"nutrition_known": True, **{f: round(v / servings, 1) for f, v in n.totals.items()}}
