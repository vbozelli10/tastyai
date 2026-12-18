"""A traced conversation: the steps of each turn, what a turn reports, the session and the content (add-tracing D1, D3, D5, D7 to D9).

The model is scripted; the search agent is the real one, on stand-in recipe tools; the
image service is a stand-in. Traces go to a sink that keeps them: nothing is sent.
"""

from __future__ import annotations

import socket
from types import SimpleNamespace

import pytest

from tastyai.agents import render
from tastyai.agents.image import Illustrator
from tastyai.agents.memory import MemoryStore
from tastyai.agents.orchestrator import Conversation
from tastyai.agents.search_agent import SearchAgent
from tastyai.agents.tracing import Tracer
from tastyai.data import settings as S
from tests.conftest import QUICK_ID, SLOW_ID, TIE_ID
from tests.images import KEY, Service, picture
from tests.scripted import call, compare, reply_text, run, scripted, submit, translation, understand
from tests.test_orchestrator_language import spanish
from tests.test_orchestrator_memory import spanish as spanish_welcome
from tests.traced import KeepingSink, costing, stand_in_tools

ITALIAN = {"description": "low-carb Italian dinner", "low_carb": True}


def search_model(*ids: str):
    """The search agent's model: one search, then a submit of `ids`."""
    return scripted(call("search_recipes", query="low carb italian"), submit(*[(i, "fits") for i in ids]))


def converse(model, messages, *, searcher=None, tracer=None, images=None, memory=None, user="ana", start=False, tools=None):
    """One session; returns its turns, the welcome (when started), the conversation and the stand-in tools."""
    tools, client = tools or stand_in_tools()

    async def go():
        search = (await SearchAgent.create(searcher, tools)).run if searcher is not None else None
        conversation = Conversation(
            model,
            search or (lambda brief: None),
            tools,
            illustrator=images,
            memory=memory,
            user=user,
            tracer=tracer,
            session_id=None,
        )
        welcome = await conversation.start() if start else None
        turns = [await conversation.send(message) for message in messages]
        return SimpleNamespace(turns=turns, welcome=welcome, conversation=conversation, client=client)

    return run(go())


def steps(turn) -> list[str]:
    return turn.record.names("step")


def search_turn(**options):
    """One search for a low-carb Italian dinner: 2 orchestrator calls, 2 search agent calls."""
    model = scripted(understand("search", **ITALIAN), reply_text())
    return converse(model, ["a low-carb Italian dinner"], searcher=search_model(QUICK_ID, TIE_ID), **options)


def choice(tmp_path, cost=0.008, **options):
    """A search, then the choice of the first recipe, with the image service as a stand-in."""
    model = scripted(
        understand("search", **ITALIAN),
        reply_text(),
        understand("present", chosen_id=QUICK_ID, **ITALIAN),
    )
    illustrator = Illustrator(KEY, tmp_path / "images", transport=Service(picture(cost=cost)).transport)
    return converse(
        model, ["a low-carb Italian dinner", "the first one"], searcher=search_model(QUICK_ID, TIE_ID), images=illustrator, **options
    )


# ---------------------------------------------------------------- 5.1 no tracer given


def test_a_conversation_that_is_given_no_tracing():
    session = converse(scripted(understand("answer", reply="Hello! What would you like to eat?")), ["hello"])
    [turn] = session.turns
    assert turn.reply == "Hello! What would you like to eat?"
    assert turn.trace.status == "off" and turn.trace.reason == "not_set" and turn.trace.trace_id == ""
    assert turn.usage.model_calls == 1  # recorded into memory all the same


# ---------------------------------------------------------------- 5.2 one trace for each turn


def test_one_message():
    sink = KeepingSink()
    session = converse(scripted(understand("answer", reply="Hello!")), ["hello"], tracer=Tracer(sink))
    roots = [r for r in sink.records if r.parent is None]
    assert len(roots) == 1
    assert roots[0].input == "hello" and roots[0].output == "Hello!"
    assert session.turns[0].record is roots[0]


def test_four_messages():
    sink = KeepingSink()
    model = scripted(*[understand("answer", reply=f"answer {n}") for n in range(4)])
    session = converse(model, ["a", "b", "c", "d"], tracer=Tracer(sink))
    roots = [r for r in sink.records if r.parent is None]
    assert [r.input for r in roots] == ["a", "b", "c", "d"]
    assert len({t.trace.trace_id for t in session.turns}) == 4


def test_a_turn_that_fails():
    sink = KeepingSink()
    model = scripted(RuntimeError("network down"), RuntimeError("network down"))
    [turn] = converse(model, ["hello"], tracer=Tracer(sink)).turns
    assert turn.reply == render.MODEL_FAILED
    assert turn.record.output == render.MODEL_FAILED
    calls = turn.record.find("model")
    assert len(calls) == 2 and all(c.status == "error" for c in calls)


# ---------------------------------------------------------------- 5.3 the steps of a turn


def test_the_steps_of_a_direct_answer():
    [turn] = converse(scripted(understand("answer", reply="Hello!")), ["hello"]).turns
    assert steps(turn) == ["understand", "respond", "localize", "remember"]


def test_the_steps_of_a_search():
    [turn] = search_turn().turns
    assert steps(turn) == ["understand", "search", "localize", "remember"]
    search = turn.record.children[1]
    assert search.names() == ["search-agent-run", "orchestrator-reply"]
    assert search.children[0].kind == "agent"
    assert search.output == {"outcome": "found", "ids": [QUICK_ID, TIE_ID]}


def test_the_steps_of_a_chosen_recipe(tmp_path):
    turns = choice(tmp_path).turns
    names = steps(turns[1])
    assert names[:2] == ["understand", "present"] and names[-1] == "remember"
    assert sorted(names[2:4]) == ["illustrate", "localize"]


def test_the_steps_of_a_comparison():
    model = scripted(understand("search", **ITALIAN), reply_text(), compare([QUICK_ID, TIE_ID], aspect="time"), reply_text())
    turns = converse(model, ["a low-carb Italian dinner", "which is faster?"], searcher=search_model(QUICK_ID, TIE_ID)).turns
    assert steps(turns[1]) == ["understand", "compare", "localize", "remember"]
    compare_step = turns[1].record.children[1]
    assert compare_step.names() == ["compare_recipes", "orchestrator-compare-reply"]
    assert compare_step.metadata["aspect"] == "time"


def test_every_node_of_the_turn_is_a_recorded_step():
    conversation = converse(scripted(), []).conversation
    nodes = set(conversation.graph.get_graph().nodes) - {"__start__", "__end__"}
    assert nodes == set(conversation.steps)


# ---------------------------------------------------------------- 5.5 what the steps hold


def test_a_call_made_by_the_orchestrator(tmp_path):
    turn = choice(tmp_path).turns[1]
    present = turn.record.children[1]
    assert present.name == "present"
    [tool] = present.children
    assert tool.name == "get_recipe" and tool.input == {"recipe_id": QUICK_ID}


def test_a_translation_is_under_localize():
    model = scripted(understand("search", language="es", **ITALIAN), reply_text(), spanish())
    [turn] = converse(model, ["una cena italiana baja en carbohidratos"], searcher=search_model(QUICK_ID)).turns
    assert turn.translated
    localize = next(s for s in turn.record.children if s.name == "localize")
    assert localize.names() == ["orchestrator-translate"]
    assert localize.metadata == {"translated": True, "translation_calls": 1, "english_lines": 0}


def test_images_switched_off():
    model = scripted(understand("search", **ITALIAN), reply_text(), understand("present", chosen_id=QUICK_ID, **ITALIAN))
    turns = converse(model, ["dinner", "the first one"], searcher=search_model(QUICK_ID)).turns
    assert turns[1].record.find("image") == []
    illustrate = next(s for s in turns[1].record.children if s.name == "illustrate")
    assert illustrate.metadata["image_status"] == "none"


def test_an_image_is_under_illustrate(tmp_path):
    turn = choice(tmp_path).turns[1]
    illustrate = next(s for s in turn.record.children if s.name == "illustrate")
    assert illustrate.names() == ["recipe-image"] and illustrate.metadata["image_status"] == "generated"


# ---------------------------------------------------------------- 5.6 the memory


def test_a_turn_that_saved_to_memory(tmp_path):
    memory = MemoryStore(tmp_path / "memory.sqlite3")
    model = scripted(understand("answer", reply="Noted.", vegetarian=True))
    [turn] = converse(model, ["I'm vegetarian"], memory=memory).turns
    remember = next(s for s in turn.record.children if s.name == "remember")
    assert remember.metadata["memory_status"] == "saved"


# ---------------------------------------------------------------- 5.7 totals on the trace


def test_the_action_and_the_language():
    model = scripted(understand("search", language="es", **ITALIAN), reply_text(), spanish())
    [turn] = converse(model, ["una cena italiana"], searcher=search_model(QUICK_ID)).turns
    assert turn.record.metadata["action"] == "search" and turn.record.metadata["language"] == "es"
    assert turn.record.metadata["usage"] == turn.usage.as_dict()


# ---------------------------------------------------------------- 5.8 the start of a session


def test_the_start_of_a_session_of_a_returning_person(tmp_path):
    memory = MemoryStore(tmp_path / "memory.sqlite3")
    assert memory.save("ana", {"vegetarian": True, "language": "es"}).status == "saved"
    sink = KeepingSink()
    model = scripted(spanish_welcome())
    session = converse(model, [], memory=memory, tracer=Tracer(sink), start=True)
    [root] = [r for r in sink.records if r.parent is None]
    assert root.name == "session-start"
    assert root.names() == ["read-memory", "orchestrator-translate"]
    assert root.output == session.welcome.text and session.welcome.translated
    assert session.welcome.usage.model_calls == 1
    assert session.welcome.trace.status == "on" and session.welcome.trace.trace_id == root.trace_id


def test_the_start_of_a_session_without_memory():
    sink = KeepingSink()
    session = converse(scripted(), [], tracer=Tracer(sink), start=True)
    assert sink.records == []
    assert session.welcome.text == render.GREETING
    assert session.welcome.usage.model_calls == 0


def test_a_welcome_in_english_makes_no_call(tmp_path):
    memory = MemoryStore(tmp_path / "memory.sqlite3")
    assert memory.save("ana", {"vegetarian": True}).status == "saved"
    session = converse(scripted(), [], memory=memory, start=True)
    assert session.welcome.returning and session.welcome.usage.model_calls == 0


# ---------------------------------------------------------------- 6. what a turn reports


def test_a_direct_answer_and_its_usage():
    [turn] = converse(scripted(understand("answer", reply="Hello!")), ["hello"]).turns
    assert turn.usage.model_calls == 1
    assert (turn.usage.input_tokens, turn.usage.output_tokens) == (120, 30)
    assert turn.usage.tool_calls == 0 and turn.usage.image_requests == 0
    assert turn.usage.seconds > 0


def test_a_search_turn_and_its_usage():
    [turn] = search_turn().turns
    assert turn.usage.model_calls == 4  # 2 of the orchestrator, 2 of the search agent
    assert turn.model_calls == 2  # the orchestrator's own, as before
    assert turn.usage.tool_calls == 1
    assert turn.usage.input_tokens == 4 * 120


def test_a_turn_in_spanish_and_its_usage():
    model = scripted(understand("search", language="es", **ITALIAN), reply_text(), spanish())
    [turn] = converse(model, ["una cena italiana"], searcher=search_model(QUICK_ID)).turns
    assert turn.translation_calls == 1
    assert turn.usage.model_calls == 2 + 2 + 1


def test_a_turn_with_an_image_and_its_usage(tmp_path):
    turn = choice(tmp_path).turns[1]
    assert turn.usage.image_requests == 1
    assert turn.usage.cost_usd >= 0.008


def test_a_cost_that_is_not_known():
    model = scripted(
        costing(understand("search", **ITALIAN), 0.0004),
        reply_text(),  # its answer reports no cost
    )
    searcher = scripted(costing(call("search_recipes", query="x"), 0.0001), costing(submit((QUICK_ID, "fits")), 0.0001))
    [turn] = converse(model, ["dinner"], searcher=searcher).turns
    assert turn.usage.cost_usd == pytest.approx(0.0006)
    assert not turn.usage.cost_complete


def test_usage_with_tracing_off():
    [turn] = search_turn(tracer=Tracer(reason="no_keys")).turns
    assert turn.trace.status == "off" and turn.trace.reason == "no_keys"
    assert turn.usage.model_calls == 4
    assert (turn.model_calls, turn.translation_calls, turn.search_runs) == (2, 0, 1)


def test_a_traced_turn():
    [turn] = search_turn(tracer=Tracer(KeepingSink())).turns
    assert turn.trace.status == "on" and turn.trace.trace_id


def test_two_traced_turns():
    model = scripted(understand("answer", reply="Hi"), understand("answer", reply="Bye"))
    turns = converse(model, ["hi", "bye"], tracer=Tracer(KeepingSink())).turns
    assert turns[0].trace.trace_id != turns[1].trace.trace_id


def test_a_turn_whose_recording_failed():
    sink = KeepingSink(fail_on="open", fail_at=2)  # the turn and its first step open; the next opening raises
    [turn] = search_turn(tracer=Tracer(sink)).turns
    assert turn.trace.status == "failed" and turn.trace.reason == "error"
    assert turn.reply.startswith("Good choice of dinner!")
    assert turn.usage.model_calls == 4  # the record in memory is complete


# ---------------------------------------------------------------- 7. session, person, content, secrets


def test_traces_of_one_session():
    sink = KeepingSink()
    model = scripted(*[understand("answer", reply="ok") for _ in range(3)])
    session = converse(model, ["a", "b", "c"], tracer=Tracer(sink))
    ids = {labels.session_id for labels in sink.labels}
    assert ids == {session.conversation.session_id}
    assert all(labels.tags == (S.TRACE_TAG,) for labels in sink.labels)


def test_two_sessions():
    sink = KeepingSink()
    tracer = Tracer(sink)
    converse(scripted(understand("answer", reply="ok")), ["a"], tracer=tracer)
    converse(scripted(understand("answer", reply="ok")), ["a"], tracer=tracer)
    first, second = sink.labels
    assert first.session_id != second.session_id


def test_a_named_person(tmp_path):
    sink = KeepingSink()
    memory = MemoryStore(tmp_path / "memory.sqlite3")
    converse(scripted(understand("answer", reply="ok")), ["a"], tracer=Tracer(sink), memory=memory, user="Ana")
    assert [labels.user for labels in sink.labels] == ["ana"]


def test_a_conversation_without_a_memory():
    sink = KeepingSink()
    converse(scripted(understand("answer", reply="ok")), ["a"], tracer=Tracer(sink), user="ana")
    assert [labels.user for labels in sink.labels] == [None]


def everything_recorded(sink) -> str:
    return repr([r.as_dict() for r in sink.records if r.parent is None]) + repr(sink.opened) + repr(sink.closed)


CONTENT = ("a low-carb Italian dinner", "Good choice of dinner", "conversation manager of TastyAI", "low carb italian")


def test_content_is_recorded_when_on():
    sink = KeepingSink()
    search_turn(tracer=Tracer(sink))
    recorded = everything_recorded(sink)
    for text in CONTENT:  # the message, the reply, a prompt, a tool argument
        assert text in recorded, text


def test_content_switched_off():
    sink = KeepingSink()
    [turn] = search_turn(tracer=Tracer(sink, content=False)).turns
    recorded = everything_recorded(sink)
    for text in CONTENT:
        assert text not in recorded, text
    assert all(r.input is None and r.output is None for r in turn.record.walk())


def test_the_numbers_stay_with_content_off():
    on = search_turn(tracer=Tracer(KeepingSink())).turns[0]
    off = search_turn(tracer=Tracer(KeepingSink(), content=False)).turns[0]

    def shape(record):
        return [(r.kind, r.name, r.model, r.input_tokens, r.output_tokens, r.cost_usd, r.status) for r in record.walk()]

    assert shape(on.record) == shape(off.record)
    assert on.usage.model_calls == off.usage.model_calls and on.usage.input_tokens == off.usage.input_tokens


def test_no_name_with_content_switched_off(tmp_path):
    sink = KeepingSink()
    memory = MemoryStore(tmp_path / "memory.sqlite3")
    converse(scripted(understand("answer", reply="ok")), ["a"], tracer=Tracer(sink, content=False), memory=memory, user="ana")
    assert [labels.user for labels in sink.labels] == [None]
    assert "'ana'" not in everything_recorded(sink)


def test_no_secret_is_recorded(tmp_path, monkeypatch):
    model_key, public, secret = "sk-or-v1-not-a-real-key-123", "pk-lf-not-real-456", "sk-lf-not-real-789"
    monkeypatch.setenv(S.API_KEY_VAR, model_key)
    monkeypatch.setenv(S.TRACE_PUBLIC_KEY_VAR, public)
    monkeypatch.setenv(S.TRACE_SECRET_KEY_VAR, secret)
    sink = KeepingSink()
    model = scripted(
        understand("search", language="es", **ITALIAN),
        reply_text(),
        spanish(),
        understand("present", chosen_id=QUICK_ID, language="es", **ITALIAN),
        spanish(),
    )
    illustrator = Illustrator(model_key, tmp_path / "images", transport=Service(picture()).transport)
    converse(model, ["una cena", "la primera"], searcher=search_model(QUICK_ID), images=illustrator, tracer=Tracer(sink))
    recorded = everything_recorded(sink)
    assert "recipe-image" in recorded and "orchestrator-translate" in recorded
    for key in (model_key, public, secret, "Authorization", "Bearer"):
        assert key not in recorded, key


def test_the_same_conversation_with_and_without_tracing(tmp_path):
    def script():
        return scripted(
            understand("search", **ITALIAN), reply_text(), understand("present", chosen_id=QUICK_ID, **ITALIAN)
        )

    plain = converse(script(), ["dinner", "the first one"], searcher=search_model(QUICK_ID, TIE_ID))
    traced = converse(script(), ["dinner", "the first one"], searcher=search_model(QUICK_ID, TIE_ID), tracer=Tracer(KeepingSink()))
    assert [t.reply for t in plain.turns] == [t.reply for t in traced.turns]
    assert [t.model_calls for t in plain.turns] == [t.model_calls for t in traced.turns]
    assert [t.usage.model_calls for t in plain.turns] == [t.usage.model_calls for t in traced.turns]


def test_records_into_memory_with_no_keys_and_no_network(monkeypatch):
    for name in (S.TRACE_PUBLIC_KEY_VAR, S.TRACE_SECRET_KEY_VAR):
        monkeypatch.delenv(name, raising=False)

    def no_network(*args, **kwargs):
        raise AssertionError("a connection was attempted")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    [turn] = search_turn(tracer=Tracer()).turns
    assert [s.name for s in turn.record.children] == ["understand", "search", "localize", "remember"]
    assert turn.record.find("tool") and turn.record.find("model")
