"""Stage 2 — clean (design D4, spec recipe-catalog).

Two kinds of work:
- Cheap, vectorized rules applied to all ~2.2M rows in `run`: exclusion rules and
  title cleaning.
- Per-line text fixes (store ads, brand names, split lines and steps). D4 applies
  these only to the much smaller candidate pool, via `fix_recipe_text`, because they
  run in Python line by line.
"""

from __future__ import annotations

import re
from pathlib import Path

import polars as pl

from tastyai.data import settings as S
from tastyai.data.common import log, require, write_parquet, write_stats
from tastyai.data.settings import Paths

# ---------------------------------------------------------------- titles


def clean_title_expr(col: str = "title") -> pl.Expr:
    """Trim spaces, fix capitalization errors and spacing before "(" (words unchanged)."""
    title = pl.col(col).fill_null("").str.strip_chars().str.replace_all(r"\s+", " ")
    # A fully upper-case title is a capitalization error: convert to title case.
    title = (
        pl.when(title.str.contains(r"[A-Z]{2}") & ~title.str.contains(r"[a-z]"))
        .then(title.str.to_titlecase())
        .otherwise(title)
    )
    return (
        title.str.replace_all(r"(\w)'S\b", "${1}'s")  # Ball'S -> Ball's
        .str.replace_all(r"(\S)\(", "${1} (")  # Cups(Candy) -> Cups (Candy)
        .alias(col)
    )


def clean_title(title: str | None) -> str:
    """Single-title version of `clean_title_expr`, for tests and callers outside polars."""
    return pl.DataFrame({"t": [title]}, schema={"t": pl.String}).select(clean_title_expr("t")).item()


# ---------------------------------------------------------------- exclusion rules

# Applied in this order; a row is counted under the first rule it fails.
EXCLUSION_RULES: dict[str, pl.Expr] = {
    "unparseable_lists": pl.col("ingredients").is_null() | pl.col("directions").is_null(),
    "empty_title": pl.col("title").str.len_chars() == 0,
    "too_few_ingredients": pl.col("n_ingredients") < S.MIN_INGREDIENTS,
    "too_many_ingredients": pl.col("n_ingredients") > S.MAX_INGREDIENTS,
    "directions_too_short": pl.col("directions_chars") < S.MIN_DIRECTIONS_CHARS,
    "directions_too_long": pl.col("directions_chars") > S.MAX_DIRECTIONS_CHARS,
}


def with_size_columns(lf: pl.LazyFrame) -> pl.LazyFrame:
    return lf.with_columns(
        pl.col("ingredients").list.len().fill_null(0).alias("n_ingredients"),
        pl.col("directions")
        .list.eval(pl.element().str.len_chars())
        .list.sum()
        .fill_null(0)
        .alias("directions_chars"),
    )


def exclusion_reason_expr() -> pl.Expr:
    expr = pl.lit(None, dtype=pl.String)
    for name, rule in reversed(EXCLUSION_RULES.items()):
        expr = pl.when(rule.fill_null(True)).then(pl.lit(name)).otherwise(expr)
    return expr.alias("exclusion_reason")


def apply_exclusions(df: pl.DataFrame) -> tuple[pl.DataFrame, dict[str, int]]:
    """Return the kept rows and the number of rows removed by each rule."""
    tagged = with_size_columns(df.lazy()).with_columns(exclusion_reason_expr()).collect()
    counts = {name: 0 for name in EXCLUSION_RULES}
    for reason, n in tagged.group_by("exclusion_reason").len().iter_rows():
        if reason is not None:
            counts[reason] = n
    kept = tagged.filter(pl.col("exclusion_reason").is_null()).drop("exclusion_reason")
    return kept, counts


# ---------------------------------------------------------------- per-line text fixes

# Stores found in front of promotion prices in the raw data (counted over all rows).
STORES = (
    "Safeway", "King Sooper's", "Target", "Whole Foods", "Rite Aid", "Family Dollar",
    "Walmart Supercenter", "Walmart", "Walgreens",
)
_PROMO_TAIL = (
    r"(?:\s+\d+\s*(?:[a-zA-Z]+\.?)?)?(?:\s+For)?\s+\$\d+(?:\.\d{2})?\s+(?:thru|through)\s+"
    r"\d{1,2}/\d{1,2}(?:/\d{2,4})?\s*$"
)
# "... Safeway 1 lb For $1.49 thru 02/09", "... Family Dollar $3.50 thru 02/07"
_STORE_PROMO = re.compile(r"\s+(?:" + "|".join(re.escape(s) for s in STORES) + ")" + _PROMO_TAIL)
# Same promotion from a store not in the list: drop only the price part.
_UNKNOWN_STORE_PROMO = re.compile(_PROMO_TAIL)
# Budget sites append the ingredient's cost: "1 medium onion $0.50"
_TRAILING_PRICE = re.compile(r"\s+\$\d+(?:\.\d{2})?\s*$")


def remove_store_ads(line: str) -> str:
    line = _STORE_PROMO.sub("", line)
    line = _UNKNOWN_STORE_PROMO.sub("", line)
    return _TRAILING_PRICE.sub("", line).strip()


# Upper-case words kept even though they look like brand names.
BRAND_ALLOW_LIST = frozenset(
    {
        "BBQ", "OZ", "LB", "LBS", "TBSP", "TSP", "PKG", "QT", "PT", "GAL", "ML", "KG",
        "USA", "US", "UK", "XL", "XXL", "BLT", "PB", "TV", "MSG", "OR", "AND", "NOT",
        "OPTIONAL", "DOUBLE", "NY", "NEW", "YORK",
    }
)
_UPPER_WORD = re.compile(r"(?<![\w'])[A-Z][A-Z'&®™\-]*[A-Z](?![\w'])")


def remove_brand_words(line: str) -> str:
    """Drop words written entirely in capitals (brands), keeping the allow-list.

    Lines with no lower-case letters at all are left alone: there the capitals
    are the writer's style, not brand names.
    """
    if not re.search(r"[a-z]", line):
        return line
    cleaned = _UPPER_WORD.sub(
        lambda m: m.group(0) if m.group(0).replace("-", "") in BRAND_ALLOW_LIST else "", line
    )
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    cleaned = re.sub(r"\s+([,.)])", r"\1", cleaned)
    return cleaned if re.search(r"[A-Za-z]", cleaned) else line


_QTY = r"(?:\d+(?:[./]\d+)?|[½¼¾⅓⅔⅛])"
_UNIT = (
    r"(?:c|cups?|tbsp?s?|tablespoons?|tsps?|teaspoons?|oz|ounces?|lbs?|pounds?|g|grams?|"
    r"kg|ml|l|liters?|qts?|quarts?|pts?|pints?|gal|gallons?|pkgs?|packages?|cans?|"
    r"jars?|bottles?|boxes?|sticks?|cloves?|heads?|bunch(?:es)?|slices?|pieces?|dash(?:es)?|"
    r"pinch(?:es)?|large|medium|small|whole)"
)
_QUANTITY_ONLY = re.compile(
    rf"^\s*{_QTY}(?:[\s\-]+{_QTY})*(?:\s*(?:to|-)\s*{_QTY})?\s*(?:{_UNIT}\.?)?\s*$",
    re.IGNORECASE,
)


def join_split_ingredients(lines: list[str]) -> list[str]:
    """Merge a line holding only a quantity (and unit) with the line after it."""
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if _QUANTITY_ONLY.match(line) and i + 1 < len(lines):
            out.append(f"{line} {lines[i + 1].strip()}")
            i += 2
            continue
        if line:
            out.append(line)
        i += 1
    return out


_ABBREVIATIONS = (
    "qt", "qts", "oz", "min", "mins", "in", "lb", "lbs", "pkg", "tsp", "tbsp", "approx",
    "pt", "doz", "hr", "hrs", "sq", "ft", "deg", "temp", "no", "vs", "approx",
)
_ENDS_WITH_ABBREVIATION = re.compile(
    r"\b(?:\d+-?)?(?:" + "|".join(_ABBREVIATIONS) + r")\.\s*$", re.IGNORECASE
)


def join_split_steps(steps: list[str]) -> list[str]:
    """Merge a step that ends mid-sentence with the step after it.

    A step ends mid-sentence when it ends in an abbreviation ("2-qt.") or when the
    next step starts with a lower-case letter ("or until tender.").
    """
    out: list[str] = []
    for step in (s.strip() for s in steps):
        if not step:
            continue
        if out and (_ENDS_WITH_ABBREVIATION.search(out[-1]) or step[0].islower()):
            out[-1] = f"{out[-1]} {step}"
        else:
            out.append(step)
    return out


def fix_ingredients(lines: list[str]) -> list[str]:
    fixed = [remove_brand_words(remove_store_ads(line)) for line in lines]
    return join_split_ingredients([line for line in fixed if line])


def fix_recipe_text(df: pl.DataFrame) -> pl.DataFrame:
    """Apply the per-line fixes to a (small) frame of recipes."""
    return df.with_columns(
        pl.col("ingredients").map_elements(
            lambda s: fix_ingredients(list(s)), return_dtype=pl.List(pl.String)
        ),
        pl.col("directions").map_elements(
            lambda s: join_split_steps(list(s)), return_dtype=pl.List(pl.String)
        ),
    )


# ---------------------------------------------------------------- stage


def run(paths: Paths) -> Path:
    src = require(paths.stage_output("raw"), "Run the read stage first.")
    df = pl.read_parquet(src).with_columns(clean_title_expr())
    before = df.height
    kept, removed = apply_exclusions(df)
    for rule, n in removed.items():
        log.info("clean: %-22s removed %s", rule, f"{n:,}")
    log.info("clean: kept %s of %s", f"{kept.height:,}", f"{before:,}")
    out = paths.stage_output("clean")
    write_parquet(kept, out)
    write_stats(paths, "clean", {"rows_in": before, "rows_out": kept.height, "removed": removed})
    return out
