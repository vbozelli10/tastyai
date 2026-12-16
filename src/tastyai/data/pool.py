"""Stage 4 — candidate pool (design D6, step 1).

Cheap keyword guesses of cuisine and meal type for all ~2.1M deduplicated
recipes, then a stratified random sample of POOL_SIZE recipes:

1. Priority recipes (keyword Italian dinners, low-carb-style and quick Italian
   recipes) are taken first, so the demo scenario is covered.
2. The remaining slots are shared across (cuisine, meal type) strata in
   proportion to the square root of each stratum's size. That keeps big strata
   (desserts, generic American) from crowding out small ones without
   over-sampling tiny ones.
"""

from __future__ import annotations

import math
from pathlib import Path

import polars as pl

from tastyai.data import keywords as K
from tastyai.data import settings as S
from tastyai.data.common import log, require, write_parquet, write_stats
from tastyai.data.settings import Paths

PRIORITY_MAX_SHARE = 0.25  # at most 25% of the pool comes from the priority set


def add_keyword_guesses(df: pl.DataFrame) -> pl.DataFrame:
    ingredients_text = pl.col("NER").list.join(" ; ")
    return (
        df.with_columns(K.keyword_cuisine_scores(pl.col("title"), ingredients_text))
        .with_columns(
            K.keyword_cuisine_expr().alias("cuisine_guess"),
            K.keyword_meal_type_expr(pl.col("title")).alias("meal_guess"),
            pl.col("title").str.contains(K.word_regex(K.LOW_CARB_STYLE)).alias("low_carb_style"),
            pl.col("title").str.contains(K.word_regex(K.QUICK_STYLE)).alias("quick_style"),
        )
        .drop([f"kw_{c}" for c in K.CUISINES])
    )


def priority_expr() -> pl.Expr:
    italian = pl.col("cuisine_guess") == "italian"
    return (italian & (pl.col("meal_guess") == "dinner")) | pl.col("low_carb_style") | (
        italian & pl.col("quick_style")
    )


def sqrt_allocation(sizes: dict[tuple[str, str], int], slots: int) -> dict[tuple[str, str], int]:
    """Share `slots` across strata ∝ sqrt(size), never more than a stratum holds."""
    alloc = {k: 0 for k in sizes}
    remaining = dict(sizes)
    left = slots
    while left > 0 and remaining:
        weights = {k: math.sqrt(v) for k, v in remaining.items()}
        total = sum(weights.values())
        given = 0
        for k in sorted(remaining):
            want = max(1, math.floor(left * weights[k] / total))
            take = min(want, remaining[k], left - given)
            alloc[k] += take
            remaining[k] -= take
            given += take
            if given >= left:
                break
        left -= given
        remaining = {k: v for k, v in remaining.items() if v > 0}
        if given == 0:
            break
    return alloc


def select_pool(df: pl.DataFrame, size: int, seed: int) -> pl.DataFrame:
    df = df.sort("raw_id")
    if df.height <= size:
        return df
    priority = df.filter(priority_expr())
    cap = int(size * PRIORITY_MAX_SHARE)
    if priority.height > cap:
        priority = priority.sample(n=cap, seed=seed).sort("raw_id")
    rest = df.join(priority.select("raw_id"), on="raw_id", how="anti")
    sizes = {
        (c, m): n for c, m, n in rest.group_by("cuisine_guess", "meal_guess").len().iter_rows()
    }
    alloc = sqrt_allocation(sizes, size - priority.height)
    parts = [priority]
    for (c, m), n in sorted(alloc.items()):
        if n:
            stratum = rest.filter((pl.col("cuisine_guess") == c) & (pl.col("meal_guess") == m))
            parts.append(stratum.sample(n=n, seed=seed).sort("raw_id"))
    return pl.concat(parts).sort("raw_id")


def run(paths: Paths, size: int = S.POOL_SIZE) -> Path:
    src = require(paths.stage_output("dedupe"), "Run the dedupe stage first.")
    df = add_keyword_guesses(pl.read_parquet(src))
    pool = select_pool(df, size, S.RANDOM_SEED)
    by_cuisine = dict(pool.group_by("cuisine_guess").len().sort("cuisine_guess").iter_rows())
    by_meal = dict(pool.group_by("meal_guess").len().sort("meal_guess").iter_rows())
    log.info("pool: %s recipes; cuisine %s; meal %s", f"{pool.height:,}", by_cuisine, by_meal)
    out = paths.stage_output("pool")
    write_parquet(pool, out)
    write_stats(
        paths,
        "pool",
        {
            "rows_in": df.height,
            "rows_out": pool.height,
            "priority": pool.filter(priority_expr()).height,
            "by_cuisine_guess": by_cuisine,
            "by_meal_guess": by_meal,
        },
    )
    return out
