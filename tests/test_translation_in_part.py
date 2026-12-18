"""A translation that fails on a few lines is sent with those lines in English
(spec conversation-orchestrator; fix-evaluation-findings tasks 1.1, 2.x, 3.x and 4.1).

The scripted model stands in for the translator. `tests/fixtures/evaluation_translations.json`
holds the five replies the evaluation saw sent in English, with both translations of each,
as LangFuse recorded them.
"""

import json
import logging
from fractions import Fraction

from tastyai.agents import language, prompts
from tastyai.data import settings as S
from tests.conftest import PROJECT_ROOT
from tests.scripted import guess_language, run, scripted, translation
from tests.test_language import RECIPE_EN, RECIPE_ES, RECIPE_KEEP, SUGGESTIONS_EN, SUGGESTIONS_ES, TITLES

RECORDED = json.loads((PROJECT_ROOT / "tests/fixtures/evaluation_translations.json").read_text())


def translate(model, text=SUGGESTIONS_EN, keep=TITLES, code="es"):
    return run(language.translate(model, text, code, keep))


def nonempty(text):
    return language.lines(text)


# ---------------------------------------------------------------- 1.1 setup


def test_the_share_of_lines_that_may_stay_in_english():
    assert S.TRANSLATION_MAX_ENGLISH_SHARE == Fraction(1, 3)
    assert [language.allowed_english("\n".join(["a"] * n)) for n in (1, 2, 3, 5, 6, 25)] == [0, 0, 1, 1, 2, 8]


# ---------------------------------------------------------------- 2.x the title check (D3)

MAGIC_EN = "3. Mexican Magic - time not stated, 391.5 kcal. Mexican Magic skillet dinner with ground beef and beans."
MAGIC_ES = "3. Mexican Magic - tiempo no indicado, 391.5 kcal. Cena mexicana Magic en sartén con carne molida y frijoles."


def test_a_title_named_twice_on_a_line():
    """Scenario "A title named twice on a line": the title kept once is enough."""
    assert language.problems(MAGIC_EN, MAGIC_ES, ["Mexican Magic"]) == []
    dropped = MAGIC_ES.replace("3. Mexican Magic", "3. Magia mexicana")
    found = language.problems(MAGIC_EN, dropped, ["Mexican Magic"])
    assert len(found) == 1 and '"Mexican Magic" must stay exactly as written' in found[0].detail


def test_a_title_on_a_line_that_does_not_have_it_is_not_asked_for():
    """The check is per line: a line without the title in English needs none in the translation."""
    assert language.problems("Which one would you like?", "¿Cuál te gustaría?", ["Mexican Magic"]) == []


# ---------------------------------------------------------------- 3.x the fallback line by line (D1)


def test_a_number_wrong_twice_on_one_line(caplog):
    """Scenario "A number wrong twice on one line": 45 for 42, twice; that line goes in English."""
    wrong = SUGGESTIONS_ES.replace("- 42 min", "- 45 min")
    model = scripted(translation(wrong), translation(wrong))
    with caplog.at_level(logging.WARNING, logger="tastyai.agents"):
        result = translate(model)
    assert result.translated and result.calls == 2 and result.english_lines == 1
    sent = nonempty(result.text)
    assert sent[1] == nonempty(SUGGESTIONS_EN)[1]  # the first recipe, as code wrote it: 42 min
    assert "45 min" not in result.text
    assert sent[0] == nonempty(SUGGESTIONS_ES)[0] and sent[2:] == nonempty(SUGGESTIONS_ES)[2:]
    assert result.text.count("\n\n") == SUGGESTIONS_ES.count("\n\n")  # the empty lines stay where they were
    assert "sent with 1 of 5 lines in English" in caplog.text


def test_a_fraction_written_as_a_word():
    """Scenario "A fraction written as a word": "metade" for "1/2", in the recorded Portuguese recipe."""
    case = next(c for c in RECORDED if c["language"] == "pt")
    found = language.problems(case["english"], case["attempts"][-1], case["keep"])
    assert [p.line for p in found] == [20] and "1, 2" in found[0].detail
    assert "metade" in nonempty(case["attempts"][-1])[19]
    model = scripted(*(translation(a) for a in case["attempts"]))
    result = translate(model, case["english"], case["keep"], "pt")
    assert result.translated and result.english_lines == 1
    sent = nonempty(result.text)
    assert sent[19] == nonempty(case["english"])[19]  # "pour 1/2 of the cream", in English
    assert len(sent) == len(nonempty(case["english"])) == 27
    assert guess_language(result.text) == "pt"  # every other line is in Portuguese


def test_many_lines_wrong():
    """Scenario "Many lines wrong": 3 lines of 6 fail twice; more than a third, so English."""
    source = "\n".join(f"{n}. Bake for {n * 10} minutes, then rest." for n in range(1, 7))
    wrong = "\n".join(
        f"{n}. Hornea durante {n * 10 + (1 if n <= 3 else 0)} minutos y deja reposar." for n in range(1, 7)
    )
    assert [p.line for p in language.problems(source, wrong, [])] == [1, 2, 3]
    model = scripted(translation(wrong), translation(wrong))
    assert translate(model, source, []) == language.Translation(source, False, 2)
    two_wrong = wrong.replace("31 minutos", "30 minutos")  # 2 of 6 is a third: sent in part
    result = translate(scripted(translation(two_wrong), translation(two_wrong)), source, [])
    assert result.translated and result.english_lines == 2


def test_a_recipe_left_out_is_never_sent_in_part():
    """Scenario "A recipe left out": another number of lines cannot be matched line by line."""
    shorter = "\n".join(line for line in SUGGESTIONS_ES.splitlines() if not line.startswith("3."))
    model = scripted(translation(shorter), translation(shorter))
    assert translate(model) == language.Translation(SUGGESTIONS_EN, False, 2)
    # Nor when the other try had the right lines but failed on more than a third of them.
    three_wrong = SUGGESTIONS_ES.replace("- 42 min", "- 45 min").replace("- 18 min", "- 20 min").replace("609,4", "600")
    model = scripted(translation(three_wrong), translation(shorter))
    assert translate(model) == language.Translation(SUGGESTIONS_EN, False, 2)


def test_the_attempt_that_failed_on_fewer_lines_is_kept():
    one = SUGGESTIONS_ES.replace("- 42 min", "- 45 min")
    two = SUGGESTIONS_ES.replace("- 18 min", "- 20 min").replace("609,4", "600")
    for order in ((one, two), (two, one)):
        result = translate(scripted(*(translation(t) for t in order)))
        assert result.english_lines == 1 and "45 min" not in result.text
        assert "18 min" in result.text and nonempty(result.text)[1] == nonempty(SUGGESTIONS_EN)[1]


def test_the_later_attempt_is_kept_on_a_tie():
    first = SUGGESTIONS_ES.replace("- 42 min", "- 45 min")
    second = first.replace("Una lasaña contundente", "Una lasaña abundante")
    result = translate(scripted(translation(first), translation(second)))
    assert "abundante" in result.text and result.english_lines == 1


def test_a_cut_off_or_empty_translation_still_falls_back_whole():
    cut = SUGGESTIONS_ES[:-8]
    assert translate(scripted(translation(cut, cut_off=True), translation(" "))) == language.Translation(
        SUGGESTIONS_EN, False, 2
    )


def test_a_line_sent_in_english_holds_the_facts_of_the_catalog():
    """No line is sent with a number, a title or a link that differs from the English line."""
    wrong = RECIPE_ES.replace("350°", "175 °C").replace("www.cookbooks.com", "www.recetas.com")
    result = translate(scripted(translation(wrong), translation(wrong)), RECIPE_EN, RECIPE_KEEP)
    assert result.english_lines == 2
    assert "175 °C" not in result.text and "www.recetas.com" not in result.text
    assert "2. Bake at 350° for 20 minutes." in result.text and RECIPE_KEEP[1] in result.text
    # What is still "wrong" with the reply sent is only that a line is in English: no fact differs.
    left = language.problems(RECIPE_EN, result.text, RECIPE_KEEP)
    assert all("left as it was" in p.detail for p in left)


def test_a_good_translation_reports_no_line_in_english():
    result = translate(scripted(translation(SUGGESTIONS_ES)))
    assert result == language.Translation(SUGGESTIONS_ES, True, 1, english_lines=0)


# ---------------------------------------------------------------- 3.9 the replies the evaluation sent in English


def test_the_recorded_replies_are_now_translated_with_one_or_two_lines_in_english():
    assert len(RECORDED) == 5
    for case in RECORDED:
        failing = {
            p.line for attempt in case["attempts"] for p in language.problems(case["english"], attempt, case["keep"])
        }
        assert all(isinstance(line, int) for line in failing), case["case"]
        model = scripted(*(translation(a) for a in case["attempts"]))
        result = translate(model, case["english"], case["keep"], case["language"])
        assert result.translated, case["case"]
        assert result.english_lines <= 2, case["case"]
        assert guess_language(result.text) == case["language"], case["case"]


def test_the_recorded_lines_fail_as_they_did():
    """The lines that sent the replies to English still fail: the number check is as strict as it was (D2)."""
    expected = {
        "despeje metade da mistura": [20],
        "de 1/2 taza en 1/2 taza": [17, 20],
        "1 paq. de 9 oz.": [10],
    }
    for marker, lines in expected.items():
        case = next(c for c in RECORDED if marker in c["attempts"][0])
        assert [p.line for p in language.problems(case["english"], case["attempts"][0], case["keep"])] == lines


def test_the_recorded_title_inside_a_description_now_passes():
    case = next(c for c in RECORDED if "Mexican Magic skillet" in c["english"])
    for attempt in case["attempts"]:
        assert language.problems(case["english"], attempt, case["keep"]) == []


# ---------------------------------------------------------------- 4.1 the translation prompt (D4)


def test_the_translation_prompt_names_the_cases_that_failed():
    text = prompts.TRANSLATION_SYSTEM
    assert "1/2 stays 1/2" in text and "never the word for half" in text
    assert "Never add a number the text does not have" in text and '"9 oz. pkg."' in text
    assert "never write a number twice" in text
    assert "wherever they appear in a line" in text
    assert "A number written as a word does not count" in prompts.TRANSLATION_RETRY
    assert "{problems}" in prompts.TRANSLATION_RETRY


# ---------------------------------------------------------------- 5.x the language report


def test_a_turn_translated_but_for_one_line():
    """Scenario "A turn translated but for one line": in the turn, its trace record and `--metrics`."""
    from tastyai.agents.cli import usage_line
    from tests.scripted import reply_text, understand
    from tests.test_orchestrator import StubSearch, found, talk
    from tests.test_orchestrator_language import QUICK, SLOW, spanish

    wrong = spanish(lambda translated: translated.replace("- 20 min", "- 25 min"))  # 1 line of 4
    model = scripted(understand("search", language="es", description="italian dinner"), reply_text(), wrong, wrong)
    turns, state, _, _ = talk(model, ["una cena italiana"], StubSearch(found(QUICK, SLOW)))
    turn = turns[0]
    assert turn.translated and turn.english_lines == 1 and turn.translation_calls == 2
    assert f"1. {QUICK['title']} - 20 min, 310 kcal and" in turn.reply  # the English line, with its facts
    assert "kcal y" in turn.reply  # the other recipe is in Spanish
    assert state["messages"][1]["content"] == turn.reply
    root = turn.record  # the record of the turn: what its trace holds
    assert root.metadata["english_lines"] == 1
    assert root.find("step", "localize")[0].metadata["english_lines"] == 1
    assert usage_line(turn.usage, english_lines=turn.english_lines).endswith("| 1 line left in English]")
    assert "left in English" not in usage_line(turn.usage)


def test_no_line_in_english_in_the_other_turns():
    """Scenarios "A translated turn", "A turn that fell back to English" and "A turn in English": 0 lines."""
    from tests.scripted import reply_text, understand
    from tests.test_orchestrator import StubSearch, found, talk
    from tests.test_orchestrator_language import QUICK, SLOW, search_es, spanish

    translated, _, _, _ = talk(scripted(*search_es()), ["una cena italiana"], StubSearch(found(QUICK)))
    assert translated[0].translated and translated[0].english_lines == 0
    wrong = spanish(lambda t: t.replace("- 20 min", "- 25 min").replace("- 45 min", "- 50 min"))
    model = scripted(understand("search", language="es", description="italian dinner"), reply_text(), wrong, wrong)
    fell_back, _, _, _ = talk(model, ["una cena italiana"], StubSearch(found(QUICK, SLOW)))
    assert not fell_back[0].translated and fell_back[0].english_lines == 0
    english, _, _, _ = talk(scripted(understand("search", description="italian dinner", language="en"), reply_text()), ["an italian dinner"], StubSearch(found(QUICK)))
    assert english[0].english_lines == 0 and english[0].translation_calls == 0


def test_a_welcome_translated_but_for_one_line(tmp_path):
    """5.3: the welcome of a returning person reports its translation the same way."""
    from tests.test_orchestrator_memory import Store, session, spanish, spanish_person

    store = Store(tmp_path / "memory" / "memory.sqlite3")
    spanish_person(store)
    wrong = spanish(lambda t: t.replace("- ", "- 1 ", 1))  # a number added to one line of the welcome
    result = session(store, scripted(wrong, wrong))
    welcome = result.welcome
    assert welcome.translated and welcome.english_lines == 1 and welcome.translation_calls == 2
    assert welcome.english_text.splitlines()[1] in welcome.text.splitlines()  # that line, as code wrote it
