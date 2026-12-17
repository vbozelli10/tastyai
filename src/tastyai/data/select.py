"""Stage 6 — final selection of the catalog (design D6, step 2).

All demo-eligible recipes (Italian, dinner, low-carb) are taken first, then the
remaining slots are shared across (cuisine, meal type) strata ∝ sqrt(size),
which caps how much any one cuisine or meal type can take.
"""

from __future__ import annotations

from pathlib import Path

import polars as pl

from tastyai.data import settings as S
from tastyai.data.common import log, require, write_parquet, write_stats
from tastyai.data.pool import sqrt_allocation
from tastyai.data.settings import Paths

CATALOG_COLUMNS = [
    "id", "raw_id", "title", "description", "ingredients", "directions", "ingredient_names",
    "link", "source", "cuisine", "cuisine_source", "meal_type",
    "time_known", "total_minutes", "time_source", "servings", "servings_source",
    "nutrition_known", "kcal", "protein_g", "carbs_g", "fat_g", "nutrition_match_share",
    "low_carb", "vegetarian", "dairy_free",
]


def demo_eligible_expr() -> pl.Expr:
    return (pl.col("cuisine") == "italian") & (pl.col("meal_type") == "dinner") & pl.col("low_carb")


def demo_coverage(df: pl.DataFrame) -> dict[str, object]:
    eligible = df.filter(demo_eligible_expr())
    # unknown time is never quick (fix-unreliable-total-time D6)
    quick = eligible.filter(pl.col("time_known") & (pl.col("total_minutes") <= S.DEMO_QUICK_MAX_MINUTES)).height
    return {
        "italian_low_carb_dinners": eligible.height,
        "of_which_quick": quick,
        "ok": eligible.height >= S.DEMO_MIN_ITALIAN_LOW_CARB_DINNERS and quick >= S.DEMO_MIN_QUICK,
    }


def select_catalog(df: pl.DataFrame, size: int, seed: int) -> pl.DataFrame:
    df = df.sort("raw_id")
    if df.height <= size:
        return df
    eligible = df.filter(demo_eligible_expr())
    rest = df.join(eligible.select("raw_id"), on="raw_id", how="anti")
    sizes = {(c, m): n for c, m, n in rest.group_by("cuisine", "meal_type").len().iter_rows()}
    alloc = sqrt_allocation(sizes, size - eligible.height)
    parts = [eligible]
    for (c, m), n in sorted(alloc.items()):
        if n:
            stratum = rest.filter((pl.col("cuisine") == c) & (pl.col("meal_type") == m))
            parts.append(stratum.sample(n=n, seed=seed).sort("raw_id"))
    return pl.concat(parts).sort("raw_id")


def to_catalog(df: pl.DataFrame) -> pl.DataFrame:
    return df.rename({"NER": "ingredient_names"}).select(CATALOG_COLUMNS)


def run(paths: Paths, size: int = S.CATALOG_SIZE) -> Path:
    src = require(paths.stage_output("enriched"), "Run the enrich stage first.")
    catalog = to_catalog(select_catalog(pl.read_parquet(src), size, S.RANDOM_SEED))
    coverage = demo_coverage(catalog)
    if coverage["ok"]:
        log.info("select: %s recipes; demo coverage %s", f"{catalog.height:,}", coverage)
    else:
        log.warning("select: demo coverage NOT met: %s", coverage)
    write_parquet(catalog, paths.catalog)
    write_stats(
        paths,
        "select",
        {
            "rows": catalog.height,
            "demo_coverage": coverage,
            "by_cuisine": dict(catalog.group_by("cuisine").len().sort("cuisine").iter_rows()),
            "by_meal_type": dict(catalog.group_by("meal_type").len().sort("meal_type").iter_rows()),
        },
    )
    return paths.catalog
