"""Recipe search over the Qdrant collection (spec recipe-search).

Meaning-based ranking with hard filters on time, nutrition and diet flags.
Cuisine is deliberately not a filter (design D11). Later changes (the recipes
MCP server) call this module.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from tastyai.data import settings as S
from tastyai.data.settings import Paths

RESULT_FIELDS = (
    "id", "title", "description", "cuisine", "meal_type", "time_known", "total_minutes", "servings",
    "nutrition_known", "kcal", "protein_g", "carbs_g", "fat_g", "low_carb", "vegetarian", "dairy_free",
)


@dataclass(frozen=True)
class Filters:
    max_total_minutes: int | None = None  # recipes with unknown time never pass
    max_carbs_g: float | None = None  # per serving; recipes with unknown nutrition never pass
    max_kcal: float | None = None  # per serving; same rule
    low_carb: bool = False
    vegetarian: bool = False
    dairy_free: bool = False

    def to_qdrant(self):
        from qdrant_client import models

        must: list[Any] = []
        if self.max_total_minutes is not None:
            must.append(models.FieldCondition(key="total_minutes", range=models.Range(lte=self.max_total_minutes)))
        if self.max_carbs_g is not None:
            must.append(models.FieldCondition(key="carbs_g", range=models.Range(lte=self.max_carbs_g)))
        if self.max_kcal is not None:
            must.append(models.FieldCondition(key="kcal", range=models.Range(lte=self.max_kcal)))
        for flag in ("low_carb", "vegetarian", "dairy_free"):
            if getattr(self, flag):
                must.append(models.FieldCondition(key=flag, match=models.MatchValue(value=True)))
        if self.max_total_minutes is not None:
            must.append(models.FieldCondition(key="time_known", match=models.MatchValue(value=True)))
        if self.max_carbs_g is not None or self.max_kcal is not None:
            must.append(models.FieldCondition(key="nutrition_known", match=models.MatchValue(value=True)))
        return models.Filter(must=must) if must else None


class RecipeSearch:
    """Open once and reuse: Qdrant local mode allows one client per storage folder."""

    def __init__(self, paths: Paths | None = None):
        from qdrant_client import QdrantClient

        self.paths = paths or Paths()
        if not self.paths.qdrant.exists():
            raise FileNotFoundError(f"{self.paths.qdrant} is missing. Run the index stage first.")
        self.client = QdrantClient(path=str(self.paths.qdrant))

    def close(self) -> None:
        self.client.close()

    def search(self, query: str, filters: Filters | None = None, limit: int | None = None) -> list[dict]:
        """Recipes ranked by meaning; every result meets every filter. Empty list when none do."""
        from tastyai.data.embedding import embed

        limit = S.DEFAULT_SEARCH_LIMIT if limit is None else limit
        vector = embed([query])[0].tolist()
        hits = self.client.query_points(
            S.COLLECTION_NAME,
            query=vector,
            query_filter=(filters or Filters()).to_qdrant(),
            limit=limit,
            with_payload=list(RESULT_FIELDS),
        ).points
        return [{**{k: h.payload.get(k) for k in RESULT_FIELDS}, "score": round(h.score, 4)} for h in hits]

    def get(self, recipe_id: str) -> dict | None:
        """The complete catalog record, or None when the id is not in the catalog."""
        try:
            point_id = int(recipe_id.removeprefix("rnlg-"))
        except ValueError:
            return None
        points = self.client.retrieve(S.COLLECTION_NAME, ids=[point_id], with_payload=True)
        return dict(points[0].payload) if points else None
