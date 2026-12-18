"""Whole turns in other languages (spec conversation-orchestrator; add-language-detection tasks 2.4 to 2.6, 5.x, 6.4 to 6.7).

The model is scripted, as in test_orchestrator.py. It also stands in for the
translator: its translation is worked out from the English reply it is sent, by
replacing the English words these tests know with Spanish ones. Numbers, titles
and links are left alone, as a good translation leaves them.
"""

import re

import pytest

from tastyai.agents import language, prompts, render
from tastyai.agents.orchestrator import Conversation, state_summary
from tastyai.agents.records import new_state
from tastyai.data import settings as S
from tests.conftest import MCP_ROWS, QUICK_ID, SLOW_ID, TIMELESS_ROWS
from tests.scripted import compare, reply_text, run, scripted, text, translation, understand
from tests.test_orchestrator import FAILED, NOTHING, FakeTools, StubSearch, found, system_text, talk

QUICK, SLOW, UNKNOWN, TIE = MCP_ROWS  # 20 min / 310 kcal / 9 g, 45 / 520 / 60, 30 / unknown, the same as QUICK
TIMELESS = TIMELESS_ROWS[0]  # time unknown
MINUTES = re.compile(r"\d+\s*min")

SPANISH = [
    ("Good choice of dinner!", "¡Buena elección para la cena!"),
    ("Which one would you like?", "¿Cuál te gustaría?"),
    ("Here is how they compare.", "Así se comparan."),
    ("Would you like one of them?", "¿Quieres alguna de ellas?"),
    ("kcal and", "kcal y"),
    ("g carbs per serving", "g de carbohidratos por porción"),
    ("Fits:", "Encaja:"),
    ("nutrition not available", "nutrición no disponible"),
    ("time not stated", "tiempo no indicado"),
    ("Total time:", "Tiempo total:"),
    ("Servings:", "Porciones:"),
    ("Nutrition per serving (estimate):", "Nutrición por porción (estimación):"),
    ("g protein", "g de proteína"),
    ("g carbohydrates", "g de carbohidratos"),
    ("g fat", "g de grasa"),
    ("Ingredients:", "Ingredientes:"),
    ("Directions:", "Preparación:"),
    ("Source:", "Fuente:"),
    ("lb. chicken breasts", "lb. de pechugas de pollo"),
    ("cup tomato sauce", "taza de salsa de tomate"),
    ("cup parmesan", "taza de parmesano"),
    ("c. Parmesan cheese", "taza de queso parmesano"),
    ("Brown the chicken in a skillet.", "Dora el pollo en una sartén."),
    ("Add the sauce and simmer until done.", "Añade la salsa y cocina a fuego lento hasta que esté listo."),
    ("Bake at 350° for 20 minutes.", "Hornea a 350° durante 20 minutos."),
    ("Stir well.", "Remueve bien."),
    ("faster than", "más rápida que"),
    (render.SEARCH_FAILED, "Lo siento, ahora mismo no puedo buscar recetas. Inténtalo de nuevo en un momento."),
    ("I couldn't find a recipe in the catalog that fits all of that.", "No encontré ninguna receta en el catálogo que cumpla todo eso."),
    ("You could allow more than", "Podrías permitir más de"),
    ("minutes.", "minutos."),
    (render.REPHRASE, "Perdona, no te entendí. ¿Puedes decirlo de otra forma?"),
    (render.WHICH_RECIPE, "¿Cuál de las recetas quieres? Dime su nombre o su número en la lista."),
]


def to_spanish(english: str) -> str:
    for before, after in SPANISH:
        english = english.replace(before, after)
    return english


def request_text(messages) -> str:
    """The reply the translator was asked to translate."""
    return messages[1].content.split("<text>\n", 1)[1].rsplit("\n</text>", 1)[0]


def spanish(change=lambda translated: translated):
    """A prepared translation into Spanish; `change` can spoil it."""
    return lambda messages: translation(change(to_spanish(request_text(messages))))


def search_es(**preferences):
    """The model replies of a search turn in Spanish: understanding, the two sentences, the translation."""
    return [
        understand("search", language="es", **{"description": "italian dinner", **preferences}),
        reply_text(),
        spanish(),
    ]


# ================================================================ the conversation language

# ---------------------------------------------------------------- 6.4 Detects the language of each message


def test_first_message_in_spanish():
    model = scripted(understand("answer", reply="¡Hola! ¿Qué te apetece cenar?", language="es"))
    turns, state, _, _ = talk(model, ["Hola, busco una cena italiana baja en carbohidratos"])
    assert state["language"] == "es" and turns[0].language == "es"
    assert turns[0].reply == "¡Hola! ¿Qué te apetece cenar?"  # the model wrote it in Spanish itself


def test_first_message_in_english():
    model = scripted(understand("answer", reply="Hello! What would you like to eat?", language="en"))
    turns, state, _, _ = talk(model, ["Hi, I'm looking for a low-carb Italian dinner"])
    assert state["language"] == "en" and turns[0].language == "en"
    assert turns[0].reply == "Hello! What would you like to eat?" and turns[0].translation_calls == 0


def test_a_model_that_reports_no_language_leaves_english():
    """An understanding without the field, as the tests written before this change give it."""
    turns, state, _, _ = talk(scripted(understand("answer", reply="Hello!")), ["hello"])
    assert state["language"] == "en" and turns[0].language == "en"


# ---------------------------------------------------------------- 2.4 messages that show no language


def test_a_message_that_shows_no_language():
    model = scripted(
        understand("answer", reply="¡Hola! ¿Qué te apetece?", language="es"),
        understand("ask", reply="¿A qué receta te refieres?", language=""),
    )
    turns, state, _, _ = talk(model, ["hola", "2"])
    assert state["language"] == "es" and [t.language for t in turns] == ["es", "es"]
    assert turns[1].reply == "¿A qué receta te refieres?"


def test_the_first_message_shows_no_language():
    turns, state, _, _ = talk(scripted(understand("answer", reply="How can I help?", language="")), ["ok"])
    assert state["language"] == "en" and turns[0].language == "en"


def test_the_language_stays_when_the_understand_step_fails():
    """Invalid output twice: the fixed reply asks to rephrase, in the language the conversation already had."""
    model = scripted(
        understand("answer", reply="¡Hola!", language="es"), text("not a tool call"), text("still not"), spanish()
    )
    turns, state, _, _ = talk(model, ["hola", "???"])
    assert turns[1].action == "rephrase" and state["language"] == "es"
    assert turns[1].reply == "Perdona, no te entendí. ¿Puedes decirlo de otra forma?"
    assert turns[1].english_reply == render.REPHRASE and turns[1].translated


def test_no_translation_is_tried_when_the_model_cannot_be_reached():
    """The model failed twice in the understand step: asking it to translate would only fail again, slowly."""
    model = scripted(
        understand("answer", reply="¡Hola!", language="es"), RuntimeError("no connection"), RuntimeError("no connection")
    )
    turns, state, _, _ = talk(model, ["hola", "una cena rápida"])
    assert turns[1].action == "error" and turns[1].reply == render.MODEL_FAILED
    assert turns[1].translation_calls == 0 and not turns[1].translated
    assert state["language"] == "es" and len(model.calls) == 3


# ---------------------------------------------------------------- 2.5 the model is told the language


def test_the_state_given_to_the_model_names_the_language():
    assert state_summary(new_state()).splitlines()[0] == "Conversation language: en"
    model = scripted(
        understand("answer", reply="¡Hola!", language="es"), understand("answer", reply="Claro.", language="")
    )
    talk(model, ["hola", "ok"])
    assert "Conversation language: en" in system_text(model, 0)  # before the first message
    assert "Conversation language: es" in system_text(model, 1)


# ---------------------------------------------------------------- 6.7 names do not change the language


def test_a_dish_name_from_another_language():
    """The understand step reports the language of the sentence, English; the Italian name changes nothing."""
    model = scripted(
        understand("answer", reply="Hello!", language="en"),
        understand("search", description="spaghetti alla puttanesca", language="en"),
        reply_text(),
    )
    turns, state, _, _ = talk(model, ["hello", "I'd like spaghetti alla puttanesca tonight"], StubSearch(found(QUICK)))
    assert state["language"] == "en" and turns[1].language == "en" and turns[1].translation_calls == 0


def test_a_recipe_title_in_english_inside_a_spanish_message():
    model = scripted(
        *search_es(),
        understand("present", chosen_id=QUICK_ID, language="es", description="italian dinner"),
        spanish(),
    )
    turns, state, _, _ = talk(
        model, ["una cena italiana", f"me quedo con el {QUICK['title']}"], StubSearch(found(QUICK, SLOW))
    )
    assert state["language"] == "es" and turns[1].language == "es" and state["chosen_id"] == QUICK_ID


def test_only_a_title_keeps_the_language():
    """A message that is only a recipe title shows no language: the understand step leaves it empty."""
    model = scripted(
        *search_es(), understand("present", chosen_id=QUICK_ID, language="", description="italian dinner"), spanish()
    )
    turns, state, _, _ = talk(model, ["una cena italiana", QUICK["title"]], StubSearch(found(QUICK, SLOW)))
    assert state["language"] == "es" and turns[1].reply.splitlines()[2] == "Tiempo total: 20 min"


# ---------------------------------------------------------------- 6.5 Follows the person when they change language


def test_from_english_to_spanish():
    model = scripted(
        understand("search", description="vegetarian dinner", vegetarian=True, language="en"),
        reply_text(),
        understand("search", description="vegetarian dinner", vegetarian=True, max_total_minutes=15, language="es"),
        reply_text(),
        spanish(),
    )
    turns, state, search, _ = talk(
        model, ["a vegetarian dinner", "¿tienes algo más rápido?"], StubSearch(found(SLOW), found(QUICK))
    )
    assert [t.language for t in turns] == ["en", "es"] and state["language"] == "es"
    assert "kcal and" in turns[0].reply and not turns[0].translated  # the first reply is in English
    assert "kcal y" in turns[1].reply and turns[1].translated  # the second in Spanish
    assert search.briefs[1].vegetarian is True and search.briefs[1].exclude_ids == [SLOW_ID]  # the state was kept
    assert [r["id"] for r in state["shown"]] == [SLOW_ID, QUICK_ID]


def test_back_to_english():
    model = scripted(
        *search_es(),
        understand("present", chosen_id=QUICK_ID, language="en", description="italian dinner"),
    )
    turns, state, _, _ = talk(model, ["una cena italiana", "thanks, show me the first one"], StubSearch(found(QUICK)))
    assert [t.language for t in turns] == ["es", "en"] and state["language"] == "en"
    assert "Total time: 20 min" in turns[1].reply and turns[1].translation_calls == 0


# ================================================================ replies in the conversation language

# ---------------------------------------------------------------- 5.3 suggestions


def test_suggestions_in_spanish():
    """Scenarios "Suggestions" and "Values in translated suggestions"."""
    model = scripted(*search_es(low_carb=True))
    turns, state, search, _ = talk(model, ["una cena italiana baja en carbohidratos"], StubSearch(found(QUICK, SLOW, TIE)))
    turn = turns[0]
    lines = [line for line in turn.reply.splitlines() if line.strip()]
    assert lines[0] == "¡Buena elección para la cena!" and lines[-1] == "¿Cuál te gustaría?"
    for position, row in enumerate((QUICK, SLOW, TIE), start=1):  # the order the search agent returned
        line = lines[position]
        assert line.startswith(f"{position}. {row['title']} - {row['total_minutes']} min, ")  # the title of the catalog
        assert f"{row['kcal']:g} kcal y {row['carbs_g']:g} g de carbohidratos por porción" in line
        assert f"Encaja: {row['title']}." in line  # the reason, in Spanish
    assert "per serving" not in turn.reply and "kcal and" not in turn.reply
    assert search.briefs[0].low_carb is True and state["last_suggested"] == [r["id"] for r in (QUICK, SLOW, TIE)]


def test_sentences_the_model_wrote_in_spanish_stay():
    """Seen with the real model: told to write English, it wrote both sentences in Spanish (design D5)."""
    opening, closing = "¡Qué buena elección para la cena de hoy!", "¿Cuál de estas te gustaría preparar?"
    model = scripted(understand("search", language="es", description="italian dinner"), reply_text(opening, closing), spanish())
    turns, *_ = talk(model, ["una cena italiana"], StubSearch(found(QUICK, SLOW)))
    turn = turns[0]
    lines = language.lines(turn.reply)
    assert turn.translated and turn.translation_calls == 1  # the first translation is accepted
    assert lines[0] == opening and lines[-1] == closing and "por porción" in lines[1]
    assert "Write both sentences in English." in model.calls[1][1].content  # what the model was asked


def test_a_fixed_sentence_left_in_english_is_not_sent():
    """The sentences call failed, so code used its own English sentences: those must be translated."""
    fixed = lambda translated: translated.replace(  # noqa: E731
        render.DEFAULT_OPENING, "Aquí tienes algunas opciones del catálogo:"
    ).replace(render.DEFAULT_CLOSING, "¿Quieres la receta completa de alguna, o busco otra cosa?")
    model = scripted(
        understand("search", language="es", description="italian dinner"),
        text("no tool call"),
        spanish(),  # the recipes in Spanish, the two fixed sentences left in English
        spanish(fixed),
    )
    turns, *_ = talk(model, ["una cena italiana"], StubSearch(found(QUICK, SLOW)))
    turn = turns[0]
    assert render.DEFAULT_CLOSING in turn.english_reply
    assert turn.translated and turn.translation_calls == 2 and render.DEFAULT_CLOSING not in turn.reply


def test_the_translator_is_told_which_titles_to_keep():
    model = scripted(*search_es())
    talk(model, ["una cena italiana"], StubSearch(found(QUICK, SLOW)))
    request = model.calls[2][1].content
    assert "code): es" in request and f"- {QUICK['title']}" in request and f"- {SLOW['title']}" in request


# ---------------------------------------------------------------- 5.4 the full recipe

LONG_ID = "rnlg-9100099"
LONG = {
    **QUICK,
    "id": LONG_ID,
    "title": "Sunday Chicken Bake",
    "ingredients": ["1 lb. chicken breasts", "1 cup tomato sauce", "1/2 c. Parmesan cheese", "1 cup parmesan", "2 cup tomato sauce"],
    "directions": ["Brown the chicken in a skillet."] + ["Stir well."] * 6 + ["Bake at 350° for 20 minutes.", "Add the sauce and simmer until done."],
    "link": "www.cookbooks.com/Recipe-Details.aspx?id=1041942",
}  # fmt: skip


def present_in_spanish(change=lambda translated: translated, more=()):
    tools = FakeTools()
    tools.records[LONG_ID] = LONG
    model = scripted(
        *search_es(), understand("present", chosen_id=LONG_ID, language="es", description="italian dinner"), spanish(change), *more
    )
    turns, state, _, _ = talk(model, ["una cena italiana", "me quedo con la primera"], StubSearch(found(LONG, SLOW)), tools)
    return turns[1], state, model


def test_the_full_recipe_in_spanish():
    """Scenarios "The full recipe", "Full recipe in another language" and "The source link"."""
    turn, state, _ = present_in_spanish()
    lines = turn.reply.splitlines()
    assert lines[0] == LONG["title"]  # the title of the catalog
    assert "Tiempo total: 20 min" in lines and "Porciones: 4" in lines
    assert "Nutrición por porción (estimación): 310 kcal, 30 g de proteína, 9 g de carbohidratos, 12 g de grasa" in lines
    start, end = lines.index("Ingredientes:"), lines.index("Preparación:")
    ingredients = lines[start + 1 : end - 1]
    steps = [line for line in lines[end + 1 :] if re.match(r"\d+\. ", line)]
    assert len(ingredients) == 5 and len(steps) == 9  # as many as the catalog has
    assert ingredients[0] == "- 1 lb. de pechugas de pollo" and ingredients[4] == "- 2 taza de salsa de tomate"  # same order
    assert steps[0] == "1. Dora el pollo en una sartén." and steps[8].startswith("9. Añade la salsa")
    assert f"Fuente: {LONG['link']}" in lines  # the link of the catalog
    for english in ("Total time:", "Servings:", "Ingredients:", "Directions:", "Source:"):
        assert english not in turn.reply
    assert state["chosen_id"] == LONG_ID and turn.translated


def test_quantities_are_not_converted():
    """Scenario "Quantities are not converted"."""
    turn, _, _ = present_in_spanish()
    assert "- 1/2 taza de queso parmesano" in turn.reply and "8. Hornea a 350° durante 20 minutos." in turn.reply
    assert not re.search(r"\d\s*(g|gramos|ml|°C)\b", turn.reply.replace(" g de ", " "))  # nothing the catalog does not have
    assert sorted(language.numbers(turn.reply)) == sorted(language.numbers(turn.english_reply))


def test_a_converted_unit_is_not_sent():
    """A translation that adds Celsius is asked for again; the corrected one is sent."""
    turn, _, model = present_in_spanish(lambda translated: translated.replace("350°", "350° (175 °C)"), more=[spanish()])
    assert "175" not in turn.reply and "Hornea a 350° durante 20 minutos." in turn.reply
    assert turn.translation_calls == 2 and turn.translated and model.replies == []


# ---------------------------------------------------------------- 5.6 fixed messages


def test_nothing_found_in_spanish():
    model = scripted(understand("search", language="es", description="dinner", max_total_minutes=5), spanish())
    turns, _, _, _ = talk(model, ["una cena en 5 minutos"], StubSearch(NOTHING))
    assert turns[0].reply == "No encontré ninguna receta en el catálogo que cumpla todo eso. Podrías permitir más de 5 minutos."
    assert turns[0].english_reply.startswith("I couldn't find a recipe") and turns[0].translated
    assert turns[0].model_calls == 1 and turns[0].translation_calls == 1


def test_a_failed_search_in_spanish():
    model = scripted(understand("search", language="es", description="dinner"), spanish())
    turns, state, _, _ = talk(model, ["una cena"], StubSearch(FAILED))
    assert turns[0].reply == "Lo siento, ahora mismo no puedo buscar recetas. Inténtalo de nuevo en un momento."
    assert state["language"] == "es" and state["preferences"]["description"] == "dinner"


# ---------------------------------------------------------------- 5.7 replies the model wrote


def test_a_reply_the_model_wrote_itself():
    """Scenario "A reply the model wrote itself": Spanish, with no translation call."""
    model = scripted(understand("answer", reply="¡Hola! ¿Qué te apetece comer?", language="es"))
    turns, _, _, _ = talk(model, ["hola"])
    assert turns[0].reply == "¡Hola! ¿Qué te apetece comer?"
    assert turns[0].translation_calls == 0 and not turns[0].translated and len(model.calls) == 1
    assert turns[0].english_reply == ""  # code wrote nothing


def test_a_clarifying_question():
    model = scripted(understand("ask", reply="¿Qué tipo de comida te apetece?", language="es"))
    turns, _, search, _ = talk(model, ["tengo hambre"])
    assert turns[0].action == "ask" and turns[0].reply == "¿Qué tipo de comida te apetece?"
    assert turns[0].translation_calls == 0 and search.briefs == []


def test_unrelated_request_in_spanish():
    model = scripted(
        understand("decline", reply="Lo siento, solo puedo ayudarte con comidas. ¿Buscamos una receta?", language="es")
    )
    turns, _, search, _ = talk(model, ["escríbeme una carta de presentación"])
    assert turns[0].action == "decline" and "receta" in turns[0].reply
    assert search.briefs == [] and turns[0].translation_calls == 0


def test_an_empty_reply_from_the_model_gets_the_fixed_one_translated():
    """The fixed fallback is written by code, so it is translated like any other."""
    model = scripted(understand("answer", reply="", language="es"), translation("Puedo ayudarte a encontrar una comida. ¿Qué te apetece?"))
    turns, _, _, _ = talk(model, ["hola"])
    assert turns[0].english_reply == render.FALLBACK_ANSWER and turns[0].translated
    assert turns[0].reply == "Puedo ayudarte a encontrar una comida. ¿Qué te apetece?"


# ---------------------------------------------------------------- 5.1 which replies code wrote


def test_which_replies_code_wrote():
    """In English nothing is translated; `english_reply` still tells who wrote the reply."""
    model = scripted(
        understand("answer", reply="Hello!", language="en"),
        understand("search", description="italian dinner", language="en"),
        reply_text(),
        understand("present", chosen_id=QUICK_ID, language="en"),
        understand("search", description="x", language="en"),
    )
    turns, _, _, _ = talk(model, ["hello", "an italian dinner", "the first", "something else"], StubSearch(found(QUICK), NOTHING))
    answer, suggestions, recipe, nothing = turns
    assert answer.english_reply == ""  # the model wrote it
    assert suggestions.english_reply == suggestions.reply and "1. " in suggestions.reply  # code
    assert recipe.english_reply == recipe.reply and "Ingredients:" in recipe.reply  # code
    assert nothing.english_reply == nothing.reply and nothing.reply.startswith("I couldn't find")  # a fixed message
    assert all(t.translation_calls == 0 and not t.translated and t.language == "en" for t in turns)


# ---------------------------------------------------------------- 5.8 what is stored


def test_the_history_holds_the_reply_the_person_read():
    model = scripted(*search_es())
    turns, state, _, _ = talk(model, ["una cena italiana"], StubSearch(found(QUICK)))
    assert state["messages"] == [
        {"role": "user", "content": "una cena italiana"},
        {"role": "assistant", "content": turns[0].reply},
    ]
    assert "kcal y" in state["messages"][1]["content"]  # Spanish in the history
    assert "kcal and" in turns[0].english_reply  # English kept in the turn
    assert turns[0].english_reply == render.suggestions_reply(
        "Good choice of dinner!", turns[0].result, "Which one would you like?"
    )


# ================================================================ cost and fallback

# ---------------------------------------------------------------- 5.2, 2.6 a turn in English


def test_a_turn_in_english_makes_no_translation_call():
    """Scenarios "A turn in English": the scripted model has no reply to spare for a translation."""
    model = scripted(understand("search", description="italian dinner", language="en"), reply_text())
    turns, _, _, _ = talk(model, ["an italian dinner"], StubSearch(found(QUICK, SLOW)))
    turn = turns[0]
    assert turn.language == "en" and turn.translation_calls == 0 and not turn.translated
    assert turn.model_calls == 2 and len(model.calls) == 2 and model.replies == []


# ---------------------------------------------------------------- 5.9 counting calls


def test_a_turn_in_another_language():
    """Scenario "A turn in another language": translation calls are counted apart, and are at most 2."""
    model = scripted(*search_es())
    turns, _, _, _ = talk(model, ["una cena italiana"], StubSearch(found(QUICK, SLOW)))
    assert turns[0].model_calls == 2 <= S.ORCHESTRATOR_MAX_MODEL_CALLS  # understand and the sentences
    assert turns[0].translation_calls == 1 <= S.TRANSLATION_MAX_CALLS and len(model.calls) == 3


def test_the_own_limit_holds_with_translation():
    """A retry in the understand step and two translations: 3 own calls and 2 translation calls, no more."""
    wrong = spanish(lambda translated: translated.replace("- 20 min", "- 25 min"))
    model = scripted(
        text("not a tool call"), understand("search", language="es", description="dinner"), reply_text(), wrong, wrong
    )
    turns, _, _, _ = talk(model, ["una cena"], StubSearch(found(QUICK)))
    assert turns[0].model_calls == 3 == S.ORCHESTRATOR_MAX_MODEL_CALLS
    assert turns[0].translation_calls == 2 == S.TRANSLATION_MAX_CALLS and len(model.calls) == 5


# ---------------------------------------------------------------- 5.10, 5.12 what a turn reports


def test_a_translated_turn():
    turns, _, _, _ = talk(scripted(*search_es()), ["una cena italiana"], StubSearch(found(QUICK)))
    assert turns[0].language == "es" and turns[0].translated and turns[0].translation_calls == 1


def test_a_turn_that_fell_back_to_english():
    """Scenarios "A turn that fell back to English" and "Many lines wrong", in a whole turn.

    Both recipe lines are wrong, 2 of 4 lines: more than a third, so the English reply is sent.
    """
    wrong = spanish(lambda translated: translated.replace("- 20 min", "- 25 min").replace("- 45 min", "- 50 min"))
    model = scripted(
        understand("search", language="es", description="italian dinner"), reply_text(), wrong, wrong,
        understand("ask", reply="¿Cuál prefieres?", language=""),
    )  # fmt: skip
    turns, state, _, _ = talk(model, ["una cena italiana", "mmm"], StubSearch(found(QUICK, SLOW)))
    fell_back = turns[0]
    assert fell_back.language == "es" and not fell_back.translated and fell_back.translation_calls == 2
    assert fell_back.reply == fell_back.english_reply and f"1. {QUICK['title']} - 20 min, 310 kcal" in fell_back.reply
    assert state["messages"][1]["content"] == fell_back.reply  # the history holds what was sent
    assert state["language"] == "es" and turns[1].language == "es"  # 5.12: still Spanish for the next message


def test_translation_unavailable_in_a_turn():
    model = scripted(
        understand("search", language="es", description="italian dinner"), reply_text(),
        RuntimeError("no connection"), RuntimeError("no connection"),
        *search_es(),
    )  # fmt: skip
    turns, state, _, _ = talk(model, ["una cena italiana", "otra"], StubSearch(found(QUICK), found(SLOW)))
    assert not turns[0].translated and "kcal and" in turns[0].reply and turns[0].translation_calls == 2
    assert turns[1].translated and "kcal y" in turns[1].reply  # tried again, in Spanish, on the next reply
    assert state["language"] == "es"


def test_a_reply_too_long_to_translate_in_a_turn():
    tools = FakeTools()
    tools.records[LONG_ID] = {**LONG, "directions": ["Stir well and wait a little longer."] * 250}
    model = scripted(*search_es(), understand("present", chosen_id=LONG_ID, language="es"))
    turns, _, _, _ = talk(model, ["una cena italiana", "la primera"], StubSearch(found(LONG)), tools)
    assert len(turns[1].english_reply) > S.TRANSLATION_MAX_SOURCE_CHARS
    assert turns[1].reply == turns[1].english_reply and "Directions:" in turns[1].reply
    assert turns[1].translation_calls == 0 and not turns[1].translated and turns[1].language == "es"


# ---------------------------------------------------------------- 5.11 unknown time


def test_unknown_time_in_another_language():
    model = scripted(*search_es())
    turns, _, _, _ = talk(model, ["un ragú"], StubSearch(found(TIMELESS, QUICK)))
    first, second = [line for line in turns[0].reply.splitlines() if line[:2] in ("1.", "2.")]
    assert first.startswith(f"1. {TIMELESS['title']} - tiempo no indicado, ") and not MINUTES.search(first)
    assert MINUTES.search(second).group() == "20 min"


# ================================================================ the same steps in every language (6.6)


def test_the_state_names_the_fastest_of_the_latest_suggestions():
    """Seen with the real model: "¿tienes algo más rápido?" went by the first recipe, not the fastest (design D3)."""
    state = {**new_state(), "shown": [SLOW, QUICK, TIMELESS], "last_suggested": [SLOW["id"], QUICK["id"], TIMELESS["id"]]}
    assert "Fastest of the latest suggestions: 20 min" in state_summary(state).splitlines()
    state = {**new_state(), "shown": [SLOW, QUICK, TIMELESS], "last_suggested": [TIMELESS["id"]]}  # no time to go by
    assert "Fastest of the latest suggestions" not in state_summary(state)
    assert "Fastest of the latest suggestions" not in state_summary(new_state())
    assert 'The conversation state names that time ("Fastest of the latest suggestions").' in prompts.ORCHESTRATOR_SYSTEM
    assert "¿tienes algo más rápido?" in prompts.ORCHESTRATOR_SYSTEM


def test_something_quicker_in_spanish():
    model = scripted(
        *search_es(),
        understand("search", language="es", description="italian dinner", max_total_minutes=40),
        reply_text(),
        spanish(),
    )
    turns, _, search, _ = talk(
        model, ["una cena italiana", "no tengo mucho tiempo, ¿tienes algo más rápido?"], StubSearch(found(SLOW), found(QUICK))
    )
    assert turns[1].action == "search" and turns[1].search_runs == 1
    assert search.briefs[1].max_total_minutes == 40 < SLOW["total_minutes"] and search.briefs[1].exclude_ids == [SLOW_ID]
    assert f"1. {QUICK['title']} - 20 min" in turns[1].reply and "kcal y" in turns[1].reply


def test_choosing_by_position_in_spanish():
    model = scripted(
        *search_es(), understand("present", chosen_id=SLOW_ID, language="es", description="italian dinner"), spanish()
    )
    turns, state, _, tools = talk(model, ["una cena italiana", "me quedo con la segunda"], StubSearch(found(QUICK, SLOW)))
    assert f"2. id {SLOW_ID}: {SLOW['title']}" in system_text(model, 3)  # the model saw which one is second
    assert turns[1].action == "present" and turns[1].reply.startswith(SLOW["title"]) and "Ingredientes:" in turns[1].reply
    assert state["chosen_id"] == SLOW_ID and tools.fetched == [SLOW_ID] and turns[1].search_runs == 0


# ---------------------------------------------------------------- 5.5, 5.9 a comparison (the real recipe tools)


@pytest.mark.slow
def test_a_comparison_in_spanish(with_recipe_tools):
    """Scenarios "A comparison", "The difference in a comparison", "Comparison question in Spanish" and "Counting calls in a comparison turn"."""
    from tests.test_orchestrator_compare import converse, sentences

    model = scripted(*search_es(), compare([QUICK_ID, SLOW_ID], "time", language="es"), sentences(), spanish())
    turns, states, search = converse(
        with_recipe_tools, model, ["una cena italiana", "¿cuál de estas es la más rápida?"], found(QUICK, SLOW)
    )
    second = turns[1]
    assert second.action == "compare" and second.search_runs == 0 and len(search.briefs) == 1  # no search
    assert second.model_calls == 2 <= S.COMPARISON_MAX_MODEL_CALLS and second.translation_calls == 1
    lines = second.reply.splitlines()
    assert lines[0] == "Así se comparan." and "Tiempo total:" in lines
    assert f"- {QUICK['title']}: 20 min" in lines and f"- {SLOW['title']}: 45 min" in lines
    assert f"{QUICK['title']} is 25 min más rápida que {SLOW['title']}." in lines  # which one, and by how much
    assert sorted(language.numbers(second.reply)) == sorted(language.numbers(second.english_reply))
    assert second.translated and second.language == "es" and second.compared == (QUICK_ID, SLOW_ID)
    assert states[1]["last_suggested"] == [QUICK_ID, SLOW_ID]  # a comparison leaves the search as it was


# ---------------------------------------------------------------- the translator can be another model


def test_a_separate_translator_is_used():
    orchestrator = scripted(understand("search", language="es", description="italian dinner"), reply_text())
    translator = scripted(spanish())

    async def go():
        conversation = Conversation(orchestrator, StubSearch(found(QUICK)), FakeTools(), translator=translator)
        return await conversation.send("una cena italiana")

    turn = run(go())
    assert turn.translated and len(translator.calls) == 1 and len(orchestrator.calls) == 2
