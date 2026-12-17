"""The image of a chosen recipe, in whole turns (spec conversation-orchestrator; add-recipe-image tasks 5.x).

The model is scripted and the image function is a stand-in that records what it
is asked for, so these tests cost nothing. Where the real image function is
used, the image service behind it is a stand-in.
"""

import asyncio

import pytest

from tastyai.agents import render
from tastyai.agents.image import Illustrator
from tastyai.agents.orchestrator import Conversation
from tastyai.data import settings as S
from tests.conftest import MCP_ROWS, QUICK_ID, SLOW_ID
from tests.images import KEY, Service, StubIllustrator, error, failed, generated, reused
from tests.scripted import compare, reply_text, run, scripted, understand
from tests.test_orchestrator import FakeTools, StubSearch, found
from tests.test_orchestrator_language import request_text, search_es, spanish, to_spanish

QUICK, SLOW, UNKNOWN, TIE = MCP_ROWS
SUGGEST = (understand("search", description="italian dinner"), reply_text())


def choose(recipe_id, **more):
    return understand("present", chosen_id=recipe_id, description="italian dinner", **more)


def talk(model, messages, illustrator=None, tools=None, translator=None):
    """Send the messages in one session; returns (turns, the state after each turn, the search stand-in)."""
    search, tools = StubSearch(found(QUICK, SLOW, TIE)), tools or FakeTools()

    async def go():
        conversation = Conversation(model, search, tools, illustrator=illustrator, translator=translator)
        turns, states = [], []
        for message in messages:
            turns.append(await conversation.send(message))
            states.append(await conversation.state())
        return turns, states

    turns, states = run(go())
    return turns, states, search


# ---------------------------------------------------------------- Generates an image for each recipe chosen


def test_choosing_a_recipe():
    """Scenario "Choosing a recipe"."""
    images = StubIllustrator()
    turns, states, _ = talk(scripted(*SUGGEST, choose(SLOW_ID)), ["an italian dinner", "I'll take the second one"], images)
    reply = turns[1].reply
    assert reply.startswith(SLOW["title"]) and "Ingredients:" in reply and "Directions:" in reply
    assert images.records == [SLOW]  # the catalog record of the recipe chosen, and nothing else
    assert turns[1].image.status == "generated" and states[1]["chosen_id"] == SLOW_ID


def test_suggestions_ask_for_no_image():
    """Scenarios "Suggestions" and "A turn with no image"."""
    images = StubIllustrator()
    turns, _, _ = talk(scripted(*SUGGEST), ["a low-carb italian dinner"], images)
    assert turns[0].action == "search" and len(turns[0].result.recipes) == 3
    assert images.records == [] and turns[0].image is None


def test_an_answer_and_a_question_ask_for_no_image():
    images = StubIllustrator()
    model = scripted(understand("answer", reply="Hello!"), understand("ask", reply="What are you in the mood for?"))
    turns, _, _ = talk(model, ["hello", "I'm hungry"], images)
    assert images.records == [] and [t.image for t in turns] == [None, None]


@pytest.mark.slow
def test_a_comparison_asks_for_no_image(with_recipe_tools):
    """Scenario "A comparison", with the real recipe tools: the compare tool is called, the image function is not."""
    from tests.test_orchestrator_compare import sentences

    images = StubIllustrator()
    model = scripted(*SUGGEST, compare([QUICK_ID, SLOW_ID], "time"), sentences())

    async def go(tools):
        conversation = Conversation(model, StubSearch(found(QUICK, SLOW)), tools, illustrator=images)
        return [await conversation.send(m) for m in ("an italian dinner", "which of these two is quicker?")]

    turns = with_recipe_tools(go)
    assert turns[1].action == "compare" and "20 min" in turns[1].reply
    assert images.records == [] and turns[1].image is None


def test_the_chosen_recipe_cannot_be_presented():
    """Scenario "The chosen recipe cannot be presented"."""
    images = StubIllustrator()
    turns, states, _ = talk(
        scripted(*SUGGEST, choose(SLOW_ID)), ["an italian dinner", "the second one"], images, tools=FakeTools(available=False)
    )
    assert turns[1].reply == render.RECIPE_UNAVAILABLE and states[1]["chosen_id"] is None
    assert images.records == [] and turns[1].image is None


def test_a_recipe_the_catalog_does_not_have():
    images = StubIllustrator()
    tools = FakeTools()
    del tools.records[SLOW_ID]
    turns, _, _ = talk(scripted(*SUGGEST, choose(SLOW_ID)), ["an italian dinner", "the second one"], images, tools=tools)
    assert turns[1].reply == render.RECIPE_UNAVAILABLE and images.records == [] and turns[1].image is None


def test_choosing_another_recipe_later():
    """Scenario "Choosing another recipe later": one image in each of the two turns."""
    images = StubIllustrator()
    model = scripted(*SUGGEST, choose(QUICK_ID), choose(TIE["id"]))
    turns, states, _ = talk(model, ["an italian dinner", "the first one", "actually, the third"], images)
    assert [r["id"] for r in images.records] == [QUICK_ID, TIE["id"]]
    assert turns[1].image.path != turns[2].image.path and states[2]["chosen_id"] == TIE["id"]
    assert turns[0].image is None


# ---------------------------------------------------------------- Presents the recipe with or without its image


def test_the_image_cannot_be_generated():
    """Scenario "The image cannot be generated": everything but the image is as in a turn that got one."""
    messages = ["an italian dinner", "I'll take the second one"]
    with_image, good_states, _ = talk(scripted(*SUGGEST, choose(SLOW_ID)), messages, StubIllustrator())
    without, bad_states, _ = talk(scripted(*SUGGEST, choose(SLOW_ID)), messages, StubIllustrator(failed("provider")))
    assert without[1].reply == with_image[1].reply and "Directions:" in without[1].reply
    assert without[1].image.status == "failed" and with_image[1].image.status == "generated"
    assert bad_states[1]["chosen_id"] == SLOW_ID
    for key in ("messages", "preferences", "shown", "last_suggested", "chosen_id", "language"):
        assert bad_states[1][key] == good_states[1][key], key


def test_the_image_service_does_not_answer():
    """Scenario "The image service does not answer"."""
    images = StubIllustrator(failed("timeout", "no answer within 60 seconds"))
    turns, states, _ = talk(scripted(*SUGGEST, choose(SLOW_ID)), ["an italian dinner", "the second one"], images)
    assert turns[1].reply.startswith(SLOW["title"]) and "Directions:" in turns[1].reply
    assert (turns[1].image.status, turns[1].image.reason, turns[1].image.path) == ("failed", "timeout", None)
    assert states[1]["messages"][-1]["content"] == turns[1].reply


def test_an_image_function_that_raises_does_not_break_the_turn():
    async def broken(record):
        raise RuntimeError("a bug")

    turns, states, _ = talk(scripted(*SUGGEST, choose(SLOW_ID)), ["an italian dinner", "the second one"], broken)
    assert turns[1].reply.startswith(SLOW["title"]) and states[1]["chosen_id"] == SLOW_ID
    assert (turns[1].image.status, turns[1].image.reason) == ("failed", "error")


# ---------------------------------------------------------------- The image does not depend on the conversation language


def spanish_choice(recipe_id):
    return [*search_es(), choose(recipe_id, language="es"), spanish()]


def test_choosing_in_spanish():
    """Scenario "Choosing in Spanish": a translated reply, and the same record as in English."""
    english, in_spanish = StubIllustrator(), StubIllustrator()
    talk(scripted(*SUGGEST, choose(SLOW_ID)), ["an italian dinner", "the second one"], english)
    turns, _, _ = talk(scripted(*spanish_choice(SLOW_ID)), ["una cena italiana", "me quedo con la segunda"], in_spanish)
    assert turns[1].language == "es" and turns[1].translated and "Ingredientes:" in turns[1].reply
    assert in_spanish.records == english.records == [SLOW]
    assert turns[1].image.status == "generated"


def test_the_same_recipe_in_two_languages(tmp_path):
    """Scenario "The same recipe in two languages": the real image function, generated once and reused."""
    service = Service()
    images = Illustrator(KEY, tmp_path / "images", "test/image-model", transport=service.transport)
    first, _, _ = talk(scripted(*SUGGEST, choose(SLOW_ID)), ["an italian dinner", "the second one"], images)
    second, _, _ = talk(scripted(*spanish_choice(SLOW_ID)), ["una cena italiana", "me quedo con la segunda"], images)
    assert len(service.requests) == 1
    assert (first[1].image.status, second[1].image.status) == ("generated", "reused")
    assert first[1].image.path == second[1].image.path
    assert SLOW["title"] in service.body()["prompt"] and "segunda" not in service.body()["prompt"]


# ---------------------------------------------------------------- Reports the image of each turn


def test_a_turn_with_a_new_image():
    """Scenario "A turn with a new image"."""
    images = StubIllustrator(generated("/images/slow.png", cost=0.008))
    turns, _, _ = talk(scripted(*SUGGEST, choose(SLOW_ID)), ["an italian dinner", "the second one"], images)
    image = turns[1].image
    assert (image.status, image.path, image.cost_usd, image.seconds) == ("generated", "/images/slow.png", 0.008, 2.5)


def test_a_turn_with_a_reused_image():
    """Scenario "A turn with a reused image"."""
    turns, _, _ = talk(
        scripted(*SUGGEST, choose(SLOW_ID)), ["an italian dinner", "the second one"], StubIllustrator(reused("/images/slow.png"))
    )
    image = turns[1].image
    assert (image.status, image.path, image.cost_usd, image.requests) == ("reused", "/images/slow.png", None, 0)


def test_a_turn_with_a_failed_image():
    """Scenario "A turn with a failed image"."""
    turns, _, _ = talk(
        scripted(*SUGGEST, choose(SLOW_ID)),
        ["an italian dinner", "the second one"],
        StubIllustrator(failed("no_credit", "Insufficient credits")),
    )
    image = turns[1].image
    assert (image.status, image.path, image.reason, image.detail) == ("failed", None, "no_credit", "Insufficient credits")


# ---------------------------------------------------------------- Runs without images when asked


def test_images_switched_off(tmp_path):
    """Scenario "Images switched off": no image function, so no request and a turn like any other."""
    with_images, _, _ = talk(scripted(*SUGGEST, choose(SLOW_ID)), ["an italian dinner", "the second one"], StubIllustrator())
    turns, states, _ = talk(scripted(*SUGGEST, choose(SLOW_ID)), ["an italian dinner", "the second one"], None)
    assert turns[1].reply == with_images[1].reply and states[1]["chosen_id"] == SLOW_ID
    assert turns[1].image is None


# ---------------------------------------------------------------- A turn has a known maximum cost


def test_a_turn_where_a_recipe_is_chosen(tmp_path):
    """Scenario "A turn where a recipe is chosen": at most 2 requests, at most one image."""
    service = Service(error(502), error(502), error(502))
    images = Illustrator(KEY, tmp_path / "images", "test/image-model", transport=service.transport)
    turns, _, _ = talk(scripted(*SUGGEST, choose(SLOW_ID)), ["an italian dinner", "the second one"], images)
    assert len(service.requests) == 2 == S.IMAGE_MAX_REQUESTS and turns[1].image.requests == 2
    assert not (tmp_path / "images").exists()

    service = Service()
    images = Illustrator(KEY, tmp_path / "images", "test/image-model", transport=service.transport)
    turns, _, _ = talk(scripted(*SUGGEST, choose(SLOW_ID)), ["an italian dinner", "the second one"], images)
    assert len(service.requests) == 1 and len(list((tmp_path / "images").iterdir())) == 1  # one image
    assert turns[1].model_calls == 1 <= S.ORCHESTRATOR_MAX_MODEL_CALLS and turns[1].translation_calls == 0


def test_a_turn_where_no_recipe_is_chosen(tmp_path):
    """Scenario "A turn where no recipe is chosen": no request to the image service."""
    service = Service()
    images = Illustrator(KEY, tmp_path / "images", "test/image-model", transport=service.transport)
    model = scripted(
        understand("answer", reply="Hello!"), *SUGGEST, understand("ask", reply="Which one?"), understand("decline", reply="Only food.")
    )
    turns, _, _ = talk(model, ["hello", "an italian dinner", "hmm", "write me a poem"], images)
    assert service.requests == [] and all(t.image is None for t in turns)


def test_the_limits_of_a_turn_hold_with_an_image():
    turns, _, _ = talk(
        scripted(*spanish_choice(SLOW_ID)), ["una cena italiana", "me quedo con la segunda"], StubIllustrator()
    )
    for turn in turns:
        assert turn.model_calls <= S.ORCHESTRATOR_MAX_MODEL_CALLS and turn.translation_calls <= S.TRANSLATION_MAX_CALLS
    assert (turns[1].model_calls, turns[1].translation_calls, turns[1].search_runs) == (1, 1, 0)


# ---------------------------------------------------------------- the image and the translation start together (D2)


class SlowTranslator:
    """A translator that takes a moment, and notes when it started and ended."""

    def __init__(self, delay):
        self.delay, self.started, self.ended = delay, [], []

    async def ainvoke(self, messages, **_):
        from tests.scripted import translation

        loop = asyncio.get_running_loop()
        self.started.append(loop.time())
        await asyncio.sleep(self.delay)
        self.ended.append(loop.time())
        return translation(to_spanish(request_text(messages)))


def test_the_translation_does_not_wait_for_the_image():
    images, translator = StubIllustrator(delay=0.4), SlowTranslator(0.4)
    model = scripted(understand("search", language="es", description="italian dinner"), reply_text(), choose(SLOW_ID, language="es"))
    turns, _, _ = talk(model, ["una cena italiana", "me quedo con la segunda"], images, translator=translator)
    assert turns[1].translated and turns[1].image.status == "generated"
    # Both steps of the second turn had started before either ended.
    assert max(images.started[-1], translator.started[-1]) < min(images.ended[-1], translator.ended[-1])
