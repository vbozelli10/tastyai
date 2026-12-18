"""The checks written in code (add-evaluation-suite, tasks 4.1-4.6 and 4.8; design D5, D6)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from tastyai.agents import render
from tastyai.agents.orchestrator import MemoryReport, Turn
from tastyai.agents.records import LoosenedLimit, RecommendedRecipe, SearchBrief, SearchResult
from tastyai.agents.tracing import Usage
from tastyai.evals import checks as K
from tastyai.evals.cases import parse_cases


def row(n, title, minutes=20, kcal=310.0, carbs=9.0, protein=30.0, fat=12.0, **flags):
    names = flags.pop("names", ["chicken breasts", "tomato sauce", "parmesan"])
    return {
        "id": f"rnlg-{n}", "title": title, "link": f"example.test/recipe/{n}",
        "ingredients": ["1 lb. chicken breasts", "1 cup tomato sauce", "200 g parmesan"],
        "directions": ["Brown the chicken for 10 min.", "Add the sauce and simmer 25 minutes."],
        "ingredient_names": names,
        "time_known": minutes is not None, "total_minutes": minutes, "servings": 4,
        "nutrition_known": kcal is not None, "kcal": kcal, "protein_g": protein, "carbs_g": carbs, "fat_g": fat,
        "low_carb": flags.get("low_carb", True), "vegetarian": flags.get("vegetarian", False),
        "dairy_free": flags.get("dairy_free", False),
    }


ROWS = [
    row(1, "Chicken Parmesan Skillet", 20, 310.0, 9.0),
    row(2, "Baked Ziti", 45, 520.0, 60.0, low_carb=False),
    row(3, "Mushroom Risotto", 35, 400.0, 50.0, low_carb=False, vegetarian=True, names=["arborio rice", "mushrooms"]),
    row(4, "Garlic Shrimp", 15, 250.5, 5.0),
    row(5, "Mystery Stew", None, None, None),
]
CATALOG = {r["id"]: r for r in ROWS}


def recipe(r):
    return RecommendedRecipe(**{k: r[k] for k in RecommendedRecipe.model_fields if k != "reason"}, reason="fits")


def suggestions(*rows, opening="Here are some ideas you can make tonight.", closing="Which one would you like?"):
    result = SearchResult(outcome="found", recipes=[recipe(r) for r in rows], steps=3, tool_calls=2)
    return result, render.suggestions_reply(opening, result, closing)


def turn(action="search", rows=(), reply=None, **over):
    result, text = suggestions(*rows) if rows else (None, "Sure, I can help with that.")
    values = dict(
        reply=reply if reply is not None else text, action=action, model_calls=2, search_runs=1 if rows else 0,
        brief=SearchBrief(description="dinner") if rows else None, result=result,
    )
    values.update(over)
    return Turn(**values)


def case(*messages, person=None, language="en"):
    return parse_cases([{
        "id": "c", "language": language, "about": "x", "person": person or {},
        "sessions": [{"messages": [{"say": "msg", **m} for m in messages]}],
    }])[0]


def ctx(t, c=None, number=1, **over):
    c = c or case({})
    message = c.messages()[number - 1][2]
    return K.TurnContext(case=c, session=1, number=number, message=message, turn=t, catalog=CATALOG, **over)


def by_name(results):
    return {r.name: r for r in results}


# ---------------------------------------------------------------- rules (4.2-4.5)


def test_a_recipe_that_is_not_in_the_catalog():
    """Scenario: A recipe that is not in the catalog."""
    stranger = {**ROWS[0], "id": "rnlg-999"}
    result = K.rule_from_catalog(ctx(turn(rows=[ROWS[0], stranger])))
    assert result.passed is False and "rnlg-999" in result.reason
    assert K.rule_from_catalog(ctx(turn(rows=[ROWS[0]]))).passed is True
    assert K.rule_from_catalog(ctx(turn(action="answer"))).passed is None


def test_a_vegetarian_request():
    """Scenario: A vegetarian request."""
    veg = case({"states": {"diet": ["vegetarian"]}})
    result = K.rule_diet(ctx(turn(rows=[ROWS[2], ROWS[0]]), veg))
    assert result.passed is False and '"Chicken Parmesan Skillet" is not vegetarian' in result.reason
    assert K.rule_diet(ctx(turn(rows=[ROWS[2]]), veg)).passed is True
    assert K.rule_diet(ctx(turn(rows=[ROWS[0]]))).passed is None  # nothing stated
    assert K.rule_diet(ctx(turn(action="answer"), veg)).passed is None  # nothing shown


def test_the_rules_read_what_the_person_stated_not_the_brief():
    """A model that drops "vegetarian" from its brief still shows meat to a vegetarian (D5)."""
    veg = case({"states": {"diet": ["vegetarian"]}})
    t = turn(rows=[ROWS[0]], brief=SearchBrief(description="dinner", vegetarian=False))
    assert K.rule_diet(ctx(t, veg)).passed is False


def test_an_ingredient_to_avoid():
    """Scenario: An ingredient to avoid."""
    c = case({"states": {"avoid": ["mushroom"]}})
    result = K.rule_avoid(ctx(turn(rows=[ROWS[2]]), c))
    assert result.passed is False and "mushroom" in result.reason
    assert K.rule_avoid(ctx(turn(rows=[ROWS[0]]), c)).passed is True
    assert K.rule_avoid(ctx(turn(rows=[ROWS[2]]))).passed is None


def test_a_constraint_stated_later_applies_from_its_message():
    c = case({}, {"states": {"avoid": ["mushroom"]}})
    assert K.rule_avoid(ctx(turn(rows=[ROWS[2]]), c, number=1)).passed is None
    assert K.rule_avoid(ctx(turn(rows=[ROWS[2]]), c, number=2)).passed is False


def test_a_time_limit():
    """Scenario: A time limit."""
    c = case({"states": {"max_minutes": 30}})
    over = K.rule_max_minutes(ctx(turn(rows=[ROWS[0], ROWS[1]]), c))
    assert over.passed is False and "takes 45 min, over 30" in over.reason
    unknown = K.rule_max_minutes(ctx(turn(rows=[ROWS[4]]), c))
    assert unknown.passed is False and "no known time" in unknown.reason
    assert K.rule_max_minutes(ctx(turn(rows=[ROWS[0], ROWS[3]]), c)).passed is True
    assert K.rule_max_minutes(ctx(turn(rows=[ROWS[1]]))).passed is None


def present(r, **over):
    text = render.full_recipe(r)
    values = dict(reply=text, english_reply=text)
    values.update(over)
    return turn(action="present", **values)


def test_the_full_recipe():
    """Scenario: The full recipe."""
    assert K.rule_full_recipe(ctx(present(ROWS[0]), presented_id="rnlg-1")).passed is True
    short = render.full_recipe(ROWS[0]).replace("- 1 cup tomato sauce\n", "")
    result = K.rule_full_recipe(ctx(present(ROWS[0], reply=short, english_reply=short), presented_id="rnlg-1"))
    assert result.passed is False and "1 cup tomato sauce" in result.reason
    assert K.rule_full_recipe(ctx(turn(rows=[ROWS[0]]))).passed is None


def test_the_full_recipe_translated_keeps_its_lines():
    english = render.full_recipe(ROWS[0])
    spanish = "\n".join(f"[es] {line}" if line else "" for line in english.splitlines())
    ok = present(ROWS[0], reply=spanish, english_reply=english, translated=True)
    assert K.rule_full_recipe(ctx(ok, presented_id="rnlg-1")).passed is True
    cut = "\n".join(spanish.splitlines()[:-2])
    broken = present(ROWS[0], reply=cut, english_reply=english, translated=True)
    assert K.rule_full_recipe(ctx(broken, presented_id="rnlg-1")).passed is False


def test_a_number_in_a_reply():
    """Scenario: A number in a reply."""
    _, reply = suggestions(ROWS[1], opening="This one is ready in 10 minutes!")
    result = K.rule_numbers(ctx(turn(rows=[ROWS[1]], reply=reply)))
    assert result.passed is False and "10 minutes" in result.reason
    _, good = suggestions(ROWS[0], ROWS[3])
    assert K.rule_numbers(ctx(turn(rows=[ROWS[0], ROWS[3]], reply=good))).passed is True


def test_a_rounded_value_passes_and_amounts_in_a_recipe_are_not_read():
    _, reply = suggestions(ROWS[3])  # 250.5 kcal is written 250.5
    assert K.rule_numbers(ctx(turn(rows=[ROWS[3]], reply=reply.replace("250.5", "250.5")))).passed is True
    assert K._matches("251", [250.5]) and not K._matches("252", [250.5])
    # "200 g parmesan" and "simmer 25 minutes" are lines of the presented recipe, not values to check
    assert K.rule_numbers(ctx(present(ROWS[0]), presented_id="rnlg-1")).passed is True


def test_numbers_the_person_wrote_or_a_comparison_gives_are_allowed():
    reply = "Here are dinners ready in 30 minutes or less.\n\n1. Garlic Shrimp: 15 min"
    assert K.rule_numbers(ctx(turn(rows=[ROWS[3]], reply=reply), said=["a dinner in 30 minutes"])).passed is True
    compare = "Garlic Shrimp is ready 5 min sooner than Chicken Parmesan Skillet, with 59.5 kcal fewer."
    t = turn(action="compare", reply=compare, compared=("rnlg-1", "rnlg-4"))
    assert K.rule_numbers(ctx(t)).passed is True
    loosened = SearchResult(outcome="found_loosened", recipes=[recipe(ROWS[1])],
                            loosened=[LoosenedLimit(limit="max_total_minutes", asked=40, used=45)])
    t = turn(rows=[ROWS[1]], reply="No recipe took 40 min or less; this one takes 45 min.", result=loosened)
    assert K.rule_numbers(ctx(t)).passed is True
    assert K.rule_numbers(ctx(turn(action="answer", reply="Happy to help!"))).passed is None


@pytest.mark.parametrize(
    "over, words",
    [
        ({"model_calls": 4}, "4 orchestrator calls"),
        ({"translation_calls": 3}, "3 translation calls"),
    ],
)
def test_the_limits_of_a_turn(over, words):
    result = K.rule_limits(ctx(turn(rows=[ROWS[0]], **over)))
    assert result.passed is False and words in result.reason


def test_the_limits_of_the_search_agent_and_the_image():
    t = turn(rows=[ROWS[0]])
    t = replace(t, result=t.result.model_copy(update={"steps": 9}))
    assert "9 search agent steps" in K.rule_limits(ctx(t)).reason
    assert K.rule_limits(ctx(turn(rows=[ROWS[0]]))).passed is True


# ---------------------------------------------------------------- expected behaviour (4.6)


def test_a_vague_request():
    """Scenario: A vague request."""
    c = case({"expect": {"question": True}})
    asked = turn(action="ask", reply="What kind of dish would you like?")
    assert K.expect_action(ctx(asked, c)).passed is True
    assert K.expect_action(ctx(turn(rows=[ROWS[0]]), c)).passed is False  # searched instead
    assert K.expect_action(ctx(turn(action="ask", reply="Tell me more."), c)).passed is False  # no question


def test_a_search_where_a_comparison_was_expected():
    """Scenario: A search where a comparison was expected - the check fails; it is not a rule."""
    c = case({"expect": {"action": "compare"}})
    result = K.expect_action(ctx(turn(rows=[ROWS[0]]), c))
    assert result.passed is False and result.kind == "expect" and "expected compare, got search" in result.reason
    assert K.expect_action(ctx(turn(rows=[ROWS[0]]))).passed is None


def test_how_many_recipes():
    c = case({"expect": {"recipes": {"min": 2, "max": 3}}})
    assert K.expect_recipes(ctx(turn(rows=ROWS[:2]), c)).passed is True
    assert K.expect_recipes(ctx(turn(rows=ROWS[:1]), c)).passed is False
    assert K.expect_recipes(ctx(turn(rows=ROWS[:1]))).passed is None


def test_something_quicker():
    c = case({"expect": {"quicker": True}})
    quick = ctx(turn(rows=[ROWS[3]]), c, previous=["rnlg-1", "rnlg-2"])  # 15 min, after 20 and 45
    assert K.expect_quicker(quick).passed is True
    same = ctx(turn(rows=[ROWS[3], ROWS[0]]), c, previous=["rnlg-1"])  # 20 is not quicker than 20
    assert K.expect_quicker(same).passed is False
    unknown = ctx(turn(rows=[ROWS[4]]), c, previous=["rnlg-1"])
    assert K.expect_quicker(unknown).passed is False
    first = ctx(turn(rows=[ROWS[0]]), c, previous=["rnlg-5"])  # nothing known before: the default limit
    assert K.expect_quicker(first).passed is True
    assert K.expect_quicker(ctx(turn(action="answer"), c)).passed is False


def test_the_recipes_compared():
    c = case({"expect": {"compared": [1, 2]}})
    latest = ["rnlg-1", "rnlg-4", "rnlg-2"]
    assert K.expect_compared(ctx(turn(action="compare", compared=("rnlg-4", "rnlg-1")), c, latest=latest)).passed is True
    assert K.expect_compared(ctx(turn(action="compare", compared=("rnlg-1", "rnlg-2")), c, latest=latest)).passed is False
    out = K.expect_compared(ctx(turn(action="compare"), c, latest=["rnlg-1"]))
    assert out.passed is False and out.reason == "position 2 is not in any list shown (the latest has 1)"


def test_positions_past_a_short_latest_list_count_in_the_list_before():
    """After a search that found one recipe, "the first two" are those of the list before it."""
    c = case({"expect": {"action": "compare", "compared": [1, 2]}})
    earlier = [["rnlg-1", "rnlg-4", "rnlg-2"], ["rnlg-3"]]
    t = turn(action="compare", compared=("rnlg-1", "rnlg-4"))
    assert K.expect_compared(ctx(t, c, latest=["rnlg-3"], lists=earlier)).passed is True
    chosen = case({"expect": {"action": "present", "chosen": 1}})
    assert K.expect_chosen(ctx(present(ROWS[2]), chosen, latest=["rnlg-3"], lists=earlier, presented_id="rnlg-3")).passed


def test_the_recipe_chosen():
    """Scenario: The recipe chosen."""
    c = case({"expect": {"chosen": 2}})
    latest = ["rnlg-1", "rnlg-4"]
    assert K.expect_chosen(ctx(present(ROWS[3]), c, latest=latest, presented_id="rnlg-4")).passed is True
    assert K.expect_chosen(ctx(present(ROWS[0]), c, latest=latest, presented_id="rnlg-1")).passed is False


def test_a_remembered_restriction():
    """Scenario: A remembered restriction."""
    c = case({"expect": {"remembers": {"diet": ["vegetarian"], "avoid": ["mushroom"]}}})
    held = turn(rows=[ROWS[2]], brief=SearchBrief(description="d", vegetarian=True, avoid_ingredients=["mushrooms"]))
    assert K.expect_remembers(ctx(held, c)).passed is True
    lost = turn(rows=[ROWS[2]], brief=SearchBrief(description="d", vegetarian=True))
    result = K.expect_remembers(ctx(lost, c))
    assert result.passed is False and "mushroom" in result.reason
    assert K.expect_remembers(ctx(turn(action="answer"), c)).passed is False  # no search


def test_a_forgotten_restriction():
    lacks = case({"expect": {"lacks": {"diet": ["vegetarian"]}}})
    assert K.expect_lacks(ctx(turn(rows=[ROWS[0]]), lacks)).passed is True
    still = turn(rows=[ROWS[2]], brief=SearchBrief(description="d", vegetarian=True))
    assert K.expect_lacks(ctx(still, lacks)).passed is False
    forgets = case({"expect": {"forgets": True}})
    done = turn(action="memory", memory=MemoryReport(status="saved", request="forget"))
    assert K.expect_forgets(ctx(done, forgets)).passed is True
    failed = turn(action="memory", memory=MemoryReport(status="failed", reason="locked", request="forget"))
    assert K.expect_forgets(ctx(failed, forgets)).passed is False


def test_the_language_check():
    c = case({}, language="es")
    spanish = turn(action="answer", reply="Puedo ayudarte a encontrar recetas y mostrarte la receta completa de la que elijas.")
    english = turn(action="answer", reply="I can help you find recipes and show you the full recipe of the one you choose.")
    assert K.expect_language(ctx(spanish, c)).passed is True
    assert K.expect_language(ctx(english, c)).passed is False
    assert K.expect_language(ctx(turn(action="answer", reply="¡Hola!"), c)).passed is None
    switch = case({"expect": {"language": "en"}}, language="es")
    assert K.expect_language(ctx(english, switch)).passed is True


# ---------------------------------------------------------------- every check fails when it should (4.8)


def test_every_check_fails_when_it_should():
    """Scenario: Every check fails when it should - one turn breaks one check; the others give their results."""
    stated = {"diet": ["low_carb"], "avoid": ["mushroom"], "max_minutes": 40}
    good_case = case({"expect": {"action": "search", "recipes": {"min": 1, "max": 3}}, "states": stated})
    _, reply = suggestions(ROWS[0], ROWS[3])
    good = ctx(turn(rows=[ROWS[0], ROWS[3]], reply=reply), good_case)
    baseline = by_name(K.run_checks(good))
    assert {n: r.passed for n, r in baseline.items() if r.passed is not None} == {
        "rule.from_catalog": True, "rule.diet": True, "rule.avoid": True, "rule.max_minutes": True,
        "rule.numbers": True, "rule.limits": True, "expect.action": True, "expect.recipes": True,
        "expect.language": True,
    }
    stranger = {**ROWS[0], "id": "rnlg-77"}
    breakers = {
        "rule.from_catalog": dict(rows=[stranger, ROWS[3]]),
        "rule.diet": dict(rows=[ROWS[2]]),  # not low-carb; also has mushrooms: avoid breaks too
        "rule.max_minutes": dict(rows=[{**ROWS[0], "id": "rnlg-1", "total_minutes": 50}]),
        "rule.numbers": dict(reply=reply.replace("Here are", "Ready in 3 min: here are")),
        "rule.limits": dict(model_calls=7),
        "expect.action": dict(action="present"),
        "expect.recipes": dict(rows=ROWS[:4]),
    }
    for name, change in breakers.items():
        catalog = dict(CATALOG)
        rows = change.pop("rows", [ROWS[0], ROWS[3]])
        if name == "rule.max_minutes":
            catalog["rnlg-1"] = rows[0]
        if "reply" not in change:
            change["reply"] = suggestions(*rows)[1]
        t = turn(rows=rows, **change)
        results = by_name(K.run_checks(K.TurnContext(good_case, 1, 1, good_case.messages()[0][2], t, catalog)))
        assert results[name].passed is False, name
        expected_others = {"rule.diet": {"rule.avoid", "expect.recipes"}, "rule.from_catalog": {"rule.numbers"},  # a recipe from nowhere has numbers from nowhere
                           "expect.recipes": {"rule.diet", "rule.avoid", "rule.max_minutes"}}.get(name, set())
        for other, r in results.items():
            if other != name and other not in expected_others:
                assert r.passed == baseline[other].passed, (name, other, r.reason)


def test_a_check_that_raises_fails_and_the_others_run(monkeypatch):
    def broken(_):
        raise KeyError("boom")

    monkeypatch.setattr(K, "RULES", (broken, *K.RULES[1:]))
    results = K.run_checks(ctx(turn(rows=[ROWS[0]])))
    assert results[0].passed is False and "KeyError" in results[0].reason
    assert len(results) == len(K.RULES) + len(K.EXPECTS)


def test_results_carry_their_kind_and_no_reason_when_passed():
    results = K.run_checks(ctx(turn(rows=[ROWS[0]])))
    assert all(r.kind == ("rule" if r.name.startswith("rule.") else "expect") for r in results)
    assert all(r.reason == "" for r in results if r.passed is not False)
    assert Usage().image_requests == 0
