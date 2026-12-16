"""Diet flags (design D10, spec "Low-carb flag" and "Vegetarian flag").

Keyword rules lean strict: a recipe wrongly flagged vegetarian or dairy-free is
worse than one that misses the flag.
"""

from __future__ import annotations

from tastyai.data import keywords as K
from tastyai.data import settings as S

_MEAT = K.py_word_regex(K.MEAT_TERMS)
_VEG_BROTH = K.py_word_regex(K.VEGETARIAN_BROTH)
_DAIRY = K.py_word_regex(K.DAIRY_TERMS)
_DAIRY_FREE = K.py_word_regex(K.DAIRY_FREE_SUBSTITUTES)


def is_low_carb(nutrition_known: bool, carbs_g_per_serving: float | None) -> bool:
    return bool(nutrition_known and carbs_g_per_serving is not None and carbs_g_per_serving <= S.LOW_CARB_MAX_CARBS_G)


def is_vegetarian(ingredients: list[str]) -> bool:
    for line in ingredients:
        if _MEAT.search(_VEG_BROTH.sub(" ", line)):
            return False
    return True


def is_dairy_free(ingredients: list[str]) -> bool:
    for line in ingredients:
        if _DAIRY.search(_DAIRY_FREE.sub(" ", line)):
            return False
    return True
