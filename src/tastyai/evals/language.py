"""Which of English, Spanish and Portuguese a reply is written in, by its function words (add-evaluation-suite, D7).

The replies are long and the languages are known, so a count of the small words each
language uses and the other two do not is enough. The recipe titles and ingredient
lines a reply copies from the catalog are in English: they are taken out first. When
the text is short or no language clearly wins, there is no guess.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from tastyai.data import settings as S

# Words that only one of the three uses. Words two of them share ("para", "que", "con"/"com"
# are kept apart, "a", "no", "me", "minutos", "ingredientes") are left out.
WORDS: dict[str, frozenset[str]] = {
    "en": frozenset(
        """the and with you your this that for are is it of to in here some would which have has what can
        these those or recipe recipes serving servings per like more less than about let my from will any be
        there they sure great option options also but not how want if at an on by as it's i'm i'd you'd you're
        here's one ones would could should them their each other enjoy looking dish dishes quick""".split()
    ),
    "es": frozenset(
        """el los las y del al un una unos unas muy pero también más receta recetas porción porciones aquí
        puedes quieres tienes hay cena cenas calorías carbohidratos opciones opción cuál cuáles su sus ya sí
        cuando donde eso esto ella mucho muchos bien hacer tiempo plato platos le lo son fue
        claro aquí gusta prefieres algún alguna ninguna estas están busco cocinar otra otras""".split()
    ),
    "pt": frozenset(
        """os e da do das nas um uma uns umas muito muitos mas também mais receita receitas porção porções
        aqui pode você vocês quer tem jantar calorias carboidratos opções opção qual quais seu sua seus suas já
        sim com quando onde isso isto ela bem fazer tempo prato pratos são foi ao à é não estão gosta
        prefere algum alguma nenhuma essas outra outras cozinhar""".split()
    ),
}
_WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?", re.UNICODE)


def counts(text: str) -> tuple[int, dict[str, int]]:
    """(the number of words, the hits of each language)."""
    words = [w.lower() for w in _WORD.findall(text)]
    return len(words), {lang: sum(w in vocabulary for w in words) for lang, vocabulary in WORDS.items()}


def guess_language(text: str, keep: Sequence[str] = ()) -> str | None:
    """The language of a reply, or None when unsure. `keep`: phrases copied from the catalog, taken out first."""
    for phrase in sorted((p for p in keep if p), key=len, reverse=True):
        text = text.replace(phrase, " ")
    text = re.sub(r"https?://\S+|\S+\.\S+/\S*", " ", text)  # links
    total, hits = counts(text)
    if total < S.LANGUAGE_MIN_WORDS:
        return None
    ranked = sorted(hits.items(), key=lambda item: item[1], reverse=True)
    (best, first), (_, second) = ranked[0], ranked[1]
    if first == 0 or first < 2 * second:
        return None
    return best
