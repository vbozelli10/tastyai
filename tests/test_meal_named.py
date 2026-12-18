"""A named meal is enough to search (spec conversation-orchestrator; fix-meal-request-search D1, D3).

Whether a message names a meal is the model's reading, so these tests check what the prompt
tells it; the live test and the evaluation cases check what the model does.
"""

from tastyai.agents import prompts


def ask_rule():
    return next(line for line in prompts.ORCHESTRATOR_SYSTEM.splitlines() if line.startswith("- ask:"))


def test_the_rule_names_what_is_enough_to_search():
    rule = ask_rule()
    assert "it names no meal, dish or ingredient" in rule
    assert '"I\'m hungry"' in rule and '"something nice"' in rule
    assert "A message that names a meal or a dish is enough to search" in rule
    assert '"what should I make for lunch?"' in rule and '"una idea para el desayuno"' in rule


def test_the_rule_keeps_one_question_and_known_preferences():
    rule = ask_rule()
    assert "Put ONE short question in reply" in rule
    assert "If any preference or wish is already known, prefer search." in rule


def test_the_prompt_does_not_quote_the_evaluation():
    """D1: a prompt that quotes its test passes it without showing the rule works."""
    text = prompts.ORCHESTRATOR_SYSTEM.lower()
    assert "qué puedo cenar" not in text and "something nice." not in prompts.ORCHESTRATOR_SYSTEM
