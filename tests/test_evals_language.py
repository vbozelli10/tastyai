"""The language of a reply, in code (add-evaluation-suite, task 4.7, design D7)."""

from __future__ import annotations

import itertools

import pytest

from tastyai.evals.language import guess_language

TITLES = [
    "Low-Carb Italian Chicken Parmesan Skillet Dinner",
    "Baked Ziti With Italian Sausage",
    "Garlic Butter Shrimp",
    "Easy Vegetable Soup",
    "Quick Beef Tacos",
]

# The parts the assistant's replies are made of: an opening the model writes, a list code writes
# (titles in English, as the catalog has them), a closing question; or a short answer of the model.
OPENINGS = {
    "en": [
        "Here are some ideas that fit what you asked for.",
        "I found a few recipes you might like.",
        "These dinners are all low in carbs and easy to make.",
        "Great choice! Here are some options for tonight.",
        "Here are a few quicker recipes for you.",
        "I looked for recipes without mushrooms, and these are the best ones.",
    ],
    "es": [
        "Aquí tienes algunas ideas que encajan con lo que buscas.",
        "Encontré algunas recetas que te pueden gustar.",
        "Estas cenas son bajas en carbohidratos y muy fáciles de hacer.",
        "¡Buena elección! Aquí tienes algunas opciones para esta noche.",
        "Aquí tienes algunas recetas más rápidas.",
        "Busqué recetas sin champiñones y estas son las mejores.",
    ],
    "pt": [
        "Aqui estão algumas ideias que combinam com o que você pediu.",
        "Encontrei algumas receitas que você pode gostar.",
        "Esses jantares têm pouco carboidrato e são muito fáceis de fazer.",
        "Ótima escolha! Aqui estão algumas opções para hoje à noite.",
        "Aqui estão algumas receitas mais rápidas para você.",
        "Procurei receitas sem cebola, e essas são as melhores.",
    ],
}
LIST_LINES = {
    "en": "{n}. {title}: {m} min, 310 kcal and 9 g carbs per serving",
    "es": "{n}. {title}: {m} min, 310 kcal y 9 g de carbohidratos por porción",
    "pt": "{n}. {title}: {m} min, 310 kcal e 9 g de carboidratos por porção",
}
CLOSINGS = {
    "en": [
        "Which one would you like to try?",
        "Do any of these sound good, or should I look for something else?",
        "Would you like the full recipe of one of them?",
        "Let me know if you want something quicker.",
        "Is there one you like, or would you prefer another cuisine?",
    ],
    "es": [
        "¿Cuál te gustaría probar?",
        "¿Te gusta alguna o prefieres que busque otra cosa?",
        "¿Quieres la receta completa de alguna de ellas?",
        "Dime si prefieres algo más rápido.",
        "¿Hay alguna que te guste o prefieres otra cocina?",
    ],
    "pt": [
        "Qual você gostaria de experimentar?",
        "Alguma delas te agrada, ou prefere que eu procure outra coisa?",
        "Você quer a receita completa de alguma delas?",
        "Me diga se você prefere algo mais rápido.",
        "Tem alguma que você gosta, ou prefere outra cozinha?",
    ],
}
ANSWERS = {
    "en": [
        "I can help you find recipes from my catalog, compare them and show you the full recipe of the one you choose.",
        "Sorry, I can only help with meals and recipes. Would you like an idea for dinner?",
        "You're welcome! Enjoy your meal, and come back whenever you need another idea.",
        "What kind of dish are you in the mood for: something light, a soup, or a dessert?",
    ],
    "es": [
        "Puedo ayudarte a encontrar recetas de mi catálogo, compararlas y mostrarte la receta completa de la que elijas.",
        "Lo siento, solo puedo ayudarte con comidas y recetas. ¿Quieres una idea para la cena?",
        "¡De nada! Que disfrutes la comida, y vuelve cuando necesites otra idea.",
        "¿Qué tipo de plato te apetece: algo ligero, una sopa o un postre?",
    ],
    "pt": [
        "Eu posso ajudar você a encontrar receitas do meu catálogo, compará-las e mostrar a receita completa da que você escolher.",
        "Desculpe, só posso ajudar com refeições e receitas. Você quer uma ideia para o jantar?",
        "De nada! Bom apetite, e volte quando precisar de outra ideia.",
        "Que tipo de prato você está com vontade de comer: algo leve, uma sopa ou uma sobremesa?",
    ],
}


def replies(lang: str) -> list[str]:
    """30 replies of one language: 26 lists of suggestions and 4 answers."""
    out = []
    for (i, opening), closing in zip(enumerate(itertools.islice(itertools.cycle(OPENINGS[lang]), 26)),
                                     itertools.cycle(CLOSINGS[lang]), strict=False):
        count = 2 + i % 4
        titles = [TITLES[(i + k) % len(TITLES)] for k in range(count)]
        lines = [LIST_LINES[lang].format(n=k + 1, title=t, m=15 + 5 * k) for k, t in enumerate(titles)]
        out.append(f"{opening}\n\n" + "\n".join(lines) + f"\n\n{closing}")
    return out + ANSWERS[lang]


@pytest.mark.parametrize("lang", ["en", "es", "pt"])
def test_thirty_replies_of_each_language(lang):
    texts = replies(lang)
    assert len(texts) == 30
    wrong = [(t, guess_language(t, TITLES)) for t in texts if guess_language(t, TITLES) != lang]
    assert not wrong


def test_a_reply_in_spanish():
    """Scenario: A reply in Spanish - with English recipe titles, it is Spanish."""
    reply = replies("es")[0]
    assert "Italian" in reply or "Ziti" in reply
    assert guess_language(reply, TITLES) == "es"


def test_a_reply_left_in_english():
    """Scenario: A reply left in English - a Portuguese message, an English reply."""
    assert guess_language(replies("en")[3], TITLES) == "en"


def test_the_titles_do_not_count():
    """A Portuguese opening around many English titles is still Portuguese once they are taken out."""
    reply = "Aqui estão as receitas que encontrei para você hoje:\n" + "\n".join(f"- {t} with the best sauce" for t in TITLES) + "\nQual você quer?"
    keep = [f"{t} with the best sauce" for t in TITLES]
    assert guess_language(reply, keep) == "pt"


def test_a_short_reply_is_not_guessed():
    assert guess_language("¡Hola! ¿Qué tal?") is None  # under 8 words
    assert guess_language("Olá! Tudo bem com você?") is None


def test_no_clear_winner_is_not_guessed():
    mixed = "Here are the recipes you wanted and some ideas. Aquí tienes las recetas y unas ideas más."
    assert guess_language(mixed) is None


def test_links_are_left_out():
    text = "Source: www.example.test/recipe/9100001 " * 5
    assert guess_language(text) is None
