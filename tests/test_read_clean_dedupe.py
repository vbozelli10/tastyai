"""Groups 3–5: reading, cleaning and deduplication (spec recipe-catalog)."""

import json

import polars as pl

from tastyai.data import clean, dedupe, read
from tastyai.data.clean import (
    apply_exclusions,
    clean_title,
    join_split_ingredients,
    join_split_steps,
    remove_brand_words,
    remove_store_ads,
)


def _recipe(title="Recipe", ingredients=None, directions=None, ner=None, raw_id=1):
    ingredients = ingredients or ["1 cup a", "1 cup b", "1 cup c"]
    return {
        "id": f"rnlg-{raw_id}",
        "raw_id": raw_id,
        "title": title,
        "ingredients": ingredients,
        "directions": directions or ["Mix everything together in a large bowl and bake 20 minutes."],
        "NER": ner or [x.split()[-1] for x in ingredients],
        "link": "x",
        "source": "Fixture",
    }


# ---------------------------------------------------------------- 3.1 read


def test_read_stage_decodes_lists_and_assigns_unique_ids(fixture_paths):
    out = read.run(fixture_paths)
    df = pl.read_parquet(out)
    assert df.schema["ingredients"] == pl.List(pl.String)
    assert df.schema["directions"] == pl.List(pl.String)
    assert df["id"].n_unique() == df.height
    assert df.filter(pl.col("raw_id") == 0)["id"].item() == "rnlg-0"


# ---------------------------------------------------------------- 4.1 exclusions


def test_too_few_ingredients_excluded():
    kept, removed = apply_exclusions(pl.DataFrame([_recipe(ingredients=["1 slice bread", "1 Tbsp. butter"])]))
    assert kept.is_empty() and removed["too_few_ingredients"] == 1


def test_empty_title_excluded():
    kept, removed = apply_exclusions(pl.DataFrame([_recipe(title="")]))
    assert kept.is_empty() and removed["empty_title"] == 1


def test_single_long_step_kept():
    step = ("Combine everything in a large pot and stir well. " * 7)[:300]
    recipe = _recipe(ingredients=[f"1 cup item{i}" for i in range(6)], directions=[step])
    kept, _ = apply_exclusions(pl.DataFrame([recipe]))
    assert kept.height == 1


# ---------------------------------------------------------------- 4.2–4.6 text fixes


def test_clean_title():
    assert clean_title("Jewell Ball'S Chicken  ") == "Jewell Ball's Chicken"
    assert clean_title("Reeses Cups(Candy)   ") == "Reeses Cups (Candy)"


def test_store_ad_removed():
    line = "1 small onion, cut into thin wedges Safeway 1 lb For $1.49 thru 02/09"
    assert remove_store_ads(line) == "1 small onion, cut into thin wedges"
    assert remove_store_ads("1/3 cup Light Dressing Family Dollar $3.50 thru 02/07") == "1/3 cup Light Dressing"
    assert remove_store_ads("1 medium onion $0.50") == "1 medium onion"


def test_brand_words_removed_but_allow_list_kept():
    assert remove_brand_words("1 env. KNOX Unflavored Gelatine") == "1 env. Unflavored Gelatine"
    assert remove_brand_words("1 cup BBQ sauce") == "1 cup BBQ sauce"
    assert remove_brand_words("1 CUP SUGAR") == "1 CUP SUGAR"  # all capitals: style, not a brand


def test_split_ingredient_lines_rejoined():
    assert join_split_ingredients(["2 medium acorn squash", "1 pound", "sausage"]) == [
        "2 medium acorn squash",
        "1 pound sausage",
    ]


def test_split_steps_rejoined():
    steps = ["Heat oven to 400F.", "Stand peppers in 2-qt.", "baking dish.", "Serve."]
    assert join_split_steps(steps) == ["Heat oven to 400F.", "Stand peppers in 2-qt. baking dish.", "Serve."]


# ---------------------------------------------------------------- 4.7 clean stage counts


def test_clean_stage_records_removals_per_rule(fixture_paths):
    read.run(fixture_paths)
    clean.run(fixture_paths)
    stats = json.loads((fixture_paths.stats / "clean.json").read_text())
    assert set(stats["removed"]) == set(clean.EXCLUSION_RULES)
    assert stats["removed"]["too_few_ingredients"] >= 1 and stats["removed"]["empty_title"] >= 1
    assert stats["rows_in"] - sum(stats["removed"].values()) == stats["rows_out"]


# ---------------------------------------------------------------- 5.1 dedupe


def test_same_recipe_from_two_websites_kept_once():
    ner = ["macaroni", "chicken breasts", "pasta sauce", "green pepper"]
    a = _recipe("Chicken Cacciatore Macaroni", ner=ner, raw_id=1, directions=["Cook and simmer 15 minutes, then serve it."])
    b = _recipe("Chicken Cacciatore Macaroni", ner=list(reversed(ner)), raw_id=2,
                directions=["Cook the macaroni, brown the chicken, simmer 15 minutes and serve with cheese."])
    out = dedupe.dedupe(pl.DataFrame([a, b]))
    assert out.height == 1
    assert out["raw_id"].item() == 2  # the more complete directions win


def test_same_title_different_recipe_both_kept():
    a = _recipe("Chicken Cacciatore", ner=["chicken thighs", "tomatoes"], raw_id=1)
    b = _recipe("Chicken Cacciatore", ner=["chicken breasts", "red wine"], raw_id=2)
    assert dedupe.dedupe(pl.DataFrame([a, b])).height == 2
