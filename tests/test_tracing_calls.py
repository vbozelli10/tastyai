"""What the five places record: model calls, tool calls, the image and the run of the search agent (add-tracing D3, D5, D6, D13).

The model is scripted, the recipe tools and the image service are stand-ins: nothing costs anything.
"""

from __future__ import annotations

import logging

import pytest

from tastyai.agents.image import Illustrator
from tastyai.agents.llm import ModelCallError, bind_record, call_model, call_structured
from tastyai.agents.records import ReplyText, SearchBrief
from tastyai.agents.search_agent import SearchAgent
from tastyai.agents.tools import ToolsUnavailable
from tastyai.agents.tracing import TraceLabels, Tracer, record
from tests.conftest import QUICK_ID, TIE_ID
from tests.images import KEY, Service, error, picture
from tests.scripted import call, reply_text, run, scripted, submit, text
from tests.traced import ROWS, costing, stand_in_tools

LABELS = TraceLabels(session_id="s1")
CHICKEN = ROWS[QUICK_ID]


def in_a_turn(work, step="understand"):
    """Run `work()` (a coroutine function) inside a turn and one step; returns (its result, the turn's record)."""

    async def go():
        tracer = Tracer()
        with tracer.turn("turn", LABELS) as root:
            with record("step", step):
                value = await work()
        return value, root

    return run(go())


# ---------------------------------------------------------------- 3. model calls


def test_one_call_under_its_step():
    model = scripted(costing(text("ok"), 0.00042, input_tokens=3900, output_tokens=120))
    _, root = in_a_turn(lambda: call_model(model, [], label="orchestrator-understand"))
    step = root.children[0]
    assert step.name == "understand"
    [model_call] = step.children
    assert model_call.kind == "model" and model_call.name == "orchestrator-understand"
    assert (model_call.input_tokens, model_call.output_tokens) == (3900, 120)
    assert model_call.model == "ScriptedModel"  # the answer names no model: the configured one is kept
    assert model_call.output == {"role": "ai", "content": "ok"}


def test_the_messages_sent_are_recorded():
    from langchain_core.messages import HumanMessage, SystemMessage

    model = scripted(text("ok"))
    messages = [SystemMessage("the prompt"), HumanMessage("hola")]
    _, root = in_a_turn(lambda: call_model(model, messages, label="orchestrator-understand"))
    assert root.children[0].children[0].input == [
        {"role": "system", "content": "the prompt"},
        {"role": "human", "content": "hola"},
    ]


def test_a_reported_cost():
    model = scripted(costing(text("ok"), 0.00042))
    _, root = in_a_turn(lambda: call_model(model, [], label="orchestrator-understand"))
    assert root.children[0].children[0].cost_usd == pytest.approx(0.00042)
    assert root.usage().cost_complete


def test_an_answer_without_a_cost():
    model = scripted(text("ok"))
    _, root = in_a_turn(lambda: call_model(model, [], label="orchestrator-understand"))
    assert root.children[0].children[0].cost_usd is None
    assert not root.usage().cost_complete


def test_a_call_that_is_tried_again():
    model = scripted(RuntimeError("timeout"), costing(text("ok"), 0.0001))
    _, root = in_a_turn(lambda: call_model(model, [], label="orchestrator-understand"))
    first, second = root.children[0].children
    assert first.status == "error" and "timeout" in first.error
    assert first.input_tokens is None and first.cost_usd is None
    assert second.status == "ok"
    assert root.usage().model_calls == 2


def test_a_call_that_fails_twice_is_recorded_twice():
    model = scripted(RuntimeError("timeout"), RuntimeError("timeout again"))

    async def work():
        with pytest.raises(ModelCallError):
            await call_model(model, [], label="search-agent")

    _, root = in_a_turn(work)
    assert [c.status for c in root.children[0].children] == ["error", "error"]


def test_output_that_was_not_valid_is_two_calls():
    from langchain_core.messages import HumanMessage

    model = scripted(call("write_reply", opening="only one sentence"), reply_text())
    bound = bind_record(model, ReplyText, "write_reply", "two sentences")
    result, root = in_a_turn(
        lambda: call_structured(bound, [HumanMessage("x")], ReplyText, name="write_reply", label="orchestrator-reply")
    )
    assert result.opening
    calls = root.children[0].children
    assert [c.name for c in calls] == ["orchestrator-reply", "orchestrator-reply"]
    assert all(c.input_tokens == 120 and c.output_tokens == 30 for c in calls)


def test_the_model_named_in_the_answer_is_recorded():
    model = scripted(reply_text())
    _, root = in_a_turn(lambda: call_model(model, [], label="orchestrator-reply"))
    assert root.children[0].children[0].model == "scripted-model"


def test_the_log_line_of_a_call_is_unchanged(caplog):
    model = scripted(reply_text())
    with caplog.at_level(logging.INFO, logger="tastyai.agents"):
        in_a_turn(lambda: call_model(model, [], label="orchestrator-understand"))
    [line] = [r.getMessage() for r in caplog.records if r.getMessage().startswith("model call")]
    assert line.startswith("model call orchestrator-understand: model=scripted-model input_tokens=120 output_tokens=30 seconds=")


def test_a_call_outside_a_turn_is_not_recorded():
    model = scripted(text("ok"))
    assert run(call_model(model, [], label="search-agent")).content == "ok"


# ---------------------------------------------------------------- 4. tool calls


def test_a_search_that_succeeds():
    tools, _ = stand_in_tools()
    outcome, root = in_a_turn(lambda: tools.call("search_recipes", {"query": "dinner"}), step="search")
    assert outcome.ok
    [tool] = root.children[0].children
    assert tool.kind == "tool" and tool.name == "search_recipes" and tool.status == "ok"
    assert tool.input == {"query": "dinner"}
    assert len(tool.output["recipes"]) == 4


def test_a_tool_error():
    tools, _ = stand_in_tools()
    outcome, root = in_a_turn(lambda: tools.call("search_recipes", {"query": "dinner", "limit": 99}), step="search")
    assert not outcome.ok
    [tool] = root.children[0].children
    assert tool.status == "tool_error" and tool.error == "limit must be between 1 and 25"
    assert tool.output == "limit must be between 1 and 25"


def test_the_connection_is_lost():
    tools, _ = stand_in_tools(gone=True)

    async def work():
        with pytest.raises(ToolsUnavailable):
            await tools.call("get_recipe", {"recipe_id": QUICK_ID})

    _, root = in_a_turn(work, step="present")
    [tool] = root.children[0].children
    assert tool.status == "error" and "gone" in tool.error


def test_a_long_tool_result_is_cut():
    tools, _ = stand_in_tools(search_text="z" * 50_000)
    _, root = in_a_turn(lambda: tools.call("search_recipes", {"query": "dinner"}), step="search")
    description = root.children[0].children[0].output["recipes"][0]["description"]
    assert len(description) == 20_000 + len(" [cut]") and description.endswith("[cut]")


# ---------------------------------------------------------------- 4. the image


def test_an_image_is_generated(tmp_path):
    service = Service(picture(cost=0.008))
    illustrator = Illustrator(KEY, tmp_path, transport=service.transport)
    result, root = in_a_turn(lambda: illustrator(CHICKEN), step="illustrate")
    assert result.status == "generated"
    [image] = root.children[0].children
    assert image.kind == "image" and image.name == "recipe-image"
    assert image.requests == 1 and image.cost_usd == pytest.approx(0.008)
    assert image.metadata["image_status"] == "generated" and image.status == "ok"
    assert image.model == illustrator.model and "Chicken" in image.input
    assert image.output == result.path
    assert root.usage().image_requests == 1 and root.usage().cost_usd == pytest.approx(0.008)


def test_a_stored_image_is_reused(tmp_path):
    service = Service(picture(cost=0.008))
    illustrator = Illustrator(KEY, tmp_path, transport=service.transport)
    run(illustrator(CHICKEN))  # outside a turn: not recorded
    result, root = in_a_turn(lambda: illustrator(CHICKEN), step="illustrate")
    assert result.status == "reused"
    [image] = root.children[0].children
    assert image.metadata["image_status"] == "reused"
    assert image.requests == 0 and image.cost_usd is None
    assert root.usage().cost_complete and root.usage().cost_usd == 0


def test_no_image_could_be_generated(tmp_path):
    service = Service(error(502), error(503))
    illustrator = Illustrator(KEY, tmp_path, transport=service.transport)
    result, root = in_a_turn(lambda: illustrator(CHICKEN), step="illustrate")
    assert result.status == "failed"
    [image] = root.children[0].children
    assert image.status == "error" and image.error.startswith("provider")
    assert image.requests == 2 and image.metadata["image_status"] == "failed"


def test_the_key_of_the_image_service_is_not_recorded(tmp_path):
    service = Service(picture())
    illustrator = Illustrator(KEY, tmp_path, transport=service.transport)
    _, root = in_a_turn(lambda: illustrator(CHICKEN), step="illustrate")
    assert KEY not in repr(root.as_dict())


# ---------------------------------------------------------------- 4. the run of the search agent


def run_search(model, brief=None, **client_options):
    tools, client = stand_in_tools(**client_options)

    async def work():
        agent = await SearchAgent.create(model, tools)
        return await agent.run(brief or SearchBrief(description="low-carb Italian chicken dinner"))

    result, root = in_a_turn(work, step="search")
    return result, root.children[0], client


def test_two_searches_and_a_submit():
    model = scripted(
        call("search_recipes", query="italian chicken"),
        call("search_recipes", query="low carb chicken"),
        submit((QUICK_ID, "quick"), (TIE_ID, "also quick")),
    )
    brief = SearchBrief(description="low-carb Italian chicken dinner", avoid_ingredients=["mushrooms"])
    result, step, _ = run_search(model, brief, short=True)
    assert [r.id for r in result.recipes] == [QUICK_ID, TIE_ID]
    [agent] = step.children
    assert agent.kind == "agent" and agent.name == "search-agent-run"
    assert agent.input["description"] == "low-carb Italian chicken dinner"
    order = [(c.kind, c.name) for c in agent.children]
    assert order[:5] == [
        ("model", "search-agent"),
        ("tool", "search_recipes"),
        ("model", "search-agent"),
        ("tool", "search_recipes"),
        ("model", "search-agent"),
    ]
    assert order[5:] == [("tool", "get_recipe"), ("tool", "get_recipe")]  # the checks of the submitted recipes
    assert agent.output["outcome"] == "found" and agent.output["ids"] == [QUICK_ID, TIE_ID]


def test_a_run_that_fails():
    model = scripted(call("search_recipes", query="dinner"), text("never asked for"))
    result, step, _ = run_search(model, gone=True)
    assert result.outcome == "failed"
    [agent] = step.children
    assert agent.status == "error" and agent.output["outcome"] == "failed"
    assert [c.status for c in agent.find("tool")] == ["error"]


def test_the_step_limit():
    from tastyai.data import settings as S

    model = scripted(*[call("search_recipes", query=f"dinner {n}") for n in range(S.SEARCH_AGENT_MAX_STEPS)])
    result, step, _ = run_search(model)
    [agent] = step.children
    assert len(agent.find("model")) == S.SEARCH_AGENT_MAX_STEPS == result.steps
