"""Cuisine and meal type: keyword scores combined with embedding similarity (design D11).

For each label, score = cosine similarity between the recipe and the label's
short description + KEYWORD_WEIGHT x keyword hits. The best label wins unless
its score is below the minimum. Below it, meal type is "other" and cuisine is
the default "american": the dataset is a collection of US home-cooking sites, and
the hand-labeled sample showed that recipes with no clear cuisine are American.
`cuisine_source` records which case applied ("scored" or "default").
Cuisine is a soft label: search never filters on it.
"""

from __future__ import annotations

import numpy as np
import polars as pl

from tastyai.data import keywords as K

CUISINE_KEYWORD_WEIGHT = 0.04  # per keyword point (title hit = 2 points)
CUISINE_MIN_SCORE = 0.70  # calibrated on the 100 hand-labeled recipes (flat between 0.68 and 0.72)
DEFAULT_CUISINE = "american"
MEAL_KEYWORD_BONUS = 0.08  # when the title's keyword meal type equals the label
MEAL_MIN_SCORE = 0.50


def label_text(title: str, ner: list[str]) -> str:
    return f"{title}. Ingredients: {', '.join(ner[:15])}"


def keyword_scores(df: pl.DataFrame) -> np.ndarray:
    """Matrix (recipes x cuisines) of keyword points."""
    ingredients_text = pl.col("NER").list.join(" ; ")
    scored = df.select(K.keyword_cuisine_scores(pl.col("title"), ingredients_text))
    return scored.to_numpy().astype(np.float32)


def assign(
    df: pl.DataFrame, recipe_vecs: np.ndarray, cuisine_vecs: np.ndarray, meal_vecs: np.ndarray
) -> tuple[list[str], list[str], list[str]]:
    cuisines = list(K.CUISINE_PROTOTYPES)
    meals = list(K.MEAL_TYPE_PROTOTYPES)

    c_scores = recipe_vecs @ cuisine_vecs.T + CUISINE_KEYWORD_WEIGHT * keyword_scores(df)
    c_best = c_scores.argmax(axis=1)
    scored = [bool(c_scores[r, i] >= CUISINE_MIN_SCORE) for r, i in enumerate(c_best)]
    cuisine = [cuisines[i] if ok else DEFAULT_CUISINE for i, ok in zip(c_best, scored, strict=True)]
    source = ["scored" if ok else "default" for ok in scored]

    kw_meal = df.select(K.keyword_meal_type_expr(pl.col("title")))[:, 0].to_list()
    bonus = np.array([[MEAL_KEYWORD_BONUS if kw == m else 0.0 for m in meals] for kw in kw_meal], dtype=np.float32)
    m_scores = recipe_vecs @ meal_vecs.T + bonus
    m_best = m_scores.argmax(axis=1)
    meal = [meals[i] if m_scores[r, i] >= MEAL_MIN_SCORE else "other" for r, i in enumerate(m_best)]
    return cuisine, meal, source


def label_recipes(df: pl.DataFrame, embed) -> pl.DataFrame:
    texts = [label_text(t, n) for t, n in zip(df["title"].to_list(), df["NER"].to_list(), strict=True)]
    recipe_vecs = embed(texts)
    cuisine_vecs = embed(list(K.CUISINE_PROTOTYPES.values()))
    meal_vecs = embed(list(K.MEAL_TYPE_PROTOTYPES.values()))
    cuisine, meal, source = assign(df, recipe_vecs, cuisine_vecs, meal_vecs)
    return df.with_columns(
        pl.Series("cuisine", cuisine), pl.Series("cuisine_source", source), pl.Series("meal_type", meal)
    )
