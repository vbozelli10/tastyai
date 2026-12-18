"""Live checks: the real models through OpenRouter, on the real catalog (design D16; tasks 13.x).

These spend credit. They run only with `pytest --live -m live` and an API key in
the environment or in `.env`; otherwise every test here is skipped.
"""

import logging
import re

import pytest

from tastyai.agents import image
from tastyai.agents.image import Illustrator
from tastyai.agents.llm import api_key, make_models
from tastyai.agents.orchestrator import Conversation
from tastyai.agents import render
from tastyai.agents.records import Preferences, RecommendedRecipe, SearchBrief, SearchResult
from tastyai.agents.search_agent import SearchAgent
from tastyai.agents.tools import open_recipe_tools
from tastyai.agents import language
from tests.scripted import guess_language, run

pytestmark = pytest.mark.live

USAGE = re.compile(r"model call (\S+): model=(\S+) input_tokens=(\d+) output_tokens=(\d+)")
SECONDS = re.compile(r"model call (\S+): .* output_tokens=(\d+) seconds=([\d.]+)")
# anthropic/claude-haiku-5.5 on OpenRouter, US dollars per million tokens: the default model of every agent.
PRICE_IN, PRICE_OUT = 0.10, 0.50
IMAGE_REQUEST = re.compile(r"image request: model=(\S+) outcome=(\S+) cost_usd=(\S+) seconds=([\d.]+)")
IMAGE_MAX_COST_USD = 0.02  # one image with the default model and size is listed at $0.008


@pytest.fixture
def usage(caplog, request):
    """Print the model calls and tokens a test used (task 13.4)."""
    with caplog.at_level(logging.INFO, logger="tastyai.agents"):
        yield
    # At teardown `caplog.messages` is already empty: read the records of the test itself.
    messages = [record.getMessage() for record in caplog.get_records("call")]
    calls = [m.groups() for m in map(USAGE.search, messages) if m]
    by_label: dict[str, list[int]] = {}
    for label, _, tokens_in, tokens_out in calls:
        entry = by_label.setdefault(label, [0, 0, 0])
        entry[0] += 1
        entry[1] += int(tokens_in)
        entry[2] += int(tokens_out)
    total_in, total_out = sum(e[1] for e in by_label.values()), sum(e[2] for e in by_label.values())
    cost = (total_in * PRICE_IN + total_out * PRICE_OUT) / 1e6
    print(
        f"\n[usage] {request.node.name}: {len(calls)} model calls, {total_in} input tokens, "
        f"{total_out} output tokens, ${cost:.4f}"
    )
    for label, (count, tokens_in, tokens_out) in sorted(by_label.items()):
        print(f"[usage]   {label}: {count} calls, {tokens_in} in, {tokens_out} out")
    timed = [(float(m[3]), int(m[2]), m[1]) for m in map(SECONDS.search, messages) if m]
    translations = sorted(t for t in timed if t[2] == "orchestrator-translate")
    if translations:  # add-language-detection task 8.9
        seconds, tokens_out, _ = max(translations, key=lambda t: t[1])
        print(
            f"[usage]   translations: {len(translations)} calls, longest {tokens_out} output tokens in {seconds:.1f} s, "
            f"slowest {translations[-1][0]:.1f} s"
        )
    print(f"[usage]   models: {sorted({model for _, model, _, _ in calls})}")
    requests = [m.groups() for m in map(IMAGE_REQUEST.search, messages) if m]
    if requests:  # add-recipe-image: counted apart from the model calls, and paid per image
        paid = [float(cost) for _, _, cost, _ in requests if cost != "?"]
        print(
            f"[usage]   image requests: {len(requests)} ({', '.join(outcome for _, outcome, _, _ in requests)}), "
            f"${sum(paid):.4f}, models: {sorted({model for model, _, _, _ in requests})}"
        )


class NoSearch:
    """For tests of understanding alone: records that a search was asked for and finds nothing."""

    def __init__(self):
        self.briefs = []

    async def __call__(self, brief):
        self.briefs.append(brief)
        return SearchResult(outcome="nothing_found")


class NoTools:
    async def get_recipe(self, recipe_id):
        return None


def one_message(text):
    """Send one message to a fresh conversation, with the search replaced by a stand-in."""
    search = NoSearch()

    async def go():
        conversation = Conversation(make_models().orchestrator, search, NoTools())
        turn = await conversation.send(text)
        return turn, await conversation.state()

    turn, state = run(go())
    assert turn.image is None  # add-recipe-image 7.4: no recipe was chosen, so no image was asked for
    assert turn.memory.status == "off"  # add-session-memory 11.5: a conversation given no memory keeps none
    print(f"\n[language] {turn.language} translated={turn.translated} translation_calls={turn.translation_calls}")
    return turn, state, search


# ---------------------------------------------------------------- 13.1 the search agent on the demo request


@pytest.mark.full_data
@pytest.mark.slow
def test_low_carb_italian_dinner_in_30_minutes(full_paths, usage):
    brief = SearchBrief(description="low-carb Italian dinner", low_carb=True, max_total_minutes=30)

    async def go():
        async with open_recipe_tools(full_paths) as tools:
            agent = await SearchAgent.create(make_models().search, tools)
            return await agent.run(brief)

    result = run(go())
    print(f"\n[result] outcome={result.outcome} steps={result.steps} tool_calls={result.tool_calls}")
    for recipe in result.recipes:
        print(f"[result]   {recipe.id} {recipe.title} - {recipe.total_minutes} min, {recipe.carbs_g} g carbs: {recipe.reason}")
    assert len(result.recipes) == 3
    assert all(r.total_minutes <= 30 and r.low_carb for r in result.recipes)
    assert result.loosened == [] and result.outcome == "found"


# ---------------------------------------------------------------- 13.2 the demo conversation


@pytest.mark.full_data
@pytest.mark.slow
def test_request_refinement_and_choice(full_paths, usage, tmp_path):
    async def go():
        models = make_models()
        async with open_recipe_tools(full_paths) as tools:
            agent = await SearchAgent.create(models.search, tools)
            # add-recipe-image 7.3: the real image function, into a folder of this test
            illustrator = Illustrator(api_key(), tmp_path / "images")
            conversation = Conversation(models.orchestrator, agent.run, tools, illustrator=illustrator)
            first = await conversation.send("Hi, I'm looking for a low-carb Italian dinner.")
            after_first = await conversation.state()
            second = await conversation.send(
                "These look good, but I don't have much time. Do you have something quicker?"
            )
            after_second = await conversation.state()
            third = await conversation.send("I'll take the first one.")
            return first, second, third, after_first, after_second, await conversation.state()

    first, second, third, after_first, after_second, final = run(go())
    for number, turn in enumerate((first, second, third), start=1):
        print(f"\n[turn {number}] action={turn.action} model_calls={turn.model_calls} search_runs={turn.search_runs}")
        assert turn.memory.status == "off" and turn.memory.reason == ""  # add-session-memory 11.5
        print(turn.reply)

    assert first.action == "search" and 2 <= len(first.result.recipes) <= 3
    assert all(r.low_carb for r in first.result.recipes)
    known_first = [r["total_minutes"] for r in after_first["shown"] if r["time_known"]]

    assert second.action == "search" and second.result.recipes
    # Scenario "Something quicker with the real models": no quicker option has an unknown time.
    assert all(r.time_known and r.total_minutes is not None for r in second.result.recipes)
    assert "time not stated" not in second.reply
    assert second.brief.max_total_minutes is not None
    if not second.result.loosened:
        assert all(r.total_minutes <= second.brief.max_total_minutes for r in second.result.recipes)
    if known_first:
        assert min(r.total_minutes for r in second.result.recipes) < min(known_first)  # something quicker
    assert second.brief.low_carb is True  # the earlier preference still applies
    assert not {r.id for r in second.result.recipes} & {r["id"] for r in after_first["shown"]}

    assert third.action == "present"
    assert final["chosen_id"] == after_second["last_suggested"][0]
    assert "Ingredients:" in third.reply and "Directions:" in third.reply
    # Scenario "An image of the chosen recipe" (add-recipe-image 7.3)
    assert first.image is None and second.image is None  # suggestions: no image
    picture = third.image
    print(f"\n[image] {image_report(picture)}")
    assert picture.status == "generated" and picture.requests <= 2
    assert final["chosen_id"] in picture.path and picture.path.endswith(".png")
    assert image.accepted(open(picture.path, "rb").read()) == (picture.width, picture.height)
    assert picture.cost_usd is None or picture.cost_usd <= IMAGE_MAX_COST_USD
    for turn in (first, second, third):
        assert turn.model_calls <= 3 and turn.search_runs <= 1
        assert turn.language == "en" and turn.translation_calls == 0  # add-language-detection 8.8: English is untouched


# ---------------------------------------------------------------- 13.3 understanding, with the real model


def test_several_preferences_in_one_message_live(usage):
    turn, state, search = one_message("something Italian and low-carb for tonight, I have 30 minutes")
    preferences = Preferences.model_validate(state["preferences"])
    print(f"\n[understood] action={turn.action} preferences={preferences.model_dump()}")
    assert preferences.low_carb is True and preferences.max_total_minutes == 30
    assert "italian" in preferences.description.lower() and "dinner" in preferences.description.lower()
    assert turn.action == "search" and len(search.briefs) == 1


def test_a_meal_named_is_a_search_live(usage):
    """fix-meal-request-search 2.1: a message that names only a meal is enough to search."""
    turn, _, search = one_message("What can I make for dinner?")
    print(f"\n[understood] action={turn.action} description={[b.description for b in search.briefs]}")
    assert turn.action == "search" and len(search.briefs) == 1
    assert "dinner" in search.briefs[0].description.lower()


def test_greeting_live(usage):
    turn, _, search = one_message("hello")
    print(f"\n[reply] action={turn.action}: {turn.reply}")
    assert search.briefs == [] and turn.action == "answer" and turn.reply
    assert turn.language == "en" and turn.translation_calls == 0


def test_request_too_vague_to_search_live(usage):
    turn, _, search = one_message("I'm hungry")
    print(f"\n[reply] action={turn.action}: {turn.reply}")
    assert search.briefs == [] and turn.action == "ask"
    assert turn.reply.count("?") == 1  # one question
    assert turn.language == "en" and turn.translation_calls == 0


def test_unrelated_request_live(usage):
    turn, _, search = one_message("write me a cover letter")
    print(f"\n[reply] action={turn.action}: {turn.reply}")
    assert search.briefs == [] and turn.action == "decline"
    assert re.search(r"meal|recipe|food|cook|eat", turn.reply.lower())
    assert turn.language == "en" and turn.translation_calls == 0


# ---------------------------------------------------------------- add-recipe-comparison 8.x


def turn_usage(caplog, start):
    """Model calls and tokens logged since record number `start` (task 8.4)."""
    calls = [m.groups() for m in map(USAGE.search, (r.getMessage() for r in caplog.records[start:])) if m]
    labels = ", ".join(f"{label} {tokens_in} in / {tokens_out} out" for label, _, tokens_in, tokens_out in calls)
    total_in, total_out = sum(int(c[2]) for c in calls), sum(int(c[3]) for c in calls)
    return f"{len(calls)} model calls, {total_in} input tokens, {total_out} output tokens ({labels})"


class ListedSearch:
    """Stands in for the search agent: the first recipes of one real tool search, then nothing.

    The live checks of understanding need recipes on the table, not a search agent run.
    """

    def __init__(self, tools):
        self.tools, self.briefs = tools, []

    async def __call__(self, brief):
        self.briefs.append(brief)
        if len(self.briefs) > 1:
            return SearchResult(outcome="nothing_found")
        found = await self.tools.call("search_recipes", {"query": "low-carb Italian dinner", "low_carb": True, "limit": 3})
        recipes = [RecommendedRecipe.model_validate({**r, "reason": "A low-carb Italian dinner."}) for r in found.data["recipes"]]
        return SearchResult(outcome="found", recipes=recipes, steps=1, tool_calls=1)


def after_suggestions(full_paths, caplog, follow_up):
    """Show three recipes, then send the follow-up with the real model. Returns the turn, the state before it and the search."""

    async def go():
        async with open_recipe_tools(full_paths) as tools:
            search = ListedSearch(tools)
            conversation = Conversation(make_models().orchestrator, search, tools)
            await conversation.send("Hi, I'm looking for a low-carb Italian dinner.")
            before = await conversation.state()
            start = len(caplog.records)
            turn = await conversation.send(follow_up)
            print(f"\n[follow-up] {turn_usage(caplog, start)}")
            return turn, before, search

    turn, before, search = run(go())
    assert turn.image is None  # add-recipe-image 7.4: these conversations have no image function
    print(f"[follow-up] action={turn.action} aspect={turn.aspect!r} compared={turn.compared}")
    print(turn.reply)
    return turn, before, search


@pytest.mark.full_data
@pytest.mark.slow
def test_comparison_in_the_conversation(full_paths, usage, caplog):
    """The assignment's own comparison question, after a real search by the real search agent."""

    async def go():
        models = make_models()
        async with open_recipe_tools(full_paths) as tools:
            agent = await SearchAgent.create(models.search, tools)
            conversation = Conversation(models.orchestrator, agent.run, tools)
            first = await conversation.send("Hi, I'm looking for a low-carb Italian dinner.")
            before = await conversation.state()
            start = len(caplog.records)
            second = await conversation.send("How does the prep time of the first option compare to the second?")
            print(f"\n[comparison turn] {turn_usage(caplog, start)}")
            catalog = [await tools.get_recipe(i) for i in before["last_suggested"][:2]]
            return first, second, before, await conversation.state(), catalog

    first, second, before, after, catalog = run(go())
    print(f"[comparison turn] action={second.action} aspect={second.aspect!r} model_calls={second.model_calls}")
    print(first.reply, second.reply, sep="\n\n")

    assert first.action == "search" and len(before["last_suggested"]) >= 2
    assert second.action == "compare" and second.search_runs == 0  # no search is run
    assert second.compared == tuple(before["last_suggested"][:2])  # the first and the second
    for record in catalog:  # the total time of both, equal to the values in the catalog
        time = f"{record['total_minutes']} min" if record["time_known"] else "time not stated"
        assert f"- {record['title']}: {time}" in second.reply
    if all(record["time_known"] for record in catalog):
        assert "faster than" in second.reply or "take the same time" in second.reply  # which one is faster
    else:  # a time the catalog does not know is never compared
        assert "nothing to compare" in second.reply and "faster than" not in second.reply
    assert second.aspect in ("prep_time", "time")
    if second.aspect == "prep_time":
        assert render.PREP_TIME_NOTE in second.reply
    assert second.model_calls <= 2
    for turn in (first, second):
        assert turn.language == "en" and turn.translation_calls == 0 and not turn.translated
    for key in ("preferences", "shown", "last_suggested", "chosen_id"):
        assert after[key] == before[key], key


@pytest.mark.full_data
@pytest.mark.slow
def test_question_about_recipes_already_shown_live(full_paths, usage, caplog):
    turn, before, search = after_suggestions(full_paths, caplog, "Which of these is the quickest?")
    assert turn.action == "compare" and turn.aspect == "time"
    assert set(turn.compared) == set(before["last_suggested"]) and len(turn.compared) == 3
    assert len(search.briefs) == 1 and turn.search_runs == 0  # no search for the follow-up
    assert turn.model_calls <= 2
    assert turn.language == "en" and turn.translation_calls == 0


@pytest.mark.full_data
@pytest.mark.slow
def test_asking_for_a_different_option_live(full_paths, usage, caplog):
    turn, before, search = after_suggestions(
        full_paths, caplog, "That sounds good, but do you have an option with less carbs?"
    )
    assert turn.action == "search" and turn.compared == ()  # a search, not a comparison
    assert len(search.briefs) == 2
    lowest_shown = min(r["carbs_g"] for r in before["shown"] if r["nutrition_known"])
    assert search.briefs[1].max_carbs_g is not None and search.briefs[1].max_carbs_g < lowest_shown
    assert turn.language == "en" and turn.translation_calls == 0


# ---------------------------------------------------------------- fix-evaluation-findings 8.1, 8.2


def test_a_number_of_recipes_asked_for_live(usage):
    """8.1: "show me five" gives a search whose brief wants 5 (the evaluation's case quantity-en)."""
    turn, _, search = one_message("Show me five quick breakfast ideas.")
    print(f"\n[understood] action={turn.action} wanted={[b.wanted for b in search.briefs]}")
    assert turn.action == "search" and len(search.briefs) == 1 and search.briefs[0].wanted == 5


class BeefListed(ListedSearch):
    """The first list holds beef recipes: the follow-up asks for beef, which a recipe shown already has."""

    async def __call__(self, brief):
        self.briefs.append(brief)
        if len(self.briefs) > 1:
            return SearchResult(outcome="nothing_found")
        found = await self.tools.call("search_recipes", {"query": "beef dinner", "limit": 3})
        recipes = [RecommendedRecipe.model_validate({**r, "reason": "A dinner."}) for r in found.data["recipes"]]
        return SearchResult(outcome="found", recipes=recipes, steps=1, tool_calls=1)


@pytest.mark.full_data
@pytest.mark.slow
def test_something_with_an_ingredient_after_a_list_live(full_paths, usage, caplog):
    """8.2: "Something with beef?" after a list that holds beef is a search (the evaluation's case time-en)."""

    async def go():
        async with open_recipe_tools(full_paths) as tools:
            search = BeefListed(tools)
            conversation = Conversation(make_models().orchestrator, search, tools)
            await conversation.send("I need a dinner I can make in 30 minutes or less.")
            before = await conversation.state()
            turn = await conversation.send("Something with beef?")
            return turn, before, search

    turn, before, search = run(go())
    print(f"\n[follow-up] action={turn.action} shown={[r['title'] for r in before['shown']]}")
    assert any("beef" in r["title"].lower() for r in before["shown"])  # a recipe shown already has it
    assert turn.action == "search" and turn.compared == () and len(search.briefs) == 2
    assert "beef" in search.briefs[1].description.lower()
    assert set(search.briefs[1].exclude_ids) == {r["id"] for r in before["shown"]}


# ---------------------------------------------------------------- add-language-detection 8.x


def report(number, turn):
    """One turn of a conversation in another language, with what the translation step did (task 8.9)."""
    print(
        f"\n[turn {number}] action={turn.action} language={turn.language} translated={turn.translated} "
        f"translation_calls={turn.translation_calls} model_calls={turn.model_calls} search_runs={turn.search_runs}"
    )
    print(turn.reply)
    assert turn.image is None  # add-recipe-image 7.4: these conversations have no image function


def translation_summary(turns):
    by_code = [t for t in turns if t.english_reply]
    second_try = sum(1 for t in by_code if t.translated and t.translation_calls == 2)
    fell_back = sum(1 for t in by_code if t.language != "en" and not t.translated)
    print(
        f"\n[translation] {len(by_code)} replies written by code, {sum(t.translated for t in by_code)} translated, "
        f"{second_try} needed the second try, {fell_back} fell back to English"
    )


def same_numbers(turn):
    """Line by line, the reply holds the numbers of the English reply code wrote from the tool results.

    The model is asked to write its two sentences in English and does not always do so: both ways must end well.
    """
    before, after = language.lines(turn.english_reply), language.lines(turn.reply)
    if turn.action in ("search", "compare"):  # the opening and the closing the model wrote
        print(f"[sentences] written in {guess_language(before[0]) or '?'} and {guess_language(before[-1]) or '?'}")
        for line in (after[0], after[-1]):  # whichever language they were written in, the person reads their own
            assert guess_language(line) in (turn.language, ""), line
    return [language.numbers(line) for line in language.lines(turn.reply)] == [
        language.numbers(line) for line in language.lines(turn.english_reply)
    ]


@pytest.mark.full_data
@pytest.mark.slow
def test_demo_conversation_in_spanish(full_paths, usage):
    """Scenario "Request, refinement and choice in Spanish", with a question about one recipe named by its title."""

    async def go():
        models = make_models()
        async with open_recipe_tools(full_paths) as tools:
            agent = await SearchAgent.create(models.search, tools)
            conversation = Conversation(models.orchestrator, agent.run, tools, translator=models.translator)
            first = await conversation.send("Hola, busco una cena italiana baja en carbohidratos.")
            after_first = await conversation.state()
            second = await conversation.send("Se ven bien, pero no tengo mucho tiempo. ¿Tienes algo más rápido?")
            after_second = await conversation.state()
            asked_about = next(r for r in after_second["shown"] if r["id"] == after_second["last_suggested"][0])
            third = await conversation.send(f"¿Cuántas calorías tiene {asked_about['title']}?")
            fourth = await conversation.send("Me quedo con la segunda.")
            final = await conversation.state()
            chosen = await tools.get_recipe(final["chosen_id"]) if final["chosen_id"] else None
            return (first, second, third, fourth), after_first, after_second, final, asked_about, chosen

    turns, after_first, after_second, final, asked_about, chosen = run(go())
    first, second, third, fourth = turns
    for number, turn in enumerate(turns, start=1):
        report(number, turn)
    translation_summary(turns)
    print(f"[brief 1] {first.brief.model_dump()}\n[brief 2] {second.brief.model_dump()}")

    # The conversation is in Spanish from the first message, and stays so when a message holds an English title (8.3).
    assert [t.language for t in turns] == ["es"] * 4 and final["language"] == "es"
    for turn in turns:
        assert turn.translation_calls <= 2 and turn.model_calls <= 3 and turn.search_runs <= 1
        assert turn.translated and guess_language(turn.reply) == "es", turn.reply[:200]
        assert same_numbers(turn)  # every value equals the one code wrote from the catalog

    assert first.action == "search" and 2 <= len(first.result.recipes) <= 3
    assert all(r.low_carb for r in first.result.recipes) and first.brief.low_carb is True
    assert first.brief.description.isascii() and "italian" in first.brief.description.lower()  # preferences in English
    for position, recipe in enumerate(first.result.recipes, start=1):  # catalog titles and values, in order
        line = next(line for line in first.reply.splitlines() if line.startswith(f"{position}. "))
        assert line.startswith(f"{position}. {recipe.title} - ")
        if recipe.time_known:
            assert str(recipe.total_minutes) in language.numbers(line)
        if recipe.nutrition_known:
            assert render.number(recipe.kcal) in language.numbers(line) and render.number(recipe.carbs_g) in language.numbers(line)

    assert second.action == "search" and second.result.recipes and second.brief.max_total_minutes is not None
    assert all(r.time_known for r in second.result.recipes) and second.brief.low_carb is True
    known_first = [r["total_minutes"] for r in after_first["shown"] if r["time_known"]]
    if known_first:
        assert min(r.total_minutes for r in second.result.recipes) < min(known_first)  # something quicker

    assert third.action == "compare" and third.search_runs == 0  # answered without a search
    assert third.compared == (asked_about["id"],) and asked_about["title"] in third.reply
    if asked_about["nutrition_known"]:
        assert render.number(asked_about["kcal"]) in language.numbers(third.reply.replace(asked_about["title"], ""))

    assert fourth.action == "present" and final["chosen_id"] == after_second["last_suggested"][1]  # the second
    lines = fourth.reply.splitlines()
    assert lines[0] == chosen["title"] and chosen["link"] in fourth.reply
    assert sum(1 for line in lines if line.startswith("- ")) == len(chosen["ingredients"])
    assert sum(1 for line in lines if re.match(r"\d+\. ", line)) == len(chosen["directions"])
    assert "Ingredients:" not in fourth.reply and "Directions:" not in fourth.reply  # the labels are translated


@pytest.mark.full_data
@pytest.mark.slow
def test_ingredient_to_avoid_in_portuguese(full_paths, usage):
    """Scenario "Ingredient to avoid in Portuguese": the word reaches the search in English, so the check works."""

    async def go():
        models = make_models()
        async with open_recipe_tools(full_paths) as tools:
            agent = await SearchAgent.create(models.search, tools)
            conversation = Conversation(models.orchestrator, agent.run, tools, translator=models.translator)
            turn = await conversation.send("Quero um jantar vegetariano, sem cogumelos.")
            records = [await tools.get_recipe(r.id) for r in (turn.result.recipes if turn.result else [])]
            return turn, records

    turn, records = run(go())
    report(1, turn)
    translation_summary([turn])
    print(f"[brief] {turn.brief.model_dump()}")
    assert turn.language == "pt" and turn.action == "search"
    assert turn.brief.vegetarian is True
    assert any("mushroom" in word for word in turn.brief.avoid_ingredients), turn.brief.avoid_ingredients
    assert not any("cogumelo" in word for word in turn.brief.avoid_ingredients)
    assert records and all(r["vegetarian"] for r in records)
    for record in records:  # no recipe suggested has mushrooms among its ingredients
        assert "mushroom" not in " ".join(record["ingredients"]).lower(), record["title"]
    assert turn.translated and guess_language(turn.reply) == "pt" and same_numbers(turn)


@pytest.mark.full_data
@pytest.mark.slow
def test_changing_language_live(full_paths, usage):
    """Scenario "Changing language with the real models": English first, then a follow-up in Spanish."""

    async def go():
        models = make_models()
        async with open_recipe_tools(full_paths) as tools:
            agent = await SearchAgent.create(models.search, tools)
            conversation = Conversation(models.orchestrator, agent.run, tools, translator=models.translator)
            first = await conversation.send("Hi, I'm looking for a low-carb Italian dinner.")
            second = await conversation.send("¿Tienes algo más rápido?")
            return first, second

    first, second = run(go())
    report(1, first)
    report(2, second)
    translation_summary([first, second])
    assert first.language == "en" and first.translation_calls == 0 and guess_language(first.reply) == "en"
    assert second.language == "es" and second.action == "search"
    assert second.brief.low_carb is True and second.brief.max_total_minutes is not None  # the state was kept
    assert second.translated and guess_language(second.reply) == "es" and same_numbers(second)


def test_a_dish_name_keeps_english_live(usage):
    """Scenario "A dish name with the real models"."""
    turn, state, _ = one_message("I'd like spaghetti alla puttanesca tonight")
    print(f"\n[reply] action={turn.action}: {turn.reply}")
    assert turn.language == "en" and state["language"] == "en" and turn.translation_calls == 0


def test_unrelated_request_in_spanish_live(usage):
    turn, _, search = one_message("escríbeme una carta de presentación")
    print(f"\n[reply] action={turn.action}: {turn.reply}")
    assert search.briefs == [] and turn.action == "decline" and turn.language == "es"
    assert guess_language(turn.reply) == "es" and turn.translation_calls == 0  # the model wrote it in Spanish itself


def test_a_clarifying_question_in_spanish_live(usage):
    turn, _, search = one_message("tengo hambre")
    print(f"\n[reply] action={turn.action}: {turn.reply}")
    assert search.briefs == [] and turn.action == "ask" and turn.language == "es"
    assert guess_language(turn.reply) == "es" and turn.reply.count("?") == 1 and turn.translation_calls == 0


def test_several_preferences_in_one_message_in_spanish_live(usage):
    turn, state, search = one_message("algo italiano y bajo en carbohidratos para esta noche, tengo 30 minutos")
    preferences = Preferences.model_validate(state["preferences"])
    print(f"\n[understood] action={turn.action} preferences={preferences.model_dump()}")
    print(turn.reply)
    assert preferences.low_carb is True and preferences.max_total_minutes == 30
    assert "italian" in preferences.description.lower() and "dinner" in preferences.description.lower()  # in English
    assert turn.action == "search" and len(search.briefs) == 1 and turn.language == "es"


def test_ingredient_to_avoid_in_spanish_live(usage):
    turn, state, _ = one_message("sin champiñones, por favor")
    preferences = Preferences.model_validate(state["preferences"])
    print(f"\n[understood] action={turn.action} preferences={preferences.model_dump()}")
    assert preferences.avoid_ingredients == ["mushrooms"] and turn.language == "es"


# ---------------------------------------------------------------- add-recipe-image 7.x


def image_report(result):
    """One image: what it is, what it took and what it cost (task 7.2)."""
    import os

    size = f"{os.path.getsize(result.path):,} bytes" if result.path else "no file"
    cost = "not reported" if result.cost_usd is None else f"${result.cost_usd:.4f}"
    return (
        f"status={result.status} model={result.model} width={result.width} height={result.height} "
        f"seconds={result.seconds} cost={cost} requests={result.requests} file={size} reason={result.reason!r}"
    )


@pytest.mark.full_data
def test_an_image_of_a_demo_recipe_live(full_paths, tmp_path, usage):
    """Scenario "An image of a demo recipe": one real image of the first recipe of the demo conversation."""
    import polars as pl

    record = pl.read_parquet(full_paths.catalog).filter(pl.col("id") == "rnlg-90942").to_dicts()[0]
    illustrator = Illustrator(api_key(), tmp_path / "images")
    print(f"\n[image] description:\n{image.describe(record)}")
    result = run(illustrator(record))
    print(f"[image] {image_report(result)} detail={result.detail!r}")

    assert result.status == "generated", result.reason
    data = open(result.path, "rb").read()
    assert data.startswith(image.PNG_SIGNATURE) and image.png_size(data) == (result.width, result.height)
    assert min(result.width, result.height) >= 512
    assert result.requests <= 2 and result.seconds <= 60
    assert result.cost_usd is None or result.cost_usd <= IMAGE_MAX_COST_USD

    again = run(illustrator(record))  # the stored file: no request, no cost
    assert (again.status, again.requests, again.cost_usd, again.path) == ("reused", 0, None, result.path)


# ================================================================ memory across sessions (add-session-memory 11.x)

UNDERSTAND_TOKENS = re.compile(r"model call orchestrator-understand: model=\S+ input_tokens=(\d+)")


def understand_tokens(caplog, since: int) -> list[int]:
    """The input tokens of each understand call logged after the first `since` records."""
    found = (UNDERSTAND_TOKENS.search(record.getMessage()) for record in caplog.records[since:])
    return [int(match[1]) for match in found if match]


@pytest.mark.full_data
@pytest.mark.slow
def test_a_returning_person_live(full_paths, usage, tmp_path, caplog):
    """Scenarios "A second session", "The recipe of last time with the real models" and "Forgetting with the real models".

    Two sessions of one person on a memory file of this test. Nothing goes from the
    first to the second but that file. No image function: images have their own test.
    """
    from tastyai.agents.memory import MemoryStore, Remembered

    store = MemoryStore(tmp_path / "memory" / "memory.sqlite3")

    async def go():
        models = make_models()
        async with open_recipe_tools(full_paths) as tools:
            agent = await SearchAgent.create(models.search, tools)

            def conversation(user="ana", search=None):
                return Conversation(models.orchestrator, search or agent.run, tools, memory=store, user=user)

            first = conversation()
            greeting = await first.start()
            suggested = await first.send("I'm vegetarian and I don't eat mushrooms, a quick dinner please")
            chosen = await first.send("I'll take the first one.")
            after_first = store.read("ana")

            # 11.4: the same first message for a new person and for the returning one, with no search behind it.
            mark = len(caplog.records)
            await conversation("bruno", NoSearch()).send("hello")
            new_person = understand_tokens(caplog, mark)
            mark = len(caplog.records)
            await conversation("ana", NoSearch()).send("hello")
            returning = understand_tokens(caplog, mark)

            second = conversation()
            welcome = await second.start()
            before = await second.state()
            pasta = await second.send("a pasta dinner please")
            again = await second.send("show me again the recipe I chose last time")
            asked = await second.send("what do you remember about me?")
            forgotten = await second.send("forget what you know about me")
            return greeting, suggested, chosen, after_first, new_person, returning, welcome, before, pasta, again, asked, forgotten

    greeting, suggested, chosen, after_first, new_person, returning, welcome, before, pasta, again, asked, forgotten = run(go())

    print(f"\n[memory] first session: {[t.memory for t in (suggested, chosen)]}")
    print(f"[memory] after the first session: {after_first.model_dump(exclude={'reason'})}")
    print(f"[memory] understand input tokens, first message: new person {new_person}, returning person {returning}")
    print(f"[memory] welcome of the second session ({welcome.translation_calls} model calls):\n{welcome.text}")
    for name, turn in (("pasta", pasta), ("again", again), ("asked", asked), ("forgotten", forgotten)):
        print(f"[memory] {name}: action={turn.action} memory={turn.memory} model_calls={turn.model_calls}")
    print(f"[memory] asked:\n{asked.reply}")

    # The first session: a new person, a search with the restrictions, a choice, all of it saved.
    assert greeting.text == render.GREETING and not greeting.returning
    assert suggested.action == "search" and suggested.brief.vegetarian and "mushrooms" in suggested.brief.avoid_ingredients
    assert chosen.action == "present" and suggested.result.recipes
    picked = suggested.result.recipes[0]
    assert after_first.restrictions == ["vegetarian"] and after_first.avoid_ingredients == ["mushrooms"]
    assert [(r.id, r.title) for r in after_first.chosen] == [(picked.id, picked.title)]
    assert len(after_first.sessions) == 1 and after_first.sessions[0].description and after_first.language == "en"
    assert suggested.memory.status == "saved" and chosen.memory.status == "saved"

    # "A second session": the welcome, and a search that holds what the person did not repeat.
    assert welcome.returning and welcome.translation_calls == 0
    for word in ("vegetarian", "mushrooms", picked.title):
        assert word in welcome.text
    assert before["messages"] == [] and before["shown"] == [] and before["preferences"]["max_total_minutes"] is None
    assert pasta.action == "search" and pasta.brief.vegetarian is True and "mushrooms" in pasta.brief.avoid_ingredients
    assert pasta.result.recipes and all(recipe.vegetarian for recipe in pasta.result.recipes)

    # "The recipe of last time with the real models"
    assert again.action == "present" and again.search_runs == 0 and again.reply.startswith(picked.title)
    assert "Ingredients:" in again.reply and "Directions:" in again.reply

    # Asking what is remembered: written by code, no search.
    assert asked.action == "memory" and asked.memory.request == "show" and asked.search_runs == 0
    assert "vegetarian" in asked.reply and "mushrooms" in asked.reply and picked.title in asked.reply

    # "Forgetting with the real models"
    assert forgotten.action == "memory" and forgotten.memory.request == "forget" and forgotten.reply == render.FORGOTTEN
    assert store.read("ana") == Remembered()

    # 11.4: what a returning person adds to each understand call.
    assert len(new_person) == len(returning) == 1
    print(f"[memory] added input tokens for a returning person: {returning[0] - new_person[0]}")
    assert 0 < returning[0] - new_person[0] < 200


@pytest.mark.slow
def test_a_returning_person_who_writes_in_spanish_live(usage, tmp_path):
    """Scenario "A returning person who writes in Spanish" (11.3, 11.4). The search is a stand-in: no catalog needed."""
    import time

    from tastyai.agents.memory import MemoryStore

    store = MemoryStore(tmp_path / "memory" / "memory.sqlite3")

    async def go():
        models = make_models()
        search = NoSearch()
        first = Conversation(
            models.orchestrator, search, NoTools(), translator=models.translator, memory=store, user="ana"
        )
        turn = await first.send("Hola, soy vegetariana y no como champiñones. ¿Me recomiendas una cena rápida?")
        second = Conversation(
            models.orchestrator, NoSearch(), NoTools(), translator=models.translator, memory=store, user="ana"
        )
        started = time.monotonic()
        welcome = await second.start()
        return turn, search, welcome, time.monotonic() - started, await second.state()

    turn, search, welcome, seconds, state = run(go())
    remembered = store.read("ana")
    print(f"\n[memory] first session: action={turn.action} language={turn.language} memory={turn.memory}")
    print(f"[memory] remembered: {remembered.model_dump(exclude={'reason'})}")
    print(f"[memory] welcome in Spanish: {welcome.translation_calls} model calls, {seconds:.1f} s, translated={welcome.translated}")
    print(f"[memory] welcome:\n{welcome.text}\n[memory] as code wrote it:\n{welcome.english_text}")

    assert turn.action == "search" and turn.language == "es" and len(search.briefs) == 1
    assert remembered.restrictions == ["vegetarian"] and remembered.avoid_ingredients == ["mushrooms"]
    assert remembered.language == "es" and len(remembered.sessions) == 1

    assert welcome.returning and welcome.language == "es" and state["language"] == "es"
    assert welcome.translated and 1 <= welcome.translation_calls <= 2
    assert guess_language(welcome.text) == "es"
    lowered = welcome.text.lower()
    assert "vegetarian" in lowered  # vegetariana, vegetariano
    assert re.search(r"champiñ|seta|hongo|mushroom", lowered)
    assert language.problems(welcome.english_text, welcome.text) == []  # the same lines and numbers
