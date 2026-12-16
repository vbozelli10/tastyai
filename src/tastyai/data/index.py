"""Stage 7 — embed the catalog and build the Qdrant collection (design D13, D14)."""

from __future__ import annotations

from pathlib import Path

import polars as pl

from tastyai.data import settings as S
from tastyai.data.common import log, require, write_stats
from tastyai.data.enrich.describe import main_ingredients
from tastyai.data.settings import Paths

_BATCH = 512


def embedding_text(title: str, description: str, ingredient_names: list[str]) -> str:
    return f"{title}. {description} Ingredients: {', '.join(main_ingredients(ingredient_names, 8))}."


def point_payload(row: dict) -> dict:
    """Full catalog record; Qdrant point ids must be integers, so `id` stays in the payload."""
    return {k: v for k, v in row.items()}


def run(paths: Paths) -> Path:
    from qdrant_client import QdrantClient, models

    from tastyai.data.embedding import embed

    catalog = pl.read_parquet(require(paths.catalog, "Run the select stage first."))
    texts = [
        embedding_text(t, d, n)
        for t, d, n in catalog.select("title", "description", "ingredient_names").iter_rows()
    ]
    log.info("index: embedding %s recipes", f"{len(texts):,}")
    vectors = embed(texts, show_progress=True)

    paths.qdrant.mkdir(parents=True, exist_ok=True)
    client = QdrantClient(path=str(paths.qdrant))
    try:
        if client.collection_exists(S.COLLECTION_NAME):
            client.delete_collection(S.COLLECTION_NAME)
        client.create_collection(
            S.COLLECTION_NAME,
            vectors_config=models.VectorParams(size=S.EMBEDDING_DIM, distance=models.Distance.COSINE),
        )
        rows = catalog.to_dicts()
        for start in range(0, len(rows), _BATCH):
            batch = rows[start : start + _BATCH]
            client.upsert(
                S.COLLECTION_NAME,
                points=[
                    models.PointStruct(id=r["raw_id"], vector=vectors[start + i].tolist(), payload=point_payload(r))
                    for i, r in enumerate(batch)
                ],
            )
        count = client.count(S.COLLECTION_NAME, exact=True).count
    finally:
        client.close()
    log.info("index: %s points in collection %r", f"{count:,}", S.COLLECTION_NAME)
    write_stats(paths, "index", {"points": count, "catalog_rows": catalog.height})
    return paths.qdrant
