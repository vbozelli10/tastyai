"""Sending to LangFuse, against a stand-in for the service on this machine (add-tracing D10, D11, D12, D17).

The real LangFuse package is used; it is pointed at the stand-in with a base URL.
"""

from __future__ import annotations

import json
import logging
import time

import pytest

from tastyai.agents import tracing
from tastyai.agents.tracing import LangfuseSink, Tracer
from tastyai.data import settings as S
from tests.conftest import QUICK_ID, TIE_ID
from tests.scripted import reply_text, run, scripted, understand
from tests.test_orchestrator_tracing import converse, search_model, search_turn
from tests.tracing_service import TracingService, closed_url

SESSION = "session.id"
USER = "user.id"


@pytest.fixture
def service():
    service = TracingService()
    yield service
    service.close()


def make_sink(service: TracingService, base_url: str | None = None) -> LangfuseSink:
    return LangfuseSink(service.public_key, service.secret_key, base_url or service.base_url)


@pytest.fixture
def sinks():
    """Sinks made in a test are shut down at its end, so that no client is left sending."""
    made: list[LangfuseSink] = []

    def make(service, base_url=None):
        sink = make_sink(service, base_url)
        made.append(sink)
        return sink

    yield make
    for sink in made:
        sink.client.shutdown()


# ---------------------------------------------------------------- 8.1 the stand-in


def test_the_stand_in_counts_what_it_gets(service, sinks):
    tracer = Tracer(sinks(service))
    assert tracer.check() == ""
    assert service.checks == 1
    converse(scripted(understand("answer", reply="Hello!")), ["hello"], tracer=tracer)
    assert tracer.send()
    assert service.batches >= 1 and "turn" in service.names()


# ---------------------------------------------------------------- 8.2 the LangFuse sink


def test_a_turn_arrives_with_its_steps_calls_and_session(service, sinks):
    tracer = Tracer(sinks(service))
    session = search_turn(tracer=tracer)
    assert tracer.send()
    [turn] = session.turns
    spans = [s for s in service.spans if s.trace_id == turn.trace.trace_id]
    names = [s.name for s in spans]
    for name in ("turn", "understand", "search", "search-agent-run", "search-agent", "search_recipes", "orchestrator-reply", "localize", "remember"):
        assert name in names, name
    types = {s.name: s.attributes.get("langfuse.observation.type") for s in spans}
    assert types["turn"] == "agent" and types["search"] == "chain" and types["search-agent-run"] == "agent"
    assert types["search-agent"] == "generation" and types["search_recipes"] == "tool"
    assert {s.attributes.get(SESSION) for s in spans} == {session.conversation.session_id}
    by_id = {s.span_id: s for s in spans}
    root = next(s for s in spans if s.name == "turn")
    assert root.parent_id == "" and root.attributes["langfuse.trace.tags"] == [S.TRACE_TAG]
    agent = next(s for s in spans if s.name == "search-agent-run")
    assert by_id[agent.parent_id].name == "search"
    call = next(s for s in spans if s.name == "orchestrator-understand")
    assert call.attributes["langfuse.observation.usage_details"] == '{"input": 120, "output": 30}'
    usage = json.loads(root.attributes["langfuse.observation.metadata.usage"])
    assert usage == turn.usage.as_dict() and usage["model_calls"] == 4
    assert json.loads(root.attributes["langfuse.observation.metadata.action"]) == "search"


def test_each_turn_is_its_own_trace(service, sinks):
    tracer = Tracer(sinks(service))
    model = scripted(understand("answer", reply="a"), understand("answer", reply="b"))
    session = converse(model, ["one", "two"], tracer=tracer)
    tracer.send()
    roots = [s for s in service.spans if s.name == "turn"]
    assert len(roots) == 2 and all(r.parent_id == "" for r in roots)
    assert {r.trace_id for r in roots} == {t.trace.trace_id for t in session.turns}


def test_no_content_reaches_the_service(service, sinks):
    tracer = Tracer(sinks(service), content=False)
    search_turn(tracer=tracer)
    tracer.send()
    for span in service.spans:
        for key in span.attributes:
            assert not key.endswith((".input", ".output")), (span.name, key)
    assert service.attribute(USER) == {None}


# ---------------------------------------------------------------- 8.3 on when both keys are set


def keys(monkeypatch, public=None, secret=None, base_url=None):
    for name, value in ((S.TRACE_PUBLIC_KEY_VAR, public), (S.TRACE_SECRET_KEY_VAR, secret), (S.TRACE_BASE_URL_VAR, base_url)):
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)


def test_both_keys_set(service, monkeypatch):
    keys(monkeypatch, service.public_key, service.secret_key, service.base_url)
    tracer = tracing.from_environment()
    try:
        assert tracer.on and isinstance(tracer.sink, LangfuseSink)
    finally:
        tracer.sink.client.shutdown()


def test_no_key_set(monkeypatch):
    keys(monkeypatch)
    tracer = tracing.from_environment()
    assert not tracer.on and tracer.reason == "no_keys"
    assert tracing.describe_reason(tracer.reason) == "no LangFuse keys are set"


def test_one_key_missing(monkeypatch):
    keys(monkeypatch, public="pk-lf-only-this-one")
    tracer = tracing.from_environment()
    assert not tracer.on and tracer.reason == f"missing_key:{S.TRACE_SECRET_KEY_VAR}"
    assert tracing.describe_reason(tracer.reason) == "LANGFUSE_SECRET_KEY is not set"


def test_switched_off_with_the_keys_set(service, monkeypatch):
    keys(monkeypatch, service.public_key, service.secret_key, service.base_url)
    tracer = tracing.from_environment(switched_off=True)
    assert not tracer.on and tracer.reason == "switched_off"
    converse(scripted(understand("answer", reply="ok")), ["hi"], tracer=tracer)
    assert service.batches == 0 and service.checks == 0


def test_content_setting(monkeypatch):
    keys(monkeypatch)
    monkeypatch.setenv(S.TRACE_CONTENT_VAR, "off")
    assert not tracing.from_environment().content
    monkeypatch.setenv(S.TRACE_CONTENT_VAR, "")
    assert tracing.from_environment().content


# ---------------------------------------------------------------- 8.4 the check of the keys


def test_keys_that_are_refused(sinks):
    service = TracingService(keys="refuse")
    try:
        tracer = Tracer(sinks(service))
        assert tracer.check() == "rejected"
        assert not tracer.on and tracer.reason == "rejected"
        [turn] = converse(scripted(understand("answer", reply="Hello!")), ["hello"], tracer=tracer).turns
        assert turn.reply == "Hello!" and turn.trace.status == "off" and turn.trace.reason == "rejected"
    finally:
        service.close()


def test_the_service_cannot_be_reached(sinks):
    service = TracingService()
    tracer = Tracer(sinks(service, base_url=closed_url()))
    service.close()
    started = time.monotonic()
    assert tracer.check() == "unreachable"
    assert time.monotonic() - started <= S.TRACE_CHECK_TIMEOUT_S + 0.5


def test_a_service_that_does_not_answer_in_time(sinks):
    service = TracingService(keys="slow", delay_s=S.TRACE_CHECK_TIMEOUT_S + 3)
    try:
        tracer = Tracer(sinks(service))
        started = time.monotonic()
        assert tracer.check() == "unreachable"
        assert time.monotonic() - started <= S.TRACE_CHECK_TIMEOUT_S + 0.5
    finally:
        service.close()


def test_keys_that_are_accepted_are_checked_once(service, sinks):
    tracer = Tracer(sinks(service))
    assert tracer.check() == "" and tracer.check() == ""
    assert tracer.on and service.checks == 1


# ---------------------------------------------------------------- 8.5 the service during a session


def test_the_service_goes_away_during_a_session(sinks):
    service = TracingService()
    tracer = Tracer(sinks(service))
    model = scripted(*[understand("answer", reply=f"answer {n}") for n in range(3)])

    async def go():
        from tastyai.agents.orchestrator import Conversation

        conversation = Conversation(model, lambda brief: None, None, tracer=tracer)
        first = [await conversation.send(m) for m in ("one", "two")]
        tracer.send()
        service.close()
        third = await conversation.send("three")
        return first, third

    first, third = run(go())
    assert [t.reply for t in first] == ["answer 0", "answer 1"]
    assert third.reply == "answer 2"
    started = time.monotonic()
    tracer.send()
    assert time.monotonic() - started <= S.TRACE_SEND_TIMEOUT_S + 0.5


def test_a_slow_tracing_service(sinks):
    service = TracingService(ingest_delay_s=3)
    try:
        traced = search_turn(tracer=Tracer(sinks(service))).turns[0]
        plain = search_turn(tracer=Tracer()).turns[0]
        assert traced.usage.seconds <= plain.usage.seconds + 0.1
    finally:
        service.close()


# ---------------------------------------------------------------- 8.6 sending at the end


def test_the_conversation_ends(service, sinks):
    tracer = Tracer(sinks(service))
    [turn] = converse(scripted(understand("answer", reply="Bye!")), ["bye"], tracer=tracer).turns
    assert tracer.send()
    assert turn.trace.trace_id in {s.trace_id for s in service.spans if s.name == "turn"}


def test_the_service_cannot_be_reached_at_the_end(sinks):
    service = TracingService()
    tracer = Tracer(sinks(service))
    converse(scripted(understand("answer", reply="ok")), ["hi"], tracer=tracer)
    service.close()
    started = time.monotonic()
    tracer.send()
    assert time.monotonic() - started <= S.TRACE_SEND_TIMEOUT_S + 0.5


# ---------------------------------------------------------------- 8.7 a failure inside a step


class BreakingSink(LangfuseSink):
    def open(self, record, labels):
        if record.name == "search-agent-run":
            raise RuntimeError("the sink broke")
        super().open(record, labels)


def test_recording_fails_inside_a_step(service, caplog):
    sink = BreakingSink(service.public_key, service.secret_key, service.base_url)
    try:
        tracer = Tracer(sink)
        model = scripted(
            understand("search", description="low-carb Italian dinner", low_carb=True),
            reply_text(),
            understand("answer", reply="Anything else?"),
        )
        with caplog.at_level(logging.WARNING, logger="tastyai.agents"):
            session = converse(model, ["a low-carb Italian dinner", "thanks"], searcher=search_model(QUICK_ID, TIE_ID), tracer=tracer)
        first, second = session.turns
        assert first.reply.startswith("Good choice of dinner!") and [r.id for r in first.result.recipes] == [QUICK_ID, TIE_ID]
        assert first.trace.status == "failed"
        assert len([r for r in caplog.records if "tracing failed" in r.message]) == 1
        assert second.trace.status == "on"  # the next turn is traced again
        tracer.send()
        roots = [s for s in service.spans if s.name == "turn"]
        assert len(roots) == 2 and all(r.parent_id == "" for r in roots)  # nothing was left open
        assert "search-agent-run" not in service.names()
    finally:
        sink.client.shutdown()


# ---------------------------------------------------------------- only our records are sent


def test_spans_of_other_libraries_are_not_sent(service, sinks):
    """The MCP client makes its own span, with `gen_ai.*` attributes, for each tool call: it is not sent."""
    from opentelemetry import trace

    tracer = Tracer(sinks(service))

    def tool_call_of_another_library():
        with tracing.record("tool", "search_recipes"):
            other = trace.get_tracer("mcp.client")
            with other.start_as_current_span("tools/call search_recipes") as span:
                span.set_attribute("gen_ai.operation.name", "execute_tool")
                span.set_attribute("gen_ai.tool.name", "search_recipes")

    async def go():
        with tracer.turn("turn", tracing.TraceLabels(session_id="s")):
            tool_call_of_another_library()

    run(go())
    assert tracer.send()
    assert sorted(service.names()) == ["search_recipes", "turn"]
