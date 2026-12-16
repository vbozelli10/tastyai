"""Stage 1 — read the raw RecipeNLG CSV (design D2, D3).

The 2.3 GB file is scanned lazily and streamed to Parquet, so it is never
loaded into memory at once.
"""

from __future__ import annotations

from pathlib import Path

import polars as pl

from tastyai.data.common import log, require, write_stats
from tastyai.data.settings import Paths

LIST_COLUMNS = ("ingredients", "directions", "NER")


def scan_raw(csv_path: Path) -> pl.LazyFrame:
    """Lazy frame of the raw CSV with ids assigned and list columns decoded."""
    lf = pl.scan_csv(csv_path, infer_schema=False)  # every column as text
    first_column = lf.collect_schema().names()[0]  # header is empty in the raw file
    return (
        lf.rename({first_column: "raw_id"})
        .with_columns(
            pl.col("raw_id").cast(pl.Int64),
            pl.col("title").fill_null(""),
            *[pl.col(c).str.json_decode(pl.List(pl.String)) for c in LIST_COLUMNS],
        )
        .with_columns(pl.format("rnlg-{}", pl.col("raw_id")).alias("id"))
        .select("id", "raw_id", "title", *LIST_COLUMNS, "link", "source")
    )


def run(paths: Paths) -> Path:
    src = require(paths.raw_csv, "Download the dataset into data/raw/ first.")
    out = paths.stage_output("raw")
    out.parent.mkdir(parents=True, exist_ok=True)
    log.info("read: streaming %s -> %s", src, out)
    scan_raw(src).sink_parquet(out)
    rows = pl.scan_parquet(out).select(pl.len()).collect().item()
    log.info("read: %s rows", f"{rows:,}")
    write_stats(paths, "read", {"rows": rows})
    return out
