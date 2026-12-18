"""The record of a turn, the usage and the tracer, without any tracing service (add-tracing D4 to D9)."""

from __future__ import annotations

import asyncio
import logging
import subprocess
import sys

import pytest

from tastyai.agents import tracing
from tastyai.agents.tracing import Record, TraceLabels, Tracer, Usage, record
from tastyai.data import settings as S
from tests.conftest import PROJECT_ROOT
from tests.traced import KeepingSink

LABELS = TraceLabels(session_id="s1", user="ana")


# ---------------------------------------------------------------- 1. setup


def test_tracing_settings():
    assert S.TRACE_PUBLIC_KEY_VAR == "LANGFUSE_PUBLIC_KEY"
    assert S.TRACE_SECRET_KEY_VAR == "LANGFUSE_SECRET_KEY"
    assert S.TRACE_BASE_URL_VAR == "LANGFUSE_BASE_URL"
    assert S.TRACE_CONTENT_VAR == "TASTYAI_TRACE_CONTENT"
    assert S.TRACE_CHECK_TIMEOUT_S == 5
    assert S.TRACE_SEND_TIMEOUT_S == 10
    assert S.TRACE_MAX_TEXT_CHARS == 20_000
    assert S.TRACE_TAG == "tastyai"


def test_env_example_names_the_tracing_variables_without_values():
    lines = (PROJECT_ROOT / ".env.example").read_text().splitlines()
    for name in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_BASE_URL", "TASTYAI_TRACE_CONTENT"):
        assert f"{name}=" in lines, name  # present, and with an empty value


def test_tracing_imports_without_langfuse():
    code = "import sys, tastyai.agents.tracing, tastyai.agents.orchestrator; print('langfuse' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "False"


def test_empty_usage():
    usage = Usage()
    assert (usage.model_calls, usage.input_tokens, usage.output_tokens, usage.cost_usd) == (0, 0, 0, 0.0)
    assert usage.cost_complete
    assert (usage.tool_calls, usage.image_requests) == (0, 0)


# ---------------------------------------------------------------- 2. the record


def test_records_nest_with_kind_name_time_and_status():
    tracer = Tracer()
    with tracer.turn("turn", LABELS, input="hello") as root:
        with record("step", "understand"):
            with record("model", "orchestrator-understand", model="m") as call:
                call.put(output="ok", input_tokens=10, output_tokens=2, cost_usd=0.001, answered=True)
        with record("step", "respond"):
            pass
    assert root.names() == ["understand", "respond"]
    understand = root.children[0]
    assert understand.kind == "step"
    assert understand.names() == ["orchestrator-understand"]
    assert understand.children[0].model == "m"
    assert all(r.status == "ok" and r.seconds >= 0 and r.started > 0 for r in root.walk())


def test_a_record_that_fails_keeps_the_error_and_raises_it():
    tracer = Tracer()
    with pytest.raises(ValueError):
        with tracer.turn("turn", LABELS) as root:
            with record("tool", "search_recipes"):
                raise ValueError("bad argument")
    tool = root.children[0]
    assert tool.status == "error"
    assert "bad argument" in tool.error
    assert root.status == "error"


def test_no_record_outside_a_turn():
    with record("model", "search-agent") as rec:
        assert rec is None
    tracing.put(output="nothing")  # does nothing, raises nothing
    assert tracing.current() is None


def test_records_of_tasks_go_under_the_record_open_when_the_task_was_made():
    async def work(name: str, delay: float):
        await asyncio.sleep(delay)
        with record("step", name):
            await asyncio.sleep(0)
            with record("model", f"{name}-call"):
                await asyncio.sleep(delay)

    async def turn():
        tracer = Tracer()
        with tracer.turn("turn", LABELS) as root:
            with record("step", "present"):
                pass
            # two steps side by side, as localize and illustrate run
            await asyncio.gather(asyncio.create_task(work("localize", 0.01)), asyncio.create_task(work("illustrate", 0)))
        return root

    root = asyncio.run(turn())
    assert sorted(root.names()) == ["illustrate", "localize", "present"]
    for step in root.children:
        if step.name != "present":
            assert step.names() == [f"{step.name}-call"]


def test_record_from_a_thread_goes_under_its_parent():
    def save():
        with record("span", "save"):
            pass

    async def turn():
        tracer = Tracer()
        with tracer.turn("turn", LABELS) as root:
            with record("step", "remember"):
                await asyncio.to_thread(save)
        return root

    root = asyncio.run(turn())
    assert root.children[0].names() == ["save"]


def test_usage_of_a_search_turn():
    tracer = Tracer()
    with tracer.turn("turn", LABELS) as root:
        with record("step", "understand"):
            with record("model", "orchestrator-understand") as c:
                c.put(input_tokens=3900, output_tokens=120, cost_usd=0.0004, answered=True)
        with record("step", "search"):
            with record("agent", "search-agent-run"):
                for _ in range(3):
                    with record("model", "search-agent") as c:
                        c.put(input_tokens=1000, output_tokens=50, cost_usd=0.0001, answered=True)
                for _ in range(3):
                    with record("tool", "search_recipes"):
                        pass
            with record("model", "orchestrator-reply") as c:
                c.put(input_tokens=400, output_tokens=40, cost_usd=0.00006, answered=True)
        with record("step", "localize"):
            with record("model", "orchestrator-translate") as c:
                c.put(input_tokens=700, output_tokens=300, cost_usd=0.0002, answered=True)
    usage = root.usage()
    assert usage.model_calls == 6
    assert usage.tool_calls == 3
    assert usage.input_tokens == 3900 + 3000 + 400 + 700
    assert usage.output_tokens == 120 + 150 + 40 + 300
    assert usage.cost_usd == pytest.approx(0.0004 + 0.0003 + 0.00006 + 0.0002)
    assert usage.cost_complete
    assert usage.seconds == root.seconds


def test_cost_of_a_turn_with_an_image():
    tracer = Tracer()
    with tracer.turn("turn", LABELS) as root:
        with record("step", "present"):
            with record("model", "orchestrator-understand") as c:
                c.put(cost_usd=0.0012, answered=True)
        with record("step", "illustrate"):
            with record("image", "recipe-image") as image:
                image.put(cost_usd=0.008, requests=1, answered=True)
    usage = root.usage()
    assert usage.cost_usd == pytest.approx(0.0092)
    assert usage.image_requests == 1


def test_no_cost_reported_makes_the_total_incomplete():
    tracer = Tracer()
    with tracer.turn("turn", LABELS) as root:
        for cost in (0.0003, None, 0.0002):
            with record("model", "orchestrator-understand") as c:
                c.put(cost_usd=cost, input_tokens=10, output_tokens=1, answered=True)
    usage = root.usage()
    assert usage.cost_usd == pytest.approx(0.0005)
    assert not usage.cost_complete


def test_a_call_with_no_answer_has_no_tokens_and_no_cost():
    tracer = Tracer()
    with tracer.turn("turn", LABELS) as root:
        with record("model", "orchestrator-understand") as c:
            c.fail(TimeoutError("no answer"))
        with record("model", "orchestrator-understand") as c:
            c.put(cost_usd=0.0001, input_tokens=10, output_tokens=1, answered=True)
    usage = root.usage()
    assert usage.model_calls == 2
    assert root.children[0].input_tokens is None and root.children[0].cost_usd is None
    assert usage.cost_complete  # nothing was charged for the call that got no answer


def test_usage_adds_up_for_a_session():
    a = Usage(model_calls=2, input_tokens=10, cost_usd=0.1, seconds=1.0)
    b = Usage(model_calls=3, input_tokens=5, cost_usd=0.2, cost_complete=False, seconds=2.0)
    total = tracing.NO_USAGE + a + b
    assert (total.model_calls, total.input_tokens, total.turns) == (5, 15, 2)
    assert total.cost_usd == pytest.approx(0.3)
    assert not total.cost_complete


def test_a_long_text_is_cut_with_a_mark():
    tracer = Tracer()
    with tracer.turn("turn", LABELS) as root:
        with record("tool", "search_recipes") as tool:
            tool.put(output={"recipes": "x" * 50_000})
    text = root.children[0].output["recipes"]
    assert text == "x" * 20_000 + S.TRACE_CUT_MARK


def test_a_short_text_is_kept_whole():
    tracer = Tracer()
    reply = "y" * 800
    with tracer.turn("turn", LABELS, input="hi") as root:
        root.put(output=reply)
    assert root.output == reply


def test_content_off_is_left_out_before_the_sink():
    sink = KeepingSink()
    tracer = Tracer(sink, content=False)
    with tracer.turn("turn", LABELS, input="I'm vegetarian") as root:
        with record("model", "orchestrator-understand", input=[{"role": "system", "content": "prompt"}]) as c:
            c.put(output="search", input_tokens=10, output_tokens=2, cost_usd=0.001, answered=True)
        root.put(output="Here are three recipes")
    for _, _, given_input, given_output, labels in sink.opened:
        assert given_input is None and given_output is None
        assert labels is None or labels.user is None
    for _, given_input, given_output, _ in sink.closed:
        assert given_input is None and given_output is None
    assert root.usage().input_tokens == 10 and root.usage().cost_usd == pytest.approx(0.001)


def test_a_sink_that_raises_never_breaks_the_work(caplog):
    sink = KeepingSink(fail_on="open", fail_at=1)  # the turn opens; the next opening raises
    tracer = Tracer(sink)
    done = []
    with caplog.at_level(logging.WARNING, logger="tastyai.agents"):
        with tracer.turn("turn", LABELS) as root:
            with record("step", "understand"):
                with record("model", "orchestrator-understand"):
                    done.append("call")
                done.append("step")
            with record("step", "respond"):
                done.append("respond")
    assert done == ["call", "step", "respond"]
    assert tracer.report(root).status == "failed"
    assert len([r for r in caplog.records if "tracing failed" in r.message]) == 1
    assert len(sink.opened) == 1  # nothing more was opened for that turn
    assert [c[0] for c in sink.closed] == ["turn"]  # what was opened was closed


def test_report_of_a_turn():
    tracer = Tracer(KeepingSink())
    with tracer.turn("turn", LABELS) as root:
        pass
    report = tracer.report(root)
    assert report.status == "on" and report.trace_id == "trace-1"
    off = Tracer(reason="no_keys")
    with off.turn("turn", LABELS) as root:
        pass
    assert off.report(root) == tracing.TraceReport(status="off", reason="no_keys")
