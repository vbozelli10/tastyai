"""Small helpers shared by the pipeline stages."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import polars as pl

from tastyai.data.settings import Paths

log = logging.getLogger("tastyai.data")


def setup_logging(level: int = logging.INFO) -> None:
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def write_stats(paths: Paths, stage: str, stats: dict[str, Any]) -> None:
    """Save a stage's counts so the quality report can show them later."""
    paths.stats.mkdir(parents=True, exist_ok=True)
    (paths.stats / f"{stage}.json").write_text(json.dumps(stats, indent=2, sort_keys=True))


def read_stats(paths: Paths, stage: str) -> dict[str, Any] | None:
    path = paths.stats / f"{stage}.json"
    return json.loads(path.read_text()) if path.exists() else None


def write_parquet(df: pl.DataFrame, path: Path) -> None:
    """Write deterministically: rows sorted by raw_id (D15)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if "raw_id" in df.columns:
        df = df.sort("raw_id")
    df.write_parquet(path)


def require(path: Path, hint: str) -> Path:
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing. {hint}")
    return path
