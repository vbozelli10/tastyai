"""The comparison text and the checks before it (spec conversation-orchestrator; add-recipe-comparison tasks 1.x to 4.x, 6.3).

Pure functions: no model, no index. The tool results are built with the compare
tool's own function, so the rules under test are the tool's.
"""

import itertools
import random

import pytest
from pydantic import ValidationError

from tastyai.agents import comparison, render
from tastyai.agents.comparison import MEASURES, Selection, comparison_text, select, single_text, verdict
from tastyai.agents.records import Preferences, RecommendedRecipe, Understanding
from tastyai.recipes_mcp.models import compare as tool_compare
from tests.conftest import MCP_ROWS

QUICK, SLOW, UNKNOWN, TIE = MCP_ROWS  # 20 min / 310 kcal / 9 g, 45 / 520 / 60, 30 / unknown, the same as QUICK


def row(number, title, minutes, kcal=None, carbs=None, protein=None, fat=None, **over):
    known = kcal is not None
    values = {
        "id": f"rnlg-77{number:05d}", "title": title, "total_minutes": minutes, "nutrition_known": known,
        "kcal": kcal, "carbs_g": carbs, "protein_g": protein, "fat_g": fat, "low_carb": bool(known and carbs <= 20),
    }  # fmt: skip
    return {**QUICK, **values, **over}


SOUP = row(1, "Tomato Soup", 25, 180.5, 22.4, 6.0, 4.5, vegetarian=True, servings=6)
STEAK = row(2, "Pepper Steak", 35, 640.0, 12.0, 48.0, 31.0, dairy_free=True)
SALAD = row(3, "Tuna Salad", 10, 290.0, 5.8, 33.5, 14.0)
STEW = row(4, "Mystery Stew", 30)
BROTH = row(5, "Plain Broth", 15)


def compared(*rows):
    """What the `compare_recipes` tool returns for these recipes."""
    return tool_compare(rows).model_dump()


# ---------------------------------------------------------------- 2.1 the record


def test_the_understanding_record_holds_a_comparison():
    record = Understanding(
        action="compare", preferences=Preferences(), compare_ids=["rnlg-1", "rnlg-2"], aspect="prep_time"
    )
    assert record.compare_ids == ["rnlg-1", "rnlg-2"] and record.aspect == "prep_time" and record.other_aspect == ""
    plain = Understanding(action="answer", preferences=Preferences(), reply="Hi")
    assert plain.compare_ids == [] and plain.aspect == "all"


def test_an_unknown_aspect_is_rejected():
    with pytest.raises(ValidationError):
        Understanding(action="compare", preferences=Preferences(), compare_ids=["rnlg-1"], aspect="spiciness")
    with pytest.raises(ValidationError):
        Understanding(action="contrast", preferences=Preferences())


# ---------------------------------------------------------------- 3.x which recipes are meant

SHOWN = [QUICK, SLOW, UNKNOWN, TIE]


def test_ids_that_were_not_shown_are_dropped():
    assert comparison.shown_ids([QUICK["id"], "rnlg-31337", SLOW["id"]], SHOWN) == [QUICK["id"], SLOW["id"]]


def test_repeated_ids_are_dropped():
    assert comparison.shown_ids([SLOW["id"], QUICK["id"], SLOW["id"]], SHOWN) == [SLOW["id"], QUICK["id"]]


def test_selection():
    assert select([QUICK["id"], SLOW["id"]], [], "time") == Selection("nothing_shown")
    assert select([], SHOWN, "time") == Selection("unclear")
    assert select(["rnlg-31337"], SHOWN, "time") == Selection("unclear")  # nothing left after the check
    assert select([QUICK["id"]], SHOWN, "time") == Selection("one", (QUICK["id"],))
    assert select([QUICK["id"], SLOW["id"]], SHOWN, "all") == Selection("several", (QUICK["id"], SLOW["id"]))
    assert select([QUICK["id"], SLOW["id"]], SHOWN, "other") == Selection("unsupported")


def test_more_than_five_recipes_is_not_a_comparison():
    six = [row(n, f"Dish {n}", 10 + n) for n in range(10, 16)]
    ids = [r["id"] for r in six]
    assert select(ids, six, "time") == Selection("unclear")
    assert select(ids[:5], six, "time").kind == "several"


def test_the_reply_for_an_aspect_the_catalog_does_not_have():
    reply = comparison.cannot_compare_reply("Taste")
    assert reply.startswith("I can't compare taste") and render.CAN_COMPARE in reply
    # the model's words are used only when they are short and hold no digit
    assert comparison.cannot_compare_reply("").startswith("I can't compare that")
    assert comparison.cannot_compare_reply("the 3 best ones").startswith("I can't compare that")
    assert comparison.cannot_compare_reply("which one my whole family would like").startswith("I can't compare that")


# ---------------------------------------------------------------- 4.1 total time


def test_total_time_of_two_recipes():
    text = comparison_text(compared(QUICK, SLOW), "time")
    assert text.splitlines() == [
        "Total time:",
        f"- {QUICK['title']}: 20 min",
        f"- {SLOW['title']}: 45 min",
        f"{QUICK['title']} is 25 min faster than {SLOW['title']}.",
    ]


def test_the_faster_recipe_is_named_whatever_the_order():
    assert comparison_text(compared(SLOW, QUICK), "time").endswith(
        f"{QUICK['title']} is 25 min faster than {SLOW['title']}."
    )


def test_total_time_of_three_recipes_gives_the_difference_to_the_next_one():
    text = comparison_text(compared(SOUP, STEAK, SALAD), "time")
    assert text.endswith("Tuna Salad is the fastest: it is 15 min faster than the next one, Tomato Soup.")


# ---------------------------------------------------------------- 4.2 nutrition


def test_carbohydrates_across_all_suggestions():
    lines = comparison_text(compared(SOUP, STEAK, SALAD), "carbs").splitlines()
    assert lines[:4] == [
        "Carbohydrates per serving:",
        "- Tomato Soup: 22.4 g",
        "- Pepper Steak: 12 g",
        "- Tuna Salad: 5.8 g",
    ]
    assert lines[4] == (
        "Tuna Salad has the fewest carbohydrates: it has 6.2 g fewer carbohydrates per serving than the next one, "
        "Pepper Steak."
    )


def test_calories_and_fat_name_the_lowest():
    assert comparison_text(compared(SOUP, STEAK), "calories").endswith(
        "Tomato Soup has 459.5 kcal less per serving than Pepper Steak."
    )
    assert comparison_text(compared(STEAK, SALAD, SOUP), "fat").endswith(
        "Tomato Soup has the least fat: it has 9.5 g less fat per serving than the next one, Tuna Salad."
    )


def test_protein_names_the_highest():
    assert comparison_text(compared(SOUP, STEAK), "protein").endswith(
        "Pepper Steak has 42 g more protein per serving than Tomato Soup."
    )
    assert comparison_text(compared(SOUP, STEAK, SALAD), "protein").endswith(
        "Pepper Steak has the most protein: it has 14.5 g more protein per serving than the next one, Tuna Salad."
    )


# ---------------------------------------------------------------- 4.3 the same value


def test_same_value():
    text = comparison_text(compared(QUICK, TIE), "time")
    assert text.endswith(f"{QUICK['title']} and {TIE['title']} take the same time.")
    assert "faster" not in text and "fastest" not in text


def test_same_best_value_among_three():
    text = comparison_text(compared(QUICK, SLOW, TIE), "carbs")
    assert text.endswith(
        f"{QUICK['title']} and {TIE['title']} have the same carbohydrates per serving, the lowest of these."
    )
    assert "fewer" not in text and "fewest" not in text


def test_values_that_read_the_same_are_a_tie():
    almost = row(6, "Other Soup", 25, 180.52, 22.4, 6.0, 4.5)
    assert comparison_text(compared(SOUP, almost), "calories").endswith(
        "Tomato Soup and Other Soup have the same calories per serving."
    )


# ---------------------------------------------------------------- 4.4 unknown nutrition


def test_one_recipe_has_unknown_nutrition():
    lines = comparison_text(compared(STEAK, STEW, SALAD), "calories").splitlines()
    assert "- Mystery Stew: nutrition not available" in lines
    assert lines[-1] == "Tuna Salad has 350 kcal less per serving than Pepper Steak."  # among the other two
    assert "Mystery Stew" not in lines[-1]


def test_no_recipe_has_known_nutrition():
    text = comparison_text(compared(STEW, BROTH), "calories")
    assert text.splitlines()[1:3] == [
        "- Mystery Stew: nutrition not available",
        "- Plain Broth: nutrition not available",
    ]
    assert text.endswith("Nutrition is not available for either of these recipes, so there is nothing to compare.")
    assert "less" not in text and "fewest" not in text
    three = comparison_text(compared(STEW, BROTH, row(7, "Third Stew", 40)), "carbs")
    assert "for any of these recipes" in three


def test_only_one_recipe_has_known_nutrition():
    text = comparison_text(compared(SALAD, STEW), "carbs")
    assert text.endswith("Nutrition is available only for Tuna Salad, so there is nothing to compare it with.")


def test_unknown_nutrition_does_not_touch_the_time():
    assert comparison_text(compared(STEW, BROTH), "time").endswith("Plain Broth is 15 min faster than Mystery Stew.")


# ---------------------------------------------------------------- 4.5 servings and diet flags


def test_servings_have_no_winner():
    assert comparison_text(compared(SOUP, STEAK), "servings").splitlines() == [
        "Servings:",
        "- Tomato Soup: 6",
        "- Pepper Steak: 4",
    ]


def test_diet_flag():
    assert comparison_text(compared(SOUP, STEAK, SALAD), "vegetarian").splitlines() == [
        "Vegetarian:",
        "- Tomato Soup: yes",
        "- Pepper Steak: no",
        "- Tuna Salad: no",
    ]
    assert comparison_text(compared(SOUP, STEAK), "dairy_free").splitlines()[1:] == [
        "- Tomato Soup: no",
        "- Pepper Steak: yes",
    ]
    assert comparison_text(compared(SOUP, SALAD), "low_carb").splitlines() == [
        "Low-carb:",
        "- Tomato Soup: no",
        "- Tuna Salad: yes",
    ]


# ---------------------------------------------------------------- 4.6 no aspect named


def test_no_aspect_named():
    assert comparison_text(compared(SOUP, STEAK), "all").splitlines() == [
        "- Tomato Soup: 25 min, 6 servings, 180.5 kcal, 6 g protein, 22.4 g carbohydrates and 4.5 g fat per serving",
        "- Pepper Steak: 35 min, 4 servings, 640 kcal, 48 g protein, 12 g carbohydrates and 31 g fat per serving",
        "Tomato Soup is 10 min faster than Pepper Steak.",
        "Tomato Soup has 459.5 kcal less per serving than Pepper Steak.",
        "Pepper Steak has 10.4 g fewer carbohydrates per serving than Tomato Soup.",
    ]


def test_no_aspect_named_with_unknown_nutrition():
    lines = comparison_text(compared(SALAD, STEW), "all").splitlines()
    assert lines[1] == "- Mystery Stew: 30 min, 4 servings, nutrition not available"
    assert lines[2] == "Tuna Salad is 20 min faster than Mystery Stew."
    assert lines[3:] == ["Nutrition is available only for Tuna Salad, so there is nothing to compare it with."]
    assert comparison_text(compared(STEW, BROTH), "all").splitlines()[3:] == [
        "Nutrition is not available for either of these recipes, so there is nothing to compare."
    ]


# ---------------------------------------------------------------- 4.7 preparation time


def test_preparation_time():
    text = comparison_text(compared(QUICK, SLOW), "prep_time")
    assert text == comparison_text(compared(QUICK, SLOW), "time") + "\n" + render.PREP_TIME_NOTE
    assert "total time only" in render.PREP_TIME_NOTE


# ---------------------------------------------------------------- 4.8 one recipe


@pytest.mark.parametrize(
    ("recipe", "aspect", "text"),
    [
        (SOUP, "time", "Tomato Soup takes 25 min in total."),
        (SOUP, "prep_time", "Tomato Soup takes 25 min in total.\n" + render.PREP_TIME_NOTE),
        (SOUP, "calories", "Tomato Soup has 180.5 kcal per serving."),
        (SOUP, "carbs", "Tomato Soup has 22.4 g of carbohydrates per serving."),
        (STEAK, "protein", "Pepper Steak has 48 g of protein per serving."),
        (STEAK, "fat", "Pepper Steak has 31 g of fat per serving."),
        (SOUP, "servings", "Tomato Soup makes 6 servings."),
        (SOUP, "vegetarian", "Tomato Soup is vegetarian."),
        (STEAK, "vegetarian", "Pepper Steak is not vegetarian."),
        (SALAD, "low_carb", "Tuna Salad is low-carb."),
        (STEAK, "dairy_free", "Pepper Steak is dairy-free."),
        (STEW, "calories", "Nutrition is not available for Mystery Stew."),
        (STEW, "all", "Mystery Stew: 30 min, 4 servings, nutrition not available."),
        (
            SALAD,
            "all",
            "Tuna Salad: 10 min, 4 servings, 290 kcal, 33.5 g protein, 5.8 g carbohydrates and 14 g fat per serving.",
        ),
    ],
)
def test_a_question_about_one_recipe(recipe, aspect, text):
    assert single_text(recipe, aspect) == text


# ---------------------------------------------------------------- 4.9 the same figure everywhere


def test_a_suggestion_and_a_comparison_show_the_same_figure():
    recipes = [RecommendedRecipe.model_validate({**r, "reason": "Fits."}) for r in (SOUP, QUICK)]
    suggestions = "\n".join(render.suggestion_line(n, r) for n, r in enumerate(recipes, start=1))
    assert "180.5 kcal and 22.4 g carbs" in suggestions and "310 kcal and 9 g carbs" in suggestions
    calories = comparison_text(compared(SOUP, QUICK), "calories")
    carbs = comparison_text(compared(SOUP, QUICK), "carbs")
    assert "Tomato Soup: 180.5 kcal" in calories and f"{QUICK['title']}: 310 kcal" in calories
    assert "Tomato Soup: 22.4 g" in carbs and f"{QUICK['title']}: 9 g" in carbs
    assert "310.0" not in calories + carbs + suggestions


# ---------------------------------------------------------------- 4.10 the winner is the tool's


def test_the_winner_is_the_one_the_compare_tool_names():
    """For time, carbohydrates and calories: the text names the tool's winner whenever there is no tie."""
    generator = random.Random(20261216)
    rows = [
        row(100 + n, f"Dish {n}", generator.randrange(5, 90), round(generator.uniform(90, 900), 1),
            round(generator.uniform(1, 80), 1), round(generator.uniform(2, 60), 1), round(generator.uniform(1, 50), 1))
        for n in range(8)
    ] + [STEW]  # fmt: skip
    titles = {r["id"]: r["title"] for r in rows}
    checked = 0
    for size in (2, 3, 4):
        for chosen in itertools.combinations(rows, size):
            result = compared(*chosen)
            for aspect in ("time", "calories", "carbs"):
                measure = MEASURES[aspect]
                sentence = verdict(measure, result["recipes"], result[measure.tool_key])
                if " same " in sentence or "Nutrition is" in sentence:
                    continue
                assert sentence.startswith(titles[result[measure.tool_key]] + " "), sentence
                # code ranks the same way when the tool names no winner, as it does for protein and fat
                assert sentence == verdict(measure, result["recipes"])
                checked += 1
    assert checked > 500


# ---------------------------------------------------------------- 6.3 no digit from the model


def test_a_sentence_with_a_digit_is_replaced():
    fixed = render.DEFAULT_COMPARISON_OPENING
    assert comparison.without_numbers("The first one is 25 minutes faster!", fixed) == fixed
    assert comparison.without_numbers("  ", fixed) == fixed
    assert comparison.without_numbers(" Since you are short on time, here they are. ", fixed) == (
        "Since you are short on time, here they are."
    )


def test_the_comparison_reply_puts_the_text_between_the_sentences():
    assert render.comparison_reply("Opening.", "BODY", "Closing?") == "Opening.\n\nBODY\n\nClosing?"
    assert render.comparison_reply("", "BODY", " ") == (
        f"{render.DEFAULT_COMPARISON_OPENING}\n\nBODY\n\n{render.DEFAULT_COMPARISON_CLOSING}"
    )
