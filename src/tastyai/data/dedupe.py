"""Stage 3 — remove duplicate recipes (design D5, spec recipe-catalog).

Key = normalized title + sorted, lower-case set of ingredient names (`NER`).
Among recipes sharing a key, the one with the most complete directions is kept
(ties: lowest raw_id, so the result is the same on every run).
"""

from __future__ import annotations

from pathlib import Path

import polars as pl

from tastyai.data.common import log, require, write_parquet, write_stats
from tastyai.data.settings import Paths

_FILLER_WORDS = r"\b(?:recipes?|the|a|an)\b"


def dedupe_key_expr() -> pl.Expr:
    title = (
        pl.col("title")
        .str.to_lowercase()
        .str.replace_all(r"[^\w\s]", " ")
        .str.replace_all(_FILLER_WORDS, " ")
        .str.replace_all(r"\s+", " ")
        .str.strip_chars()
    )
    ingredients = (
        pl.col("NER")
        .list.eval(pl.element().str.to_lowercase().str.strip_chars())
        .list.unique()
        .list.sort()
        .list.join("|")
    )
    return pl.concat_str([title, ingredients], separator="#").alias("dedupe_key")


def dedupe(df: pl.DataFrame) -> pl.DataFrame:
    if "directions_chars" not in df.columns:
        df = df.with_columns(
            pl.col("directions").list.eval(pl.element().str.len_chars()).list.sum().alias("directions_chars")
        )
    return (
        df.with_columns(dedupe_key_expr())
        .sort(["dedupe_key", "directions_chars", "raw_id"], descending=[False, True, False])
        .unique(subset="dedupe_key", keep="first", maintain_order=True)
        .drop("dedupe_key")
    )


def run(paths: Paths) -> Path:
    src = require(paths.stage_output("clean"), "Run the clean stage first.")
    df = pl.read_parquet(src)
    out_df = dedupe(df)
    removed = df.height - out_df.height
    log.info("dedupe: removed %s duplicates, kept %s", f"{removed:,}", f"{out_df.height:,}")
    out = paths.stage_output("dedupe")
    write_parquet(out_df, out)
    write_stats(paths, "dedupe", {"rows_in": df.height, "rows_out": out_df.height, "duplicates": removed})
    return out
