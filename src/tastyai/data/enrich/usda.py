"""USDA FoodData Central reference data and the ingredient-name mapping (design D9).

Two committed resources are produced from the downloaded USDA files, so the
pipeline itself never needs the raw USDA download:

- resources/usda_foods.csv     one row per food: kcal, protein, fat, carbs per 100 g
- resources/usda_portions.csv  household portions with their gram weights

and one committed, hand-reviewable mapping:

- resources/ingredient_usda_map.csv  ingredient name -> USDA food
"""

from __future__ import annotations

import re
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import polars as pl

from tastyai.data import settings as S
from tastyai.data.common import log
from tastyai.data.settings import RESOURCES_DIR, Paths

FOODS_CSV = RESOURCES_DIR / "usda_foods.csv"
PORTIONS_CSV = RESOURCES_DIR / "usda_portions.csv"
MAP_CSV = RESOURCES_DIR / "ingredient_usda_map.csv"

NUTRIENTS = {  # nutrient id -> column; the first id found wins for each column
    "kcal": (1008, 2048, 2047),
    "protein_g": (1003,),
    "fat_g": (1004,),
    "carbs_g": (1005, 1050),
}
# Categories that are prepared dishes or brands rather than ingredients.
EXCLUDED_CATEGORIES = {3, 21, 22, 24, 25, 26, 27}  # baby, fast food, meals, AI/AN, restaurant, branded, QC

# ---------------------------------------------------------------- download (task 8.1)


def download(paths: Paths) -> list[Path]:
    paths.usda.mkdir(parents=True, exist_ok=True)
    folders = []
    for url in (S.USDA_SR_LEGACY_URL, S.USDA_FOUNDATION_URL):
        zip_path = paths.usda / url.rsplit("/", 1)[1]
        if not zip_path.exists():
            log.info("usda: downloading %s", url)
            urllib.request.urlretrieve(url, zip_path)
        folder = paths.usda / zip_path.stem
        if not folder.exists():
            with zipfile.ZipFile(zip_path) as z:
                z.extractall(folder)
        folders.append(folder)
    return folders


def _table(folder: Path, name: str) -> pl.DataFrame:
    path = next(folder.rglob(name))
    return pl.read_csv(path, infer_schema=False)


# ---------------------------------------------------------------- reference tables


def _portion_unit(measure: str | None, modifier: str | None) -> str:
    """Normalize a USDA portion's unit: cup, tablespoon, ..., or its first word (clove, slice)."""
    text = " ".join(t for t in (measure, modifier) if t and t != "undetermined").lower()
    text = re.sub(r"[^a-z ]", " ", text).strip()
    for pattern, unit in (
        (r"^fl\s*oz|^fluid ounce", "fluid_ounce"),
        (r"^cups?\b", "cup"),
        (r"^(tbsp|tablespoons?)\b", "tablespoon"),
        (r"^(tsp|teaspoons?)\b", "teaspoon"),
        (r"^(oz|ounces?)\b", "ounce"),
        (r"^(lb|pounds?)\b", "pound"),
        (r"^(extra large|jumbo)\b", "large"),
    ):
        if re.search(pattern, text):
            return unit
    return text.split(" ")[0] if text else ""


def build_reference(paths: Paths) -> tuple[Path, Path]:
    """Write the compact foods and portions tables from the downloaded USDA files."""
    foods, nutrients, portions = [], [], []
    for folder in download(paths):
        food = _table(folder, "food.csv").filter(
            pl.col("data_type").is_in(["sr_legacy_food", "foundation_food"])
        )
        food = food.filter(~pl.col("food_category_id").cast(pl.Int64).is_in(list(EXCLUDED_CATEGORIES)))
        foods.append(food.select("fdc_id", "data_type", "description", "food_category_id"))
        nutrients.append(
            _table(folder, "food_nutrient.csv")
            .select("fdc_id", "nutrient_id", "amount")
            .join(food.select("fdc_id"), on="fdc_id")
        )
        units = _table(folder, "measure_unit.csv").rename({"id": "measure_unit_id", "name": "measure"})
        portions.append(
            _table(folder, "food_portion.csv")
            .join(food.select("fdc_id"), on="fdc_id")
            .join(units, on="measure_unit_id", how="left")
            .select("fdc_id", "amount", "measure", "modifier", "portion_description", "gram_weight")
        )
    food = pl.concat(foods)
    nut = pl.concat(nutrients).with_columns(
        pl.col("nutrient_id").cast(pl.Int64), pl.col("amount").cast(pl.Float64, strict=False)
    ).filter(pl.col("amount").is_not_null())
    for column, ids in NUTRIENTS.items():
        rank = {nid: i for i, nid in enumerate(ids)}  # lower rank = preferred nutrient id
        values = (
            nut.filter(pl.col("nutrient_id").is_in(ids))
            .with_columns(pl.col("nutrient_id").replace_strict(rank).alias("rank"))
            .sort("fdc_id", "rank")
            .group_by("fdc_id", maintain_order=True)
            .first()
            .select("fdc_id", pl.col("amount").alias(column))
        )
        food = food.join(values, on="fdc_id", how="left")
    food = (
        food.with_columns(pl.col("fdc_id").cast(pl.Int64), pl.col("food_category_id").cast(pl.Int64))
        .filter(pl.col("kcal").is_not_null() & pl.col("carbs_g").is_not_null())
        .with_columns(pl.col("protein_g").fill_null(0.0), pl.col("fat_g").fill_null(0.0))
        .sort("fdc_id")
    )
    portion = (
        pl.concat(portions)
        .with_columns(
            pl.col("fdc_id").cast(pl.Int64),
            pl.col("amount").cast(pl.Float64).fill_null(1.0),
            pl.col("gram_weight").cast(pl.Float64),
            pl.struct("measure", "modifier")
            .map_elements(lambda r: _portion_unit(r["measure"], r["modifier"] or r.get("portion_description")), return_dtype=pl.String)
            .alias("unit"),
        )
        .filter(pl.col("gram_weight") > 0)
        .join(food.select("fdc_id"), on="fdc_id")
        .select("fdc_id", "amount", "unit", "modifier", "gram_weight")
        .sort("fdc_id", "unit", "gram_weight")
    )
    RESOURCES_DIR.mkdir(parents=True, exist_ok=True)
    food.write_csv(FOODS_CSV)
    portion.write_csv(PORTIONS_CSV)
    log.info("usda: %s foods, %s portions", food.height, portion.height)
    return FOODS_CSV, PORTIONS_CSV


def load_foods() -> pl.DataFrame:
    return pl.read_csv(FOODS_CSV)


def load_portions() -> pl.DataFrame:
    return pl.read_csv(PORTIONS_CSV, schema_overrides={"modifier": pl.String})


# ---------------------------------------------------------------- name normalization

_CONTAINERS = r"^(?:pkgs?|packages?|cans?|jars?|boxes?|bags?|containers?|envs?|envelopes?|bottles?|cartons?|tubs?)\b\.?\s*"
_DESCRIPTORS = {
    "fresh", "large", "medium", "small", "boneless", "skinless", "chopped", "diced", "minced",
    "sliced", "shredded", "grated", "softened", "melted", "packed", "firmly", "lightly", "finely",
    "coarsely", "thinly", "cold", "warm", "hot", "cooked", "uncooked", "whole", "ground fresh",
    "extra", "virgin", "light", "dark", "pure", "plain", "regular", "good", "quality", "organic",
    "boned", "halved", "peeled", "seeded", "cubed", "beaten", "divided", "optional", "the",
}


def normalize_name(name: str) -> str:
    text = name.lower().strip()
    text = re.sub(_CONTAINERS, "", text)
    text = re.sub(r"[^a-z\s\-']", " ", text)
    words = [w for w in text.replace("-", " ").split() if w not in _DESCRIPTORS]
    return " ".join(words)


def _singular(word: str) -> str:
    for suffix, repl in (("ies", "y"), ("oes", "o"), ("ches", "ch"), ("shes", "sh"), ("ses", "s"), ("s", "")):
        if word.endswith(suffix) and len(word) > len(suffix) + 2:
            return word[: -len(suffix)] + repl
    return word


def lookup_keys(name: str) -> list[str]:
    """Keys tried in order: the name, its singular, then without leading words."""
    words = normalize_name(name).split()
    keys: list[str] = []
    for start in range(len(words)):
        tail = words[start:]
        if not tail:
            continue
        keys.append(" ".join(tail))
        keys.append(" ".join(tail[:-1] + [_singular(tail[-1])]))
    return list(dict.fromkeys(k for k in keys if k))


# ---------------------------------------------------------------- mapping (task 8.3)


# Words that mark the plain, default form of a food ("Sugars, granulated", "Egg, whole, raw").
_GENERIC = {"raw", "granulated", "all-purpose", "whole", "table", "fresh", "salted", "plain", "regular", "ground", "white"}
# Words that mark a substitute or special variant the recipe did not ask for.
_VARIANT = {
    "substitute", "imitation", "meatless", "tofu", "lunchmeat", "low", "reduced", "light", "lite",
    "fat-free", "nonfat", "free", "diet", "babyfood", "infant", "toddler", "dehydrated", "powder",
    "frozen", "canned", "sweetened", "unenriched", "industrial", "commercial", "restaurant", "human",
    "dried", "dry", "pancake", "bread", "pastry", "bun", "breaded", "deli", "roll", "steak", "cholesterol",
    "goat", "sheep", "turkey", "cube", "condensed", "prepackaged", "spread", "baby", "kernel", "spelt",
    "oil", "candy", "candie", "chocolate", "loaf", "relish", "drink", "green", "nestle", "buttermilk",
}
# Category words USDA puts before the food's own name ("Spices, cinnamon, ground").
_PREFIXES = {
    "spice", "soup", "sauce", "leavening", "agent", "alcoholic", "beverage", "crustacean",
    "mollusk", "fish", "nut", "seed", "cheese", "cream", "sugar", "flour", "salad", "dressing", "vinegar",
}
# Names that mean one specific food in a recipe (the query used to find it in USDA).
GENERIC_ALIASES = {
    "oil": "soybean oil salad or cooking",
    "eggs": "whole egg raw",
    "egg": "whole egg raw",
    "white sugar": "granulated sugar",
    "sour cream": "sour cream full fat",
    "corn": "sweet yellow corn raw",
    "spaghetti": "pasta dry enriched",
    "pasta": "pasta dry enriched",
    "lasagna noodles": "pasta dry enriched",
    "elbow macaroni": "pasta dry enriched",
    "macaroni": "pasta dry enriched",
    "hamburger": "ground beef raw",
    "black olives": "ripe olives",
    "bay leaves": "bay leaf",
    "mint": "spearmint fresh",
    "mint leaves": "spearmint fresh",
    "dry mustard": "ground mustard seed",
    "lemon zest": "lemon peel raw",
    "orange juice": "orange juice raw",
    "tomato sauce": "canned tomato sauce",
    "coconut": "dried shredded coconut meat",
    "vegetable oil": "soybean oil salad or cooking",
    "pepper": "black pepper",
    "flour": "all-purpose wheat flour",
    "all purpose flour": "all-purpose wheat flour",
    "all-purpose flour": "all-purpose wheat flour",
    "potatoes": "potatoes flesh and skin raw",
    "potato": "potatoes flesh and skin raw",
    "milk": "whole milk",
    "bacon": "pork cured bacon",
    "chicken": "chicken broilers or fryers meat only raw",
    "chicken breasts": "chicken broilers or fryers breast meat only raw",
    "chicken breast": "chicken broilers or fryers breast meat only raw",
    "mayonnaise": "salad dressing mayonnaise regular",
    "basil leaves": "basil fresh",
}
_WORD = re.compile(r"[a-z]+(?:-[a-z]+)*")


def _words(text: str) -> list[str]:
    return [_singular(w) for w in _WORD.findall(text.lower())]


def _main_names(description: str) -> list[set[str]]:
    """Ways to read the food's own name: the first comma part and, when that part is a
    category ("Spices", "Cream"), the next part alone and both together."""
    parts = [set(_words(p)) for p in description.split(",")]
    names = [parts[0]]
    if len(parts) > 1 and parts[0] and parts[0] <= _PREFIXES:
        names += [parts[1], parts[0] | parts[1]]
    return names


def _lexical_score(name_words: list[str], description: str) -> float:
    """Reward descriptions that are the plain form of exactly this food."""
    desc_words = _words(description)
    desc_set = set(desc_words)
    mains = _main_names(description)
    coverage = sum(w in desc_set for w in name_words) / len(name_words)
    extra = desc_set - set(name_words)
    core = set(name_words) - _GENERIC  # "whole milk" names the food "Milk, whole"
    exact = set(name_words) in mains or (bool(core) and core in mains)
    head_in_main = any(name_words[-1] in m for m in mains)
    return (
        0.35 * coverage
        + (0.15 if exact else 0.10 if head_in_main else 0.0)
        + 0.04 * len(extra & _GENERIC)
        - 0.12 * len(extra & _VARIANT)
        - 0.01 * len(extra)
    )


def build_mapping(name_counts: pl.DataFrame, embed, size: int = S.USDA_MAP_SIZE) -> pl.DataFrame:
    """Map the most frequent ingredient names to USDA foods.

    Candidates are the descriptions that contain the name's head noun plus the 30
    most similar by embedding; each is scored by embedding similarity plus a
    lexical score (all words present, head noun first, generic form preferred,
    substitutes and variants penalized). `embed(list[str]) -> np.ndarray` returns
    L2-normalized vectors.
    """
    foods = load_foods()
    top = name_counts.sort(["occurrences", "name"], descending=[True, False]).head(size)
    total = name_counts["occurrences"].sum()
    descriptions = foods["description"].to_list()
    by_word: dict[str, set[int]] = {}
    for i, d in enumerate(descriptions):
        for w in set(_words(d)):
            by_word.setdefault(w, set()).add(i)
    food_vecs = embed([d.lower() for d in descriptions])
    names = top["name"].to_list()
    queries = [GENERIC_ALIASES.get(n, n) for n in names]
    sims = embed(queries) @ food_vecs.T
    best_ids, best_sims = [], []
    for r, name in enumerate(queries):
        name_words = _words(name) or [name]
        candidates = by_word.get(name_words[-1], set()) | set(np.argsort(-sims[r])[:30].tolist())
        best = max(candidates, key=lambda i: (sims[r, i] + _lexical_score(name_words, descriptions[i]), -i))
        best_ids.append(best)
        best_sims.append(round(float(sims[r, best]), 3))
    return top.with_columns(
        (pl.col("occurrences").cum_sum() / total).round(4).alias("cumulative_share"),
        pl.Series("fdc_id", foods["fdc_id"].gather(best_ids).to_list()),
        pl.Series("usda_description", [descriptions[i] for i in best_ids]),
        pl.Series("similarity", best_sims),
        pl.lit(False).alias("reviewed"),
    )


def load_mapping() -> dict[str, int]:
    if not MAP_CSV.exists():
        raise FileNotFoundError(f"{MAP_CSV} is missing. Run `tastyai-data build-usda-map` first.")
    df = pl.read_csv(MAP_CSV).filter(pl.col("fdc_id").is_not_null())
    return dict(zip(df["name"].to_list(), df["fdc_id"].to_list(), strict=True))
