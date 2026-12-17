"""Stage 5 — fill in the missing fields for the candidate pool (design D7–D12).

Steps: per-line text fixes, total time, ingredient parsing, nutrition and
servings, diet flags, cuisine and meal type, short description.
"""

from __future__ import annotations

from pathlib import Path

import polars as pl

from tastyai.data import settings as S
from tastyai.data.clean import fix_recipe_text
from tastyai.data.common import log, require, write_parquet, write_stats
from tastyai.data.enrich import describe, diet, labels, nutrition, timing, usda
from tastyai.data.settings import Paths


def _fixed_pool(paths: Paths) -> pl.DataFrame:
    pool = pl.read_parquet(require(paths.stage_output("pool"), "Run the pool stage first."))
    return fix_recipe_text(pool).with_columns(pl.col("ingredients").list.len().alias("n_ingredients"))


def parsed_lines(paths: Paths, df: pl.DataFrame) -> pl.DataFrame:
    """Parse results for every ingredient line in `df`, reusing earlier results (D1)."""
    cache = paths.stage_output("parsed_lines")
    lines = df.select(pl.col("ingredients").explode())["ingredients"].drop_nulls().unique().to_list()
    done = pl.read_parquet(cache) if cache.exists() else None
    todo = lines if done is None else sorted(set(lines) - set(done["line"].to_list()))
    if todo:
        log.info("enrich: parsing %s new ingredient lines", f"{len(todo):,}")
        new = nutrition.parse_unique_lines(todo)
        done = new if done is None else pl.concat([done, new])
        cache.parent.mkdir(parents=True, exist_ok=True)
        done.sort("line").write_parquet(cache)
    return done


def name_counts(df: pl.DataFrame, parsed: pl.DataFrame) -> pl.DataFrame:
    """How often each normalized food name appears across the recipes' ingredient lines."""
    lines = df.select(pl.col("ingredients").explode().alias("line"))
    return (
        lines.join(parsed.select("line", "name"), on="line")
        .with_columns(pl.col("name").map_elements(usda.normalize_name, return_dtype=pl.String))
        .filter(pl.col("name") != "")
        .group_by("name")
        .agg(pl.len().alias("occurrences"))
    )


def build_usda_map(paths: Paths) -> Path:
    """Task 8.3: generate resources/ingredient_usda_map.csv from the pool's ingredient names."""
    from tastyai.data.embedding import embed

    if not usda.FOODS_CSV.exists():
        usda.build_reference(paths)
    df = _fixed_pool(paths)
    counts = name_counts(df, parsed_lines(paths, df))
    mapping = usda.build_mapping(counts, embed)
    if usda.MAP_CSV.exists():  # keep earlier hand-review corrections
        reviewed = pl.read_csv(usda.MAP_CSV).filter(pl.col("reviewed"))
        if reviewed.height:
            keep = reviewed.select("name", "fdc_id", "usda_description", "reviewed")
            mapping = mapping.drop("fdc_id", "usda_description", "reviewed").join(keep, on="name", how="left")
            mapping = mapping.with_columns(pl.col("reviewed").fill_null(False))
    mapping.write_csv(usda.MAP_CSV)
    covered = mapping["cumulative_share"].max()
    log.info("usda map: %s names cover %.1f%% of ingredient occurrences", mapping.height, covered * 100)
    return usda.MAP_CSV


def main_dish_rule(df: pl.DataFrame) -> pl.DataFrame:
    """`timing.for_meal_type` for every row: it needs the meal type, which is set after the time."""
    incomplete = (pl.col("time_source") == timing.PREPARATION) & pl.col("meal_type").is_in(S.MAIN_DISH_MEAL_TYPES)
    return df.with_columns(
        pl.when(incomplete).then(False).otherwise(pl.col("time_known")).alias("time_known"),
        pl.when(incomplete).then(None).otherwise(pl.col("total_minutes")).alias("total_minutes"),
        pl.when(incomplete).then(pl.lit(timing.NO_COOKING)).otherwise(pl.col("time_source")).alias("time_source"),
    )


def enrich(df: pl.DataFrame, parsed: pl.DataFrame, embed) -> pl.DataFrame:
    mapping = usda.load_mapping()
    foods = {r["fdc_id"]: r for r in usda.load_foods().iter_rows(named=True)}
    conv = nutrition.GramConverter()
    by_line = {
        r[0]: nutrition.ParsedLine(r[1] or "", r[2], nutrition.normalize_unit(r[3]), r[4] or 1.0, r[5] or "")
        for r in parsed.select("line", "name", "quantity", "unit", "multiplier", "size").iter_rows()
    }
    rows = []
    for rec in df.select("id", "ingredients", "directions", "n_ingredients").iter_rows(named=True):
        lines = [by_line[x] for x in rec["ingredients"] if x in by_line]
        n = nutrition.recipe_nutrition(lines, mapping, foods, conv)
        servings, servings_source = nutrition.estimate_servings(rec["directions"], n.total_grams if n.known else None)
        per = nutrition.per_serving(n, servings)
        time = timing.estimate(rec["directions"], rec["n_ingredients"])
        rows.append(
            {
                "id": rec["id"],
                "time_known": time.known,
                "total_minutes": time.minutes,  # empty when the time is unknown
                "time_source": time.source,
                "servings": servings,
                "servings_source": servings_source,
                "nutrition_match_share": round(n.matched_share, 3),
                **per,
                "low_carb": diet.is_low_carb(per["nutrition_known"], per["carbs_g"]),
                "vegetarian": diet.is_vegetarian(rec["ingredients"]),
                "dairy_free": diet.is_dairy_free(rec["ingredients"]),
            }
        )
    fields = pl.DataFrame(
        rows,
        schema={
            "id": pl.String, "time_known": pl.Boolean, "total_minutes": pl.Int64, "time_source": pl.String,
            "servings": pl.Int64, "servings_source": pl.String,
            "nutrition_match_share": pl.Float64, "nutrition_known": pl.Boolean, "kcal": pl.Float64,
            "protein_g": pl.Float64, "carbs_g": pl.Float64, "fat_g": pl.Float64, "low_carb": pl.Boolean,
            "vegetarian": pl.Boolean, "dairy_free": pl.Boolean,
        },
    )
    out = main_dish_rule(labels.label_recipes(df.join(fields, on="id"), embed))
    descriptions = [
        describe.describe(c if source == "scored" else "other", m, ner, d, t)  # a default cuisine is not stated
        for c, source, m, ner, d, t in out.select(
            "cuisine", "cuisine_source", "meal_type", "NER", "directions", "total_minutes"
        ).iter_rows()
    ]
    return out.with_columns(pl.Series("description", descriptions))


def label_check(paths: Paths, embed) -> Path | None:
    """Label the hand-labeled recipes directly, so accuracy does not depend on which
    recipes the pool happens to hold. Returns None when none of them are in this dataset."""
    from tastyai.data.report import LABELS_CSV

    out = paths.interim / "label_check.parquet"
    out.unlink(missing_ok=True)
    if not LABELS_CSV.exists():
        return None
    ids = pl.read_csv(LABELS_CSV, infer_schema=False)["id"].to_list()
    df = (
        pl.scan_parquet(paths.stage_output("dedupe"))
        .filter(pl.col("id").is_in(ids))
        .select("id", "raw_id", "title", "NER")
        .collect()
    )
    if df.is_empty():
        return None
    write_parquet(labels.label_recipes(df, embed).select("id", "raw_id", "cuisine", "meal_type"), out)
    return out


def run(paths: Paths) -> Path:
    from tastyai.data.embedding import embed

    df = _fixed_pool(paths)
    out_df = enrich(df, parsed_lines(paths, df), embed)
    label_check(paths, embed)
    known = out_df["nutrition_known"].mean()
    log.info("enrich: %s recipes, nutrition known for %.1f%%", f"{out_df.height:,}", known * 100)
    out = paths.stage_output("enriched")
    write_parquet(out_df, out)
    write_stats(
        paths,
        "enrich",
        {
            "rows": out_df.height,
            "nutrition_known_share": round(float(known), 4),
            "servings_source": dict(out_df.group_by("servings_source").len().sort("servings_source").iter_rows()),
            "low_carb": int(out_df["low_carb"].sum()),
            "time_known_share": round(float(out_df["time_known"].mean()), 4),
            "time_source": dict(out_df.group_by("time_source").len().sort("time_source").iter_rows()),
            "cuisine_source": dict(out_df.group_by("cuisine_source").len().sort("cuisine_source").iter_rows()),
        },
    )
    return out
